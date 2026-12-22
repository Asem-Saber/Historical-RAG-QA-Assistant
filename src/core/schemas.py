from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from src.core.config import (
    MAX_NAME_LENGTH,
    MAX_QUESTION_CHARS,
    MAX_TOP_K,
    MAX_USERNAME_LENGTH,
    MIN_PASSWORD_LENGTH,
    MIN_USERNAME_LENGTH,
    TOP_K,
)

USERNAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
from src.db.models import DocumentStatus

PENDING = "Pending"
READY = "Ready"
FAILED = "Failed"

PUBLIC_STATUS = {
    DocumentStatus.PENDING: PENDING,
    DocumentStatus.PARSING: PENDING,
    DocumentStatus.CHUNKING: PENDING,
    DocumentStatus.INDEXING: PENDING,
    DocumentStatus.READY: READY,
    DocumentStatus.FAILED: FAILED,
}


def public_status(value: str) -> str:
    try:
        return PUBLIC_STATUS[DocumentStatus(value)]
    except ValueError:
        return PENDING


class RegisterRequest(BaseModel):
    email: EmailStr
    username: str = Field(
        min_length=MIN_USERNAME_LENGTH,
        max_length=MAX_USERNAME_LENGTH,
        pattern=USERNAME_PATTERN,
    )
    first_name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    last_name: str | None = Field(default=None, max_length=MAX_NAME_LENGTH)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH)

    @field_validator("username", "first_name", "last_name", mode="before")
    @classmethod
    def strip(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value

    @field_validator("last_name", mode="after")
    @classmethod
    def drop_empty(cls, value: str | None) -> str | None:
        return value or None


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
    username: str
    first_name: str
    last_name: str | None = None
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
    indexed_at: datetime | None = None

    @field_validator("status", mode="before")
    @classmethod
    def collapse_status(cls, value: str) -> str:
        return public_status(value)


class UploadResponse(BaseModel):
    document: DocumentResponse
    ingesting: bool
    workflow_id: str | None = None


class ReingestRequest(BaseModel):
    rtl: bool | None = None
    fix_digits: bool = False
    describe_pictures: bool | None = None


class ChunkResponse(BaseModel):
    index: int
    kind: str
    text: str
    heading_path: list[str] = []
    pages: list[int] = []
    n_tokens: int = 0


class ChunkPage(BaseModel):
    total: int
    chunks: list[ChunkResponse]

class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    top_k: int = Field(default=TOP_K, ge=1, le=MAX_TOP_K)
    document_ids: list[str] | None = Field(default=None, max_length=MAX_TOP_K)
    session_id: str | None = None

    @property
    def scopes_documents(self) -> bool:
        return "document_ids" in self.model_fields_set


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
    session_id: str
    model: str = ""
    usage: dict = Field(default_factory=dict)
    cited: list[int] = Field(default_factory=list)
    sources: list[SourceResponse] = Field(default_factory=list)


class ChatSessionCreate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    document_ids: list[str] | None = None


class ChatSessionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    document_ids: list[str] | None = None


class ChatSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    document_ids: list[str] | None = None
    created_at: datetime
    updated_at: datetime


class ChatMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: str
    content: str
    sources: list[SourceResponse] | None = None
    created_at: datetime


class ChatSessionDetail(ChatSessionResponse):
    messages: list[ChatMessageResponse] = Field(default_factory=list)


class DocumentEvent(BaseModel):
    document_id: str
    status: str
    chunk_count: int = 0
    error_message: str | None = None
