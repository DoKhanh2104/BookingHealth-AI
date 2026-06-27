"""
RAG Pipeline chính — LangChain Agent with Tool Calling + Model Fallback.

Logic fallback:
  Thử model 1 → nếu 429/quota → thử model 2 → nếu 429/quota → thử model 3 → ...
  Mỗi model có quota riêng biệt, cùng 1 API key.
"""
from __future__ import annotations

import json
import logging
import re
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
from app.services.intent_classifier import classify, classify_with_context, Intent
from app.services.direct_handler import handle_direct
from app.services.screening_log import log_screening
from app.services.few_shot import get_few_shot_section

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


def _extract_doctors(messages: list) -> list:
    """Quét các message (đặc biệt là tool output JSON) để gom danh sách bác sĩ {id, name, specialty}.

    Dùng cho nút "Xem chi tiết" ở frontend. Tự loại trùng theo id, tối đa 6 bác sĩ.
    """
    seen: dict = {}
    for m in messages:
        content = getattr(m, "content", None)
        if not isinstance(content, str) or "doctor_id" not in content:
            continue
        try:
            data = json.loads(content)
        except Exception:
            continue
        docs = data.get("doctors") if isinstance(data, dict) else None
        if not docs:
            continue
        for d in docs:
            did = d.get("doctor_id")
            if did and did not in seen:
                rating = d.get("avg_rating")
                fee = d.get("fee")
                seen[did] = {
                    "id": did,
                    "name": d.get("name"),
                    "specialty": d.get("specialties"),
                    "rating": rating if isinstance(rating, (int, float)) else None,
                    "fee": fee if isinstance(fee, str) and "Chưa" not in fee else None,
                    "clinic": d.get("clinic"),
                }
    return list(seen.values())[:6]


# Intent không phụ thuộc ngữ cảnh hội thoại → vẫn cho phép trả lời mẫu nhanh dù giữa chừng.
_CONTEXT_FREE_INTENTS = {
    Intent.GREETING, Intent.PLATFORM_INFO, Intent.LIST_SPECIALTIES, Intent.BOOKING_GUIDE,
}


# ── Phát hiện CẤP CỨU (ưu tiên trước mọi layer — an toàn tính mạng) ──────────────
_EMERGENCY_PATTERNS = re.compile(
    r"(đau\s*thắt\s*ngực|đau\s*ngực\s*(dữ dội|trái|nhiều|kéo dài)|"
    r"khó\s*thở\s*(nặng|dữ dội|nhiều)|vã\s*mồ\s*hôi|nhồi\s*máu|đột\s*quỵ|tai\s*biến|"
    r"méo\s*miệng|liệt\s*(nửa người|tay|chân|mặt)|co\s*giật|ngất\s*xỉu|bất\s*tỉnh|"
    r"hôn\s*mê|ngừng\s*thở|tím\s*tái|sốc\s*phản\s*vệ|"
    r"chảy\s*máu\s*(nhiều|ồ ạt|không cầm|không ngừng)|"
    r"tự\s*tử|tự\s*sát|ngộ\s*độc\s*nặng)",
    re.IGNORECASE,
)

_EMERGENCY_MSG = (
    "**CẢNH BÁO KHẨN CẤP**\n\n"
    "Các dấu hiệu bạn mô tả có thể là tình huống **cấp cứu nguy hiểm đến tính mạng** "
    "(ví dụ nhồi máu cơ tim, đột quỵ...).\n\n"
    "Hãy **GỌI NGAY 115** hoặc đến phòng cấp cứu bệnh viện gần nhất **ngay lập tức**. "
    "Tuyệt đối không tự ý dùng thuốc khi chưa có chỉ định của bác sĩ.\n\n"
    "BookingHealth chỉ hỗ trợ đặt lịch khám thông thường, **không thay thế cấp cứu y tế**."
)


def _detect_emergency(question: str) -> bool:
    return bool(_EMERGENCY_PATTERNS.search(question or ""))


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

        log.info("ModelFallbackManager: %d model(s) configured", len(models))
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
                "Model [%d] '%s' hết quota! Cooldown %ds. Chuyển sang '%s'.",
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
        log.info("Building agent with model: %s", model_name)
        llm = self.manager.build_llm(model_name)
        self.agent = create_react_agent(model=llm, tools=ALL_TOOLS)
        self._current_model = model_name
        log.info("Agent ready — model=%s, tools=%d", model_name, len(ALL_TOOLS))

    def _build_system_message(self, user_location: dict | None) -> str:
        loc_str = (
            f"lat={user_location['lat']}, lon={user_location['lon']}"
            if user_location
            else "Chưa cung cấp"
        )
        return SYSTEM_PROMPT.format(
            symptom_map=SYMPTOM_SPECIALTY_MAP,
            few_shot_examples=get_few_shot_section(),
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
                msgs = response["messages"]
                return msgs[-1].content, _extract_doctors(msgs)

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
                            "Vui lòng thử lại sau 1 phút.",
                            [],
                        )
                else:
                    log.error("Agent error (non-quota): %s", e)
                    return (
                        "Xin lỗi, tôi đang gặp sự cố kỹ thuật. "
                        "Vui lòng thử lại sau hoặc liên hệ hỗ trợ.",
                        [],
                    )

        return "Xin lỗi, không thể xử lý yêu cầu lúc này. Vui lòng thử lại.", []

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
                        "Stream attempt %d/%d — Model '%s' hết quota.",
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
        user_id: int | None = None,
    ) -> dict:
        """Synchronous chat — Hybrid: Direct Handler → LLM fallback.

        Trả về dict {"answer": str, "doctors": [...], "screening_id": int|None}.
        `screening_id` là id bản ghi nhật ký sàng lọc — frontend gửi kèm khi đánh giá hữu ích.
        """
        # ── Layer 0: Chặn CẤP CỨU trước tiên (an toàn tính mạng, không qua LLM/quota) ──
        if _detect_emergency(question):
            log.warning("Emergency keywords detected — returning safety warning.")
            sid = log_screening(question, _EMERGENCY_MSG, specialty=None,
                                confidence=None, user_id=user_id)
            return {"answer": _EMERGENCY_MSG, "doctors": [], "screening_id": sid}

        # ── Layer 1: Intent classification (< 1ms, không tốn quota) ──────────
        history = [m for m in (chat_history or [])]
        classified = classify_with_context(question, history)
        log.info(
            "Intent: %s (confidence=%.2f) | specialty=%s",
            classified.intent, classified.confidence, classified.specialty,
        )

        # ── Layer 2: Direct handler CHỈ cho câu đứng độc lập (turn đầu) hoặc intent
        #    không cần ngữ cảnh. Câu hỏi NỐI TIẾP (đã có lịch sử) → đẩy xuống LLM agent
        #    để trả lời theo ngữ cảnh → hội thoại phức tạp, liên tiếp thông minh hơn. ──
        history_len = len(chat_history or [])
        use_direct = (
            classified.confidence >= 0.75
            and classified.intent not in ("unknown", "check_schedule", "find_nearby")
            and (history_len == 0 or classified.intent in _CONTEXT_FREE_INTENTS)
        )

        if use_direct:
            direct = handle_direct(classified, question)
            if direct is not None:
                text, doctors = direct
                log.info("Direct response (no LLM used) for intent: %s", classified.intent)
                sid = log_screening(question, text, classified.specialty,
                                    classified.confidence, user_id)
                return {"answer": text, "doctors": doctors, "screening_id": sid}

        # ── Layer 3: LLM Agent cho câu phức tạp / nối tiếp (có đủ lịch sử ngữ cảnh) ──
        log.info("Routing to LLM agent for intent: %s", classified.intent)
        messages = [SystemMessage(content=self._build_system_message(user_location))]
        for msg in (chat_history or []):
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            else:
                messages.append(AIMessage(content=msg["content"]))
        messages.append(HumanMessage(content=question))
        text, doctors = self._invoke_with_fallback(messages)
        sid = log_screening(question, text, classified.specialty,
                            classified.confidence, user_id)
        return {"answer": text, "doctors": doctors, "screening_id": sid}

    async def chat_stream(
        self,
        question: str,
        chat_history: list | None = None,
        user_location: dict | None = None,
        user_id: int | None = None,
        screening_out: dict | None = None,
    ) -> AsyncIterator[str]:
        """Async streaming chat — Hybrid: Direct Handler → LLM fallback.

        `screening_out`: dict tùy chọn để hàm ghi lại `screening_id` sau khi log xong
        (vì async generator không return được giá trị). Caller đọc lại sau vòng lặp.
        """
        # ── Layer 0: Chặn CẤP CỨU trước tiên (an toàn tính mạng) ──
        if _detect_emergency(question):
            for i in range(0, len(_EMERGENCY_MSG), 80):
                yield _EMERGENCY_MSG[i:i + 80]
            sid = log_screening(question, _EMERGENCY_MSG, specialty=None,
                                confidence=None, user_id=user_id)
            if screening_out is not None:
                screening_out["screening_id"] = sid
            return

        # ── Layer 1: Intent classification ────────────────────────────────────
        history = [m for m in (chat_history or [])]
        classified = classify_with_context(question, history)

        # ── Layer 2: Direct handler — chỉ cho câu độc lập / intent không cần ngữ cảnh ──
        history_len = len(chat_history or [])
        use_direct = (
            classified.confidence >= 0.75
            and classified.intent not in ("unknown", "check_schedule", "find_nearby")
            and (history_len == 0 or classified.intent in _CONTEXT_FREE_INTENTS)
        )

        if use_direct:
            direct = handle_direct(classified, question)
            if direct is not None:
                text, _ = direct
                log.info("⚡ Direct stream response for intent: %s", classified.intent)
                # Có full text sẵn → ghi log ngay rồi mới giả lập stream từng đoạn nhỏ
                sid = log_screening(question, text, classified.specialty,
                                    classified.confidence, user_id)
                if screening_out is not None:
                    screening_out["screening_id"] = sid
                chunk_size = 80
                for i in range(0, len(text), chunk_size):
                    yield text[i:i + chunk_size]
                return

        # ── Layer 3: LLM Agent streaming ──────────────────────────────────────
        log.info("LLM streaming for intent: %s", classified.intent)
        messages = [SystemMessage(content=self._build_system_message(user_location))]
        for msg in (chat_history or []):
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            else:
                messages.append(AIMessage(content=msg["content"]))
        messages.append(HumanMessage(content=question))
        # stream_mode="values" → mỗi chunk là snapshot đầy đủ; chunk cuối = câu trả lời cuối.
        final_text = ""
        async for chunk in self._astream_with_fallback(messages):
            final_text = chunk
            yield chunk
        sid = log_screening(question, final_text, classified.specialty,
                            classified.confidence, user_id)
        if screening_out is not None:
            screening_out["screening_id"] = sid


# ── Singleton RAG instance ────────────────────────────────────────────────────
_rag_instance: Optional[BookingHealthRAG] = None


def get_rag() -> BookingHealthRAG:
    global _rag_instance
    if _rag_instance is None:
        _rag_instance = BookingHealthRAG()
    return _rag_instance
