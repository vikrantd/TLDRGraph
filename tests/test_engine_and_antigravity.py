"""Tests for TLDRGraphEngine parsing, route seam linking, architecture.yaml, and SHA-256 drift."""

import os
from tldrgraph.engine import TLDRGraphEngine
from tldrgraph.graph_model import save_architecture_spec


def _seed_sample_monorepo(root: str) -> None:
    files = {
        "app/web/Chat.tsx": (
            "// Browser chat page\n"
            "export function ChatPage() {\n"
            "  return fetch('/api/chat/send');\n"
            "}\n"
        ),
        "app/server/routes.ts": (
            "// Backend chat router\n"
            "import { runModel } from './llm';\n"
            "app.post('/api/chat/send', async (c) => runModel(c));\n"
        ),
        "app/server/llm.ts": (
            "// Upstream model gateway\n"
            "import { recordSpend } from './db';\n"
            "export async function runModel(ctx: any) { return recordSpend(ctx); }\n"
        ),
        "app/server/db.ts": (
            "// Ledger persistence\n"
            "export async function recordSpend(ctx: any) { return true; }\n"
        ),
        "blog-video-one/render.ts": "export function renderOne() {}\n",
        "blog-video-two/render.ts": "export function renderTwo() {}\n",
        "krut-video-promo/render.ts": "export function renderPromo() {}\n",
    }
    for rel, body in files.items():
        full = os.path.join(root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(body)


def test_engine_route_seams_clone_grouping_and_incremental_status(tmp_path):
    root = str(tmp_path)
    _seed_sample_monorepo(root)

    engine = TLDRGraphEngine(root, embedding_mode="off")
    snap = engine.scan()

    # Clone video folders collapse into media_pipelines
    sub_ids = {s["id"] for s in snap["subsystems"]}
    assert "media_pipelines" in sub_ids

    # Frontend fetch('/api/chat/send') links to app/server/routes.ts via http_call seam
    http_edges = [e for e in snap["edges"] if e["relation"] == "http_call"]
    assert any(e["source"] == "app/web/Chat.tsx" and e["target"] == "app/server/routes.ts" for e in http_edges)

    # Auto flows trace Chat.tsx -> routes.ts -> llm.ts -> db.ts
    assert len(snap["flows"]) >= 1

    # Author Antigravity architecture.yaml and verify curated flow enrichment + symbol lines
    save_architecture_spec(root, {
        "subsystems": [
            {"id": "core", "name": "Core App", "paths": ["app"]},
            {"id": "media_pipelines", "name": "Media", "paths": ["blog-video", "krut-video"], "is_clone_group": True},
        ],
        "modules": {
            "app/server/llm.ts": "Streams completions and records spend.",
        },
        "flows": [
            {
                "id": "chat_e2e",
                "title": "End-to-End Chat Flow",
                "subsystem_id": "core",
                "summary": "Browser chat request through router, LLM, and ledger.",
                "steps": [
                    {"id": "s1", "title": "Send Prompt", "file": "app/web/Chat.tsx", "symbol": "ChatPage", "summary": "Calls /api/chat/send"},
                    {"id": "s2", "title": "Route Request", "file": "app/server/routes.ts", "symbol": "routes.ts", "summary": "Dispatches to runModel"},
                    {"id": "s3", "title": "Invoke Model", "file": "app/server/llm.ts", "symbol": "runModel", "summary": "Runs completion"},
                    {"id": "s4", "title": "Record Spend", "file": "app/server/db.ts", "symbol": "recordSpend", "summary": "Writes ledger row"},
                ],
            }
        ],
    })

    snap2 = engine.scan()
    assert snap2["has_architecture_spec"] is True
    assert snap2["flows"][0]["id"] == "chat_e2e"
    assert snap2["flows"][0]["curated"] is True
    assert snap2["flows"][0]["steps"][2]["line_start"] == 3

    st_clean = engine.status()
    assert st_clean["needs_rescan"] is False

    # Modify a source file and add a new file -> status() detects both immediately
    with open(os.path.join(root, "app/server/llm.ts"), "a", encoding="utf-8") as f:
        f.write("\nexport function fallbackModel() {}\n")
    with open(os.path.join(root, "app/server/health.ts"), "w", encoding="utf-8") as f:
        f.write("export const ok = true;\n")

    st_dirty = engine.status()
    assert st_dirty["needs_rescan"] is True
    assert "app/server/llm.ts" in st_dirty["modified_files"]
    assert "app/server/health.ts" in st_dirty["added_files"]
