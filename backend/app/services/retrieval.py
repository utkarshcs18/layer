"""Hybrid retrieval (BM25 + hashed semantic vectors + Reciprocal Rank Fusion) with commit-SHA isolation."""

import hashlib
import math
import re
from dataclasses import dataclass

import numpy as np
from rank_bm25 import BM25Okapi

from app.models import CodeChunk

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+")
_EMBED_DIM = 384
_BROAD_QUERY_RE = re.compile(
    r"\b(architecture|overview|structure|routes?|endpoints?|api|services?|modules?|entry\s*points?|flow|trace|how\s+does)\b",
    re.IGNORECASE,
)
_ARCH_FILE_RE = re.compile(
    r"(main|app|server|index|routes?|router|controller|service|api|model|schema|db|database|store|auth|config|page)\.",
    re.IGNORECASE,
)


def _tokenize(text: str) -> list[str]:
    """Tokenize code and camelCase/snake_case identifiers into lowercase search terms."""
    raw_tokens = _TOKEN_RE.findall(text)
    expanded: list[str] = []
    for tok in raw_tokens:
        expanded.append(tok.lower())
        # Split snake_case and camelCase for better symbol matching
        for sub in re.split(r"_|(?<=[a-z])(?=[A-Z])", tok):
            if sub and sub.lower() != tok.lower():
                expanded.append(sub.lower())
    return expanded


def _hashed_embedding(text: str) -> np.ndarray:
    """
    Fast, deterministic local feature-hashed embedding vector (384-d, L2-normalized).

    Serves as the zero-external-API dense vector baseline; can be swapped for
    SentenceTransformers + Qdrant without changing the retrieval interface.
    """
    vec = np.zeros(_EMBED_DIM, dtype=np.float32)
    tokens = _tokenize(text)
    if not tokens:
        return vec
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % _EMBED_DIM
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec


@dataclass
class RetrievedChunk:
    chunk: CodeChunk
    score: float


class HybridRetriever:
    """Hybrid dense + BM25 retriever with Reciprocal Rank Fusion (RRF)."""

    def retrieve(
        self,
        chunks: list[CodeChunk],
        query: str,
        top_k: int = 8,
        commit_sha: str | None = None,
    ) -> list[RetrievedChunk]:
        scoped = [c for c in chunks if not commit_sha or c.commit_sha == commit_sha]
        if not scoped:
            return []

        corpus_tokens = [_tokenize(f"{c.file_path} {c.symbol} {c.content}") for c in scoped]
        query_tokens = _tokenize(query)
        if not query_tokens:
            return [RetrievedChunk(chunk=c, score=0.0) for c in scoped[:top_k]]

        # 1. BM25 keyword/symbol ranking
        bm25 = BM25Okapi(corpus_tokens)
        bm25_scores = bm25.get_scores(query_tokens)
        bm25_ranked = sorted(range(len(scoped)), key=lambda i: bm25_scores[i], reverse=True)

        # 2. Dense cosine similarity ranking
        query_vec = _hashed_embedding(query)
        dense_scores = [
            float(np.dot(query_vec, _hashed_embedding(f"{c.file_path} {c.symbol} {c.content}")))
            for c in scoped
        ]
        dense_ranked = sorted(range(len(scoped)), key=lambda i: dense_scores[i], reverse=True)

        # 3. Reciprocal Rank Fusion (k = 60)
        rrf_k = 60.0
        fused: dict[int, float] = {}
        for rank, idx in enumerate(bm25_ranked, start=1):
            if bm25_scores[idx] > 0:
                fused[idx] = fused.get(idx, 0.0) + 1.0 / (rrf_k + rank)
        for rank, idx in enumerate(dense_ranked, start=1):
            if dense_scores[idx] > 0:
                fused[idx] = fused.get(idx, 0.0) + 1.0 / (rrf_k + rank)

        if not fused:
            return [RetrievedChunk(chunk=c, score=0.0) for c in scoped[: min(3, top_k)]]

        ordered = sorted(fused.items(), key=lambda item: item[1], reverse=True)[: max(top_k * 4, 24)]

        # 4. Second-stage reranker (symbol match, path relevance, token coverage, architectural boost)
        query_token_set = set(query_tokens)
        is_broad = bool(_BROAD_QUERY_RE.search(query))
        reranked: list[tuple[int, float]] = []
        for idx, base_rrf in ordered:
            chunk = scoped[idx]
            symbol_tokens = set(_tokenize(chunk.symbol))
            path_tokens = set(_tokenize(chunk.file_path))
            content_tokens = set(_tokenize(chunk.content))

            symbol_overlap = len(query_token_set & symbol_tokens) / max(len(query_token_set), 1)
            path_overlap = len(query_token_set & path_tokens) / max(len(query_token_set), 1)
            content_coverage = len(query_token_set & content_tokens) / max(len(query_token_set), 1)
            arch_boost = 0.35 if (is_broad and _ARCH_FILE_RE.search(chunk.file_path)) else 0.0

            final_score = base_rrf * (
                1.0 + 0.45 * symbol_overlap + 0.25 * path_overlap + 0.30 * content_coverage + arch_boost
            )
            reranked.append((idx, final_score))

        reranked.sort(key=lambda item: item[1], reverse=True)

        # 5. File-diverse selection (cap chunks per file so one large file doesn't crowd out the codebase)
        selected: list[tuple[int, float]] = []
        per_file_count: dict[str, int] = {}
        max_per_file = 1 if is_broad else 2

        for idx, score in reranked:
            fp = scoped[idx].file_path
            if per_file_count.get(fp, 0) >= max_per_file:
                continue
            selected.append((idx, score))
            per_file_count[fp] = per_file_count.get(fp, 0) + 1
            if len(selected) >= top_k:
                break

        # Backfill if strict diversity didn't reach top_k
        if len(selected) < top_k:
            selected_ids = {idx for idx, _ in selected}
            for idx, score in reranked:
                if idx not in selected_ids:
                    selected.append((idx, score))
                    if len(selected) >= top_k:
                        break

        max_score = selected[0][1] if selected else 1.0
        return [
            RetrievedChunk(chunk=scoped[idx], score=round(score / max(max_score, 1e-9), 4))
            for idx, score in selected
        ]


retriever = HybridRetriever()
