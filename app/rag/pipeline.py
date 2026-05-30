"""
RAG Pipeline chính — LangChain Agent with Tool Calling + Model Fallback.

Logic fallback:
  Thử model 1 → nếu 429/quota → thử model 2 → nếu 429/quota → thử model 3 → ...
  Mỗi model có quota riêng biệt, cùng 1 API key.
"""
from __future__ import annotations

import logging
import time
import threading
from datetime import datetime
from typing import AsyncIterator, List, Optional

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langgraph.prebuilt import create_react_agent

from app.config import get_settings
from app.tools import ALL_TOOLS
from app.rag.prompt_templates import SYSTEM_PROMPT, SYMPTOM_SPECIALTY_MAP
from app.services.intent_classifier import classify, Intent
from app.services.direct_handler import handle_direct

log = logging.getLogger(__name__)
settings = get_settings()


_QUOTA_ERROR_CODES = {429, 503}
_QUOTA_KEYWORDS = [
    "quota", "rate limit", "resource_exhausted",
    "RESOURCE_EXHAUSTED", "too many requests",
    "quota exceeded", "rateLimitExceeded",
]


def _is_quota_error(error: Exception) -> bool:
    """Kiểm tra xem error có phải quota/rate-limit không."""
    err_str = str(error).lower()
    return any(kw.lower() in err_str for kw in _QUOTA_KEYWORDS)


# ── Model Fallback Manager ────────────────────────────────────────────────────

class ModelFallbackManager:
    """
    Quản lý danh sách model theo thứ tự ưu tiên.
    Khi model hiện tại hết quota → tự động chuyển sang model tiếp theo.
    Cooldown 60s trước khi retry model đã bị quota.
    """

    COOLDOWN_SECONDS = 60  # Google reset quota mỗi phút

    def __init__(self, models: List[str], api_key: str):
        self._models = models
        self._api_key = api_key
        self._current_index = 0
        self._cooldowns: dict = {}   # model_name → cooldown_until (timestamp)
        self._lock = threading.Lock()

        log.info("🤖 ModelFallbackManager: %d model(s) configured", len(models))
        for i, m in enumerate(models):
            log.info("   [%d] %s%s", i + 1, m, " ← primary" if i == 0 else "")

    @property
    def current_model(self) -> str:
        return self._models[self._current_index]

    def get_active_model(self) -> str:
        """Trả về model đang active (không trong cooldown)."""
        with self._lock:
            now = time.time()
            for attempt in range(len(self._models)):
                idx = (self._current_index + attempt) % len(self._models)
                model = self._models[idx]
                cooldown_until = self._cooldowns.get(model, 0)
                if now >= cooldown_until:
                    if attempt > 0:
                        log.info("⚡ Sử dụng model fallback [%d]: %s", idx + 1, model)
                    self._current_index = idx
                    return model

            # Tất cả models đang cooldown → chờ model hết cooldown sớm nhất
            earliest_model = min(self._cooldowns, key=lambda m: self._cooldowns[m])
            wait_time = self._cooldowns[earliest_model] - now
            log.warning(
                "⏳ Tất cả %d model đang bị rate limit. Chờ %.0fs...",
                len(self._models), wait_time,
            )
            time.sleep(max(1, wait_time))
            self._current_index = self._models.index(earliest_model)
            return earliest_model

    def mark_quota_exceeded(self, model: str):
        """Đánh dấu model bị quota, bật cooldown và chuyển sang model tiếp theo."""
        with self._lock:
            if model not in self._models:
                return
            until = time.time() + self.COOLDOWN_SECONDS
            self._cooldowns[model] = until
            idx = self._models.index(model)
            next_idx = (idx + 1) % len(self._models)
            next_model = self._models[next_idx]
            self._current_index = next_idx
            log.warning(
                "🚫 Model [%d] '%s' hết quota! Cooldown %ds. Chuyển sang '%s'.",
                idx + 1, model, self.COOLDOWN_SECONDS, next_model,
            )

    def build_llm(self, model: Optional[str] = None) -> ChatGoogleGenerativeAI:
        """Tạo LLM instance cho model được chỉ định (hoặc model hiện tại)."""
        target = model or self.get_active_model()
        return ChatGoogleGenerativeAI(
            model=target,
            google_api_key=self._api_key,
            temperature=0.3,
            max_tokens=2048,
            # max_retries=0: tắt retry nội bộ của LangChain
            # để lỗi 429 được bắt NGAY bởi fallback logic của chúng ta
            # thay vì chờ 2+4+8+16+32s = ~1 phút
            max_retries=0,
        )


# ── Singleton Manager ─────────────────────────────────────────────────────────
_fallback_manager: Optional[ModelFallbackManager] = None


def get_fallback_manager() -> ModelFallbackManager:
    global _fallback_manager
    if _fallback_manager is None:
        _fallback_manager = ModelFallbackManager(
            models=settings.model_priority_list,
            api_key=settings.GOOGLE_API_KEY,
        )
    return _fallback_manager


# ── RAG Agent ─────────────────────────────────────────────────────────────────

class BookingHealthRAG:
    """
    ReAct Agent: Gemini + 6 SQL/Geocoding tools.
    Tự động fallback sang model khác khi hết quota (429).
    """

    def __init__(self):
        self.manager = get_fallback_manager()
        # Build agent với model hiện tại
        self._build_agent(self.manager.get_active_model())

    def _build_agent(self, model_name: str):
        """(Re)build agent với model mới."""
        log.info("🔧 Building agent with model: %s", model_name)
        llm = self.manager.build_llm(model_name)
        self.agent = create_react_agent(model=llm, tools=ALL_TOOLS)
        self._current_model = model_name
        log.info("✅ Agent ready — model=%s, tools=%d", model_name, len(ALL_TOOLS))

    def _build_system_message(self, user_location: dict | None) -> str:
        loc_str = (
            f"lat={user_location['lat']}, lon={user_location['lon']}"
            if user_location
            else "Chưa cung cấp"
        )
        return SYSTEM_PROMPT.format(
            symptom_map=SYMPTOM_SPECIALTY_MAP,
            current_time=datetime.now().strftime("%d/%m/%Y %H:%M"),
            user_location=loc_str,
        )

    def _invoke_with_fallback(self, messages: list) -> str:
        """
        Gọi agent với tự động fallback:
        - Nếu bị 429/quota → đánh dấu cooldown model hiện tại, build lại agent với model mới, retry.
        - Thử tối đa len(models) lần.
        """
        max_attempts = len(self.manager._models)

        for attempt in range(max_attempts):
            active_model = self.manager.get_active_model()

            # Rebuild agent nếu model đã thay đổi
            if active_model != self._current_model:
                self._build_agent(active_model)

            try:
                response = self.agent.invoke({"messages": messages})
                last_msg = response["messages"][-1]
                return last_msg.content

            except Exception as e:
                if _is_quota_error(e):
                    log.warning(
                        "⚠️  Attempt %d/%d — Model '%s' hết quota: %s",
                        attempt + 1, max_attempts, active_model, str(e)[:120],
                    )
                    self.manager.mark_quota_exceeded(active_model)
                    # Nếu còn model khác thì tiếp tục retry
                    if attempt < max_attempts - 1:
                        continue
                    else:
                        return (
                            "⚠️ Tất cả model AI đang bị giới hạn tạm thời. "
                            "Vui lòng thử lại sau 1 phút."
                        )
                else:
                    log.error("Agent error (non-quota): %s", e)
                    return (
                        "Xin lỗi, tôi đang gặp sự cố kỹ thuật. "
                        "Vui lòng thử lại sau hoặc liên hệ hỗ trợ."
                    )

        return "Xin lỗi, không thể xử lý yêu cầu lúc này. Vui lòng thử lại."

    async def _astream_with_fallback(self, messages: list):
        """
        Async streaming với fallback — nếu bị quota thì rebuild agent và retry.
        """
        max_attempts = len(self.manager._models)

        for attempt in range(max_attempts):
            active_model = self.manager.get_active_model()

            if active_model != self._current_model:
                self._build_agent(active_model)

            try:
                async for chunk in self.agent.astream(
                    {"messages": messages},
                    stream_mode="values",
                ):
                    last = chunk["messages"][-1]
                    if hasattr(last, "content") and isinstance(last.content, str) and last.content:
                        yield last.content
                return  # Thành công → thoát

            except Exception as e:
                if _is_quota_error(e):
                    log.warning(
                        "⚠️  Stream attempt %d/%d — Model '%s' hết quota.",
                        attempt + 1, max_attempts, active_model,
                    )
                    self.manager.mark_quota_exceeded(active_model)
                    if attempt < max_attempts - 1:
                        yield f"\n\n_(Đang chuyển sang model dự phòng, vui lòng chờ...)_\n"
                        continue
                    else:
                        yield (
                            "⚠️ Tất cả model AI đang bị giới hạn tạm thời. "
                            "Vui lòng thử lại sau 1 phút."
                        )
                else:
                    log.error("Streaming agent error: %s", e)
                    yield "Xin lỗi, đã xảy ra lỗi. Vui lòng thử lại."
                return

    # ── Public API ────────────────────────────────────────────────────

    def chat(
        self,
        question: str,
        chat_history: list | None = None,
        user_location: dict | None = None,
    ) -> str:
        """Synchronous chat — Hybrid: Direct Handler → LLM fallback."""
        # ── Layer 1: Intent classification (< 1ms, không tốn quota) ──────────
        classified = classify(question)
        log.info(
            "🎯 Intent: %s (confidence=%.2f) | specialty=%s",
            classified.intent, classified.confidence, classified.specialty,
        )

        # ── Layer 2: Direct handler nếu confidence cao và không có history phức tạp ──
        # Chỉ dùng direct handler khi câu hỏi đứng độc lập (không cần context)
        history_len = len(chat_history or [])
        use_direct = classified.confidence >= 0.75 and (
            classified.intent not in ("unknown", "check_schedule", "find_nearby")
        )

        if use_direct:
            direct_response = handle_direct(classified, question)
            if direct_response:
                log.info("⚡ Direct response (no LLM used) for intent: %s", classified.intent)
                return direct_response

        # ── Layer 3: Fallback sang LLM Agent cho câu phức tạp ──────────────
        log.info("🤖 Routing to LLM agent for intent: %s", classified.intent)
        messages = [SystemMessage(content=self._build_system_message(user_location))]
        for msg in (chat_history or []):
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            else:
                messages.append(AIMessage(content=msg["content"]))
        messages.append(HumanMessage(content=question))
        return self._invoke_with_fallback(messages)

    async def chat_stream(
        self,
        question: str,
        chat_history: list | None = None,
        user_location: dict | None = None,
    ) -> AsyncIterator[str]:
        """Async streaming chat — Hybrid: Direct Handler → LLM fallback."""
        # ── Layer 1: Intent classification ────────────────────────────────────
        classified = classify(question)

        # ── Layer 2: Direct handler (không stream vì response ngắn) ──────────
        use_direct = classified.confidence >= 0.75 and (
            classified.intent not in ("unknown", "check_schedule", "find_nearby")
        )

        if use_direct:
            direct_response = handle_direct(classified, question)
            if direct_response:
                log.info("⚡ Direct stream response for intent: %s", classified.intent)
                # Giả lập stream bằng cách yield từng đoạn nhỏ
                chunk_size = 80
                for i in range(0, len(direct_response), chunk_size):
                    yield direct_response[i:i + chunk_size]
                return

        # ── Layer 3: LLM Agent streaming ──────────────────────────────────────
        log.info("🤖 LLM streaming for intent: %s", classified.intent)
        messages = [SystemMessage(content=self._build_system_message(user_location))]
        for msg in (chat_history or []):
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            else:
                messages.append(AIMessage(content=msg["content"]))
        messages.append(HumanMessage(content=question))
        async for chunk in self._astream_with_fallback(messages):
            yield chunk


# ── Singleton RAG instance ────────────────────────────────────────────────────
_rag_instance: Optional[BookingHealthRAG] = None


def get_rag() -> BookingHealthRAG:
    global _rag_instance
    if _rag_instance is None:
        _rag_instance = BookingHealthRAG()
    return _rag_instance
