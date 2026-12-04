from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from src.core.config import (
    MAX_QUESTION_CHARS,
    MAX_TOP_K,
    MIN_PASSWORD_LENGTH,
    TOP_K,
)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=MIN_PASSWORD_LENGTH)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    created_at: datetime


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    status: str
    chunk_count: int
    file_size: int
    mime_type: str
    content_hash: str
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class UploadResponse(BaseModel):
    document: DocumentResponse
    ingesting: bool
    workflow_id: str | None = None


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    top_k: int = Field(default=TOP_K, ge=1, le=MAX_TOP_K)
    document_ids: list[str] | None = Field(default=None, max_length=MAX_TOP_K)


class SourceResponse(BaseModel):
    number: int
    chunk_id: str
    document_id: str
    filename: str
    content_type: str
    pages: list[int] = Field(default_factory=list)
    heading_path: list[str] = Field(default_factory=list)
    score: float = 0.0
    image_path: str | None = None
    content: str = ""


class ChatResponse(BaseModel):
    question: str
    answer: str
    grounded: bool
    model: str = ""
    usage: dict = Field(default_factory=dict)
    cited: list[int] = Field(default_factory=list)
    sources: list[SourceResponse] = Field(default_factory=list)
