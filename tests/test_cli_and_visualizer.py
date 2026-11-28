"""Tests for Click CLI commands, standalone zero-CDN visualizer HTML, and live source API."""

import json
import os
import re
import socketserver
import threading
import urllib.error
import urllib.request
from click.testing import CliRunner

from tldrgraph.cli import cli
from tldrgraph.visualizer.render import _make_handler, generate_visualizer_html


def test_cli_workflow_and_offline_visualizer(tmp_path):
    root = str(tmp_path)
    src_dir = os.path.join(root, "pkg")
    os.makedirs(src_dir, exist_ok=True)
    with open(os.path.join(src_dir, "entry.py"), "w", encoding="utf-8") as f:
        f.write('"""Entry CLI."""\nfrom .service import execute_task\ndef main():\n    return execute_task()\n')
    with open(os.path.join(src_dir, "service.py"), "w", encoding="utf-8") as f:
        f.write('"""Domain service."""\nfrom .store import save_row\ndef execute_task():\n    return save_row()\n')
    with open(os.path.join(src_dir, "store.py"), "w", encoding="utf-8") as f:
        f.write('"""SQLite persistence."""\ndef save_row():\n    return True\n')

    runner = CliRunner()

    res_init = runner.invoke(cli, ["init", root, "--embeddings", "off", "--json"])
    assert res_init.exit_code == 0, res_init.output
    init_data = json.loads(res_init.output)
    assert init_data["modules"] == 3
    assert os.path.isfile(init_data["visualizer"])
    assert os.path.isfile(os.path.join(root, ".agents", "skills", "tldrgraph-init", "SKILL.md"))
    assert os.path.isfile(os.path.join(root, "AGENTS.md"))

    # Query returns concise ranked files
    res_q = runner.invoke(cli, ["query", "SQLite persistence save_row", "--path", root, "--embeddings", "off", "--json"])
    assert res_q.exit_code == 0
    hits = json.loads(res_q.output)
    assert hits[0]["file"] == "pkg/store.py"

    # Flows, layers, status, doctor all succeed
    assert runner.invoke(cli, ["flows", "--path", root]).exit_code == 0
    assert runner.invoke(cli, ["layers", "--path", root]).exit_code == 0
    assert runner.invoke(cli, ["status", "--path", root]).exit_code == 0
    assert runner.invoke(cli, ["doctor", "--path", root, "--embeddings", "off"]).exit_code == 0

    # Standalone HTML contains zero external http(s) CDN dependencies
    html_path = generate_visualizer_html(root)
    with open(html_path, "r", encoding="utf-8") as f:
        html = f.read()
    external_urls = re.findall(r"https?://[^\s\"'<>]+", html)
    assert external_urls == [], f"Unexpected external URLs in standalone HTML: {external_urls}"
    assert "window.__TLDRGRAPH_DATA__" in html
    assert "pkg/store.py" in html


def test_live_file_server_and_path_traversal_guard(tmp_path):
    root = str(tmp_path)
    secret_outside = os.path.join(os.path.dirname(root), "outside_secret_test.txt")
    with open(os.path.join(root, "app.py"), "w", encoding="utf-8") as f:
        f.write("def hello():\n    return 42\n")
    html_path = generate_visualizer_html(root)

    handler = _make_handler(root, html_path)
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/__api/file?path=app.py") as resp:
            body = json.loads(resp.read().decode("utf-8"))
            assert "def hello():" in body["content"]

        # Path traversal outside root must return 404
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/__api/file?path=../../{os.path.basename(secret_outside)}")
            assert False, "Expected 404 for path traversal"
        except urllib.error.HTTPError as err:
            assert err.code == 404
    finally:
        httpd.shutdown()
        httpd.server_close()
