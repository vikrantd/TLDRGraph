"""
Deterministic Subsystem & Branching Workflow DAG Discovery for TLDRGraph.

1. Groups files into meaningful Subsystems (collapsing repetitive clone folders
   such as `*-video*` / `*-shorts*` in monorepos so they never clutter the map).
2. Synthesizes real branching / fan-out / converging workflow DAGs (not flat
   straight lines) along import and HTTP-route edges when no curated spec exists.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

_CLONE_FAMILY_PATTERNS: Tuple[Tuple[str, str, str], ...] = (
    (
        r"^(blog-video|krut-video|mnemor-video|mnemio-.*video|.*-shorts|series-ai-explained|social-)",
        "media_pipelines",
        "Video & Social Render Pipelines",
    ),
    (
        r"^(seo|sales|mnemio-sales|mnemio-brand|krut-landing)",
        "growth_tooling",
        "SEO, Brand & Sales Automation",
    ),
)
_ACRONYMS = {"ai", "api", "ui", "mcp", "cli", "db", "seo", "llm", "dam"}


def _human_title(slug: str) -> str:
    words = re.sub(r"[_-]+", " ", slug).strip().split()
    if not words:
        return "Core"
    return " ".join(w.upper() if w.lower() in _ACRONYMS else w.capitalize() for w in words)


def _match_clone_family(top_dir: str) -> Optional[Tuple[str, str]]:
    for pat, fam_id, fam_name in _CLONE_FAMILY_PATTERNS:
        if re.search(pat, top_dir, re.IGNORECASE):
            return fam_id, fam_name
    return None


def _single_repo_subsystem(rel_files: List[str], repo_name: str) -> Optional[Tuple[List[Dict[str, Any]], Dict[str, str]]]:
    top_counts = Counter(f.split("/")[0] if "/" in f else "_root" for f in rel_files)
    non_aux = [k for k in top_counts if k not in ("_root", "scripts", "docs", ".github")]
    if len(non_aux) > 2 or sum(top_counts.values()) > 80:
        return None
    sid = re.sub(r"[^a-z0-9_]", "_", repo_name.lower())
    sub = {
        "id": sid,
        "name": _human_title(repo_name),
        "description": f"Core modules of {repo_name}",
        "is_clone_group": False,
    }
    return [sub], {f: sid for f in rel_files}


def discover_subsystems(rel_files: List[str], root_dir: str) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    """Partition `rel_files` into clean Subsystems and return `(subsystems, file_to_sub_id)`."""
    repo_name = os.path.basename(os.path.abspath(root_dir)) or "app"
    single = _single_repo_subsystem(rel_files, repo_name)
    if single is not None:
        return single

    subs: Dict[str, Dict[str, Any]] = {}
    file_to_sub: Dict[str, str] = {}
    clone_members: Dict[str, Set[str]] = defaultdict(set)

    for fpath in rel_files:
        top = fpath.split("/")[0] if "/" in fpath else "root"
        fam = _match_clone_family(top)
        if fam:
            fam_id, fam_name = fam
            clone_members[fam_id].add(top)
            subs.setdefault(fam_id, {"id": fam_id, "name": fam_name, "description": "", "is_clone_group": True})
            file_to_sub[fpath] = fam_id
        else:
            sid = re.sub(r"[^a-z0-9_]", "_", top.lower())
            subs.setdefault(sid, {"id": sid, "name": _human_title(top), "description": f"Modules under {top}/", "is_clone_group": False})
            file_to_sub[fpath] = sid

    for fam_id, members in clone_members.items():
        sample = ", ".join(sorted(members)[:4])
        extra = f" (+{len(members) - 4} more)" if len(members) > 4 else ""
        subs[fam_id]["description"] = f"Grouped {len(members)} template pipelines: {sample}{extra}"

    counts = Counter(file_to_sub.values())
    ordered = sorted(subs.values(), key=lambda s: (bool(s.get("is_clone_group")), -counts[s["id"]], s["id"]))
    return ordered, file_to_sub


def _score_entry_module(mod: Dict[str, Any], out_deg: int, in_deg: int) -> float:
    if out_deg == 0:
        return -1.0
    fpath = mod["file"].lower()
    base = os.path.basename(fpath)
    score = float(min(out_deg, 10)) * 2.0 - float(min(in_deg, 6)) * 0.8
    score += 14.0 if mod.get("routes") else 0.0
    score += 12.0 if mod.get("api_calls") else 0.0
    if base in {"cli.py", "app.ts", "index.ts", "server.mjs", "server.ts", "main.tsx", "sidepanel.js", "background.js"}:
        score += 15.0
    if any(seg in fpath for seg in ("/routes/", "/pages/", "/messaging/", "/runtime/", "/hiring/")):
        score += 9.0
    return score


def _rank_targets(
    curr: str,
    seen: Set[str],
    adj: Dict[str, List[Tuple[str, str]]],
    modules_by_file: Dict[str, Dict[str, Any]],
    in_deg: Dict[str, int],
) -> List[Tuple[str, str]]:
    curr_layer = modules_by_file[curr].get("layer_id")
    scored: List[Tuple[float, str, str]] = []
    for tgt, rel in adj.get(curr, ()):
        tmod = modules_by_file.get(tgt)
        if not tmod or tgt == curr:
            continue
        if in_deg.get(tgt, 0) > 14 and tmod.get("layer_id") == "infra":
            continue
        sc = (20.0 if rel.startswith("HTTP") else 0.0) + (10.0 if tmod.get("layer_id") != curr_layer else 0.0)
        sc += (7.0 if tmod.get("layer_id") == "data" else 0.0) - (4.0 if tgt in seen else 0.0)
        sc += min(len(adj.get(tgt, ())), 6) * 1.2 - min(in_deg.get(tgt, 0), 10) * 0.4
        scored.append((sc, tgt, rel))
    scored.sort(reverse=True)
    return [(t, r) for _, t, r in scored]


def _trace_branching_dag(
    root_file: str,
    adj: Dict[str, List[Tuple[str, str]]],
    modules_by_file: Dict[str, Dict[str, Any]],
    in_deg: Dict[str, int],
) -> Tuple[List[str], List[Tuple[str, str, str]]]:
    nodes = [root_file]
    raw_edges: List[Tuple[str, str, str]] = []
    seen = {root_file}
    first_hops = _rank_targets(root_file, seen, adj, modules_by_file, in_deg)[:3]
    for tgt, rel in first_hops:
        if tgt not in seen and len(nodes) < 8:
            nodes.append(tgt)
            seen.add(tgt)
        if tgt in seen:
            raw_edges.append((root_file, tgt, rel))

    for branch_head, _ in first_hops:
        sub_hops = _rank_targets(branch_head, seen, adj, modules_by_file, in_deg)[:2]
        for sub_tgt, sub_rel in sub_hops:
            if sub_tgt not in seen and len(nodes) < 8:
                nodes.append(sub_tgt)
                seen.add(sub_tgt)
            if sub_tgt in seen and sub_tgt != branch_head:
                raw_edges.append((branch_head, sub_tgt, sub_rel))
    return nodes, list(dict.fromkeys(raw_edges))


def _format_auto_flow(
    nodes: List[str],
    raw_edges: List[Tuple[str, str, str]],
    modules_by_file: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    root_mod = modules_by_file[nodes[0]]
    sub_id = root_mod["subsystem_id"]
    stem = os.path.splitext(root_mod["label"])[0]
    id_of = {fpath: f"s{i + 1}" for i, fpath in enumerate(nodes)}
    out_counts = Counter(src for src, _, _ in raw_edges)

    steps = []
    for idx, fpath in enumerate(nodes):
        mod = modules_by_file[fpath]
        syms = mod.get("symbols") or []
        top_sym = syms[0].get("name") if syms else mod["label"]
        kind = "trigger" if idx == 0 else ("decision" if out_counts[fpath] >= 2 else ("store" if mod.get("layer_id") == "data" else "step"))
        steps.append({
            "id": id_of[fpath],
            "kind": kind,
            "title": _human_title(os.path.splitext(mod["label"])[0]),
            "file": fpath,
            "symbol": top_sym or mod["label"],
            "summary": mod.get("summary") or f"Executes logic in {fpath}",
        })

    flow_edges = [
        {
            "from": id_of[src],
            "to": id_of[tgt],
            "label": "" if lbl == "imports" else lbl,
            "kind": "http" if lbl.startswith("HTTP") else ("parallel" if out_counts[src] >= 2 else "calls"),
        }
        for src, tgt, lbl in raw_edges
        if src in id_of and tgt in id_of
    ]
    return {
        "id": "auto_" + re.sub(r"[^a-z0-9_]", "_", f"{sub_id}_{stem}".lower())[:48],
        "title": f"{_human_title(stem)} Workflow",
        "subsystem_id": sub_id,
        "category": "Auto-Discovered Workflow",
        "summary": root_mod.get("summary") or f"Workflow branching from {nodes[0]} across {len(steps)} modules.",
        "curated": False,
        "steps": steps,
        "edges": flow_edges,
    }


def discover_auto_flows(
    modules: List[Dict[str, Any]],
    edges: List[Dict[str, Any]],
    subsystems: List[Dict[str, Any]],
    max_flows: int = 12,
) -> List[Dict[str, Any]]:
    """Build clean branching / converging 3-to-8 node workflows per subsystem."""
    modules_by_file = {m["file"]: m for m in modules}
    adj: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    in_deg: Counter[str] = Counter()
    for edge in edges:
        src, tgt = edge["source"], edge["target"]
        if src != tgt and src in modules_by_file and tgt in modules_by_file:
            adj[src].append((tgt, str(edge.get("label") or edge.get("relation") or "imports")))
            in_deg[tgt] += 1

    clone_subs = {s["id"] for s in subsystems if s.get("is_clone_group")}
    candidates = sorted(
        (
            (_score_entry_module(m, len(adj.get(m["file"], ())), in_deg[m["file"]]), m["file"])
            for m in modules
            if m["subsystem_id"] not in clone_subs
        ),
        reverse=True,
    )

    flows: List[Dict[str, Any]] = []
    claimed: Set[str] = set()
    per_sub: Counter[str] = Counter()
    for score, root_file in candidates:
        if score <= 2.0 or len(flows) >= max_flows:
            break
        sub_id = modules_by_file[root_file]["subsystem_id"]
        if per_sub[sub_id] >= 5:
            continue
        nodes, dag_edges = _trace_branching_dag(root_file, adj, modules_by_file, in_deg)
        if len(nodes) < 3 or len(set(nodes) & claimed) > (len(nodes) * 2) // 3:
            continue
        claimed.update(nodes)
        per_sub[sub_id] += 1
        flows.append(_format_auto_flow(nodes, dag_edges, modules_by_file))
    return flows
