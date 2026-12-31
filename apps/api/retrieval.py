"""Workspace-scoped BM25, rank fusion and optional local query/passage reranking."""

import math
import os
import re
from collections import Counter, OrderedDict, defaultdict
from functools import lru_cache
from pathlib import Path
from threading import Lock

import numpy as np
import onnxruntime as ort
from langchain_core.documents import Document
from tokenizers import Tokenizer

STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "did",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "out",
        "should",
        "the",
        "this",
        "to",
        "was",
        "what",
        "when",
        "where",
        "why",
        "with",
    ]
)
TERM = re.compile(r"\w+(?:[.:-]\w+)*")


def terms(text):
    # Keep error codes intact while matching their individual components.
    for token in TERM.findall(text.casefold()):
        if token not in STOP:
            yield token
        if any(c in token for c in "._:-"):
            for part in re.split(r"[._:-]+", token):
                if part and part not in STOP:
                    yield part


class BM25:
    def __init__(self, sources):
        self.lengths = {}
        self.postings = defaultdict(dict)
        for doc_id, source in sources.items():
            for pos, body in enumerate(source["passages"]):
                key = (doc_id, pos)
                counts = Counter(terms(source["title"] + "\n" + body))
                self.lengths[key] = sum(counts.values())
                for word, count in counts.items():
                    self.postings[word][key] = count
        self.avg = max(1, sum(self.lengths.values()) / max(1, len(self.lengths)))

    def search(self, query, limit):
        scores = Counter()
        k1, b = 1.5, 0.75
        for word in sorted(set(terms(query))):
            matches = self.postings.get(word, {})
            idf = math.log1p(
                (len(self.lengths) - len(matches) + 0.5) / (len(matches) + 0.5)
            )
            for key, tf in matches.items():
                norm = 1 - b + b * self.lengths[key] / self.avg
                scores[key] += idf * (tf * (k1 + 1)) / (tf + k1 * norm)
        return dict(sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:limit])


# Source IDs are immutable. A new document set always produces a new cache key.
_cache = OrderedDict()
_cache_lock = Lock()


def lexical(workspace, ids, load, question, limit):
    key = (str(workspace), frozenset(ids))
    with _cache_lock:
        corpus = _cache.get(key)
        if corpus is not None:
            _cache.move_to_end(key)
    if corpus is None:
        corpus = BM25(load(ids))
        with _cache_lock:
            _cache[key] = corpus
            while len(_cache) > 4:
                _cache.popitem(last=False)
    return corpus.search(question, limit)


def invalidate(workspace):
    with _cache_lock:
        for key in list(_cache):
            if key[0] == str(workspace):
                del _cache[key]


class CrossEncoder:
    def __init__(self, path):
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.model = ort.InferenceSession(
            str(path / "onnx/model_quint8_avx2.onnx"),
            options,
            providers=["CPUExecutionProvider"],
        )

    def predict(self, query, passages):
        scores = []
        for start in range(0, len(passages), 8):
            batch = self.tokenizer.encode_batch(
                [(query, p) for p in passages[start : start + 8]]
            )
            inputs = {
                "input_ids": np.array([x.ids for x in batch], dtype=np.int64),
                "attention_mask": np.array(
                    [x.attention_mask for x in batch], dtype=np.int64
                ),
                "token_type_ids": np.array([x.type_ids for x in batch], dtype=np.int64),
            }
            logits = self.model.run(
                None, {a.name: inputs[a.name] for a in self.model.get_inputs()}
            )[0]
            scores.extend(logits.flatten().tolist())
        return scores


@lru_cache(maxsize=1)
def encoder():
    path = Path(os.getenv("RCA_RERANKER_PATH", ".local/reranker"))
    if (
        not (path / "onnx/model_quint8_avx2.onnx").is_file()
        or not (path / "tokenizer.json").is_file()
    ):
        return None
    return CrossEncoder(path)


def rerank(question, candidates):
    model = encoder()
    texts = [doc.metadata["title"] + "\n" + doc.page_content for doc in candidates]
    query_terms = set(terms(question))
    codes = {term for term in query_terms if any(c.isdigit() or c == "_" for c in term)}
    logits = model.predict(question, texts) if model else [0] * len(texts)
    for doc, body, logit in zip(candidates, texts, logits, strict=True):
        words = set(terms(body))
        coverage = len(query_terms & words) / max(1, len(query_terms))
        exact = len(codes & words) / max(1, len(codes))
        relevance = 1 / (1 + math.exp(-max(-50, min(50, logit)))) if model else coverage
        score = (0.75 * relevance + 0.15 * coverage + 0.30 * exact) / (
            1.20 if codes else 0.90
        )
        doc.metadata["rerank_score"] = round(score, 6)
    candidates.sort(key=lambda d: -d.metadata["rerank_score"])
    return "cross_encoder" if model else "term_coverage"


def rank(question, load, vector, bm25, method, do_rerank, limit):
    """Fuse independent ranked lists, then rescore a bounded candidate set."""
    fusion = Counter()
    for results in (vector, bm25):
        for position, key in enumerate(results, 1):
            fusion[key] += 1 / (60 + position)
    base = fusion if method == "hybrid" else vector if method == "vector" else bm25
    keys = sorted(base, key=lambda key: (-base[key], key))[: max(16, limit * 3)]
    if not keys:
        return [], "none"
    sources = load({key[0] for key in keys})
    candidates = []
    for doc_id, pos in keys:
        source = sources.get(doc_id)
        if not source or not 0 <= pos < len(source["passages"]):
            continue
        key = (doc_id, pos)
        candidates.append(
            Document(
                page_content=source["passages"][pos],
                metadata={
                    "source_id": doc_id,
                    "title": source["title"],
                    "kind": source["kind"],
                    "passage": pos + 1,
                    "score": round(base[key], 6),
                    "vector_score": vector.get(key),
                    "bm25_score": bm25.get(key),
                    "rrf_score": round(fusion[key], 6) if method == "hybrid" else None,
                    "rerank_score": None,
                },
            )
        )
    reranker = rerank(question, candidates) if candidates and do_rerank else "none"
    return candidates[:limit], reranker
