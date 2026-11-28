"""
Semantic color palette for TLDRGraph layers and subsystems (high-contrast, no AI purple slop).
"""

from __future__ import annotations

from typing import Any, Dict, List

PALETTE: List[Dict[str, str]] = [
    {"color": "#0ea5e9", "border": "#0284c7", "bg": "rgba(14, 165, 233, 0.12)", "name": "Sky"},
    {"color": "#10b981", "border": "#059669", "bg": "rgba(16, 185, 129, 0.12)", "name": "Emerald"},
    {"color": "#f59e0b", "border": "#d97706", "bg": "rgba(245, 158, 11, 0.12)", "name": "Amber"},
    {"color": "#14b8a6", "border": "#0d9488", "bg": "rgba(20, 184, 166, 0.12)", "name": "Teal"},
    {"color": "#f43f5e", "border": "#e11d48", "bg": "rgba(244, 63, 94, 0.12)", "name": "Rose"},
    {"color": "#3b82f6", "border": "#2563eb", "bg": "rgba(59, 130, 246, 0.12)", "name": "Blue"},
    {"color": "#84cc16", "border": "#65a30d", "bg": "rgba(132, 204, 22, 0.12)", "name": "Lime"},
]

FALLBACK_COLOR: Dict[str, str] = {
    "color": "#64748b",
    "border": "#475569",
    "bg": "rgba(100, 116, 139, 0.12)",
    "name": "Slate",
}


def palette_at(index: int) -> Dict[str, str]:
    """Return palette entry for `index`, cycling cleanly."""
    return PALETTE[index % len(PALETTE)]


def style_layers(layers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Attach semantic colors to ordered layer definitions."""
    styled: List[Dict[str, Any]] = []
    ordered = sorted(layers, key=lambda l: int(l.get("order", 99)))
    for idx, layer in enumerate(ordered):
        lid = str(layer.get("id") or f"layer_{idx + 1}")
        pal = FALLBACK_COLOR if lid in ("infra", "utility") and idx == len(ordered) - 1 else palette_at(idx)
        styled.append({
            "id": lid,
            "name": str(layer.get("name") or lid),
            "order": int(layer.get("order", idx + 1)),
            "description": str(layer.get("description") or ""),
            "color": pal["color"],
            "border": pal["border"],
            "bg": pal["bg"],
        })
    return styled
