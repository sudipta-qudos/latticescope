"""Semantic similarity backends.

fastembed (default): BAAI/bge-small-en-v1.5 via ONNX Runtime on CPU. Small
(~130 MB), no PyTorch needed, fast enough for a few hundred abstracts.

tfidf (fallback): scikit-learn TF-IDF with uni+bigrams. Lexical rather than
semantic, but needs no model download. Used automatically if fastembed is not
installed or its model cannot be downloaded.
"""
from __future__ import annotations

import logging

import numpy as np

log = logging.getLogger("latticescope")

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def _unit(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return m / n


class TfidfBackend:
    name = "tfidf"

    def similarities(self, docs, anchors, seeds):
        from sklearn.feature_extraction.text import TfidfVectorizer
        corpus = list(docs) + list(anchors) + list(seeds)
        if not corpus:
            return np.zeros((0, 0)), np.zeros((0, 0))
        vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2),
                              sublinear_tf=True, min_df=1, max_df=0.6 if len(docs) > 20 else 1.0)
        try:
            X = vec.fit_transform(corpus)
        except ValueError:            # empty vocabulary
            return np.zeros((len(docs), len(anchors))), np.zeros((len(docs), len(seeds)))
        D = X[: len(docs)]
        A = X[len(docs): len(docs) + len(anchors)]
        S = X[len(docs) + len(anchors):]
        topic = (D @ A.T).toarray() if len(anchors) else np.zeros((len(docs), 0))
        seed = (D @ S.T).toarray() if len(seeds) else np.zeros((len(docs), 0))
        return topic, seed


class FastEmbedBackend:
    name = "fastembed"

    def __init__(self, model_name: str):
        import os
        from fastembed import TextEmbedding  # noqa: WPS433
        cache = os.environ.get("LATTICESCOPE_MODEL_CACHE") or None
        self.model = TextEmbedding(model_name=model_name, cache_dir=cache)
        self.model_name = model_name

    def _embed(self, texts):
        if not texts:
            return np.zeros((0, 384))
        return _unit(np.array(list(self.model.embed(list(texts)))))

    def similarities(self, docs, anchors, seeds):
        D = self._embed(docs)
        A = self._embed([BGE_QUERY_PREFIX + a for a in anchors])
        S = self._embed(seeds)
        topic = D @ A.T if len(anchors) else np.zeros((len(docs), 0))
        seed = D @ S.T if len(seeds) else np.zeros((len(docs), 0))
        return topic, seed


def get_backend(name: str, model: str | None = None):
    if name == "fastembed":
        try:
            return FastEmbedBackend(model or "BAAI/bge-small-en-v1.5")
        except Exception as e:  # noqa: BLE001
            log.warning("fastembed unavailable (%s); falling back to TF-IDF", e)
    return TfidfBackend()
