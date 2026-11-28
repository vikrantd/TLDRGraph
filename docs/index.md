---
title: TLDRGraph — Sub-10ms Hybrid File Search & Multi-Flow Code Graphs
---

# TLDRGraph 🌐

<p align="center">
  <img src="assets/tldrgraph_logo.svg" alt="TLDRGraph Logo" width="380" />
</p>

<p align="center">
  <strong>Sub-10ms Hybrid File Search &amp; Anti-Spaghetti Multi-Flow Code Graphs.</strong> ⚡<br>
  <em>SQLite FTS5 + Model2Vec Static Retrieval Embeddings + Separate Execution Flow Graphs for Humans &amp; Coding Agents.</em>
</p>

<p align="center">
  <a href="https://pypi.org/project/tldrgraph/"><img src="https://img.shields.io/badge/pypi-v0.3.0-0ea5e9.svg?logo=pypi&logoColor=white" alt="PyPI version"></a>
  <a href="https://pypi.org/project/tldrgraph/"><img src="https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-3776AB.svg?logo=python&logoColor=white" alt="Python versions"></a>
  <a href="https://github.com/vikrantd/TLDRGraph/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-10b981.svg" alt="License: MIT"></a>
</p>

---

## 💡 What is TLDRGraph v0.3?

Whole-repository dependency graphs quickly turn into unreadable hairballs, while traditional RAG tools take minutes to index and burn thousands of tokens per lookup.

**TLDRGraph v0.3** combines **ultra-fast hybrid file localization** with **separate, human-readable execution flow graphs**:

```mermaid
flowchart LR
    A["Source Files"] --> B["Static Parser & HTTP Seam Linker"]
    B --> C["SQLite FTS5 + Model2Vec Slice Cache"]
    B --> D["Antigravity Curated architecture.yaml"]
    C --> E["tldrgraph query (~1–8 ms File Recall)"]
    D --> F["Multi-Flow Visualizer & Live Code Reader"]
```

---

## 🏆 Key Capabilities

- **⚡ 77.5% Recall@1 & 0.836 MRR on SWE-bench Lite**: Fuses 4-column weighted SQLite FTS5 BM25 with `Model2Vec` (`minishlab/potion-retrieval-32M`), RRF, and 1-hop graph neighbors — indexing 170× faster than transformer ONNX models while outperforming `Mem0`, `Codebase-Memory-MCP`, `BM25`, `Graphify`, `Aider`, and `Chunked Dense RAG`.
- **🗺️ Separate Flow Graphs (Zero Spaghetti)**: Renders each user/system journey as its own focused 3–8 step layered DAG alongside scoped **Subsystem Swimlanes** and collapsible monorepo clone groups.
- **🔗 Cross-Layer Seam Linking**: Automatically connects local imports, `@scope/pkg` monorepo aliases, and frontend `fetch('/api/...')` calls to backend route handlers.
- **🤖 Antigravity-Native Incremental Updates**: Generates `.tldrgraph/agent_brief.json` and tracks SHA-256 file hashes so Antigravity keeps `.tldrgraph/architecture.yaml` up to date as code evolves.
- **📂 1-Click File & Editor Navigation**: Inspect highlighted line ranges inline, read full live files via `tldrgraph ui --serve`, or jump straight to VS Code / Cursor (`vscode://file...`).

---

## 🚀 Quickstart

=== "Install"

    ```bash
    pip install tldrgraph
    ```

=== "Initialize & Curate"

    ```bash
    tldrgraph init .
    tldrgraph status
    ```

=== "Hybrid File Search"

    ```bash
    tldrgraph query "monthly llm budget quota enforcement"
    ```

=== "Launch Multi-Flow Visualizer"

    ```bash
    tldrgraph ui --serve
    ```
