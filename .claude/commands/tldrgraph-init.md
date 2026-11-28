---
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
4. **`flows`**: **Separate branching workflow graphs for separate user/system journeys** (5–12 workflows; 4–10 nodes each). **Never flatten real code into a single straight line**—model actual decisions (`kind: decision`), auth/budget/validation early exits (`kind: guard`), parallel calls (`kind: parallel`), fallbacks/loops (`kind: retry`), storage writes (`kind: store`), and final results (`kind: outcome`), plus named `scenarios` so readers can click through each execution path!

## Step 3: Re-compile & Verify
Run:

```bash
tldrgraph init <path>
tldrgraph status --path <path>
```

Verify that every flow resolves cleanly, `tldrgraph query "<topic>" --path <path>` returns the right files, and `.tldrgraph/TLDRGRAPH_VISUALIZER.html` is generated.
