"""Zero-dependency Model Context Protocol (MCP) JSON-RPC 2.0 stdio server for tex2skill."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, BinaryIO

from tex2skill.config import VALID_TARGETS
from tex2skill.demo_paper import load_demo_paper
from tex2skill.latex_parser import parse_latex_source, parse_latex_text
from tex2skill.models import PaperDocument
from tex2skill.skill_compiler import compile_skill_bundle, write_skill_bundle

_PROTOCOL_VERSION = "2024-11-05"

_TOOLS_MANIFEST: list[dict[str, Any]] = [
    {
        "name": "paper_inspect_structure",
        "description": (
            "Inspect a LaTeX paper (.tex file, directory, .tar.gz archive, inline latex snippet, or built-in demo) "
            "and return title, authors, abstract, section hierarchy, custom \\newcommand macros, citation summary, "
            "and progressive-disclosure token compression metrics."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path to a .tex file, LaTeX directory, or .tar.gz archive.",
                },
                "latex": {
                    "type": "string",
                    "description": "Optional inline raw LaTeX manuscript or snippet to inspect directly.",
                },
                "demo": {
                    "type": "boolean",
                    "description": "If true, inspect the built-in synthetic FM-SJR research paper.",
                },
            },
        },
    },
    {
        "name": "paper_extract_equations_and_tables",
        "description": (
            "Extract macro-expanded canonical KaTeX equations (with resolved \\label cross-references), "
            "algorithms, theorems, and GitHub-Flavored Markdown hyperparameter/ablation tables from LaTeX sources."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path to a .tex file, LaTeX directory, or .tar.gz archive.",
                },
                "latex": {
                    "type": "string",
                    "description": "Optional inline raw LaTeX source to extract equations and tables from.",
                },
                "bib": {
                    "type": "string",
                    "description": "Optional inline BibTeX source when passing inline latex.",
                },
                "demo": {
                    "type": "boolean",
                    "description": "If true, extract from the built-in synthetic FM-SJR paper.",
                },
            },
        },
    },
    {
        "name": "paper_compile_skill",
        "description": (
            "Compile a LaTeX paper (.tex, directory, .tar.gz, inline latex, or demo) into a verified "
            "AI coding-agent SKILL.md bundle with progressive-disclosure reference files."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path to a .tex file, LaTeX directory, or .tar.gz archive.",
                },
                "latex": {
                    "type": "string",
                    "description": "Optional inline raw LaTeX source to compile.",
                },
                "bib": {
                    "type": "string",
                    "description": "Optional inline BibTeX source when passing inline latex.",
                },
                "demo": {
                    "type": "boolean",
                    "description": "If true, compile the built-in synthetic FM-SJR paper.",
                },
                "target": {
                    "type": "string",
                    "enum": ["generic", "codex", "claude", "cursor"],
                    "description": "Target coding-agent ecosystem preset (default: 'generic').",
                },
                "output_dir": {
                    "type": "string",
                    "description": "Optional directory path where SKILL.md and references/*.md will be written.",
                },
            },
        },
    },
]


def _resolve_document_from_args(args: dict[str, Any]) -> PaperDocument:
    if bool(args.get("demo")):
        return load_demo_paper()
    inline_latex = str(args.get("latex") or "").strip()
    if inline_latex:
        bib_src = str(args.get("bib") or "").strip()
        return parse_latex_text(inline_latex, bib_source=bib_src, entrypoint_name="inline.tex")
    raw_path = str(args.get("path") or "").strip()
    if raw_path:
        return parse_latex_source(Path(raw_path))
    raise ValueError("Provide one of 'path', 'latex', or 'demo': true.")


def handle_rpc_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process a single JSON-RPC 2.0 request or notification and return an optional response."""
    method = str(msg.get("method") or "")
    msg_id = msg.get("id")
    raw_params = msg.get("params")
    params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}

    if msg_id is None and method.startswith("notifications/"):
        return None

    if method == "initialize":
        client_ver = str(params.get("protocolVersion") or _PROTOCOL_VERSION)
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": client_ver,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "tex2skill", "version": "0.1.0"},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"tools": _TOOLS_MANIFEST},
        }

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        raw_args = params.get("arguments")
        args: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
        return _execute_tool(msg_id, tool_name, args)

    if msg_id is not None:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return None


def _tool_error(msg_id: Any, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "result": {
            "isError": True,
            "content": [{"type": "text", "text": message}],
        },
    }


def _execute_tool(msg_id: Any, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    if tool_name not in {
        "paper_inspect_structure",
        "paper_extract_equations_and_tables",
        "paper_compile_skill",
    }:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32602, "message": f"Unknown tool: {tool_name}"},
        }

    try:
        doc = _resolve_document_from_args(args)
    except Exception as exc:
        return _tool_error(msg_id, f"Failed to load LaTeX paper: {exc}")

    if tool_name == "paper_inspect_structure":
        bundle = compile_skill_bundle(doc, target="generic")
        payload = {
            "title": doc.title,
            "slug": doc.slug,
            "authors": doc.authors,
            "abstract": doc.abstract,
            "entrypoint_name": doc.entrypoint_name,
            "source_files": doc.source_files,
            "macros": {k: v.to_dict() for k, v in doc.macros.items()},
            "sections": [s.to_dict() for s in doc.sections],
            "counts": {
                "macros": len(doc.macros),
                "sections": len(doc.sections),
                "equations": len(doc.equations),
                "algorithms": len(doc.algorithms),
                "tables": len(doc.tables),
                "theorems": len(doc.theorems),
                "citations": len(doc.citations),
            },
            "unresolved_refs": doc.unresolved_refs,
            "token_metrics": bundle.metrics.to_dict(),
        }
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [
                    {"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}
                ]
            },
        }

    if tool_name == "paper_extract_equations_and_tables":
        extracted = {
            "title": doc.title,
            "macros": {k: v.to_dict() for k, v in doc.macros.items()},
            "equations": [e.to_dict() for e in doc.equations],
            "algorithms": [a.to_dict() for a in doc.algorithms],
            "theorems": [th.to_dict() for th in doc.theorems],
            "tables": [t.to_dict() for t in doc.tables],
            "citations": [c.to_dict() for c in doc.citations],
        }
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [
                    {"type": "text", "text": json.dumps(extracted, indent=2, ensure_ascii=False)}
                ]
            },
        }

    # paper_compile_skill
    target = str(args.get("target") or "generic").strip().lower()
    if target not in VALID_TARGETS:
        target = "generic"

    try:
        bundle = compile_skill_bundle(doc, target=target)
        written_files: list[str] = []
        raw_out = str(args.get("output_dir") or "").strip()
        if raw_out:
            out_dir = Path(raw_out)
            paths = write_skill_bundle(bundle, out_dir)
            written_files = [p.relative_to(out_dir).as_posix() for p in paths]
    except Exception as exc:
        return _tool_error(msg_id, f"Skill compilation failed: {exc}")

    result_payload = {
        "skill_name": bundle.skill_name,
        "target_preset": bundle.target_preset,
        "metrics": bundle.metrics.to_dict(),
        "written_files": written_files,
        "files": bundle.files_map(),
    }
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "result": {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(result_payload, indent=2, ensure_ascii=False),
                }
            ]
        },
    }


def serve_mcp_stdio(stdin: BinaryIO | None = None, stdout: BinaryIO | None = None) -> int:
    """Run MCP JSON-RPC 2.0 server over stdio supporting both NDJSON and Content-Length framing."""
    in_stream = stdin or sys.stdin.buffer
    out_stream = stdout or sys.stdout.buffer

    while True:
        first_line = in_stream.readline()
        if not first_line:
            break
        stripped = first_line.strip()
        if not stripped:
            continue

        use_framing = False
        if stripped.lower().startswith(b"content-length:"):
            use_framing = True
            try:
                length = int(stripped.split(b":", 1)[1].strip())
            except ValueError:
                continue
            while True:
                hdr = in_stream.readline()
                if not hdr or hdr in {b"\r\n", b"\n"}:
                    break
            raw_body = in_stream.read(length)
        else:
            raw_body = stripped

        try:
            msg = json.loads(raw_body.decode("utf-8"))
        except Exception:
            continue

        if not isinstance(msg, dict):
            continue

        resp = handle_rpc_message(msg)
        if resp is not None:
            encoded = json.dumps(resp, ensure_ascii=False).encode("utf-8")
            if use_framing:
                header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
                out_stream.write(header + encoded)
            else:
                out_stream.write(encoded + b"\n")
            out_stream.flush()

    return 0
