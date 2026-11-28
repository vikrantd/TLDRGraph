"""
Standalone HTML compiler and local live-source server for TLDRGraph Visualizer.
"""

from __future__ import annotations

import http.server
import json
import os
import re
import socketserver
import threading
from typing import Any, Dict, List, Optional
import urllib.parse
import webbrowser

from ..paths import visualizer_path
from .palette import style_layers
from .payload import prepare_visualizer_data

ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def _read_asset(name: str) -> str:
    with open(os.path.join(ASSETS_DIR, name), "r", encoding="utf-8") as f:
        return f.read()


def _safe_json(payload: Any) -> str:
    return (
        json.dumps(payload, separators=(",", ":"))
        .replace("</script>", "<\\/script>")
        .replace("<!--", "<\\!--")
    )


def render_html(data: Dict[str, Any], layers_config: Optional[List[Dict[str, Any]]] = None) -> str:
    """Inline CSS, JS, and graph JSON into a zero-CDN standalone HTML page."""
    template = _read_asset("index.html")
    layers = layers_config if layers_config is not None else style_layers(data.get("layers") or [])
    replacements = {
        "/*__STYLES__*/": _read_asset("style.css"),
        "/*__DATA_JSON__*/": _safe_json(data),
        "/*__LAYERS_JSON__*/": _safe_json(layers),
        "/*__APP_JS__*/": _read_asset("app.js"),
    }
    pattern = re.compile("|".join(re.escape(k) for k in replacements))
    return pattern.sub(lambda m: replacements[m.group(0)], template)


def generate_visualizer_html(root_dir: str = ".") -> str:
    """Compile `.tldrgraph/TLDRGRAPH_VISUALIZER.html` and return its absolute path."""
    root = os.path.abspath(root_dir)
    out_path = visualizer_path(root)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    data = prepare_visualizer_data(root)
    html = render_html(data, data.get("layers"))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path


def _make_handler(root: str, html_path: str):
    class VisualizerHTTPHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path in ("/", "/index.html", "/.tldrgraph/TLDRGRAPH_VISUALIZER.html"):
                with open(html_path, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
                return

            if parsed.path == "/__api/file":
                qs = urllib.parse.parse_qs(parsed.query)
                rel = (qs.get("path") or [""])[0].lstrip("/")
                target = os.path.abspath(os.path.join(root, rel))
                if not (target.startswith(root + os.sep) and os.path.isfile(target)):
                    self._send(404, b'{"error":"file not found"}', "application/json")
                    return
                try:
                    with open(target, "r", encoding="utf-8", errors="replace") as f:
                        content = f.read()
                    payload = json.dumps({"path": rel, "content": content}).encode("utf-8")
                    self._send(200, payload, "application/json; charset=utf-8")
                except OSError as exc:
                    err = json.dumps({"error": str(exc)}).encode("utf-8")
                    self._send(500, err, "application/json")
                return

            self._send(404, b"Not found", "text/plain; charset=utf-8")

    return VisualizerHTTPHandler


def serve_visualizer(root_dir: str, html_path: str, port: int = 8777, open_browser: bool = True) -> None:
    """Serve visualizer and live repository files over `http://127.0.0.1:<port>`."""
    root = os.path.abspath(root_dir)
    handler_cls = _make_handler(root, os.path.abspath(html_path))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", port), handler_cls)
    url = f"http://127.0.0.1:{port}/"
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
