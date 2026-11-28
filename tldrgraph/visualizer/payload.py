"""
Visualizer data payload builder for TLDRGraph.

Transforms `.tldrgraph/graph.json` into a clean, bounded, multi-flow and
subsystem-scoped payload ready for standalone browser rendering.
"""

from __future__ import annotations

from collections import Counter
import os
from typing import Any, Dict, List

from ..engine import TLDRGraphEngine
from ..graph_model import DEFAULT_LAYER_DEFS, load_snapshot
from .palette import palette_at, style_layers


def _format_subsystems(
    raw_subs: List[Dict[str, Any]],
    mod_counts: Counter[str],
    flow_counts: Counter[str],
) -> List[Dict[str, Any]]:
    subsystems: List[Dict[str, Any]] = []
    for idx, sub in enumerate(raw_subs):
        pal = palette_at(idx)
        sid = str(sub.get("id") or f"sub_{idx + 1}")
        subsystems.append({
            "id": sid,
            "name": str(sub.get("name") or sid),
            "description": str(sub.get("description") or ""),
            "is_clone_group": bool(sub.get("is_clone_group", False)),
            "color": pal["color"],
            "bg": pal["bg"],
            "module_count": mod_counts[sid],
            "flow_count": flow_counts[sid],
        })
    return subsystems


def _format_module(
    mod: Dict[str, Any],
    default_layer: Dict[str, Any],
    layer_by_id: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    lid = str(mod.get("layer_id") or default_layer["id"])
    linfo = layer_by_id.get(lid, default_layer)
    fpath = mod["file"]
    return {
        "id": fpath,
        "file": fpath,
        "label": str(mod.get("label") or os.path.basename(fpath)),
        "language": str(mod.get("language") or "plain"),
        "subsystem_id": str(mod.get("subsystem_id") or ""),
        "subsystem": str(mod.get("subsystem") or ""),
        "layer_id": lid,
        "layer": linfo["name"],
        "summary": str(mod.get("summary") or ""),
        "summary_source": str(mod.get("summary_source") or "auto"),
        "line_count": int(mod.get("line_count", 0)),
        "degree": int(mod.get("degree", 0)),
        "symbols": list(mod.get("symbols") or [])[:25],
        "routes": list(mod.get("routes") or [])[:15],
        "imports": list(mod.get("imports") or []),
        "imported_by": list(mod.get("imported_by") or []),
        "flows": list(mod.get("flows") or []),
        "preview": str(mod.get("preview") or "")[:2800],
    }


def _load_or_scan(root: str) -> Dict[str, Any]:
    snap = load_snapshot(root)
    if snap and "modules" in snap:
        return snap
    return TLDRGraphEngine(root).scan()


def prepare_visualizer_data(root_dir: str = ".") -> Dict[str, Any]:
    """Build complete visualizer JSON payload from snapshot (or scan if missing)."""
    root = os.path.abspath(root_dir)
    snap = _load_or_scan(root)
    layers = style_layers(snap.get("layers") or DEFAULT_LAYER_DEFS)
    default_layer = layers[-1]
    layer_by_id = {l["id"]: l for l in layers}

    modules = [_format_module(m, default_layer, layer_by_id) for m in (snap.get("modules") or [])]
    flows = snap.get("flows") or []
    edges = snap.get("edges") or []
    mod_counts = Counter(m["subsystem_id"] for m in modules)
    flow_counts = Counter(str(f.get("subsystem_id") or "") for f in flows)
    subsystems = _format_subsystems(snap.get("subsystems") or [], mod_counts, flow_counts)

    return {
        "repo_name": os.path.basename(root) or "Repository",
        "root": root,
        "has_architecture_spec": bool(snap.get("has_architecture_spec")),
        "subsystems": subsystems,
        "layers": layers,
        "modules": modules,
        "edges": edges,
        "subsystem_edges": snap.get("subsystem_edges") or [],
        "flows": flows,
        "stats": {
            "total_subsystems": len(subsystems),
            "total_layers": len(layers),
            "total_modules": len(modules),
            "total_edges": len(edges),
            "total_flows": len(flows),
            "curated_flows": sum(1 for f in flows if f.get("curated")),
        },
    }
