"""
Core Workspace Engine for TLDRGraph.

Coordinates source scanning, cross-file import & HTTP route linking, subsystem
and multi-flow synthesis, SHA-256 incremental dirty-file tracking, and SQLite
hybrid file search indexing.
"""

from __future__ import annotations

from collections import defaultdict
import json
import os
from typing import Any, Dict, List, Optional, Tuple

from .auto_flows import discover_auto_flows, discover_subsystems
from .code_parser import detect_workspace_aliases, parse_source_file
from .edge_linker import build_dependency_edges, build_subsystem_edges
from .graph_model import (
    DEFAULT_LAYER_DEFS,
    classify_file_layer,
    load_architecture_spec,
    load_snapshot,
    save_snapshot,
    validate_and_enrich_flows,
)
from .hybrid_search import HybridFileSearcher
from .ignore_rules import discover_source_files
from .paths import agent_brief_path, architecture_path, ensure_state_dir, search_db_path


def _match_subsystem_id(fpath: str, subs: List[Dict[str, Any]], fallback_id: str) -> str:
    for sub in subs:
        for pref in sub["prefixes"]:
            if not pref or fpath == pref or fpath.startswith(pref + "/"):
                return sub["id"]
    return fallback_id


def _assign_subsystems_from_spec(
    rel_files: List[str],
    root_dir: str,
    spec_subs: Optional[List[Dict[str, Any]]],
) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    subs = [
        {
            "id": str(item["id"]),
            "name": str(item.get("name") or item["id"]),
            "description": str(item.get("description") or ""),
            "prefixes": [str(p).strip("/") for p in (item.get("paths") or item.get("prefixes") or [])],
            "is_clone_group": bool(item.get("is_clone_group", False)),
        }
        for item in (spec_subs or [])
        if isinstance(item, dict) and item.get("id")
    ]
    if not subs:
        return discover_subsystems(rel_files, root_dir)
    fallback_id = subs[-1]["id"]
    return subs, {f: _match_subsystem_id(f, subs, fallback_id) for f in rel_files}


def _normalize_mod_spec(raw_entry: Any) -> Dict[str, Any]:
    if isinstance(raw_entry, str):
        return {"summary": raw_entry}
    return raw_entry if isinstance(raw_entry, dict) else {}


def _fallback_summary(fpath: str, rec: Dict[str, Any], layer_name: str) -> str:
    if rec.get("routes"):
        return f"Defines {', '.join(rec['routes'][:3])} in {layer_name}."
    syms = [s["name"] for s in (rec.get("symbols") or [])[:4]]
    if syms:
        return f"Provides {', '.join(syms)} ({layer_name})."
    return f"{os.path.basename(fpath)} module in {layer_name}."


def _to_search_record(mod_node: Dict[str, Any], rec: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "key": mod_node["file"],
        "file": mod_node["file"],
        "subsystem": mod_node["subsystem"],
        "layer": mod_node["layer"],
        "layer_id": mod_node["layer_id"],
        "intent": mod_node["summary"],
        "docstring": rec["docstring"],
        "symbols": rec["symbols"],
        "routes": rec["routes"],
        "line_count": rec["line_count"],
        "code_hash": rec["code_hash"],
        "raw_code": rec["raw_code"],
    }


def _compile_single_module(
    fpath: str,
    rec: Dict[str, Any],
    sub_id: str,
    sub_names: Dict[str, str],
    layers: List[Dict[str, Any]],
    mod_spec: Dict[str, Any],
    prev_hash: str,
    inbound: List[str],
    outbound: List[str],
) -> Tuple[Dict[str, Any], Dict[str, Any], bool]:
    lid, lname = classify_file_layer(fpath, rec["routes"], layers)
    if mod_spec.get("layer_id"):
        lid = str(mod_spec["layer_id"])
        lname = next((str(l["name"]) for l in layers if str(l["id"]) == lid), lname)
    if mod_spec.get("subsystem_id") and mod_spec["subsystem_id"] in sub_names:
        sub_id = str(mod_spec["subsystem_id"])

    curated = str(mod_spec.get("summary") or "").strip()
    recorded_hash = str(mod_spec.get("code_hash") or prev_hash or "")
    is_dirty = bool(recorded_hash and recorded_hash != rec["code_hash"])
    summary = curated or rec["docstring"] or _fallback_summary(fpath, rec, lname)

    mod_node = {
        "id": fpath,
        "file": fpath,
        "label": rec["label"],
        "language": rec["language"],
        "subsystem_id": sub_id,
        "subsystem": sub_names.get(sub_id, sub_id),
        "layer_id": lid,
        "layer": lname,
        "summary": summary,
        "summary_source": "agent" if curated else ("docstring" if rec["docstring"] else "auto"),
        "line_count": rec["line_count"],
        "code_hash": rec["code_hash"],
        "symbols": rec["symbols"],
        "routes": rec["routes"],
        "api_calls": rec["api_calls"],
        "imports": sorted(set(outbound)),
        "imported_by": sorted(set(inbound)),
        "degree": len(inbound) + len(outbound),
        "preview": rec["preview"],
    }
    return mod_node, _to_search_record(mod_node, rec), is_dirty


class TLDRGraphEngine:
    """High-level repository scanner, hybrid file searcher, and graph compiler."""

    def __init__(self, root_dir: str = ".", embedding_mode: Optional[str] = None):
        self.root_dir = os.path.abspath(root_dir)
        self.embedding_mode = embedding_mode

    def _parse_all_files(self, include_tests: bool) -> Dict[str, Dict[str, Any]]:
        parsed: Dict[str, Dict[str, Any]] = {}
        for rel in discover_source_files(self.root_dir, include_tests=include_tests):
            rec = parse_source_file(self.root_dir, rel)
            if rec:
                parsed[rel] = rec
        return parsed

    def _build_modules(
        self,
        parsed_by_file: Dict[str, Dict[str, Any]],
        edges: List[Dict[str, Any]],
        spec: Dict[str, Any],
        layers: List[Dict[str, Any]],
        subsystems: List[Dict[str, Any]],
        file_to_sub: Dict[str, str],
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str], List[str]]:
        sub_names = {s["id"]: s["name"] for s in subsystems}
        clone_subs = {s["id"] for s in subsystems if s.get("is_clone_group")}
        spec_modules = spec.get("modules") if isinstance(spec.get("modules"), dict) else {}
        prev_snap = load_snapshot(self.root_dir) or {}
        prev_hashes = {m["file"]: m.get("code_hash", "") for m in (prev_snap.get("modules") or []) if isinstance(m, dict) and m.get("file")}

        inbound: Dict[str, List[str]] = defaultdict(list)
        outbound: Dict[str, List[str]] = defaultdict(list)
        for edge in edges:
            outbound[edge["source"]].append(edge["target"])
            inbound[edge["target"]].append(edge["source"])

        modules, search_records, dirty, unmapped = [], [], [], []
        for fpath, rec in parsed_by_file.items():
            mspec = _normalize_mod_spec(spec_modules.get(fpath))
            mnode, srec, is_dirty = _compile_single_module(
                fpath, rec, file_to_sub[fpath], sub_names, layers, mspec,
                prev_hashes.get(fpath, ""), inbound[fpath], outbound[fpath],
            )
            modules.append(mnode)
            search_records.append(srec)
            if is_dirty:
                dirty.append(fpath)
            if mnode["summary_source"] != "agent" and mnode["degree"] >= 2 and mnode["subsystem_id"] not in clone_subs:
                unmapped.append(fpath)
        return modules, search_records, dirty, unmapped

    def _compile_flows(
        self,
        spec: Dict[str, Any],
        modules: List[Dict[str, Any]],
        edges: List[Dict[str, Any]],
        subsystems: List[Dict[str, Any]],
        raw_code_by_file: Dict[str, str],
    ) -> List[Dict[str, Any]]:
        modules_by_file = {m["file"]: m for m in modules}
        raw_flows = spec.get("flows") if isinstance(spec.get("flows"), list) and spec.get("flows") else None
        source_flows = raw_flows or discover_auto_flows(modules, edges, subsystems)
        flows = validate_and_enrich_flows(source_flows, modules_by_file, raw_code_by_file)

        membership: Dict[str, List[str]] = defaultdict(list)
        for fl in flows:
            for st in fl["steps"]:
                if fl["title"] not in membership[st["file"]]:
                    membership[st["file"]].append(fl["title"])
        for mod in modules:
            mod["flows"] = membership.get(mod["file"], [])
        return flows

    def scan(self, include_tests: bool = False) -> Dict[str, Any]:
        """Scan repository, build hybrid search index, compile graph & agent brief."""
        ensure_state_dir(self.root_dir)
        parsed_by_file = self._parse_all_files(include_tests)
        aliases = detect_workspace_aliases(self.root_dir, set(parsed_by_file.keys()))
        edges = build_dependency_edges(parsed_by_file, aliases)

        spec = load_architecture_spec(self.root_dir) or {}
        layers = spec.get("layers") if isinstance(spec.get("layers"), list) and spec.get("layers") else DEFAULT_LAYER_DEFS
        subsystems, file_to_sub = _assign_subsystems_from_spec(list(parsed_by_file.keys()), self.root_dir, spec.get("subsystems"))
        modules, search_records, dirty_files, unmapped_hubs = self._build_modules(
            parsed_by_file, edges, spec, layers, subsystems, file_to_sub
        )
        raw_code_map = {fpath: rec["raw_code"] for fpath, rec in parsed_by_file.items()}
        flows = self._compile_flows(spec, modules, edges, subsystems, raw_code_map)

        searcher = HybridFileSearcher(db_path=search_db_path(self.root_dir), embedding_mode=self.embedding_mode)
        idx_stats = searcher.index_files(search_records, edges=[(e["source"], e["target"]) for e in edges])
        diag = searcher.diagnostics()
        searcher.close()

        modules_by_file = {m["file"]: m for m in modules}
        snapshot_data = {
            "root": self.root_dir,
            "has_architecture_spec": os.path.isfile(architecture_path(self.root_dir)),
            "subsystems": subsystems,
            "layers": layers,
            "modules": modules,
            "edges": edges,
            "subsystem_edges": build_subsystem_edges(edges, modules_by_file),
            "flows": flows,
            "dirty_files": dirty_files,
            "unmapped_hub_files": unmapped_hubs[:50],
            "search_index": {**idx_stats, **diag},
        }
        save_snapshot(self.root_dir, snapshot_data)
        self._write_agent_brief(subsystems, layers, modules, edges, flows, dirty_files, unmapped_hubs)
        return snapshot_data

    def _write_agent_brief(
        self,
        subsystems: List[Dict[str, Any]],
        layers: List[Dict[str, Any]],
        modules: List[Dict[str, Any]],
        edges: List[Dict[str, Any]],
        flows: List[Dict[str, Any]],
        dirty_files: List[str],
        unmapped_hub_files: List[str],
    ) -> str:
        clone_subs = {s["id"] for s in subsystems if s.get("is_clone_group")}
        top_hubs = sorted(
            (m for m in modules if m["subsystem_id"] not in clone_subs),
            key=lambda x: (-len(x["routes"]), -x["degree"], x["file"]),
        )[:60]
        brief = {
            "instructions": (
                "Read key entry-point and hub source files in this repository, then create or update "
                ".tldrgraph/architecture.yaml with clear subsystems, layers, concise 1-sentence module "
                "summaries, and separate human-readable end-to-end Flows (3-8 steps each). "
                "Then run `tldrgraph init <path>` to validate and rebuild the interactive visualizer."
            ),
            "architecture_yaml_path": architecture_path(self.root_dir),
            "has_architecture_yaml": os.path.isfile(architecture_path(self.root_dir)),
            "dirty_files_since_last_sync": dirty_files,
            "unmapped_hub_files": unmapped_hub_files[:40],
            "detected_subsystems": subsystems,
            "active_layers": layers,
            "current_flow_count": len(flows),
            "curated_flow_count": sum(1 for f in flows if f.get("curated")),
            "top_hub_modules": [
                {
                    "file": m["file"],
                    "subsystem_id": m["subsystem_id"],
                    "layer_id": m["layer_id"],
                    "degree": m["degree"],
                    "routes": m["routes"][:6],
                    "symbols": [s["name"] for s in m["symbols"][:8]],
                    "imports": m["imports"][:8],
                    "summary": m["summary"],
                }
                for m in top_hubs
            ],
            "total_modules": len(modules),
            "total_edges": len(edges),
        }
        path = agent_brief_path(self.root_dir)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(brief, f, indent=2)
        return path

    def query_files(self, query: str, top_k: int = 10) -> List[Dict[str, Any]]:
        """Run hybrid file search (`SQLite FTS5 BM25 + Model2Vec + RRF + 1-Hop Graph`)."""
        db_file = search_db_path(self.root_dir)
        if not os.path.isfile(db_file):
            self.scan()
        searcher = HybridFileSearcher(db_path=db_file, embedding_mode=self.embedding_mode)
        try:
            return searcher.search(query, top_k=top_k)
        finally:
            searcher.close()

    def status(self) -> Dict[str, Any]:
        """Check current snapshot freshness against live source file SHA-256 hashes."""
        snap = load_snapshot(self.root_dir)
        if not snap:
            return {"initialized": False, "root": self.root_dir}

        live_files = set(discover_source_files(self.root_dir))
        snap_hashes = {m["file"]: m.get("code_hash") for m in (snap.get("modules") or [])}
        added = sorted(live_files - set(snap_hashes))
        removed = sorted(set(snap_hashes) - live_files)
        modified = [
            fpath
            for fpath in sorted(live_files & set(snap_hashes))
            if (rec := parse_source_file(self.root_dir, fpath)) and rec["code_hash"] != snap_hashes[fpath]
        ]
        return {
            "initialized": True,
            "root": self.root_dir,
            "has_architecture_spec": os.path.isfile(architecture_path(self.root_dir)),
            "subsystems": len(snap.get("subsystems") or []),
            "layers": len(snap.get("layers") or []),
            "modules": len(snap.get("modules") or []),
            "edges": len(snap.get("edges") or []),
            "flows": len(snap.get("flows") or []),
            "curated_flows": sum(1 for f in (snap.get("flows") or []) if f.get("curated")),
            "added_files": added,
            "modified_files": modified,
            "removed_files": removed,
            "needs_rescan": bool(added or modified or removed),
            "search_index": snap.get("search_index") or {},
        }
