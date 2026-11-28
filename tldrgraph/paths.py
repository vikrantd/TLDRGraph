"""
Canonical on-disk locations for TLDRGraph state inside `.tldrgraph/`.
"""

from __future__ import annotations

import os

STATE_DIRNAME = ".tldrgraph"
SNAPSHOT_FILENAME = "graph.json"
ARCHITECTURE_FILENAME = "architecture.yaml"
AGENT_BRIEF_FILENAME = "agent_brief.json"
SEARCH_DB_FILENAME = "search.db"
VISUALIZER_FILENAME = "TLDRGRAPH_VISUALIZER.html"
CONTRACT_FILENAME = "AGENT_CONTRACT.md"


def state_dir(root_dir: str) -> str:
    """Return the `.tldrgraph` directory path for `root_dir`."""
    return os.path.join(os.path.abspath(root_dir), STATE_DIRNAME)


def ensure_state_dir(root_dir: str) -> str:
    """Create and return `.tldrgraph` directory for `root_dir`."""
    path = state_dir(root_dir)
    os.makedirs(path, exist_ok=True)
    return path


def state_path(root_dir: str, filename: str) -> str:
    """Return absolute path to `filename` inside `.tldrgraph/`."""
    return os.path.join(state_dir(root_dir), filename)


def snapshot_path(root_dir: str) -> str:
    """Return path to `.tldrgraph/graph.json`."""
    return state_path(root_dir, SNAPSHOT_FILENAME)


def architecture_path(root_dir: str) -> str:
    """Return path to `.tldrgraph/architecture.yaml`."""
    return state_path(root_dir, ARCHITECTURE_FILENAME)


def agent_brief_path(root_dir: str) -> str:
    """Return path to `.tldrgraph/agent_brief.json`."""
    return state_path(root_dir, AGENT_BRIEF_FILENAME)


def search_db_path(root_dir: str) -> str:
    """Return path to `.tldrgraph/search.db`."""
    return state_path(root_dir, SEARCH_DB_FILENAME)


def visualizer_path(root_dir: str) -> str:
    """Return path to `.tldrgraph/TLDRGRAPH_VISUALIZER.html`."""
    return state_path(root_dir, VISUALIZER_FILENAME)
