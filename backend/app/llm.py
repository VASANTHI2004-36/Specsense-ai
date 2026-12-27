"""Grounded answer generation with inline page citations and refusal fallback.

Supports three providers via environment variables (no extra SDKs required):
1. ``gemini``  — Google Gemini REST API (``GEMINI_API_KEY``)
2. ``openai``  — Any OpenAI-compatible endpoint (OpenAI, Groq, Ollama via ``OPENAI_BASE_URL``)
3. ``local``   — Deterministic offline extractive generator for zero-key testing & evaluation
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from .retrieval import ScoredChunk, tokenize

REFUSAL_MESSAGE = (
    "I couldn't find reliable information to answer that question in your uploaded documents. "
    "Try rephrasing with exact component names or uploading the relevant datasheet."
)

SYSTEM_PROMPT = (
    "You are SpecSense AI, a strict technical documentation assistant. "
    "Answer the user's question using ONLY the provided numbered context snippets. "
    "Cite every claim inline using the format [Source: filename, p.X]. "
    "If the context does not contain the answer, respond strictly with: "
    f'"{REFUSAL_MESSAGE}"'
)


def _build_prompt(question: str, retrieved: list[ScoredChunk]) -> str:
    blocks = []
    for idx, item in enumerate(retrieved, start=1):
        ch = item.chunk
        blocks.append(f"[{idx}] {ch['filename']} (Page {ch['page_num']}):\n{ch['content']}")
    context_text = "\n\n".join(blocks)
    return f"Context:\n{context_text}\n\nQuestion: {question}\n\nAnswer (with inline citations):"


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int = 25) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _call_gemini(question: str, retrieved: list[ScoredChunk], api_key: str, model: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"parts": [{"text": _build_prompt(question, retrieved)}]}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 512},
    }
    data = _post_json(url, payload, headers={})
    candidates = data.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
    text = "".join(p.get("text", "") for p in parts).strip()
    return text or REFUSAL_MESSAGE


def _call_openai_compat(
    question: str,
    retrieved: list[ScoredChunk],
    api_key: str,
    base_url: str,
    model: str,
) -> str:
    url = f"{base_url}/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": 512,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _build_prompt(question, retrieved)},
        ],
    }
    data = _post_json(url, payload, headers={"Authorization": f"Bearer {api_key}"})
    choices = data.get("choices") or []
    return (choices[0].get("message", {}).get("content", "").strip() if choices else "") or REFUSAL_MESSAGE


def _local_extractive_answer(question: str, retrieved: list[ScoredChunk]) -> str:
    """Offline fallback: extracts the most relevant sentences verbatim with page citations."""
    q_terms = set(tokenize(question))
    scored_lines: list[tuple[float, str, dict[str, Any]]] = []

    for rank_idx, item in enumerate(retrieved):
        ch = item.chunk
        # Split on sentence boundaries and Markdown bullet/table lines
        raw_lines = [ln.strip(" -*•") for ln in re.split(r"(?<=[.!?])\s+|\n+", ch["content"]) if ln.strip()]
        for ln in raw_lines:
            if ln.startswith("#") or len(ln) < 18:
                continue
            ln_terms = set(tokenize(ln))
            if not ln_terms:
                continue
            overlap = len(q_terms & ln_terms) / max(len(q_terms), 1)
            # Small boost for higher-ranked chunks
            score = overlap + (0.08 * (len(retrieved) - rank_idx))
            if overlap > 0:
                scored_lines.append((score, ln, ch))

    if not scored_lines:
        # Return top snippet excerpt directly if keyword match was across multiple lines
        top_ch = retrieved[0].chunk
        excerpt = top_ch["content"][:320].strip()
        return f"{excerpt} [Source: {top_ch['filename']}, p.{top_ch['page_num']}]"

    scored_lines.sort(key=lambda row: row[0], reverse=True)
    selected: list[str] = []
    seen: set[str] = set()
    for _, line, ch in scored_lines:
        norm = line.lower()
        if norm in seen:
            continue
        seen.add(norm)
        selected.append(f"{line} [Source: {ch['filename']}, p.{ch['page_num']}]")
        if len(selected) >= 3:
            break

    return " ".join(selected)


def generate_grounded_answer(
    *,
    question: str,
    retrieved: list[ScoredChunk],
    passed_guardrail: bool,
    provider: str = "auto",
    gemini_api_key: str = "",
    gemini_model: str = "gemini-2.0-flash",
    openai_api_key: str = "",
    openai_base_url: str = "https://api.openai.com/v1",
    openai_model: str = "gpt-4o-mini",
) -> tuple[str, str, bool]:
    """Return ``(answer_text, provider_used, refused)``."""
    if not passed_guardrail or not retrieved:
        return REFUSAL_MESSAGE, "guardrail", True

    resolved = provider
    if resolved == "auto":
        if gemini_api_key:
            resolved = "gemini"
        elif openai_api_key:
            resolved = "openai"
        else:
            resolved = "local"

    try:
        if resolved == "gemini" and gemini_api_key:
            answer = _call_gemini(question, retrieved, gemini_api_key, gemini_model)
            return answer, f"gemini:{gemini_model}", REFUSAL_MESSAGE[:30] in answer
        if resolved == "openai" and openai_api_key:
            answer = _call_openai_compat(question, retrieved, openai_api_key, openai_base_url, openai_model)
            return answer, f"openai:{openai_model}", REFUSAL_MESSAGE[:30] in answer
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError):
        # Graceful fallback so demo never crashes if an API key is invalid or rate-limited
        return _local_extractive_answer(question, retrieved), "local-fallback", False

    return _local_extractive_answer(question, retrieved), "local-extractive", False


def format_citations(retrieved: list[ScoredChunk], max_snippet: int = 240) -> list[dict[str, Any]]:
    citations: list[dict[str, Any]] = []
    for item in retrieved:
        ch = item.chunk
        snippet = ch["content"].replace("\n", " ").strip()
        if len(snippet) > max_snippet:
            snippet = snippet[:max_snippet].rstrip() + "…"
        citations.append(
            {
                "document_id": ch["document_id"],
                "filename": ch["filename"],
                "page_num": ch["page_num"],
                "chunk_index": ch["chunk_index"],
                "snippet": snippet,
                "bm25_score": item.bm25_score,
                "vector_score": item.vector_score,
                "rrf_score": item.rrf_score,
            }
        )
    return citations
