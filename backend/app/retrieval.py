"""Hybrid Retrieval Engine: Okapi BM25 + Vector Cosine Search + Reciprocal Rank Fusion (RRF).

Design highlights (great for interviews):
- Combines **lexical precision** (BM25 catches exact part numbers like ``DHT22``, ``GPIO34``,
  ``ACS712-05B``) with **vector cosine similarity**.
- Automatically upgrades from pure-Python TF-IDF vectors to dense ``sentence-transformers``
  embeddings if the package is installed, with zero API changes.
- Uses **raw similarity gating** (never RRF rank score alone!) so out-of-scope queries trigger
  the refusal guardrail instead of returning unrelated chunks.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*", re.IGNORECASE)

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "in", "on", "at", "to", "for", "of", "with", "by", "from", "as", "or",
    "and", "but", "if", "then", "than", "that", "this", "these", "those",
    "it", "its", "what", "which", "who", "when", "where", "why", "how",
    "does", "do", "did", "can", "could", "should", "would", "will", "about",
    "into", "over", "under", "between", "me", "my", "you", "your",
}


def tokenize(text: str) -> list[str]:
    """Lowercase tokenizer preserving technical identifiers like ``dht22`` and ``3.3v``."""
    raw_tokens = TOKEN_RE.findall(text.lower())
    expanded: list[str] = []
    for tok in raw_tokens:
        if tok in STOPWORDS or len(tok) < 2:
            continue
        expanded.append(tok)
        if "-" in tok or "_" in tok:
            for part in re.split(r"[-_]", tok):
                if len(part) >= 2 and part not in STOPWORDS:
                    expanded.append(part)
    return expanded


@dataclass
class ScoredChunk:
    chunk: dict[str, Any]
    bm25_score: float
    vector_score: float
    rrf_score: float


def _bm25_scores(query_tokens: list[str], doc_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    n_docs = len(doc_tokens)
    if n_docs == 0 or not query_tokens:
        return [0.0] * n_docs

    avgdl = sum(len(d) for d in doc_tokens) / max(n_docs, 1)
    df: Counter[str] = Counter()
    tfs: list[Counter[str]] = []
    for d in doc_tokens:
        counts = Counter(d)
        tfs.append(counts)
        for term in counts:
            df[term] += 1

    scores: list[float] = []
    unique_query_terms = set(query_tokens)
    for d_idx, d in enumerate(doc_tokens):
        dl = len(d)
        tf = tfs[d_idx]
        score = 0.0
        for term in unique_query_terms:
            freq = tf.get(term, 0)
            if freq == 0:
                continue
            idf = math.log((n_docs - df[term] + 0.5) / (df[term] + 0.5) + 1.0)
            denom = freq + k1 * (1.0 - b + b * (dl / max(avgdl, 1e-6)))
            score += idf * ((freq * (k1 + 1.0)) / denom)
        scores.append(score)
    return scores


def _tfidf_cosine_scores(query_tokens: list[str], doc_tokens: list[list[str]]) -> list[float]:
    n_docs = len(doc_tokens)
    if n_docs == 0 or not query_tokens:
        return [0.0] * n_docs

    df: Counter[str] = Counter()
    for d in doc_tokens:
        for term in set(d):
            df[term] += 1

    def idf(term: str) -> float:
        return math.log((n_docs + 1.0) / (df.get(term, 0) + 1.0)) + 1.0

    q_tf = Counter(query_tokens)
    q_vec = {term: (1.0 + math.log(count)) * idf(term) for term, count in q_tf.items()}
    q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1e-9

    scores: list[float] = []
    for d in doc_tokens:
        if not d:
            scores.append(0.0)
            continue
        d_tf = Counter(d)
        d_vec = {term: (1.0 + math.log(count)) * idf(term) for term, count in d_tf.items()}
        d_norm = math.sqrt(sum(v * v for v in d_vec.values())) or 1e-9
        dot = sum(val * d_vec.get(term, 0.0) for term, val in q_vec.items())
        scores.append(dot / (q_norm * d_norm))
    return scores


def _try_dense_cosine_scores(query: str, chunks: list[dict[str, Any]]) -> list[float] | None:
    """Use ``sentence-transformers`` dense embeddings if installed in the environment."""
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore
        import numpy as np  # type: ignore
    except ImportError:
        return None

    model = SentenceTransformer("all-MiniLM-L6-v2")
    texts = [c["content"] for c in chunks]
    doc_embs = model.encode(texts, normalize_embeddings=True)
    q_emb = model.encode([query], normalize_embeddings=True)[0]
    return [float(np.dot(doc_emb, q_emb)) for doc_emb in doc_embs]


class HybridRetriever:
    def __init__(self, rrf_k: int = 60, min_vector_score: float = 0.10, min_bm25_score: float = 2.0) -> None:
        self.rrf_k = rrf_k
        self.min_vector_score = min_vector_score
        self.min_bm25_score = min_bm25_score

    def search(
        self,
        query: str,
        chunks: list[dict[str, Any]],
        top_k: int = 4,
        use_dense_if_available: bool = False,
    ) -> tuple[list[ScoredChunk], bool]:
        """Return ``(top_chunks, passed_guardrail)`` ranked by Reciprocal Rank Fusion."""
        if not chunks or not query.strip():
            return [], False

        query_tokens = tokenize(query)
        doc_tokens = [tokenize(f"{c['filename']} {c['content']}") for c in chunks]

        bm25 = _bm25_scores(query_tokens, doc_tokens)
        vector = _try_dense_cosine_scores(query, chunks) if use_dense_if_available else None
        if vector is None:
            vector = _tfidf_cosine_scores(query_tokens, doc_tokens)

        # Rank lists for RRF
        bm25_ranks = {idx: rank for rank, idx in enumerate(sorted(range(len(chunks)), key=lambda i: bm25[i], reverse=True))}
        vec_ranks = {idx: rank for rank, idx in enumerate(sorted(range(len(chunks)), key=lambda i: vector[i], reverse=True))}

        results: list[ScoredChunk] = []
        for idx, chunk in enumerate(chunks):
            rrf = (1.0 / (self.rrf_k + bm25_ranks[idx] + 1)) + (1.0 / (self.rrf_k + vec_ranks[idx] + 1))
            results.append(
                ScoredChunk(
                    chunk=chunk,
                    bm25_score=round(bm25[idx], 4),
                    vector_score=round(vector[idx], 4),
                    rrf_score=round(rrf, 5),
                )
            )

        # Sort by RRF, breaking ties with vector score then BM25
        results.sort(key=lambda r: (r.rrf_score, r.vector_score, r.bm25_score), reverse=True)
        top_results = results[:top_k]

        best_vec = max((r.vector_score for r in top_results), default=0.0)
        best_bm25 = max((r.bm25_score for r in top_results), default=0.0)

        # Raw relevance guardrail: prevents returning junk chunks on unrelated queries
        threshold = 0.30 if (use_dense_if_available and best_vec > 0.25) else self.min_vector_score
        passed_guardrail = best_vec >= threshold and best_bm25 >= self.min_bm25_score
        return top_results, passed_guardrail
