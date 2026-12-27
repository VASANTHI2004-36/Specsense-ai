"""Offline RAG evaluation harness for SpecSense AI.

Computes real, defensible resume metrics over ``eval/benchmark.json``:
- Recall@k (did the expected filename + page appear in top-k retrieved chunks?)
- MRR (Mean Reciprocal Rank of the first matching citation)
- Term Grounding Accuracy (did the generated answer include key factual terms?)
- Refusal Accuracy (did out-of-scope questions trigger the refusal guardrail?)
- Median & p95 query latency (ms)
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.ingestion import chunk_pages, extract_pages  # noqa: E402
from app.llm import generate_grounded_answer  # noqa: E402
from app.retrieval import HybridRetriever  # noqa: E402


def load_sample_chunks() -> list[dict]:
    sample_dir = ROOT / "sample_docs"
    all_chunks: list[dict] = []
    doc_id = 1
    for path in sorted(sample_dir.glob("*")):
        if path.suffix.lower() not in (".md", ".txt", ".pdf"):
            continue
        pages = extract_pages(path.name, path.read_bytes())
        chunks = chunk_pages(pages, chunk_size=700, chunk_overlap=120)
        for ch in chunks:
            all_chunks.append(
                {
                    "id": len(all_chunks) + 1,
                    "document_id": doc_id,
                    "filename": path.name,
                    "page_num": ch["page_num"],
                    "chunk_index": ch["chunk_index"],
                    "content": ch["content"],
                }
            )
        doc_id += 1
    return all_chunks


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(int(round((pct / 100.0) * (len(ordered) - 1))), len(ordered) - 1)
    return ordered[idx]


def main() -> None:
    top_k = 3
    chunks = load_sample_chunks()
    benchmark = json.loads((ROOT / "eval" / "benchmark.json").read_text(encoding="utf-8"))
    retriever = HybridRetriever(rrf_k=60, min_vector_score=0.10, min_bm25_score=2.0)

    answerable = 0
    hits_at_k = 0
    reciprocal_ranks: list[float] = []
    term_hits = 0
    refusal_total = 0
    refusal_correct = 0
    latencies_ms: list[float] = []

    print(f"Loaded {len(chunks)} chunks from sample_docs/ | Running {len(benchmark)} benchmark queries (top_k={top_k})\n")
    for item in benchmark:
        t0 = time.perf_counter()
        scored, passed = retriever.search(item["question"], chunks, top_k=top_k)
        answer, _, refused = generate_grounded_answer(
            question=item["question"],
            retrieved=scored,
            passed_guardrail=passed,
            provider="local",
        )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        if item["should_refuse"]:
            refusal_total += 1
            ok = refused
            if ok:
                refusal_correct += 1
            print(f"[{item['id']}] REFUSAL {'PASS' if ok else 'FAIL'} | {item['question']}")
            continue

        answerable += 1
        rank_found = 0
        for rank, res in enumerate(scored, start=1):
            if (
                res.chunk["filename"] == item["expected_filename"]
                and res.chunk["page_num"] == item["expected_page"]
            ):
                rank_found = rank
                break

        if rank_found > 0:
            hits_at_k += 1
            reciprocal_ranks.append(1.0 / rank_found)
        else:
            reciprocal_ranks.append(0.0)

        lower_ans = answer.lower()
        found_term = any(term.lower() in lower_ans for term in item["expected_terms"])
        if found_term:
            term_hits += 1

        status = "PASS" if (rank_found > 0 and found_term and not refused) else "FAIL"
        print(
            f"[{item['id']}] {status} | rank={rank_found or '-'} | term_hit={found_term} | "
            f"refused={refused} | {item['question']}"
        )

    recall = (hits_at_k / answerable) * 100 if answerable else 0.0
    mrr = statistics.mean(reciprocal_ranks) if reciprocal_ranks else 0.0
    grounding = (term_hits / answerable) * 100 if answerable else 0.0
    refusal_acc = (refusal_correct / refusal_total) * 100 if refusal_total else 0.0
    p50 = percentile(latencies_ms, 50)
    p95 = percentile(latencies_ms, 95)

    print("\n--- SpecSense AI Evaluation Summary ---")
    print(f"Answerable Queries : {answerable}")
    print(f"Recall@{top_k}           : {recall:.1f}% ({hits_at_k}/{answerable})")
    print(f"MRR                : {mrr:.3f}")
    print(f"Answer Term Hit    : {grounding:.1f}% ({term_hits}/{answerable})")
    print(f"Refusal Accuracy   : {refusal_acc:.1f}% ({refusal_correct}/{refusal_total})")
    print(f"Median Latency     : {p50:.2f} ms")
    print(f"p95 Latency        : {p95:.2f} ms")


if __name__ == "__main__":
    main()
