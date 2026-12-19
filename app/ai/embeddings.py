"""Embeddings abstraction with local Hugging Face support and deterministic TF-IDF fallback."""

from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache
from typing import Any

import numpy as np

from app.core.config import get_web_settings
from app.core.logging import get_logger

logger = get_logger("ai.embeddings")

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[+#.\-/][a-z0-9]+)*|[a-z0-9]\+{2}|[a-z0-9]#")

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "to",
        "was",
        "were",
        "will",
        "with",
        "you",
        "your",
        "we",
        "our",
        "this",
        "they",
        "their",
    }
)


def _tokenize(text: str) -> list[str]:
    """Extract normalized unigram and bigram tokens for TF-IDF similarity."""
    if not text:
        return []
    low = text.lower()
    raw_tokens = _TOKEN_RE.findall(low)
    unigrams = [tok for tok in raw_tokens if tok not in _STOPWORDS and len(tok) >= 1]
    if len(unigrams) < 2:
        return unigrams
    bigrams = [f"{unigrams[i]}_{unigrams[i + 1]}" for i in range(len(unigrams) - 1)]
    return unigrams + bigrams


class EmbeddingProvider:
    """Computes dense embeddings via local Hugging Face or deterministic numpy TF-IDF."""

    def __init__(
        self,
        backend: str | None = None,
        model_name: str | None = None,
        local_files_only: bool | None = None,
    ) -> None:
        settings = get_web_settings()
        self.requested_backend = (backend or settings.embedding_backend or "auto").strip().lower()
        self.model_name = model_name or settings.hf_embedding_model
        self.local_files_only = (
            settings.hf_local_files_only if local_files_only is None else local_files_only
        )
        self._hf_model: Any | None = None
        self._active_backend: str = "tfidf"
        self._init_backend()

    @property
    def active_backend(self) -> str:
        """Return the resolved runtime backend ('hf' or 'tfidf')."""
        return self._active_backend

    def _init_backend(self) -> None:
        if self.requested_backend == "tfidf":
            self._active_backend = "tfidf"
            return

        if self.requested_backend in {"auto", "hf"}:
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]

                kwargs: dict[str, Any] = {}
                if self.local_files_only:
                    kwargs["local_files_only"] = True
                self._hf_model = SentenceTransformer(self.model_name, **kwargs)
                self._active_backend = "hf"
                return
            except Exception as exc:
                logger.info(
                    "Falling back to deterministic TF-IDF embeddings (requested=%s, reason=%s)",
                    self.requested_backend,
                    type(exc).__name__,
                )
                self._hf_model = None
                self._active_backend = "tfidf"
                return

        self._active_backend = "tfidf"

    def embed(self, texts: list[str]) -> np.ndarray:
        """Embed a list of texts into an L2-normalized 2D float32 numpy array."""
        if not texts:
            return np.zeros((0, 1), dtype=np.float32)

        if self._active_backend == "hf" and self._hf_model is not None:
            try:
                vecs = self._hf_model.encode(
                    texts,
                    normalize_embeddings=True,
                    convert_to_numpy=True,
                    show_progress_bar=False,
                )
                arr = np.asarray(vecs, dtype=np.float32)
                if arr.ndim == 1:
                    arr = arr.reshape(1, -1)
                return arr
            except Exception as exc:
                logger.warning("HF embedding encode failed (%s); falling back to TF-IDF.", type(exc).__name__)
                self._active_backend = "tfidf"

        return self._embed_tfidf(texts)

    @staticmethod
    def _embed_tfidf(texts: list[str]) -> np.ndarray:
        """Deterministic numpy TF-IDF embeddings over the provided text batch."""
        tokenized = [_tokenize(t) for t in texts]
        vocab: dict[str, int] = {}
        df: Counter[str] = Counter()

        for toks in tokenized:
            for tok in set(toks):
                if tok not in vocab:
                    vocab[tok] = len(vocab)
                df[tok] += 1

        if not vocab:
            return np.zeros((len(texts), 1), dtype=np.float32)

        n_docs = len(texts)
        mat = np.zeros((n_docs, len(vocab)), dtype=np.float32)

        for row_idx, toks in enumerate(tokenized):
            if not toks:
                continue
            tf = Counter(toks)
            total = float(len(toks))
            for tok, count in tf.items():
                col_idx = vocab[tok]
                # Sublinear TF * smooth IDF
                tf_weight = (1.0 + math.log(count)) / (1.0 + math.log(total)) if total > 1 else float(count)
                idf = math.log((1.0 + n_docs) / (1.0 + df[tok])) + 1.0
                mat[row_idx, col_idx] = float(tf_weight * idf)

        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms = np.where(norms > 1e-12, norms, 1.0)
        return mat / norms

    def cosine_similarity(self, text_a: str, text_b: str) -> float:
        """Compute cosine similarity in [0.0, 1.0] between two texts."""
        a = (text_a or "").strip()
        b = (text_b or "").strip()
        if not a or not b:
            return 0.0
        vecs = self.embed([a, b])
        if vecs.shape[0] < 2 or vecs.shape[1] == 0:
            return 0.0
        norm_a = float(np.linalg.norm(vecs[0]))
        norm_b = float(np.linalg.norm(vecs[1]))
        if norm_a < 1e-12 or norm_b < 1e-12:
            return 0.0
        sim = float(np.dot(vecs[0], vecs[1]) / (norm_a * norm_b))
        return round(min(1.0, max(0.0, sim)), 4)

    def rank_chunks(
        self, query: str, chunks: list[str], top_k: int = 5
    ) -> list[tuple[int, float, str]]:
        """Rank candidate text chunks against a query, returning `(index, score, chunk)`."""
        if not query or not chunks:
            return []
        non_empty = [(idx, chunk) for idx, chunk in enumerate(chunks) if chunk and chunk.strip()]
        if not non_empty:
            return []

        texts = [query] + [chunk for _idx, chunk in non_empty]
        vecs = self.embed(texts)
        q_vec = vecs[0]
        q_norm = float(np.linalg.norm(q_vec))
        if q_norm < 1e-12:
            return [(idx, 0.0, chunk) for idx, chunk in non_empty[:top_k]]

        scored: list[tuple[int, float, str]] = []
        for pos, (orig_idx, chunk) in enumerate(non_empty, start=1):
            c_vec = vecs[pos]
            c_norm = float(np.linalg.norm(c_vec))
            sim = float(np.dot(q_vec, c_vec) / (q_norm * c_norm)) if c_norm >= 1e-12 else 0.0
            scored.append((orig_idx, round(min(1.0, max(0.0, sim)), 4), chunk))

        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[: max(1, top_k)]


@lru_cache(maxsize=1)
def get_embedding_provider() -> EmbeddingProvider:
    """Return a cached EmbeddingProvider instance."""
    return EmbeddingProvider()


def clear_embedding_provider_cache() -> None:
    """Reset the cached EmbeddingProvider (useful in tests when env vars change)."""
    get_embedding_provider.cache_clear()


def cosine_similarity(text_a: str, text_b: str) -> float:
    """Module-level cosine similarity helper using the configured EmbeddingProvider."""
    return get_embedding_provider().cosine_similarity(text_a, text_b)


def rank_chunks(query: str, chunks: list[str], top_k: int = 5) -> list[tuple[int, float, str]]:
    """Module-level chunk ranking helper using the configured EmbeddingProvider."""
    return get_embedding_provider().rank_chunks(query, chunks, top_k=top_k)
