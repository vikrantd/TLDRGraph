"""
Hybrid File Search Engine for TLDRGraph.

Combines:
1. SQLite FTS5 Multi-Field BM25 (weighted across file path, exported symbols,
   routes, docstrings/intents, and code identifiers)
2. Dense Semantic Slice Retrieval (Model2Vec static retrieval vectors or FastEmbed,
   content-hash cached in SQLite so unchanged files re-index in 0 ms)
3. Weighted Reciprocal Rank Fusion (RRF) + Calibrated Score Blending + 1-Hop
   Dependency Graph Coupling Boost
"""

from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import os
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from .embedder import LocalEmbedder
from .tokenizer import build_fts_index_text, build_fts_or_query

SLICE_WORDS = 85
SLICE_STRIDE = 70
MAX_SLICES_PER_FILE = 64
RRF_K = 35.0
GRAPH_NEIGHBOR_BOOST = 0.08


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _build_slices(record: Dict[str, Any]) -> List[str]:
    """Build semantic slices for a file: 1 summary card + windowed code chunks."""
    fpath = record.get("file", "")
    layer = record.get("layer", "") or record.get("subsystem", "")
    intent = (record.get("intent") or record.get("docstring") or "").strip()
    symbols = record.get("symbols") or []
    sym_names = [s["name"] if isinstance(s, dict) else str(s) for s in symbols[:20]]
    routes = record.get("routes") or []

    card_parts = [f"File {fpath}" + (f" ({layer})" if layer else "")]
    if intent:
        card_parts.append(intent)
    if sym_names:
        card_parts.append("Symbols: " + ", ".join(sym_names))
    if routes:
        card_parts.append("Routes: " + ", ".join(str(r) for r in routes[:10]))
    slices = [". ".join(card_parts)]

    raw_code = (record.get("raw_code") or "").strip()
    if not raw_code:
        return slices
    words = raw_code.split()
    for start in range(0, len(words), SLICE_STRIDE):
        if len(slices) >= MAX_SLICES_PER_FILE:
            break
        slices.append(f"{fpath} ({layer}): {' '.join(words[start:start + SLICE_WORDS])}")
    return slices


def _symbol_summary_str(record: Dict[str, Any]) -> str:
    parts: List[str] = []
    for sym in (record.get("symbols") or [])[:40]:
        if isinstance(sym, dict):
            args = ", ".join(sym.get("args") or [])
            doc = (sym.get("docstring") or "")[:120]
            parts.append(f"{sym.get('name', '')}({args}) {doc}")
        else:
            parts.append(str(sym))
    parts.extend(str(r) for r in (record.get("routes") or [])[:20])
    return " ".join(parts)


def _record_meta_and_sig(fkey: str, rec: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    sig = _sha256(json.dumps({
        "file": rec.get("file", ""),
        "layer": rec.get("layer", ""),
        "subsystem": rec.get("subsystem", ""),
        "intent": rec.get("intent", ""),
        "docstring": rec.get("docstring", ""),
        "symbols": rec.get("symbols", []),
        "routes": rec.get("routes", []),
        "code_hash": rec.get("code_hash") or _sha256(rec.get("raw_code", "")),
    }, sort_keys=True, default=str))
    meta = {
        "key": fkey,
        "file": rec.get("file", fkey),
        "subsystem": rec.get("subsystem", ""),
        "layer": rec.get("layer", ""),
        "layer_id": rec.get("layer_id", ""),
        "intent": (rec.get("intent") or rec.get("docstring") or "").strip(),
        "symbols": [s["name"] if isinstance(s, dict) else str(s) for s in (rec.get("symbols") or [])[:15]],
        "routes": list(rec.get("routes") or [])[:10],
        "line_count": rec.get("line_count", 0),
    }
    return meta, sig


def _fuse_rankings(
    bm25_raw: Dict[str, float],
    dense_raw: Dict[str, float],
    pool: int,
) -> Dict[str, float]:
    bm25_ranked = sorted(bm25_raw.items(), key=lambda x: x[1], reverse=True)
    dense_ranked = sorted(dense_raw.items(), key=lambda x: x[1], reverse=True)
    max_bm25 = bm25_ranked[0][1] if bm25_ranked and bm25_ranked[0][1] > 0 else 1.0
    max_dense = max(dense_ranked[0][1], 1e-6) if dense_ranked else 1.0
    min_dense = min(dense_ranked[-1][1], 0.0) if dense_ranked else 0.0
    dense_span = max(max_dense - min_dense, 0.25)

    scores: Dict[str, float] = defaultdict(float)
    for rank, (fkey, val) in enumerate(bm25_ranked):
        scores[fkey] += 0.45 * (val / max_bm25) + 8.0 / (RRF_K + rank + 1)
    for rank, (fkey, val) in enumerate(dense_ranked[:pool]):
        norm = max(0.0, (val - min_dense) / dense_span)
        scores[fkey] += 0.55 * norm + 10.0 / (RRF_K + rank + 1)
    return scores


class HybridFileSearcher:
    """Fast local hybrid file retrieval backed by SQLite FTS5 + cached dense vectors."""

    def __init__(
        self,
        db_path: str = ":memory:",
        embedding_mode: Optional[str] = None,
        allow_download: bool = True,
        embedder: Optional[LocalEmbedder] = None,
    ):
        self.db_path = db_path
        if db_path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.embedder = embedder or LocalEmbedder(mode=embedding_mode, allow_download=allow_download)
        self._files: Dict[str, Dict[str, Any]] = {}
        self._neighbors: Dict[str, List[str]] = defaultdict(list)
        self._slice_keys: List[str] = []
        self._slice_matrix: Optional[np.ndarray] = None
        self._init_schema()
        if db_path != ":memory:":
            self._load_persisted_state()

    def close(self) -> None:
        self.conn.close()

    def _init_schema(self) -> None:
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS file_docs (
                file_key TEXT PRIMARY KEY,
                file_path TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                meta_json TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS file_fts USING fts5(
                file_key UNINDEXED,
                path_tokens,
                symbol_tokens,
                intent_tokens,
                body_tokens
            );
            CREATE TABLE IF NOT EXISTS vector_cache (
                slice_hash TEXT NOT NULL,
                model_name TEXT NOT NULL,
                dim INTEGER NOT NULL,
                vec_blob BLOB NOT NULL,
                PRIMARY KEY (slice_hash, model_name)
            );
            CREATE TABLE IF NOT EXISTS file_slices (
                file_key TEXT NOT NULL,
                slice_idx INTEGER NOT NULL,
                slice_hash TEXT NOT NULL,
                PRIMARY KEY (file_key, slice_idx)
            );
            CREATE TABLE IF NOT EXISTS file_edges (
                src_key TEXT NOT NULL,
                tgt_key TEXT NOT NULL,
                PRIMARY KEY (src_key, tgt_key)
            );
        """)
        self.conn.commit()

    def _load_persisted_state(self) -> None:
        for fkey, meta_json in self.conn.execute("SELECT file_key, meta_json FROM file_docs").fetchall():
            try:
                self._files[fkey] = json.loads(meta_json)
            except ValueError:
                continue
        self._neighbors.clear()
        for src, tgt in self.conn.execute("SELECT src_key, tgt_key FROM file_edges").fetchall():
            self._neighbors[src].append(tgt)
            self._neighbors[tgt].append(src)
        self._rebuild_memory_matrix()

    def index_files(
        self,
        records: Sequence[Dict[str, Any]],
        edges: Optional[Iterable[Tuple[str, str]]] = None,
    ) -> Dict[str, int]:
        """Incrementally index `records` into FTS5 and dense vector cache."""
        existing = dict(self.conn.execute("SELECT file_key, content_hash FROM file_docs").fetchall())
        seen_keys = set()
        reindexed = 0
        pending_slices: List[Tuple[str, str]] = []

        for rec in records:
            fkey = str(rec.get("key") or rec.get("file"))
            seen_keys.add(fkey)
            meta, signature = _record_meta_and_sig(fkey, rec)
            self._files[fkey] = meta
            if existing.get(fkey) == signature:
                continue
            reindexed += 1
            self._upsert_fts_doc(fkey, rec, signature, meta)
            pending_slices.extend(self._replace_file_slices(fkey, rec))

        self._prune_removed_files(set(existing) - seen_keys)
        self._store_edges(edges)
        encoded_count = self._encode_missing_slices(pending_slices)
        self.conn.commit()
        self._rebuild_memory_matrix()
        return {"total_files": len(seen_keys), "reindexed_files": reindexed, "encoded_slices": encoded_count}

    def _replace_file_slices(self, fkey: str, rec: Dict[str, Any]) -> List[Tuple[str, str]]:
        slices = _build_slices(rec)
        self.conn.execute("DELETE FROM file_slices WHERE file_key = ?", (fkey,))
        out: List[Tuple[str, str]] = []
        for idx, text in enumerate(slices):
            shash = _sha256(text)
            self.conn.execute(
                "INSERT INTO file_slices(file_key, slice_idx, slice_hash) VALUES (?, ?, ?)",
                (fkey, idx, shash),
            )
            out.append((shash, text))
        return out

    def _upsert_fts_doc(self, fkey: str, rec: Dict[str, Any], sig: str, meta: Dict[str, Any]) -> None:
        fpath = rec.get("file", fkey)
        intent_str = f"{rec.get('intent', '')} {rec.get('docstring', '')} {rec.get('layer', '')} {rec.get('subsystem', '')}"
        self.conn.execute("DELETE FROM file_fts WHERE file_key = ?", (fkey,))
        self.conn.execute(
            "INSERT INTO file_fts(file_key, path_tokens, symbol_tokens, intent_tokens, body_tokens) VALUES (?, ?, ?, ?, ?)",
            (
                fkey,
                build_fts_index_text(fpath),
                build_fts_index_text(_symbol_summary_str(rec)),
                build_fts_index_text(intent_str),
                build_fts_index_text((rec.get("raw_code") or "")[:96000]),
            ),
        )
        self.conn.execute(
            "INSERT OR REPLACE INTO file_docs(file_key, file_path, content_hash, meta_json) VALUES (?, ?, ?, ?)",
            (fkey, fpath, sig, json.dumps(meta)),
        )

    def _prune_removed_files(self, removed: set[str]) -> None:
        for fkey in removed:
            self._files.pop(fkey, None)
            self.conn.execute("DELETE FROM file_docs WHERE file_key = ?", (fkey,))
            self.conn.execute("DELETE FROM file_fts WHERE file_key = ?", (fkey,))
            self.conn.execute("DELETE FROM file_slices WHERE file_key = ?", (fkey,))

    def _store_edges(self, edges: Optional[Iterable[Tuple[str, str]]]) -> None:
        if edges is None:
            return
        self.conn.execute("DELETE FROM file_edges")
        self._neighbors.clear()
        for src, tgt in edges:
            if src != tgt and src in self._files and tgt in self._files:
                self.conn.execute("INSERT OR IGNORE INTO file_edges(src_key, tgt_key) VALUES (?, ?)", (src, tgt))
                self._neighbors[src].append(tgt)
                self._neighbors[tgt].append(src)

    def _encode_missing_slices(self, pending: List[Tuple[str, str]]) -> int:
        if not pending or not self.embedder.available:
            return 0
        model = self.embedder.model_name
        dedup: Dict[str, str] = {}
        for shash, text in pending:
            if shash not in dedup and not self.conn.execute(
                "SELECT 1 FROM vector_cache WHERE slice_hash = ? AND model_name = ?",
                (shash, model),
            ).fetchone():
                dedup[shash] = text
        if not dedup:
            return 0
        hashes = list(dedup.keys())
        vecs = self.embedder.encode([dedup[h] for h in hashes])
        if vecs is None:
            return 0
        dim = int(vecs.shape[1])
        self.conn.executemany(
            "INSERT OR REPLACE INTO vector_cache(slice_hash, model_name, dim, vec_blob) VALUES (?, ?, ?, ?)",
            [(hashes[i], model, dim, vecs[i].tobytes()) for i in range(len(hashes))],
        )
        return len(hashes)

    def _rebuild_memory_matrix(self) -> None:
        self._slice_keys = []
        self._slice_matrix = None
        if not self.embedder.available or not self._files:
            return
        rows = self.conn.execute(
            """
            SELECT fs.file_key, vc.vec_blob, vc.dim
            FROM file_slices fs
            JOIN vector_cache vc ON vc.slice_hash = fs.slice_hash
            WHERE vc.model_name = ?
            ORDER BY fs.file_key, fs.slice_idx
            """,
            (self.embedder.model_name,),
        ).fetchall()
        if not rows:
            return
        dim = int(rows[0][2])
        vecs = [np.frombuffer(blob, dtype=np.float32) for _, blob, d in rows if d == dim]
        if len(vecs) == len(rows):
            self._slice_keys = [r[0] for r in rows]
            self._slice_matrix = np.vstack(vecs)

    def _bm25_scores(self, query: str, pool: int) -> Dict[str, float]:
        fts_q = build_fts_or_query(query)
        if not fts_q:
            return {}
        rows = self.conn.execute(
            """
            SELECT file_key, -bm25(file_fts, 0.0, 5.5, 3.5, 3.0, 1.0) AS score
            FROM file_fts
            WHERE file_fts MATCH ?
            ORDER BY score DESC
            LIMIT ?
            """,
            (fts_q, pool),
        ).fetchall()
        return {fkey: max(float(s), 0.0) for fkey, s in rows if fkey in self._files}

    def _dense_scores(self, query: str) -> Dict[str, float]:
        if self._slice_matrix is None or not self.embedder.available:
            return {}
        q_mat = self.embedder.encode([query])
        if q_mat is None:
            return {}
        sims = np.dot(self._slice_matrix, q_mat[0])
        best: Dict[str, float] = {}
        for idx, sim in enumerate(sims):
            fkey = self._slice_keys[idx]
            val = float(sim)
            if fkey not in best or val > best[fkey]:
                best[fkey] = val
        return best

    def _apply_neighbor_boost(self, scores: Dict[str, float]) -> None:
        if not self._neighbors or not scores:
            return
        for seed_key, seed_score in sorted(scores.items(), key=lambda x: x[1], reverse=True)[:3]:
            for nbr in self._neighbors.get(seed_key, ()):
                if nbr in scores:
                    scores[nbr] += GRAPH_NEIGHBOR_BOOST * seed_score

    def search(self, query: str, top_k: int = 10) -> List[Dict[str, Any]]:
        """Return top-k ranked file records via Hybrid BM25 + Dense + RRF + 1-hop boost."""
        if not query or not self._files:
            return []
        pool = max(top_k * 6, 40)
        scores = _fuse_rankings(self._bm25_scores(query, pool), self._dense_scores(query), pool)
        self._apply_neighbor_boost(scores)
        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_k]
        top_val = ranked[0][1] if ranked and ranked[0][1] > 0 else 1.0
        return [
            {**self._files[fkey], "score": round(val / top_val, 3), "raw_score": round(val, 4)}
            for fkey, val in ranked
            if fkey in self._files
        ]

    def diagnostics(self) -> Dict[str, Any]:
        return {
            "db_path": self.db_path,
            "indexed_files": len(self._files),
            "embedding_backend": self.embedder.backend,
            "embedding_model": self.embedder.model_name or None,
            "embedding_dim": self.embedder.dim or None,
            "slice_vectors": len(self._slice_keys),
            "embedder_reason": self.embedder.reason,
            "fts5": True,
        }
