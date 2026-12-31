import math

import pytest

from apps.api import retrieval

SOURCES = {
    "a": {"title": "Orchid", "kind": "Note", "passages": ["DB_TIMEOUT DB_TIMEOUT"]},
    "b": {"title": "Orchid", "kind": "Note", "passages": ["DB_TIMEOUT"]},
}


def test_bm25_frequency_and_length():
    corpus = retrieval.BM25(SOURCES)
    scores = corpus.search("orchid", 2)
    assert list(scores) == [("b", 0), ("a", 0)]
    # N=2, df=2, lengths=7 and 4 for the two code-bearing passages.
    assert scores["b", 0] == pytest.approx(
        math.log(1.2) * 2.5 / (1 + 1.5 * (0.25 + 0.75 * 4 / 5.5))
    )
    assert list(corpus.search("db_timeout", 1)) == [("a", 0)]
    assert not corpus.search("out of the", 2)


def test_fusion_prefers_agreement():
    sources = {
        **SOURCES,
        "c": {"title": "Cache", "kind": "Note", "passages": ["Cache misses"]},
    }
    docs, mode = retrieval.rank(
        "test",
        lambda ids: sources,
        {("a", 0): 0.93, ("b", 0): 0.79},
        {("c", 0): 3, ("b", 0): 2},
        "hybrid",
        False,
        3,
    )
    assert docs[0].metadata["source_id"] == "b" and mode == "none"
    assert docs[0].metadata["rrf_score"] == pytest.approx(2 / 62, abs=1e-6)


def test_rerank_before_limit(monkeypatch):
    class Encoder:
        def predict(self, query, texts):
            return [-6, 6]

    monkeypatch.setattr(retrieval, "encoder", lambda: Encoder())
    docs, mode = retrieval.rank(
        "Orchid",
        lambda ids: SOURCES,
        {("a", 0): 0.9, ("b", 0): 0.7},
        {},
        "vector",
        True,
        1,
    )
    assert mode == "cross_encoder" and docs[0].metadata["source_id"] == "b"


def test_missing_model_fallback(monkeypatch):
    monkeypatch.setattr(retrieval, "encoder", lambda: None)
    docs, mode = retrieval.rank(
        "DB_TIMEOUT", lambda ids: SOURCES, {}, {("b", 0): 2}, "bm25", True, 1
    )
    assert mode == "term_coverage" and docs[0].metadata["rerank_score"] > 0
