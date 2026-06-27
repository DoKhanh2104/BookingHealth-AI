"""
FastAPI router: /api/ai/chat (REST + WebSocket streaming).
"""
import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import StreamingResponse

from app.schemas.chat import (
    ChatRequest, ChatResponse, ErrorResponse,
    FeedbackRequest, FeedbackResponse,
)
from app.rag.pipeline import get_rag
from app.services.screening_log import record_feedback

log = logging.getLogger(__name__)
router = APIRouter(prefix="/ai", tags=["AI Chat"])


@router.post(
    "/chat",
    response_model=ChatResponse,
    responses={500: {"model": ErrorResponse}},
    summary="Gửi câu hỏi đến AI trợ lý BookingHealth",
)
async def chat_endpoint(request: ChatRequest):
    rag = get_rag()
    history = [m.model_dump() for m in (request.chat_history or [])]
    location = request.user_location.model_dump() if request.user_location else None

    if request.stream:
        
        async def event_generator():
            screening_out: dict = {}
            async for chunk in rag.chat_stream(
                request.question, history, location, request.user_id, screening_out,
            ):
                yield f"data: {json.dumps({'chunk': chunk}, ensure_ascii=False)}\n\n"
            
            yield f"data: {json.dumps({'screening_id': screening_out.get('screening_id')})}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(event_generator(), media_type="text/event-stream")

    from app.services.intent_classifier import classify_with_context
    classified = classify_with_context(request.question, history)

    result = rag.chat(request.question, history, location, request.user_id)
    return ChatResponse(
        answer=result["answer"],
        question=request.question,
        intent=classified.intent.value,
        specialty=classified.specialty,
        doctors=result.get("doctors") or None,
        screening_id=result.get("screening_id"),
    )


@router.post(
    "/chat/feedback",
    response_model=FeedbackResponse,
    summary="Đánh giá câu trả lời AI có hữu ích không",
)
async def feedback_endpoint(request: FeedbackRequest):
    """
    Ghi nhận đánh giá hữu ích/không cho 1 lượt sàng lọc AI.

    - **screening_id**: id bản ghi lấy từ `ChatResponse.screening_id`
    - **useful**: `true` = hữu ích, `false` = không

    Dữ liệu này dùng để lọc mẫu chất lượng cao phục vụ cải thiện AI về sau.
    """
    ok = record_feedback(request.screening_id, 1 if request.useful else 0)
    if not ok:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy bản ghi sàng lọc #{request.screening_id}.",
        )
    return FeedbackResponse(ok=True, message="Đã ghi nhận đánh giá. Cảm ơn bạn!")


@router.websocket("/chat/ws")
async def websocket_chat(websocket: WebSocket):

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
            user_id = data.get("user_id")

            try:
                screening_out: dict = {}
                async for chunk in rag.chat_stream(
                    question, history, location, user_id, screening_out,
                ):
                    await websocket.send_json({"chunk": chunk})
                    await asyncio.sleep(0)  # yield control
                await websocket.send_json({
                    "done": True,
                    "screening_id": screening_out.get("screening_id"),
                })
            except Exception as e:
                log.error("Streaming error: %s", e)
                await websocket.send_json({"error": "Lỗi xử lý câu hỏi"})

    except WebSocketDisconnect:
        log.info("WebSocket disconnected: %s", websocket.client)
