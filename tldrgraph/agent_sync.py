"""
Antigravity-first agent skill, contract, and `.gitignore` installer for TLDRGraph.
"""

from __future__ import annotations

import os
from typing import Dict, Optional

from .paths import ARCHITECTURE_FILENAME, CONTRACT_FILENAME, STATE_DIRNAME, ensure_state_dir

BLOCK_BEGIN = "<!-- BEGIN TLDRGRAPH -->"
BLOCK_END = "<!-- END TLDRGRAPH -->"
GITIGNORE_BEGIN = "# BEGIN TLDRGRAPH"
GITIGNORE_END = "# END TLDRGRAPH"

GITIGNORE_BODY = "\n".join([
    "# TLDRGraph generated state (architecture.yaml and AGENT_CONTRACT.md stay committable)",
    f"{STATE_DIRNAME}/*",
    f"!{STATE_DIRNAME}/{ARCHITECTURE_FILENAME}",
    f"!{STATE_DIRNAME}/{CONTRACT_FILENAME}",
])

AGENTS_MD_BODY = """## TLDRGraph

This repository uses **TLDRGraph** for fast hybrid file localization and readable, multi-flow architecture graphs.

### 1. Fast File Lookup (Hybrid Search)
Before blind text searching, check relevant files in `<2 ms` using hybrid BM25 + dense vector search:

```bash
tldrgraph query "<feature, bug, route, or symbol>"
tldrgraph status
```

Then open the returned file paths directly to read the implementation.

### 2. Building or Updating the Graph (Antigravity Agent Workflow)
Run:

```bash
tldrgraph init
```

- `tldrgraph init` scans source files, builds `.tldrgraph/search.db`, writes `.tldrgraph/agent_brief.json` (showing subsystems, hub modules, and any new/modified files), and compiles `.tldrgraph/TLDRGRAPH_VISUALIZER.html`.
- When `.tldrgraph/architecture.yaml` is missing or `tldrgraph status` reports dirty/new files, read the real source files and create/update `.tldrgraph/architecture.yaml` (subsystems, layers, 1-sentence module summaries, and separate 3–8 step end-to-end Flows), then re-run `tldrgraph init`.
- Full schema: `.tldrgraph/AGENT_CONTRACT.md` · Skill: `.agents/skills/tldrgraph-init/SKILL.md`.

## Code Quality & Architectural Standards
- **File Length Limit**: Every source file in `tldrgraph/` must be strictly under 400 lines.
- **Function Complexity**: Functions and methods must be focused (`<= 50` lines) with cyclomatic complexity `<= 15`.
"""

SKILL_MD_BODY = """---
name: tldrgraph-init
description: Build or incrementally update this repository's TLDRGraph hybrid file index and multi-flow architecture visualizer
---

# TLDRGraph: Antigravity Architecture & Multi-Flow Graph Workflow

Use this workflow to build or update readable, anti-spaghetti code graphs and the hybrid file-search index.

## Step 1: Scan & Inspect Repo State
Run:

```bash
tldrgraph init <path>
```

This deterministically parses source files, resolves imports and HTTP route seams, builds the SQLite FTS5 + Model2Vec hybrid search index (`.tldrgraph/search.db`), and writes `.tldrgraph/agent_brief.json`.

## Step 2: Author or Update `.tldrgraph/architecture.yaml`
Read `.tldrgraph/agent_brief.json`, then **open the real entry-point and hub source files** (never guess from filenames).

Write or incrementally update `<path>/.tldrgraph/architecture.yaml` with:
1. **`subsystems`**: Distinct apps/domains in the repo (collapse repetitive template folders into one group).
2. **`layers`**: 4–6 clean architectural layers ordered from entry/UI down to storage/infra.
3. **`modules`**: Crisp 1-sentence plain-English summaries for important hub files (`path/to/file.ts: "What it does"`).
4. **`flows`**: **Separate graphs for separate user/system journeys** (5–12 flows; each flow has **3 to 8 steps** with `id`, `title`, `file`, `symbol`, `summary`, and optional `edges` with `from`, `to`, `label`). Keep each flow focused so it reads in 5 seconds without spaghetti!

## Step 3: Re-compile & Verify
Run:

```bash
tldrgraph init <path>
tldrgraph status --path <path>
```

Verify that every flow resolves cleanly, `tldrgraph query "<topic>" --path <path>` returns the right files, and `.tldrgraph/TLDRGRAPH_VISUALIZER.html` is generated.
"""

CONTRACT_MD_BODY = """# TLDRGraph Agent Contract (`architecture.yaml`)

TLDRGraph separates **fast deterministic code indexing** from **human-readable architectural storytelling**.

## `.tldrgraph/architecture.yaml` Schema

```yaml
schema_version: 2
subsystems:
  - id: server
    name: Backend API & Runtime
    description: Hono HTTP gateway, auth, LLM proxy, and K8s controller
    paths: [krut-ai/apps/server, krut-ai/packages/shared]

layers:
  - id: entry
    name: UI & Client Entry
    order: 1
    description: React pages, CLI commands, and browser extension views
  - id: api
    name: API Routes & Gateways
    order: 2
    description: HTTP routers, middleware, and messaging webhooks
  - id: service
    name: Core Domain & Orchestration
    order: 3
    description: Runtime reconciliation, sync workers, and domain services
  - id: data
    name: Data, Memory & State
    order: 4
    description: Postgres Drizzle schema, Hindsight memory banks, and SQLite stores
  - id: infra
    name: Infra, Sandbox & Shared
    order: 5
    description: Containers, egress firewall, Helm charts, and shared schemas

modules:
  krut-ai/apps/server/src/app.ts: "Mounts /api/me, /api/admin, CSP, CSRF origin checks, and cookie guards."
  krut-ai/apps/server/src/routes/llm.ts: "OpenAI-compatible LLM gateway enforcing allowlists, group budgets, and token usage metering."

flows:
  - id: llm_gateway_request
    title: Metered LLM Completion Flow
    subsystem_id: server
    category: AI Runtime
    summary: How a user assistant pod calls an LLM through Krut without ever holding provider API keys.
    steps:
      - id: s1
        title: Validate Runtime Key
        file: krut-ai/apps/server/src/routes/llm.ts
        symbol: llmRoutes
        summary: Verifies Bearer krut_ key hash against active user runtime in Postgres.
      - id: s2
        title: Check Group Budget & Catalog
        file: krut-ai/apps/server/src/lib/budget.ts
        symbol: budgetFor
        summary: Checks monthly USD spend against group quota and resolves allowed model fallback chain.
      - id: s3
        title: Stream & Meter Usage
        file: krut-ai/apps/server/src/routes/llm.ts
        symbol: tapUsage
        summary: Streams SSE chunks back to Hermes while recording prompt/completion tokens and cost in llmUsage.
    edges:
      - from: s1
        to: s2
        label: active user
      - from: s2
        to: s3
        label: within budget
```

## Rules for High-Clarity Graphs
1. **Read real code first**: Every `file` in `flows` and `modules` must exist in the repository.
2. **One flow = one clear story**: Keep each flow between **3 and 8 steps**. Split distinct features into separate flows instead of merging everything into one giant diagram.
3. **Incremental updates**: Run `tldrgraph status` to see `added_files`, `modified_files`, and `removed_files` since the last build, and update only affected modules/flows.
"""


def _write_if_changed(path: str, content: str) -> bool:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                if f.read() == content:
                    return False
        except OSError:
            pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return True


def upsert_block(existing: Optional[str], body: str, begin: str, end: str) -> str:
    """Insert or update a delimited managed block inside `existing` text."""
    block = f"{begin}\n{body.strip()}\n{end}\n"
    if not existing or not existing.strip():
        return block
    start = existing.find(begin)
    stop = existing.find(end)
    if start != -1 and stop != -1 and stop > start:
        head = existing[:start]
        tail = existing[stop + len(end):].lstrip("\n")
        return f"{head}{block}{tail}"
    sep = "" if existing.endswith("\n\n") else ("\n" if existing.endswith("\n") else "\n\n")
    return f"{existing}{sep}{block}"


def ensure_gitignore(root_dir: str) -> str:
    """Ensure `.gitignore` ignores generated `.tldrgraph/*` except committable specs."""
    path = os.path.join(os.path.abspath(root_dir), ".gitignore")
    existing = ""
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                existing = f.read()
        except OSError:
            existing = ""
    updated = upsert_block(existing, GITIGNORE_BODY, GITIGNORE_BEGIN, GITIGNORE_END)
    _write_if_changed(path, updated)
    return path


def install_agent_files(root_dir: str, all_agents: bool = False) -> Dict[str, str]:
    """Install Antigravity skill, `AGENTS.md` block, contract, and `.gitignore`."""
    root = os.path.abspath(root_dir)
    ensure_state_dir(root)
    written: Dict[str, str] = {}

    written["gitignore"] = ensure_gitignore(root)

    contract_p = os.path.join(root, STATE_DIRNAME, CONTRACT_FILENAME)
    _write_if_changed(contract_p, CONTRACT_MD_BODY)
    written["contract"] = contract_p

    agents_p = os.path.join(root, "AGENTS.md")
    existing_agents = ""
    if os.path.isfile(agents_p):
        try:
            with open(agents_p, "r", encoding="utf-8") as f:
                existing_agents = f.read()
        except OSError:
            existing_agents = ""
    _write_if_changed(agents_p, upsert_block(existing_agents, AGENTS_MD_BODY, BLOCK_BEGIN, BLOCK_END))
    written["AGENTS.md"] = agents_p

    # Antigravity & Codex native skill location
    skill_p = os.path.join(root, ".agents", "skills", "tldrgraph-init", "SKILL.md")
    _write_if_changed(skill_p, SKILL_MD_BODY)
    written["antigravity_skill"] = skill_p

    if all_agents or os.path.isdir(os.path.join(root, ".claude")):
        claude_p = os.path.join(root, ".claude", "commands", "tldrgraph-init.md")
        _write_if_changed(claude_p, SKILL_MD_BODY)
        written["claude_command"] = claude_p

    if all_agents or os.path.isdir(os.path.join(root, ".cursor")):
        cursor_p = os.path.join(root, ".cursor", "commands", "tldrgraph-init.md")
        _write_if_changed(cursor_p, SKILL_MD_BODY)
        written["cursor_command"] = cursor_p

    return written
