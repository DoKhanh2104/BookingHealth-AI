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
    stream: bool = Field(default=False, description="Có stream response hay không")


class ChatResponse(BaseModel):
    answer: str
    question: str
    intent: Optional[str] = None
    specialty: Optional[str] = None
    tools_used: Optional[list[str]] = None


class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None
