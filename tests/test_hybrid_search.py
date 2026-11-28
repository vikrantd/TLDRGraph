"""Tests for SQLite FTS5 + Model2Vec HybridFileSearcher and sub-tokenization."""

import os
from tldrgraph.embedder import LocalEmbedder
from tldrgraph.hybrid_search import HybridFileSearcher
from tldrgraph.tokenizer import build_fts_or_query, tokenize_code


SAMPLE_RECORDS = [
    {
        "key": "src/routes/llm.ts",
        "file": "src/routes/llm.ts",
        "subsystem": "Krut AI",
        "layer": "API Routes",
        "layer_id": "api",
        "intent": "Metered OpenAI-compatible LLM gateway enforcing monthly USD quotas.",
        "docstring": "",
        "symbols": [{"name": "llmRoutes", "args": []}, {"name": "tapUsage", "args": ["stream"]}],
        "routes": ["POST /v1/chat/completions"],
        "line_count": 120,
        "raw_code": "export const llmRoutes = new Hono(); async function tapUsage(stream) { return budgetFor(userId); }",
    },
    {
        "key": "src/lib/budget.ts",
        "file": "src/lib/budget.ts",
        "subsystem": "Krut AI",
        "layer": "Core Domain",
        "layer_id": "service",
        "intent": "Checks monthly group spend against monthlyBudgetUsd limit.",
        "docstring": "",
        "symbols": [{"name": "budgetFor", "args": ["userId"]}, {"name": "spendThisMonth", "args": ["userId"]}],
        "routes": [],
        "line_count": 50,
        "raw_code": "export async function budgetFor(userId: string) { const spent = await spendThisMonth(userId); }",
    },
    {
        "key": "src/hiring/aptitude.mjs",
        "file": "src/hiring/aptitude.mjs",
        "subsystem": "Mnemio Site",
        "layer": "API Routes",
        "layer_id": "api",
        "intent": "Timed 30-puzzle proctored candidate test grading and Slack report.",
        "docstring": "",
        "symbols": [{"name": "grade", "args": ["attempt"]}, {"name": "finalize", "args": ["app"]}],
        "routes": ["POST /api/aptitude/submit"],
        "line_count": 200,
        "raw_code": "export function grade(attempt) { return correct - wrong * WRONG_PENALTY; }",
    },
]


def test_camel_and_snake_subtokenization():
    tokens = tokenize_code("src/routes/userRuntimes_v2.ts monthlyBudgetUsd")
    assert "user" in tokens
    assert "runtimes" in tokens
    assert "monthly" in tokens
    assert "budget" in tokens
    assert "usd" in tokens
    fts_q = build_fts_or_query("monthlyBudgetUsd /api/aptitude/submit")
    assert '"monthly"' in fts_q
    assert '"aptitude"' in fts_q


def test_fts5_zero_model_search_and_incremental_cache(tmp_path):
    db_path = os.path.join(str(tmp_path), "search.db")
    searcher = HybridFileSearcher(db_path=db_path, embedding_mode="off", allow_download=False)
    stats1 = searcher.index_files(SAMPLE_RECORDS, edges=[("src/routes/llm.ts", "src/lib/budget.ts")])
    assert stats1["total_files"] == 3
    assert stats1["reindexed_files"] == 3

    # Second pass with identical content hashes re-indexes 0 files
    stats2 = searcher.index_files(SAMPLE_RECORDS, edges=[("src/routes/llm.ts", "src/lib/budget.ts")])
    assert stats2["reindexed_files"] == 0

    hits = searcher.search("monthlyBudgetUsd spend quota", top_k=3)
    assert hits[0]["file"] == "src/lib/budget.ts"
    # 1-hop neighbor llm.ts is also boosted/present
    hit_files = [h["file"] for h in hits]
    assert "src/routes/llm.ts" in hit_files

    apt_hits = searcher.search("proctored puzzle grading WRONG_PENALTY", top_k=2)
    assert apt_hits[0]["file"] == "src/hiring/aptitude.mjs"

    # Pruning deleted files works cleanly
    searcher.index_files(SAMPLE_RECORDS[:2])
    assert searcher.diagnostics()["indexed_files"] == 2
    searcher.close()


def test_model2vec_embedder_when_installed(tmp_path):
    emb = LocalEmbedder(mode="model2vec", allow_download=True)
    if not emb.available:
        return
    vecs = emb.encode(["monthly token budget limit", "proctored hiring exam"])
    assert vecs is not None
    assert vecs.shape[0] == 2
    assert vecs.shape[1] > 64

    db_path = os.path.join(str(tmp_path), "m2v.db")
    searcher = HybridFileSearcher(db_path=db_path, embedder=emb)
    stats = searcher.index_files(SAMPLE_RECORDS)
    assert stats["encoded_slices"] >= 3
    hits = searcher.search("enforce LLM spending cap per user group", top_k=2)
    assert hits[0]["file"] in ("src/routes/llm.ts", "src/lib/budget.ts")
    searcher.close()
