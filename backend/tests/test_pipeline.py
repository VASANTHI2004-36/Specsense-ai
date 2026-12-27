"""Core pipeline tests runnable with standard-library unittest (no extra installs)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.auth import AuthError, create_access_token, decode_access_token, hash_password, verify_password  # noqa: E402
from app.db import Database  # noqa: E402
from app.ingestion import chunk_pages, compute_sha256, extract_pages  # noqa: E402
from app.llm import format_citations, generate_grounded_answer  # noqa: E402
from app.retrieval import HybridRetriever  # noqa: E402


class SpecSensePipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db")
        self.retriever = HybridRetriever(rrf_k=60, min_vector_score=0.10, min_bm25_score=2.0)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_password_and_jwt_roundtrip(self) -> None:
        pw_hash = hash_password("StrongPass123!")
        self.assertTrue(verify_password("StrongPass123!", pw_hash))
        self.assertFalse(verify_password("WrongPassword", pw_hash))

        token = create_access_token(42, "vasanthi@example.com", "unit-secret", expires_in_seconds=60)
        payload = decode_access_token(token, "unit-secret")
        self.assertEqual(payload["sub"], "42")
        self.assertEqual(payload["email"], "vasanthi@example.com")

        with self.assertRaises(AuthError):
            decode_access_token(token, "different-secret")

    def test_tenant_isolation_and_deduplication(self) -> None:
        u1 = self.db.create_user("a@example.com", "User A", hash_password("pass123"))
        u2 = self.db.create_user("b@example.com", "User B", hash_password("pass123"))

        sample_bytes = b"<!-- page: 1 -->\nESP32 runs at 3.3V logic.\n<!-- page: 2 -->\nADC1 works with Wi-Fi."
        file_hash = compute_sha256(sample_bytes)
        pages = extract_pages("esp32.md", sample_bytes)
        chunks = chunk_pages(pages, chunk_size=200, chunk_overlap=40)

        self.db.create_document_with_chunks(
            user_id=u1["id"],
            filename="esp32.md",
            content_type="text/markdown",
            file_hash=file_hash,
            storage_key="user_1/esp32.md",
            page_count=len(pages),
            chunks=chunks,
        )

        # Deduplication finds same hash for user 1, NOT for user 2
        self.assertIsNotNone(self.db.get_document_by_hash(u1["id"], file_hash))
        self.assertIsNone(self.db.get_document_by_hash(u2["id"], file_hash))

        # Tenant isolation: user 2 gets zero chunks
        self.assertEqual(len(self.db.get_chunks_for_user(u1["id"])), 2)
        self.assertEqual(len(self.db.get_chunks_for_user(u2["id"])), 0)

    def test_hybrid_retrieval_citations_and_refusal(self) -> None:
        u1 = self.db.create_user("dev@example.com", "Dev", hash_password("pass123"))
        doc_bytes = (
            b"<!-- page: 1 -->\nDHT22 operates at 3.3 V to 5.5 V and can be polled once every 2 seconds.\n"
            b"<!-- page: 2 -->\nACS712-05B sensitivity is 185 mV/A and requires a voltage divider with ESP32."
        )
        pages = extract_pages("sensors.md", doc_bytes)
        chunks = chunk_pages(pages, chunk_size=300, chunk_overlap=50)
        self.db.create_document_with_chunks(
            user_id=u1["id"],
            filename="sensors.md",
            content_type="text/markdown",
            file_hash=compute_sha256(doc_bytes),
            storage_key="user_1/sensors.md",
            page_count=len(pages),
            chunks=chunks,
        )
        stored_chunks = self.db.get_chunks_for_user(u1["id"])

        # In-scope technical question
        scored, passed = self.retriever.search("What is ACS712-05B sensitivity?", stored_chunks, top_k=2)
        self.assertTrue(passed)
        answer, provider, refused = generate_grounded_answer(
            question="What is ACS712-05B sensitivity?",
            retrieved=scored,
            passed_guardrail=passed,
            provider="local",
        )
        self.assertFalse(refused)
        self.assertEqual(provider, "local-extractive")
        self.assertIn("185 mV/A", answer)
        self.assertIn("p.2", answer)
        self.assertEqual(format_citations(scored)[0]["page_num"], 2)

        # Out-of-scope question triggers refusal guardrail
        oos_scored, oos_passed = self.retriever.search("How do I bake sourdough bread?", stored_chunks, top_k=2)
        self.assertFalse(oos_passed)
        _, oos_provider, oos_refused = generate_grounded_answer(
            question="How do I bake sourdough bread?",
            retrieved=oos_scored,
            passed_guardrail=oos_passed,
            provider="local",
        )
        self.assertTrue(oos_refused)
        self.assertEqual(oos_provider, "guardrail")


if __name__ == "__main__":
    unittest.main()
