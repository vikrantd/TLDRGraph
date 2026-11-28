"""
Cross-file dependency, HTTP route seam, and subsystem edge linker for TLDRGraph.
"""

from __future__ import annotations

from collections import defaultdict
import re
from typing import Any, Dict, List, Set, Tuple

from .code_parser import resolve_import_target, resolve_python_import


def normalize_endpoint_path(route_str: str) -> str:
    path = route_str.split()[-1].strip()
    path = re.sub(r":[A-Za-z0-9_]+(\{[^}]*\})?", ":param", path)
    path = re.sub(r"\{[A-Za-z0-9_]+\}", ":param", path)
    return path.rstrip("/") or "/"


def _collect_import_edges(
    parsed_files: Dict[str, Dict[str, Any]],
    aliases: Dict[str, str],
) -> List[Tuple[str, str, str, str]]:
    known = set(parsed_files.keys())
    raw_edges: List[Tuple[str, str, str, str]] = []
    for fpath, rec in parsed_files.items():
        for spec in rec.get("raw_js_imports") or []:
            tgt = resolve_import_target(fpath, spec, known, aliases)
            if tgt:
                raw_edges.append((fpath, tgt, "imports", ""))
        for level, mod in rec.get("raw_py_imports") or []:
            tgt = resolve_python_import(fpath, level, mod, known)
            if tgt:
                raw_edges.append((fpath, tgt, "imports", ""))
    return raw_edges


def _prefix_route_owners(norm: str, route_owners: Dict[str, List[str]]) -> List[str]:
    if len(norm) < 6:
        return []
    return [
        owner
        for r_norm, owners in route_owners.items()
        if norm.startswith(r_norm + "/") or r_norm.startswith(norm + "/")
        for owner in owners
    ]


def _collect_http_edges(parsed_files: Dict[str, Dict[str, Any]]) -> List[Tuple[str, str, str, str]]:
    route_owners: Dict[str, List[str]] = defaultdict(list)
    for fpath, rec in parsed_files.items():
        for route in rec.get("routes") or []:
            norm = normalize_endpoint_path(route)
            if len(norm) > 3:
                route_owners[norm].append(fpath)

    raw_edges: List[Tuple[str, str, str, str]] = []
    for fpath, rec in parsed_files.items():
        for call_path in rec.get("api_calls") or []:
            norm = normalize_endpoint_path(call_path)
            owners = route_owners.get(norm) or _prefix_route_owners(norm, route_owners)
            for owner in owners[:2]:
                raw_edges.append((fpath, owner, "http_call", f"HTTP {call_path}"))
    return raw_edges


def build_dependency_edges(
    parsed_files: Dict[str, Dict[str, Any]],
    aliases: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Resolve file-to-file import edges and client-to-route HTTP seam edges."""
    seen: Set[Tuple[str, str, str]] = set()
    edges: List[Dict[str, Any]] = []
    for src, tgt, rel, label in _collect_import_edges(parsed_files, aliases) + _collect_http_edges(parsed_files):
        if src != tgt and (src, tgt, rel) not in seen:
            seen.add((src, tgt, rel))
            edges.append({"source": src, "target": tgt, "relation": rel, "label": label})
    return edges


def build_subsystem_edges(
    edges: List[Dict[str, Any]],
    modules_by_file: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Aggregate cross-subsystem dependency counts and sample labels."""
    counts: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for edge in edges:
        sm = modules_by_file.get(edge["source"])
        tm = modules_by_file.get(edge["target"])
        if not sm or not tm or sm["subsystem_id"] == tm["subsystem_id"]:
            continue
        key = (sm["subsystem_id"], tm["subsystem_id"])
        bucket = counts.setdefault(key, {"source": key[0], "target": key[1], "count": 0, "labels": []})
        bucket["count"] += 1
        lbl = edge.get("label") or edge.get("relation") or ""
        if lbl and lbl not in bucket["labels"] and len(bucket["labels"]) < 3:
            bucket["labels"].append(lbl)
    return list(counts.values())
