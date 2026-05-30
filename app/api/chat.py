"""
FastAPI router: /api/ai/chat (REST + WebSocket streaming).
"""
import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import StreamingResponse

from app.schemas.chat import ChatRequest, ChatResponse, ErrorResponse
from app.rag.pipeline import get_rag

log = logging.getLogger(__name__)
router = APIRouter(prefix="/ai", tags=["AI Chat"])


@router.post(
    "/chat",
    response_model=ChatResponse,
    responses={500: {"model": ErrorResponse}},
    summary="Gửi câu hỏi đến AI trợ lý BookingHealth",
)
async def chat_endpoint(request: ChatRequest):
    """
    REST endpoint — nhận câu hỏi và trả về câu trả lời từ AI.

    - **question**: Câu hỏi của bệnh nhân (tối đa 1000 ký tự)
    - **chat_history**: Lịch sử cuộc trò chuyện (tối đa 10 turns gần nhất)
    - **user_location**: Vị trí GPS `{lat, lon}` (tùy chọn, dùng cho tìm phòng khám gần)
    - **stream**: `false` cho REST, `true` không dùng endpoint này (dùng WebSocket)
    """
    rag = get_rag()
    history = [m.model_dump() for m in (request.chat_history or [])]
    location = request.user_location.model_dump() if request.user_location else None

    if request.stream:
        # SSE streaming via REST
        async def event_generator():
            async for chunk in rag.chat_stream(request.question, history, location):
                yield f"data: {json.dumps({'chunk': chunk}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(event_generator(), media_type="text/event-stream")

    # Normal sync response
    # Re-run classify to get intent and specialty (rag.chat also runs it internally but returns string)
    from app.services.intent_classifier import classify
    classified = classify(request.question)
    
    answer = rag.chat(request.question, history, location)
    return ChatResponse(
        answer=answer, 
        question=request.question,
        intent=classified.intent.value,
        specialty=classified.specialty
    )


@router.websocket("/chat/ws")
async def websocket_chat(websocket: WebSocket):
    """
    WebSocket endpoint — streaming token-by-token.

    Client gửi JSON:
    ```json
    {
      "question": "Bác sĩ tim mạch nào tốt nhất?",
      "chat_history": [],
      "user_location": {"lat": 16.047, "lon": 108.206}
    }
    ```

    Server stream từng chunk text, kết thúc bằng `{"done": true}`.
    """
    await websocket.accept()
    rag = get_rag()
    log.info("WebSocket connected: %s", websocket.client)

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"error": "Invalid JSON"})
                continue

            question = data.get("question", "").strip()
            if not question:
                await websocket.send_json({"error": "Câu hỏi không được để trống"})
                continue

            history = data.get("chat_history", [])
            location = data.get("user_location")

            try:
                async for chunk in rag.chat_stream(question, history, location):
                    await websocket.send_json({"chunk": chunk})
                    await asyncio.sleep(0)  # yield control
                await websocket.send_json({"done": True})
            except Exception as e:
                log.error("Streaming error: %s", e)
                await websocket.send_json({"error": "Lỗi xử lý câu hỏi"})

    except WebSocketDisconnect:
        log.info("WebSocket disconnected: %s", websocket.client)
