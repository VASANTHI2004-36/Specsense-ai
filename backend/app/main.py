"""FastAPI entrypoint for SpecSense AI — Citation-Grounded RAG Assistant."""

from __future__ import annotations

import time
from typing import Any

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware

from .auth import AuthError, create_access_token, decode_access_token, hash_password, verify_password
from .config import settings
from .db import Database
from .ingestion import chunk_pages, compute_sha256, extract_pages
from .llm import format_citations, generate_grounded_answer
from .retrieval import HybridRetriever
from .schemas import (
    AuthResponse,
    DocumentResponse,
    LoginRequest,
    QueryRequest,
    QueryResponse,
    RegisterRequest,
    UserResponse,
)
from .storage import build_storage

app = FastAPI(title=settings.app_name, version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

db = Database(settings.db_path)
storage = build_storage(
    backend=settings.storage_backend,
    upload_dir=settings.upload_dir,
    s3_bucket=settings.s3_bucket,
    s3_region=settings.s3_region,
)
retriever = HybridRetriever(rrf_k=settings.rrf_k, min_vector_score=settings.min_retrieval_score)


def get_current_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token.")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_access_token(token, settings.jwt_secret)
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    user = db.get_user_by_id(int(payload["sub"]))
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found.")
    return user


# ---- Health ----
@app.get("/api/health")
def health_check() -> dict[str, str]:
    active_llm = (
        "gemini"
        if (settings.llm_provider in ("auto", "gemini") and settings.gemini_api_key)
        else "openai"
        if (settings.llm_provider in ("auto", "openai") and settings.openai_api_key)
        else "local-extractive"
    )
    return {
        "status": "ok",
        "app": settings.app_name,
        "storage": settings.storage_backend,
        "llm_provider": active_llm,
    }


# ---- Auth ----
@app.post("/api/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest) -> AuthResponse:
    if db.get_user_by_email(payload.email):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered.")
    user = db.create_user(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
    )
    token = create_access_token(user["id"], user["email"], settings.jwt_secret, settings.jwt_exp_seconds)
    return AuthResponse(access_token=token, user=UserResponse(**user))


@app.post("/api/auth/login", response_model=AuthResponse)
def login(payload: LoginRequest) -> AuthResponse:
    user = db.get_user_by_email(payload.email)
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    token = create_access_token(user["id"], user["email"], settings.jwt_secret, settings.jwt_exp_seconds)
    public_user = {k: user[k] for k in ("id", "email", "full_name", "created_at")}
    return AuthResponse(access_token=token, user=UserResponse(**public_user))


@app.get("/api/auth/me", response_model=UserResponse)
def me(current_user: dict[str, Any] = Depends(get_current_user)) -> UserResponse:
    return UserResponse(**current_user)


# ---- Documents ----
@app.post("/api/docs/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> DocumentResponse:
    filename = file.filename or "document.txt"
    if not filename.lower().endswith((".pdf", ".md", ".txt")):
        raise HTTPException(status_code=400, detail="Only .pdf, .md, and .txt files are supported.")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    # SHA-256 deduplication per user (skips re-chunking identical files)
    file_hash = compute_sha256(data)
    existing = db.get_document_by_hash(current_user["id"], file_hash)
    if existing:
        return DocumentResponse(**{k: existing[k] for k in DocumentResponse.model_fields if k in existing}, deduplicated=True)

    try:
        pages = extract_pages(filename, data)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not pages:
        raise HTTPException(status_code=400, detail="No readable text could be extracted from this file.")

    chunks = chunk_pages(pages, chunk_size=settings.chunk_size, chunk_overlap=settings.chunk_overlap)
    storage_key = storage.save(
        user_id=current_user["id"],
        file_hash=file_hash,
        filename=filename,
        data=data,
        content_type=file.content_type or "application/octet-stream",
    )
    doc = db.create_document_with_chunks(
        user_id=current_user["id"],
        filename=filename,
        content_type=file.content_type or "application/octet-stream",
        file_hash=file_hash,
        storage_key=storage_key,
        page_count=len(pages),
        chunks=chunks,
    )
    return DocumentResponse(**{k: doc[k] for k in DocumentResponse.model_fields if k in doc}, deduplicated=False)


@app.get("/api/docs", response_model=list[DocumentResponse])
def list_documents(current_user: dict[str, Any] = Depends(get_current_user)) -> list[DocumentResponse]:
    docs = db.list_documents(current_user["id"])
    return [DocumentResponse(**doc) for doc in docs]


@app.delete("/api/docs/{doc_id}")
def delete_document(doc_id: int, current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, str]:
    deleted = db.delete_document(current_user["id"], doc_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found.")
    storage.delete(deleted["storage_key"])
    return {"status": "deleted", "id": str(doc_id)}


# ---- RAG Query & History ----
@app.post("/api/query", response_model=QueryResponse)
def query_documents(
    payload: QueryRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> QueryResponse:
    t0 = time.perf_counter()
    chunks = db.get_chunks_for_user(current_user["id"], document_ids=payload.document_ids)
    scored, passed_guardrail = retriever.search(payload.question, chunks, top_k=payload.top_k)

    answer, provider_used, refused = generate_grounded_answer(
        question=payload.question,
        retrieved=scored,
        passed_guardrail=passed_guardrail,
        provider=settings.llm_provider,
        gemini_api_key=settings.gemini_api_key,
        gemini_model=settings.gemini_model,
        openai_api_key=settings.openai_api_key,
        openai_base_url=settings.openai_base_url,
        openai_model=settings.openai_model,
    )
    citations = [] if refused else format_citations(scored)
    latency_ms = (time.perf_counter() - t0) * 1000.0

    db.save_chat_turn(
        user_id=current_user["id"],
        question=payload.question,
        answer=answer,
        citations=citations,
        refused=refused,
        provider=provider_used,
        latency_ms=latency_ms,
    )

    return QueryResponse(
        question=payload.question,
        answer=answer,
        citations=citations,
        refused=refused,
        provider=provider_used,
        latency_ms=round(latency_ms, 2),
    )


@app.get("/api/history")
def get_history(current_user: dict[str, Any] = Depends(get_current_user)) -> list[dict[str, Any]]:
    return db.list_chat_history(current_user["id"])
