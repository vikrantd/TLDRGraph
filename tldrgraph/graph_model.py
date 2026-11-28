"""
Architecture specification & Graph Snapshot models for TLDRGraph.

Supports `.tldrgraph/architecture.yaml` (human- and agent-editable architecture
map with Subsystems, Layers, Module intents, and distinct Flow Graphs) and
`.tldrgraph/graph.json` (the compiled graph snapshot consumed by CLI & UI).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from typing import Any, Dict, List, Optional, Tuple
import yaml

from . import __version__
from .paths import architecture_path, snapshot_path

SPEC_SCHEMA_VERSION = 2

DEFAULT_LAYER_DEFS: List[Dict[str, Any]] = [
    {"id": "entry", "name": "UI, Clients & Entry Points", "order": 1, "description": "Web pages, CLI commands, browser extensions, and server entry points"},
    {"id": "api", "name": "API Routes & Gateways", "order": 2, "description": "HTTP routers, middleware, auth gates, and webhook/messaging endpoints"},
    {"id": "service", "name": "Core Domain & Runtime", "order": 3, "description": "Business logic, orchestrators, controllers, sync workers, and builders"},
    {"id": "data", "name": "Data, Memory & Storage", "order": 4, "description": "Database schemas, SQL/ORM clients, caches, vector stores, and state"},
    {"id": "infra", "name": "Infra, Sandbox & Shared", "order": 5, "description": "Containers, firewalls, K8s charts, build scripts, and shared utilities"},
]

_ENTRY_TOKENS = ("/pages/", "/components/", "/views/", "mnemio-extension/src/", "/cli.py", "/main.tsx")
_API_TOKENS = ("/routes/", "/controllers/", "/auth/", "/messaging/", "/hiring/", "/comments/")
_DATA_TOKENS = ("/db/", "schema.", "drizzle", "prisma", "sqlite", "/memory/", "store.", "hybrid_search")
_INFRA_TOKENS = ("/infra/", "dockerfile", "firewall", "sandbox", "deploy", "/scripts/", "/packages/shared", "utils", "tokenizer", "ignore_rules", "paths.py")
_SERVER_ENTRY_BASES = {"index.ts", "server.mjs", "server.ts", "app.ts", "cli.py"}


def _match_custom_layer_rules(norm: str, layers: List[Dict[str, Any]]) -> Optional[Tuple[str, str]]:
    for layer in sorted(layers, key=lambda x: int(x.get("order", 99))):
        for rule in layer.get("rules") or []:
            pats = [p.lower() for p in (rule.get("path_contains") or rule.get("file_contains") or [])]
            excl = [p.lower() for p in (rule.get("exclude") or rule.get("exclude_file") or [])]
            if pats and any(p in norm for p in pats) and not any(e in norm for e in excl):
                return str(layer["id"]), str(layer["name"])
    return None


def _default_layer_bucket(norm: str, base: str, has_routes: bool) -> str:
    if any(x in norm for x in _ENTRY_TOKENS):
        return "entry"
    if base in _SERVER_ENTRY_BASES:
        return "api" if has_routes else "entry"
    if has_routes or any(x in norm for x in _API_TOKENS):
        return "api"
    if any(x in norm for x in _DATA_TOKENS):
        return "data"
    if any(x in norm for x in _INFRA_TOKENS):
        return "infra"
    return "service"


def classify_file_layer(rel_path: str, routes: List[str], layers: List[Dict[str, Any]]) -> Tuple[str, str]:
    """Assign `(layer_id, layer_name)` using custom rules if present, else path heuristics."""
    norm = f"/{rel_path.lower().strip('/')}"
    matched = _match_custom_layer_rules(norm, layers)
    if matched:
        return matched
    bucket = _default_layer_bucket(norm, os.path.basename(norm), bool(routes))
    by_id = {str(l["id"]): str(l["name"]) for l in layers}
    if bucket in by_id:
        return bucket, by_id[bucket]
    last = layers[-1]
    return str(last["id"]), str(last["name"])


def load_architecture_spec(root_dir: str) -> Optional[Dict[str, Any]]:
    """Load `.tldrgraph/architecture.yaml` if it exists and is valid."""
    path = architecture_path(root_dir)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_architecture_spec(root_dir: str, spec: Dict[str, Any]) -> str:
    """Persist `.tldrgraph/architecture.yaml` cleanly."""
    path = architecture_path(root_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = {"schema_version": SPEC_SCHEMA_VERSION, **spec}
    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(payload, f, default_flow_style=False, sort_keys=False, allow_unicode=True, width=100)
    return path


def _enrich_single_step(
    step: Any,
    s_idx: int,
    step_num: int,
    modules_by_file: Dict[str, Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    if not isinstance(step, dict):
        return None
    fpath = str(step.get("file") or "").strip()
    mod = modules_by_file.get(fpath)
    if not mod:
        return None
    sym_name = str(step.get("symbol") or "").strip()
    line_start, line_end = _resolve_step_lines(mod, sym_name, step.get("line"))
    return {
        "id": str(step.get("id") or f"s{s_idx + 1}"),
        "step_number": step_num,
        "title": str(step.get("title") or sym_name or mod["label"]),
        "file": fpath,
        "symbol": sym_name or mod["label"],
        "line_start": line_start,
        "line_end": line_end,
        "subsystem_id": mod["subsystem_id"],
        "layer_id": mod["layer_id"],
        "layer": mod["layer"],
        "summary": str(step.get("summary") or mod.get("summary") or "")[:240],
    }


def validate_and_enrich_flows(
    raw_flows: List[Dict[str, Any]],
    modules_by_file: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Validate flow steps against real repository files and attach line/layer metadata."""
    valid_flows: List[Dict[str, Any]] = []
    for idx, flow in enumerate(raw_flows or []):
        if not isinstance(flow, dict) or not flow.get("steps"):
            continue
        steps_out: List[Dict[str, Any]] = []
        for s_idx, raw_step in enumerate(flow.get("steps") or []):
            enriched = _enrich_single_step(raw_step, s_idx, len(steps_out) + 1, modules_by_file)
            if enriched:
                steps_out.append(enriched)
        if len(steps_out) < 2:
            continue
        step_ids = {s["id"] for s in steps_out}
        first = steps_out[0]
        valid_flows.append({
            "id": str(flow.get("id") or f"flow_{idx + 1}"),
            "title": str(flow.get("title") or first["title"]),
            "subsystem_id": str(flow.get("subsystem_id") or first["subsystem_id"]),
            "category": str(flow.get("category") or "Execution Flow"),
            "summary": str(flow.get("summary") or f"End-to-end flow starting at {first['file']}"),
            "curated": bool(flow.get("curated", True)),
            "step_count": len(steps_out),
            "layers_involved": list(dict.fromkeys(s["layer"] for s in steps_out if s.get("layer"))),
            "entry_file": first["file"],
            "steps": steps_out,
            "edges": _resolve_flow_edges(flow.get("edges"), steps_out, step_ids),
        })
    return valid_flows


def _resolve_step_lines(mod: Dict[str, Any], sym_name: str, explicit_line: Any) -> Tuple[int, int]:
    if isinstance(explicit_line, int) and explicit_line > 0:
        return explicit_line, min(mod.get("line_count", explicit_line), explicit_line + 35)
    if sym_name:
        clean = sym_name.replace("()", "").strip().lower()
        for sym in mod.get("symbols") or []:
            if sym.get("name", "").lower() == clean:
                return int(sym.get("start", 1)), int(sym.get("end", sym.get("start", 1)))
    return 1, min(int(mod.get("line_count", 30)) or 30, 40)


def _resolve_flow_edges(raw_edges: Any, steps: List[Dict[str, Any]], step_ids: set[str]) -> List[Dict[str, str]]:
    if isinstance(raw_edges, list) and raw_edges:
        out = [
            {
                "from": str(e.get("from") or e.get("source") or ""),
                "to": str(e.get("to") or e.get("target") or ""),
                "label": str(e.get("label") or ""),
                "kind": str(e.get("kind") or "calls"),
            }
            for e in raw_edges
            if isinstance(e, dict)
        ]
        valid = [e for e in out if e["from"] in step_ids and e["to"] in step_ids and e["from"] != e["to"]]
        if valid:
            return valid
    return [
        {"from": steps[i]["id"], "to": steps[i + 1]["id"], "label": "", "kind": "next"}
        for i in range(len(steps) - 1)
    ]


def save_snapshot(root_dir: str, payload: Dict[str, Any]) -> str:
    """Save compiled `.tldrgraph/graph.json` snapshot."""
    path = snapshot_path(root_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    envelope = {
        "tldrgraph_version": __version__,
        "schema_version": SPEC_SCHEMA_VERSION,
        "built_at": datetime.now(timezone.utc).isoformat(),
        **payload,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(envelope, f, indent=2)
    return path


def load_snapshot(root_dir: str) -> Optional[Dict[str, Any]]:
    """Load `.tldrgraph/graph.json` if present."""
    path = snapshot_path(root_dir)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None
