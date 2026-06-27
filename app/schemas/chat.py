"""
Pydantic schemas for chat API.
"""
from pydantic import BaseModel, Field
from typing import Optional


class UserLocation(BaseModel):
    lat: float = Field(..., description="Vĩ độ (latitude)", ge=-90, le=90)
    lon: float = Field(..., description="Kinh độ (longitude)", ge=-180, le=180)


class ChatMessage(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000, description="Câu hỏi của bệnh nhân")
    chat_history: Optional[list[ChatMessage]] = Field(default=[], description="Lịch sử trò chuyện")
    user_location: Optional[UserLocation] = Field(default=None, description="Vị trí GPS của bệnh nhân")
    user_id: Optional[int] = Field(default=None, description="Id người dùng đăng nhập (để ghi nhật ký sàng lọc; None = ẩn danh)")
    stream: bool = Field(default=False, description="Có stream response hay không")


class DoctorRef(BaseModel):
    
    id: int
    name: Optional[str] = None
    specialty: Optional[str] = None
    rating: Optional[float] = None
    fee: Optional[str] = None
    clinic: Optional[str] = None


class ChatResponse(BaseModel):
    answer: str
    question: str
    intent: Optional[str] = None
    specialty: Optional[str] = None
    tools_used: Optional[list[str]] = None
    doctors: Optional[list[DoctorRef]] = None
    screening_id: Optional[int] = Field(
        default=None,
        description="Id bản ghi nhật ký sàng lọc — gửi kèm khi đánh giá hữu ích (POST /ai/chat/feedback)",
    )


class FeedbackRequest(BaseModel):
    screening_id: int = Field(..., description="Id bản ghi sàng lọc (lấy từ ChatResponse.screening_id)")
    useful: bool = Field(..., description="True = câu trả lời hữu ích, False = không hữu ích")


class FeedbackResponse(BaseModel):
    ok: bool
    message: Optional[str] = None


class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None
