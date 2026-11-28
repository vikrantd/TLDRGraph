"""
Smart source file discovery and noise filtering for TLDRGraph.

Skips vendor directories, build outputs, hidden state dirs, lockfiles, binary
assets, minified bundles, and backup folders (`.v4bak`, `*-backup`, `backups/`)
so code graphs never drown in generated noise.
"""

from __future__ import annotations

import os
import re
from typing import Dict, List, Set, Tuple

CODE_EXTENSIONS: Dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".swift": "swift",
    ".sh": "shell",
    ".sql": "sql",
    ".prisma": "prisma",
}

IGNORED_DIRS: Set[str] = {
    ".git", ".hg", ".svn", ".tldrgraph", ".codechakra", "graphify-out",
    "node_modules", "bower_components", "vendor", "Pods",
    "venv", ".venv", "env", ".env", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".tox", ".nox", ".eggs",
    "dist", "build", "out", "target", "coverage", "htmlcov",
    ".next", ".nuxt", ".svelte-kit", ".turbo", ".parcel-cache",
    "site", "backups", "backup", "tmp", "temp", "logs",
    ".idea", ".vscode", ".cursor", ".claude", ".agents", ".gemini",
    ".outreach", "preview-v2",
}

_BACKUP_DIR_RE = re.compile(r"(?:^|[._-])(bak|backup|old|archive|tmp)(?:[0-9]*)$", re.IGNORECASE)
_SKIP_FILE_SUFFIXES: Tuple[str, ...] = (
    ".min.js", ".min.css", ".bundle.js", ".chunk.js", ".d.ts",
    ".bak", ".orig", ".pyc", ".pyo",
)
MAX_SOURCE_BYTES = 512_000


def is_ignored_dir(dirname: str) -> bool:
    """Return True if directory `dirname` should be skipped during traversal."""
    if not dirname:
        return True
    if dirname in IGNORED_DIRS or dirname.endswith(".egg-info"):
        return True
    if dirname.startswith(".") and dirname not in (".github",):
        return True
    return bool(_BACKUP_DIR_RE.search(dirname))


def is_source_file(rel_path: str, abs_path: str) -> bool:
    """Return True if `rel_path` is a readable, non-minified source code file."""
    lower = rel_path.lower().replace("\\", "/")
    base = os.path.basename(lower)
    if base.startswith("."):
        return False
    if any(lower.endswith(sfx) for sfx in _SKIP_FILE_SUFFIXES):
        return False
    if "bak" in base and re.search(r"\.v?\d*bak$", base):
        return False
    _, ext = os.path.splitext(base)
    if ext not in CODE_EXTENSIONS:
        return False
    if "/public/assets/" in f"/{lower}" and ext == ".js" and base in ("gsap.min.js", "three.min.js"):
        return False
    try:
        size = os.path.getsize(abs_path)
    except OSError:
        return False
    return 0 < size <= MAX_SOURCE_BYTES


def discover_source_files(root_dir: str, include_tests: bool = False) -> List[str]:
    """Walk `root_dir` and return sorted repo-relative POSIX source file paths."""
    root = os.path.abspath(root_dir)
    found: List[str] = []

    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not is_ignored_dir(d))
        for fname in sorted(files):
            abs_p = os.path.join(current, fname)
            rel_p = os.path.relpath(abs_p, root).replace(os.sep, "/")
            if not is_source_file(rel_p, abs_p):
                continue
            if not include_tests and is_test_path(rel_p):
                continue
            found.append(rel_p)
    return found


def is_test_path(rel_path: str) -> bool:
    """Return True if `rel_path` is a unit/integration test or benchmark script."""
    norm = f"/{rel_path.lower().strip('/')}"
    base = os.path.basename(norm)
    if any(seg in norm for seg in ("/tests/", "/test/", "/__tests__/", "/__mocks__/", "/e2e/", "/benchmarks/")):
        return True
    if base.startswith("test_") or base.endswith(("_test.py", "_test.go", ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.js")):
        return True
    return base == "conftest.py"


def language_of(rel_path: str) -> str:
    """Return language identifier for `rel_path`."""
    _, ext = os.path.splitext(rel_path.lower())
    return CODE_EXTENSIONS.get(ext, "plain")
