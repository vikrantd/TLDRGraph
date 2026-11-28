"""
CLI Entry Point for TLDRGraph:
1. Fast Hybrid File Search (`tldrgraph query`)
2. Readable Multi-Flow & Subsystem Code Graphs (`tldrgraph init`, `tldrgraph ui`)
3. Antigravity-native incremental workflow (`tldrgraph status`, `tldrgraph install`)
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional
import click
from tabulate import tabulate

from . import __version__
from .agent_sync import install_agent_files
from .embedder import EMBEDDINGS_ENV, LocalEmbedder
from .engine import TLDRGraphEngine
from .graph_model import load_snapshot
from .hybrid_search import HybridFileSearcher
from .paths import agent_brief_path, architecture_path, search_db_path, snapshot_path
from .visualizer import generate_visualizer_html, serve_visualizer

embeddings_opt = click.option(
    "--embeddings",
    type=click.Choice(["auto", "model2vec", "fastembed", "off"]),
    default=None,
    help=f"Embedding mode (default: auto -> Model2Vec potion-retrieval-32M; env ${EMBEDDINGS_ENV}).",
)


def _print_init_summary(root: str, snap: Dict[str, Any], summary: Dict[str, Any]) -> None:
    click.echo(f"\n🌐 TLDRGraph initialized: {root}")
    click.echo(
        f"  • Mapped {summary['modules']} files across {summary['subsystems']} subsystem(s) "
        f"& {summary['layers']} layer(s) ({summary['edges']} links)"
    )
    click.echo(f"  • Flows: {summary['flows']} separate flow graph(s) ({summary['curated_flows']} agent-curated)")
    click.echo(
        f"  • Hybrid Search: SQLite FTS5 + {summary['search_backend']} "
        f"({snap['search_index'].get('reindexed_files', 0)} updated)"
    )
    click.echo(f"  • Visualizer: {summary['visualizer']}")
    if not snap["has_architecture_spec"]:
        click.echo(
            f"\n💡 Agent Next Step: Read {os.path.relpath(summary['agent_brief'], root)} and key source files, "
            f"write {os.path.relpath(summary['architecture_yaml'], root)}, then rerun `tldrgraph init`."
        )
    elif snap["dirty_files"]:
        click.echo(
            f"\n🔄 {len(snap['dirty_files'])} file(s) changed since last spec sync: "
            + ", ".join(snap["dirty_files"][:5])
        )
    click.echo()


@click.group()
@click.version_option(__version__, prog_name="tldrgraph")
def cli() -> None:
    """TLDRGraph: Fast Hybrid File Search & Readable Multi-Flow Code Graphs."""


@cli.command()
@click.argument("path", default=".", type=click.Path(exists=True))
@click.option("--include-tests", is_flag=True, help="Include test files in graph & index.")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON summary for coding agents.")
@embeddings_opt
def init(path: str, include_tests: bool, as_json: bool, embeddings: Optional[str]) -> None:
    """Scan code, build hybrid file-search index, and compile multi-flow visualizer."""
    root = os.path.abspath(path)
    install_agent_files(root)
    snap = TLDRGraphEngine(root, embedding_mode=embeddings).scan(include_tests=include_tests)
    html_path = generate_visualizer_html(root)
    needs_agent = not snap["has_architecture_spec"] or bool(snap["dirty_files"])
    summary = {
        "status": "needs_agent_curation" if needs_agent else "ready",
        "root": root,
        "subsystems": len(snap["subsystems"]),
        "layers": len(snap["layers"]),
        "modules": len(snap["modules"]),
        "edges": len(snap["edges"]),
        "flows": len(snap["flows"]),
        "curated_flows": sum(1 for f in snap["flows"] if f.get("curated")),
        "dirty_files": snap["dirty_files"],
        "unmapped_hub_files_count": len(snap["unmapped_hub_files"]),
        "search_backend": snap["search_index"].get("embedding_backend"),
        "agent_brief": agent_brief_path(root),
        "architecture_yaml": architecture_path(root),
        "snapshot": snapshot_path(root),
        "visualizer": html_path,
    }
    if as_json:
        click.echo(json.dumps(summary, indent=2))
        return
    _print_init_summary(root, snap, summary)


@cli.command()
@click.argument("path", default=".", type=click.Path(exists=True))
@click.option("--include-tests", is_flag=True, help="Include test files.")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON summary.")
@embeddings_opt
def scan(path: str, include_tests: bool, as_json: bool, embeddings: Optional[str]) -> None:
    """Alias for `tldrgraph init`."""
    click.get_current_context().invoke(
        init, path=path, include_tests=include_tests, as_json=as_json, embeddings=embeddings
    )


@cli.command()
@click.argument("query_text")
@click.option("--top-k", default=10, show_default=True, help="Number of matching files to return.")
@click.option("--path", default=".", type=click.Path(exists=True), help="Repository root path.")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON array for programmatic agent use.")
@embeddings_opt
def query(query_text: str, top_k: int, path: str, as_json: bool, embeddings: Optional[str]) -> None:
    """Hybrid file search (SQLite FTS5 BM25 + Model2Vec dense vectors + RRF + 1-hop graph)."""
    hits = TLDRGraphEngine(path, embedding_mode=embeddings).query_files(query_text, top_k=top_k)
    if as_json:
        click.echo(json.dumps(hits, indent=2))
        return
    if not hits:
        click.echo(f"No matching files found for: '{query_text}'")
        return
    click.echo(f"\n🔍 Hybrid File Search: '{query_text}' (top {len(hits)} files)\n")
    rows = []
    for rank, h in enumerate(hits, 1):
        syms = ", ".join((h.get("routes") or [])[:2] + (h.get("symbols") or [])[:3]) or "-"
        intent = (h.get("intent") or "").replace("\n", " ")
        intent = intent[:73] + "..." if len(intent) > 76 else intent
        scope = h.get("subsystem") or h.get("layer") or "-"
        rows.append([rank, h["file"], scope[:26], syms[:36], intent, f"{h['score']:.3f}"])
    click.echo(tabulate(rows, headers=["#", "File", "Scope", "Key Symbols / Routes", "Summary", "Score"], tablefmt="github"))
    click.echo()


@cli.command()
@click.option("--path", default=".", type=click.Path(exists=True), help="Repository root path.")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON.")
def flows(path: str, as_json: bool) -> None:
    """List all discovered or agent-curated execution Flow Graphs."""
    root = os.path.abspath(path)
    snap = load_snapshot(root) or TLDRGraphEngine(root).scan()
    flow_list = snap.get("flows") or []
    if as_json:
        click.echo(json.dumps(flow_list, indent=2))
        return
    if not flow_list:
        click.echo("No flows mapped yet. Run `tldrgraph init`.")
        return
    click.echo(f"\n⚡ Execution Flow Graphs ({len(flow_list)} flows):\n")
    for idx, fl in enumerate(flow_list, 1):
        tag = "curated" if fl.get("curated") else "auto"
        click.echo(f"  {idx}. [{fl['subsystem_id']}] {fl['title']} ({fl['step_count']} steps, {tag})")
        click.echo(f"     {fl['summary']}")
        chain = " ➔ ".join(f"{s['title']} ({os.path.basename(s['file'])})" for s in fl["steps"])
        click.echo(f"     {chain}\n")


@cli.command()
@click.option("--path", default=".", type=click.Path(exists=True), help="Repository root path.")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON.")
def layers(path: str, as_json: bool) -> None:
    """Show file counts across subsystems and architectural layers."""
    root = os.path.abspath(path)
    snap = load_snapshot(root) or TLDRGraphEngine(root).scan()
    if as_json:
        click.echo(json.dumps({"subsystems": snap.get("subsystems"), "layers": snap.get("layers")}, indent=2))
        return
    click.echo("\n🏛️  Subsystems & Layers Summary:\n")
    for sub in snap.get("subsystems") or []:
        cnt = sum(1 for m in (snap.get("modules") or []) if m.get("subsystem_id") == sub["id"])
        click.echo(f"  • [Subsystem] {sub['name']:<34} : {cnt:>4} files  — {sub.get('description', '')}")
    click.echo()
    for lyr in snap.get("layers") or []:
        cnt = sum(1 for m in (snap.get("modules") or []) if m.get("layer_id") == lyr["id"])
        click.echo(f"  • [Layer {lyr['order']}]   {lyr['name']:<34} : {cnt:>4} files")
    click.echo()


@cli.command()
@click.option("--path", default=".", type=click.Path(exists=True), help="Repository root path.")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON.")
def status(path: str, as_json: bool) -> None:
    """Check graph & index freshness against live source file SHA-256 hashes."""
    st = TLDRGraphEngine(path).status()
    if as_json:
        click.echo(json.dumps(st, indent=2))
        return
    if not st.get("initialized"):
        click.echo(f"⚠️  Not initialized in {st['root']}. Run `tldrgraph init`.")
        return
    click.echo(f"\n📊 TLDRGraph Status: {st['root']}")
    click.echo(f"  • Subsystems: {st['subsystems']} · Layers: {st['layers']} · Files: {st['modules']} · Edges: {st['edges']}")
    click.echo(f"  • Flows: {st['flows']} ({st['curated_flows']} curated) · architecture.yaml: {'yes' if st['has_architecture_spec'] else 'no'}")
    if st["needs_rescan"]:
        click.echo(
            f"  • 🔄 Changes detected: +{len(st['added_files'])} added, "
            f"~{len(st['modified_files'])} modified, -{len(st['removed_files'])} removed"
        )
        for fpath in (st["added_files"] + st["modified_files"])[:10]:
            click.echo(f"      - {fpath}")
    else:
        click.echo("  • ✅ Up to date with working tree")
    click.echo()


@cli.command(name="ui")
@click.option("--path", default=".", type=click.Path(exists=True), help="Repository root path.")
@click.option("--serve", is_flag=True, help="Start local HTTP server for full live source reading.")
@click.option("--port", default=8777, show_default=True, help="Port for --serve.")
@click.option("--open/--no-open", "open_browser", default=True, help="Open browser automatically with --serve.")
def ui_cmd(path: str, serve: bool, port: int, open_browser: bool) -> None:
    """Compile and optionally serve `.tldrgraph/TLDRGRAPH_VISUALIZER.html`."""
    html_path = generate_visualizer_html(path)
    click.echo(f"\n🌐 Visualizer compiled: {html_path}")
    if not serve:
        click.echo("   Open directly in any browser (inline previews included), or pass `--serve` for full live files.\n")
        return
    click.echo(f"📡 Serving live at http://127.0.0.1:{port}/  (Ctrl+C to stop)\n")
    serve_visualizer(path, html_path, port=port, open_browser=open_browser)


@cli.command()
@click.option("--path", default=".", type=click.Path(exists=True), help="Repository root path.")
@click.option("--all-agents", is_flag=True, help="Also write Claude/Cursor command mirrors.")
def install(path: str, all_agents: bool) -> None:
    """Install TLDRGraph Antigravity skill, AGENTS.md instructions, and `.gitignore`."""
    written = install_agent_files(path, all_agents=all_agents)
    click.echo("✅ Installed TLDRGraph agent integration:")
    for k, v in written.items():
        click.echo(f"  • {k}: {v}")


@cli.command()
@click.option("--path", default=".", type=click.Path(exists=True), help="Repository root path.")
@embeddings_opt
@click.option("--json", "as_json", is_flag=True, help="Emit JSON.")
def doctor(path: str, embeddings: Optional[str], as_json: bool) -> None:
    """Report active hybrid search backend, model status, and SQLite index diagnostics."""
    db_p = search_db_path(path)
    emb = LocalEmbedder(mode=embeddings, allow_download=False)
    diag: Dict[str, Any] = {
        "search_db": db_p,
        "search_db_exists": os.path.isfile(db_p),
        "embedding_backend": emb.backend,
        "embedding_model": emb.model_name or None,
        "embedding_dim": emb.dim or None,
        "embedder_available": emb.available,
        "embedder_reason": emb.reason,
    }
    if os.path.isfile(db_p):
        hs = HybridFileSearcher(db_path=db_p, embedder=emb)
        diag.update(hs.diagnostics())
        hs.close()
    if as_json:
        click.echo(json.dumps(diag, indent=2))
        return
    click.echo("\n🩺 TLDRGraph Doctor")
    for k, v in diag.items():
        click.echo(f"  • {k:<20}: {v}")
    click.echo()


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
