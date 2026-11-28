"""
Multi-language static source parser for TLDRGraph.

Extracts module header comments/docstrings, public symbols with line ranges,
HTTP route declarations, client endpoint calls, and resolved local file imports.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from .ignore_rules import language_of

_JS_IMPORT_RE = re.compile(
    r"""(?:import|export)\s+(?:type\s+)?(?:[\s\S]*?\s+from\s+)?['"]([^'"]+)['"]|require\(\s*['"]([^'"]+)['"]\s*\)"""
)
_JS_SYM_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?(function|class|const|interface|type)\s+([A-Za-z_$][A-Za-z0-9_$]*)"
)
_ROUTE_DEF_RE = re.compile(
    r"""\.\s*(get|post|put|patch|delete|all|route)\s*\(\s*['"`](/[^'"`\s)]*)['"`]""",
    re.IGNORECASE,
)
_PY_ROUTE_RE = re.compile(
    r"""@\w+\.(get|post|put|patch|delete|route)\(\s*['"]([^'"]+)['"]""",
    re.IGNORECASE,
)
_FETCH_CALL_RE = re.compile(
    r"""(?:fetch|axios(?:\.\w+)?|api)\s*\(\s*(?:[A-Za-z0-9_$.]+\s*\+\s*)?['"`](/api/[^'"`\s?)]+|/[a-z0-9/_-]+)['"`]""",
    re.IGNORECASE,
)
_URL_PATH_CHECK_RE = re.compile(
    r"""pathname\s*(?:===|\.startsWith\()\s*['"](/api/[^'"]+|/hindsight[^'"]*|/llm[^'"]*)['"]"""
)
_RESOLVE_EXTS = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".py", "/index.ts", "/index.tsx", "/index.js", "/__init__.py")


def sha256_text(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8", errors="replace")).hexdigest()


def _clean_comment_lines(lines: List[str]) -> str:
    cleaned: List[str] = []
    for raw in lines:
        s = re.sub(r"^(?://+|#+|/\*+|\*+/|\*)\s?", "", raw.strip())
        s = re.sub(r"\s*\*+/\s*$", "", s).strip()
        if s and not s.startswith("!") and not set(s) <= {"-", "=", "_", "*"}:
            cleaned.append(s)
    return re.sub(r"\s+", " ", " ".join(cleaned)).strip()[:280]


def _extract_python_docstring(content: str) -> str:
    try:
        doc = ast.get_docstring(ast.parse(content))
        if doc:
            first_para = doc.strip().split("\n\n")[0].replace("\n", " ")
            return re.sub(r"\s+", " ", first_para).strip()[:280]
    except SyntaxError:
        pass
    return ""


def _collect_leading_comments(lines: List[str], allow_hash: bool) -> List[str]:
    collected: List[str] = []
    in_block = False
    for raw in lines[:45]:
        s = raw.strip()
        if not s or s.startswith("#!"):
            if not s and collected and not in_block:
                break
            continue
        if in_block or s.startswith("/*"):
            in_block = True
            collected.append(s)
            if "*/" in (s[2:] if s.startswith("/*") else s):
                break
            continue
        if s.startswith("//") or (allow_hash and s.startswith("#")):
            collected.append(s)
            continue
        break
    return collected


def extract_header_doc(content: str, lang: str) -> str:
    """Extract top-of-file module docstring or leading comment block."""
    if lang == "python":
        py_doc = _extract_python_docstring(content)
        if py_doc:
            return py_doc
    comments = _collect_leading_comments(content.splitlines(), allow_hash=lang in ("python", "shell"))
    return _clean_comment_lines(comments)


def _parse_python_symbols_and_imports(content: str) -> Tuple[List[Dict[str, Any]], List[Tuple[int, str]]]:
    symbols: List[Dict[str, Any]] = []
    raw_imports: List[Tuple[int, str]] = []
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return symbols, raw_imports

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name.startswith("_") and node.name != "__init__":
                continue
            args = [a.arg for a in node.args.args if a.arg != "self"][:5] if hasattr(node, "args") else []
            doc = (ast.get_docstring(node) or "").strip().split("\n")[0][:140]
            symbols.append({
                "name": node.name,
                "kind": "class" if isinstance(node, ast.ClassDef) else "function",
                "start": node.lineno,
                "end": getattr(node, "end_lineno", node.lineno),
                "args": args,
                "docstring": doc,
            })
        elif isinstance(node, ast.ImportFrom):
            raw_imports.append((node.level or 0, node.module or ""))
        elif isinstance(node, ast.Import):
            raw_imports.extend((0, alias.name) for alias in node.names)
    return symbols[:35], raw_imports


def _brace_end_line(lines: List[str], start_idx: int) -> int:
    depth = 0
    opened = False
    for idx in range(start_idx, min(len(lines), start_idx + 160)):
        depth += lines[idx].count("{") - lines[idx].count("}")
        opened = opened or ("{" in lines[idx])
        if opened and depth <= 0:
            return idx + 1
        if not opened and idx > start_idx and lines[idx].strip().endswith(";"):
            return idx + 1
    return min(len(lines), start_idx + 15)


def _keep_js_symbol(kind_kw: str, name: str, line: str) -> bool:
    if name.startswith("_"):
        return False
    if kind_kw != "const":
        return True
    if name.isupper() and len(name) < 4:
        return False
    return line.lstrip().startswith("export ") or any(tok in line for tok in ("=>", "Hono", "createMiddleware"))


def _parse_js_ts_symbols_and_imports(content: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    lines = content.splitlines()
    symbols: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    kind_map = {"class": "class", "interface": "type", "type": "type"}
    for idx, line in enumerate(lines):
        match = _JS_SYM_RE.match(line)
        if not match:
            continue
        kind_kw, name = match.group(1), match.group(2)
        if name in seen or not _keep_js_symbol(kind_kw, name, line):
            continue
        seen.add(name)
        symbols.append({
            "name": name,
            "kind": kind_map.get(kind_kw, "function"),
            "start": idx + 1,
            "end": _brace_end_line(lines, idx),
            "args": [],
            "docstring": "",
        })
        if len(symbols) >= 35:
            break
    specs = [m.group(1) or m.group(2) for m in _JS_IMPORT_RE.finditer(content) if (m.group(1) or m.group(2))]
    return symbols, specs


def _extract_routes_and_calls(content: str) -> Tuple[List[str], List[str]]:
    routes: List[str] = []
    for m in _ROUTE_DEF_RE.finditer(content):
        verb = m.group(1).upper()
        routes.append(f"MOUNT {m.group(2)}" if verb == "ROUTE" else f"{verb} {m.group(2)}")
    routes.extend(f"{m.group(1).upper()} {m.group(2)}" for m in _PY_ROUTE_RE.finditer(content))
    routes.extend(f"HANDLE {m.group(1)}" for m in _URL_PATH_CHECK_RE.finditer(content))
    dedup_routes = list(dict.fromkeys(routes))[:25]

    calls = [m.group(1) for m in _FETCH_CALL_RE.finditer(content) if len(m.group(1)) > 2]
    return dedup_routes, list(dict.fromkeys(calls))[:25]


def _match_candidate(bases: Tuple[str, ...], known_files: Set[str]) -> Optional[str]:
    for base in bases:
        for ext in _RESOLVE_EXTS:
            cand = f"{base}{ext}"
            if cand in known_files:
                return cand
    return None


def resolve_import_target(
    importer_rel: str,
    spec: str,
    known_files: Set[str],
    workspace_aliases: Dict[str, str],
) -> Optional[str]:
    """Resolve an import specifier to a known repo-relative file path."""
    if not spec:
        return None
    for alias_prefix, target_dir in workspace_aliases.items():
        if spec == alias_prefix or spec.startswith(alias_prefix + "/"):
            suffix = spec[len(alias_prefix):].lstrip("/") or "src/index"
            hit = _match_candidate((f"{target_dir}/{suffix}".strip("/"),), known_files)
            if hit:
                return hit
    if spec.startswith("."):
        norm = os.path.normpath(os.path.join(os.path.dirname(importer_rel), spec)).replace(os.sep, "/")
        stemmed = re.sub(r"\.(js|mjs|cjs)$", "", norm)
        return _match_candidate((norm, stemmed), known_files)
    return None


def resolve_python_import(importer_rel: str, level: int, module: str, known_files: Set[str]) -> Optional[str]:
    """Resolve a Python absolute or relative import to a known repo file."""
    parts = importer_rel.split("/")[:-1]
    if level > 0:
        base_parts = parts[: max(0, len(parts) - (level - 1))] + (module.split(".") if module else [])
    elif module:
        base_parts = module.split(".")
    else:
        return None
    joined = "/".join(base_parts)
    for cand in (f"{joined}.py", f"{joined}/__init__.py"):
        if cand in known_files:
            return cand
    return None


def detect_workspace_aliases(root_dir: str, known_files: Set[str]) -> Dict[str, str]:
    """Detect monorepo package name aliases (`@krut/shared` -> `krut-ai/packages/shared`)."""
    aliases: Dict[str, str] = {}
    checked: Set[str] = set()
    for dirname in sorted({os.path.dirname(f) for f in known_files if "/" in f}):
        parts = dirname.split("/")
        for depth in range(1, min(len(parts) + 1, 5)):
            sub = "/".join(parts[:depth])
            if sub in checked:
                continue
            checked.add(sub)
            pkg_json = os.path.join(root_dir, sub, "package.json")
            if not os.path.isfile(pkg_json):
                continue
            try:
                with open(pkg_json, "r", encoding="utf-8") as f:
                    name = json.load(f).get("name")
                if isinstance(name, str) and name.startswith("@"):
                    aliases[name] = sub
            except Exception:
                continue
    return aliases


def parse_source_file(root_dir: str, rel_path: str) -> Optional[Dict[str, Any]]:
    """Parse one source file and return its structured metadata record."""
    try:
        with open(os.path.join(root_dir, rel_path), "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
    except OSError:
        return None

    lang = language_of(rel_path)
    lines = content.splitlines()
    routes, api_calls = _extract_routes_and_calls(content)
    py_imports: List[Tuple[int, str]] = []
    js_imports: List[str] = []
    symbols: List[Dict[str, Any]] = []
    if lang == "python":
        symbols, py_imports = _parse_python_symbols_and_imports(content)
    elif lang in ("typescript", "javascript"):
        symbols, js_imports = _parse_js_ts_symbols_and_imports(content)

    return {
        "file": rel_path,
        "label": os.path.basename(rel_path),
        "language": lang,
        "line_count": len(lines),
        "code_hash": sha256_text(content),
        "docstring": extract_header_doc(content, lang),
        "symbols": symbols,
        "routes": routes,
        "api_calls": api_calls,
        "raw_py_imports": py_imports,
        "raw_js_imports": js_imports,
        "raw_code": content,
        "preview": "\n".join(lines[:48])[:3200],
    }
