"""Document parsing, SHA-256 deduplication, and page-aware overlapping chunking."""

from __future__ import annotations

import hashlib
import io
import re
from typing import Any

PAGE_MARKER_RE = re.compile(r"<!--\s*page:\s*(\d+)\s*-->", re.IGNORECASE)


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_pages(filename: str, data: bytes) -> list[tuple[int, str]]:
    """Return list of ``(page_num, text)`` pairs from PDF, Markdown, or plain-text files."""
    lower = filename.lower()
    if lower.endswith(".pdf"):
        return _extract_pdf_pages(data)
    text = data.decode("utf-8", errors="ignore").replace("\r\n", "\n").strip()
    if not text:
        return []
    if PAGE_MARKER_RE.search(text):
        return _split_marked_pages(text)
    if "\f" in text:
        parts = [p.strip() for p in text.split("\f") if p.strip()]
        return [(idx + 1, part) for idx, part in enumerate(parts)]
    return [(1, text)]


def _extract_pdf_pages(data: bytes) -> list[tuple[int, str]]:
    """Extract text page-by-page using PyMuPDF (fitz) or pypdf when available."""
    try:
        import fitz  # type: ignore

        pages: list[tuple[int, str]] = []
        with fitz.open(stream=data, filetype="pdf") as doc:
            for idx, page in enumerate(doc):
                content = page.get_text("text").strip()
                if content:
                    pages.append((idx + 1, content))
        return pages
    except ImportError:
        pass

    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(io.BytesIO(data))
        pages = []
        for idx, page in enumerate(reader.pages):
            content = (page.extract_text() or "").strip()
            if content:
                pages.append((idx + 1, content))
        return pages
    except ImportError as exc:
        raise RuntimeError(
            "PDF parsing requires 'pypdf' or 'pymupdf'. Install backend requirements to upload PDFs."
        ) from exc


def _split_marked_pages(text: str) -> list[tuple[int, str]]:
    matches = list(PAGE_MARKER_RE.finditer(text))
    pages: list[tuple[int, str]] = []
    for i, match in enumerate(matches):
        page_num = int(match.group(1))
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if body:
            pages.append((page_num, body))
    return pages


def _split_page_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Paragraph-aware recursive chunker with configurable character overlap."""
    cleaned = re.sub(r"[ \t]+", " ", text).strip()
    if len(cleaned) <= chunk_size:
        return [cleaned] if cleaned else []

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned) if p.strip()]
    chunks: list[str] = []
    current = ""

    def flush(buf: str) -> None:
        buf = buf.strip()
        if buf:
            chunks.append(buf)

    for para in paragraphs:
        candidate = f"{current}\n\n{para}".strip() if current else para
        if len(candidate) <= chunk_size:
            current = candidate
            continue

        if current:
            flush(current)
            tail = current[-chunk_overlap:].strip() if chunk_overlap > 0 else ""
            current = f"{tail}\n\n{para}".strip() if tail and len(tail) + len(para) + 2 <= chunk_size else ""
            if current:
                continue

        # Fallback: split oversized paragraph by sliding window aligned to whitespace
        step = max(chunk_size - chunk_overlap, 1)
        start = 0
        while start < len(para):
            end = min(start + chunk_size, len(para))
            if end < len(para):
                space_pos = para.rfind(" ", start + step // 2, end)
                if space_pos > start:
                    end = space_pos
            flush(para[start:end])
            if end >= len(para):
                break
            start = max(end - chunk_overlap, start + 1)
        current = ""

    if current:
        flush(current)
    return chunks


def chunk_pages(
    pages: list[tuple[int, str]],
    chunk_size: int = 700,
    chunk_overlap: int = 120,
) -> list[dict[str, Any]]:
    """Convert extracted ``(page_num, text)`` pairs into indexed chunk dicts."""
    output: list[dict[str, Any]] = []
    chunk_index = 0
    for page_num, text in pages:
        for piece in _split_page_text(text, chunk_size=chunk_size, chunk_overlap=chunk_overlap):
            output.append(
                {
                    "page_num": page_num,
                    "chunk_index": chunk_index,
                    "content": piece,
                }
            )
            chunk_index += 1
    return output
