<!-- BEGIN TLDRGRAPH -->
## TLDRGraph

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
<!-- END TLDRGRAPH -->
