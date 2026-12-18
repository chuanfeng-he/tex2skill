"""Integration tests for the Paper-to-Skill Web Studio and stdio JSON-RPC 2.0 MCP server."""

from __future__ import annotations

import io
import json
import threading
import urllib.request
from pathlib import Path

from tex2skill.demo_paper import load_demo_paper
from tex2skill.latex_parser import parse_latex_text
from tex2skill.mcp_server import serve_mcp_stdio
from tex2skill.skill_compiler import compile_skill_bundle
from tex2skill.studio_server import create_studio_server, export_studio_html


def test_studio_html_export_and_xss_script_breakout_guard(tmp_path: Path) -> None:
    adv_doc = parse_latex_text(
        r"\documentclass{article}\title{ Safe </script><script>alert(1)</script> Title }"
        r"\begin{document}\section{Intro}Body\end{document}"
    )
    adv_bundle = compile_skill_bundle(adv_doc)
    out_html = export_studio_html(adv_bundle, tmp_path / "studio.html")
    content = out_html.read_text(encoding="utf-8")
    assert "tex2skill Studio" in content
    # Ensure raw </script> never appears inside the JSON payload block
    json_block = content.split('<script id="initial-bundle" type="application/json">', 1)[1].split(
        "</script>", 1
    )[0]
    assert "<\\/script>" in json_block
    parsed_state = json.loads(json_block)
    assert "alert(1)" in parsed_state["document"]["title"]


def test_studio_live_http_endpoints_and_api_compile() -> None:
    initial = compile_skill_bundle(load_demo_paper())
    server = create_studio_server(initial, host="127.0.0.1", port=0)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base_url}/", timeout=5) as resp:
            assert resp.status == 200
            html_body = resp.read().decode("utf-8")
            assert "Flow-Matched Action Chunking" in html_body

        with urllib.request.urlopen(f"{base_url}/api/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
            assert health["status"] == "ok"

        snippet_payload = json.dumps(
            {
                "latex": (
                    r"\documentclass{article}"
                    r"\newcommand{\energy}{\mathcal{E}_{\phi}}"
                    r"\title{Live Compiled Studio Snippet}"
                    r"\begin{document}"
                    r"\begin{equation}\energy(z) = \|z\|_2^2\end{equation}"
                    r"\end{document}"
                ),
                "target": "codex",
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{base_url}/api/compile",
            data=snippet_payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            compiled_json = json.loads(resp.read().decode("utf-8"))
            assert compiled_json["document"]["title"] == "Live Compiled Studio Snippet"
            assert compiled_json["target_preset"] == "codex"
            assert (
                compiled_json["document"]["equations"][0]["expanded_latex"]
                == r"\mathcal{E}_{\phi}(z) = \|z\|_2^2"
            )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_mcp_server_ndjson_framing_all_tools(tmp_path: Path) -> None:
    out_skill_dir = tmp_path / "mcp_skill_out"
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "paper_inspect_structure", "arguments": {"demo": True}},
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "paper_extract_equations_and_tables",
                "arguments": {
                    "latex": r"\newcommand{\myf}{f_{\theta}}\begin{equation}\myf(x)=0\end{equation}"
                },
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "paper_compile_skill",
                "arguments": {"demo": True, "target": "claude", "output_dir": str(out_skill_dir)},
            },
        },
    ]

    ndjson_in = "\n".join(json.dumps(r) for r in requests) + "\n"
    stdin_buf = io.BytesIO(ndjson_in.encode("utf-8"))
    stdout_buf = io.BytesIO()

    rc = serve_mcp_stdio(stdin=stdin_buf, stdout=stdout_buf)
    assert rc == 0

    lines = [
        json.loads(line)
        for line in stdout_buf.getvalue().decode("utf-8").splitlines()
        if line.strip()
    ]
    assert len(lines) == 6  # notification produces no response
    assert lines[0]["result"]["serverInfo"]["name"] == "tex2skill"
    assert lines[1]["result"] == {}

    tool_names = [t["name"] for t in lines[2]["result"]["tools"]]
    assert tool_names == [
        "paper_inspect_structure",
        "paper_extract_equations_and_tables",
        "paper_compile_skill",
    ]

    inspect_data = json.loads(lines[3]["result"]["content"][0]["text"])
    assert inspect_data["counts"]["equations"] == 4
    assert inspect_data["token_metrics"]["startup_reduction_pct"] >= 70.0

    extract_data = json.loads(lines[4]["result"]["content"][0]["text"])
    assert extract_data["equations"][0]["expanded_latex"] == r"f_{\theta}(x)=0"

    compile_data = json.loads(lines[5]["result"]["content"][0]["text"])
    assert compile_data["target_preset"] == "claude"
    assert "SKILL.md" in compile_data["written_files"]
    assert (out_skill_dir / "SKILL.md").is_file()


def test_mcp_server_content_length_framing_and_error_handling() -> None:
    def _frame(obj: dict[str, object]) -> bytes:
        body = json.dumps(obj).encode("utf-8")
        return f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body

    raw_in = _frame({"jsonrpc": "2.0", "id": 10, "method": "tools/list"}) + _frame(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "nonexistent_tool", "arguments": {}},
        }
    )
    stdin_buf = io.BytesIO(raw_in)
    stdout_buf = io.BytesIO()
    assert serve_mcp_stdio(stdin=stdin_buf, stdout=stdout_buf) == 0

    raw_out = stdout_buf.getvalue()
    assert raw_out.startswith(b"Content-Length:")
    # Parse framed responses back out
    cursor = 0
    responses: list[dict[str, object]] = []
    while cursor < len(raw_out):
        sep = raw_out.index(b"\r\n\r\n", cursor)
        hdr = raw_out[cursor:sep].decode("ascii")
        length = int(hdr.split(":", 1)[1].strip())
        body_start = sep + 4
        body_bytes = raw_out[body_start : body_start + length]
        responses.append(json.loads(body_bytes.decode("utf-8")))
        cursor = body_start + length

    assert len(responses) == 2
    assert responses[0]["id"] == 10
    assert responses[1]["id"] == 11
    assert "error" in responses[1]
