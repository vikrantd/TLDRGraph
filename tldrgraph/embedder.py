"""
Lightweight local embedding backends for TLDRGraph hybrid file search.

Primary backend: `Model2Vec` (`minishlab/potion-retrieval-32M`) — static
distilled retrieval vectors running in pure NumPy (~200x faster than ONNX
transformers on CPU, <0.5 ms query latency).
Secondary backend: `FastEmbed` (`BAAI/bge-small-en-v1.5`) when requested.
Gracefully degrades to `None` (pure SQLite FTS5 BM25) when offline/disabled.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

DEFAULT_MODEL2VEC = "minishlab/potion-retrieval-32M"
DEFAULT_FASTEMBED = "BAAI/bge-small-en-v1.5"
EMBEDDINGS_ENV = "TLDRGRAPH_EMBEDDINGS"

BACKEND_MODEL2VEC = "model2vec"
BACKEND_FASTEMBED = "fastembed"
BACKEND_OFF = "off"

_MODEL_POOL: Dict[Tuple[str, str], Any] = {}


def resolve_embedding_mode(mode: Optional[str] = None) -> str:
    """Resolve embedding backend preference: `auto`, `model2vec`, `fastembed`, or `off`."""
    raw = (mode if mode is not None else os.environ.get(EMBEDDINGS_ENV, "auto")).strip().lower()
    if raw in ("0", "false", "no", "off", "none", "bm25"):
        return BACKEND_OFF
    if raw in ("fastembed", "bge"):
        return BACKEND_FASTEMBED
    if raw in ("model2vec", "potion", "on", "true", "1"):
        return BACKEND_MODEL2VEC
    return "auto"


def _normalize_rows(matrix: np.ndarray) -> np.ndarray:
    arr = np.asarray(matrix, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0.0] = 1.0
    return (arr / norms).astype(np.float32)


class LocalEmbedder:
    """Unified wrapper over Model2Vec or FastEmbed with in-process model caching."""

    def __init__(self, mode: Optional[str] = None, allow_download: bool = True):
        self.requested_mode = resolve_embedding_mode(mode)
        self.allow_download = allow_download
        self.backend = BACKEND_OFF
        self.model_name = ""
        self.dim = 0
        self.reason = ""
        self._model: Any = None
        self._init_backend()

    def _init_backend(self) -> None:
        if self.requested_mode == BACKEND_OFF:
            self.reason = "disabled via policy"
            return
        if self.requested_mode in ("auto", BACKEND_MODEL2VEC):
            if self._try_load_model2vec():
                return
            if self.requested_mode == BACKEND_MODEL2VEC:
                return
        if self.requested_mode in ("auto", BACKEND_FASTEMBED):
            self._try_load_fastembed()

    def _try_load_model2vec(self) -> bool:
        key = (BACKEND_MODEL2VEC, DEFAULT_MODEL2VEC)
        if key in _MODEL_POOL:
            self._model = _MODEL_POOL[key]
            self.backend = BACKEND_MODEL2VEC
            self.model_name = DEFAULT_MODEL2VEC
            self.dim = int(self._model.dim)
            return True
        try:
            from model2vec import StaticModel
            if not self.allow_download:
                os.environ.setdefault("HF_HUB_OFFLINE", "1")
            model = StaticModel.from_pretrained(DEFAULT_MODEL2VEC)
            _MODEL_POOL[key] = model
            self._model = model
            self.backend = BACKEND_MODEL2VEC
            self.model_name = DEFAULT_MODEL2VEC
            self.dim = int(model.dim)
            return True
        except Exception as exc:
            self.reason = f"model2vec unavailable: {exc}"
            return False

    def _try_load_fastembed(self) -> bool:
        key = (BACKEND_FASTEMBED, DEFAULT_FASTEMBED)
        if key in _MODEL_POOL:
            self._model = _MODEL_POOL[key]
            self.backend = BACKEND_FASTEMBED
            self.model_name = DEFAULT_FASTEMBED
            self.dim = 384
            return True
        try:
            from fastembed import TextEmbedding
            kwargs: Dict[str, Any] = {"model_name": DEFAULT_FASTEMBED}
            if not self.allow_download:
                kwargs["local_files_only"] = True
            model = TextEmbedding(**kwargs)
            _MODEL_POOL[key] = model
            self._model = model
            self.backend = BACKEND_FASTEMBED
            self.model_name = DEFAULT_FASTEMBED
            self.dim = int(getattr(model, "embedding_size", 384))
            return True
        except Exception as exc:
            self.reason = f"fastembed unavailable: {exc}"
            return False

    @property
    def available(self) -> bool:
        return self._model is not None and self.backend != BACKEND_OFF

    def encode(self, texts: Sequence[str]) -> Optional[np.ndarray]:
        """Encode `texts` into L2-normalized float32 matrix `(N, dim)`."""
        if not self.available or not texts:
            return None
        items = list(texts)
        try:
            if self.backend == BACKEND_MODEL2VEC:
                raw = self._model.encode(items)
            else:
                raw = list(self._model.embed(items))
            return _normalize_rows(np.asarray(raw, dtype=np.float32))
        except Exception as exc:
            self.reason = f"encode failed: {exc}"
            return None
