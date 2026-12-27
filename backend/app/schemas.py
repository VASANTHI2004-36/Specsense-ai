"""Pydantic v2 request and response schemas for SpecSense AI API."""

from __future__ import annotations

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: str
    password: str


class UserResponse(BaseModel):
    id: int
    email: str
    full_name: str
    created_at: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class DocumentResponse(BaseModel):
    id: int
    filename: str
    content_type: str
    file_hash: str
    page_count: int
    chunk_count: int
    created_at: str
    deduplicated: bool = False


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=600)
    top_k: int = Field(default=4, ge=1, le=10)
    document_ids: list[int] | None = None


class CitationItem(BaseModel):
    document_id: int
    filename: str
    page_num: int
    chunk_index: int
    snippet: str
    bm25_score: float
    vector_score: float
    rrf_score: float


class QueryResponse(BaseModel):
    question: str
    answer: str
    citations: list[CitationItem]
    refused: bool
    provider: str
    latency_ms: float
