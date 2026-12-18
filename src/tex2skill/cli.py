"""Command-line interface for tex2skill (compile, from-arxiv, studio, mcp)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from tex2skill.config import VALID_TARGETS, load_config
from tex2skill.demo_paper import load_demo_paper
from tex2skill.latex_parser import parse_latex_source
from tex2skill.mcp_server import serve_mcp_stdio
from tex2skill.models import CompiledSkillBundle, PaperDocument
from tex2skill.skill_compiler import (
    compile_from_arxiv,
    compile_skill_bundle,
    render_skill_card_svg,
    resolve_skill_output_dir,
    write_skill_bundle,
)
from tex2skill.studio_server import export_studio_html, run_studio_server

__version__ = "0.1.0"

_SUBCOMMANDS: frozenset[str] = frozenset({"compile", "from-arxiv", "studio", "mcp"})


def _add_output_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=None,
        help="Output directory for compiled skill bundle or file artifact.",
    )
    parser.add_argument(
        "--install-dir",
        type=Path,
        default=None,
        help="Workspace root where agent-specific skill folder (.agents/.claude/.cursor) is installed.",
    )
    parser.add_argument(
        "--target",
        choices=sorted(VALID_TARGETS),
        default=None,
        help="Target coding-agent preset: generic, codex, claude, or cursor.",
    )
    parser.add_argument(
        "--format",
        choices=["skill", "markdown", "json"],
        default="skill",
        help="Compilation output format (default: skill).",
    )
    parser.add_argument(
        "--svg",
        type=Path,
        default=None,
        help="Optional file path to render an 880x520 dark-glass SVG summary card.",
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="tex2skill",
        description=(
            "Compile arXiv & LaTeX paper sources (.tex, .bib, .tar.gz) into verified AI coding-agent "
            "SKILL.md bundles, macro-expanded KaTeX Markdown, Web Studio, and MCP tools."
        ),
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"tex2skill {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command")

    # 1. tex2skill compile [PATH | --demo]
    p_compile = subparsers.add_parser(
        "compile",
        help="Compile a local .tex file, directory, .tar.gz archive, or --demo into a SKILL.md bundle.",
    )
    p_compile.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=None,
        help="Path to .tex file, multi-file LaTeX directory, or .tar.gz archive.",
    )
    p_compile.add_argument(
        "--demo",
        action="store_true",
        help="Compile the built-in multi-file synthetic FM-SJR research paper offline.",
    )
    _add_output_options(p_compile)

    # 2. tex2skill from-arxiv ARXIV_ID
    p_arxiv = subparsers.add_parser(
        "from-arxiv",
        help="Explicitly download an arXiv LaTeX e-print source bundle and compile it into SKILL.md.",
    )
    p_arxiv.add_argument(
        "arxiv_id",
        help="arXiv identifier (e.g. 2310.01234 or 2310.01234v2).",
    )
    p_arxiv.add_argument(
        "--timeout",
        type=float,
        default=25.0,
        help="HTTP timeout in seconds (default: 25.0).",
    )
    _add_output_options(p_arxiv)

    # 3. tex2skill studio [PATH | --demo]
    p_studio = subparsers.add_parser(
        "studio",
        help="Launch the zero-build interactive Paper-to-Skill Web Studio on 127.0.0.1 or export HTML.",
    )
    p_studio.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=None,
        help="Path to .tex file, LaTeX directory, or .tar.gz archive.",
    )
    p_studio.add_argument(
        "--demo",
        action="store_true",
        help="Open Web Studio preloaded with the built-in synthetic FM-SJR paper.",
    )
    p_studio.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host address (default: 127.0.0.1).",
    )
    p_studio.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Bind TCP port on host (default: 8765).",
    )
    p_studio.add_argument(
        "--export-html",
        type=Path,
        default=None,
        help="Export standalone interactive HTML Studio file and exit without starting a server.",
    )
    p_studio.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the default web browser.",
    )

    # 4. tex2skill mcp
    subparsers.add_parser(
        "mcp",
        help="Start the stdio JSON-RPC 2.0 Model Context Protocol (MCP) server.",
    )

    return parser


def _emit_compiled_output(
    bundle: CompiledSkillBundle,
    *,
    fmt: str,
    output_dir: Path | None,
    install_dir: Path | None,
    target: str,
    svg_path: Path | None,
) -> int:
    if svg_path is not None:
        svg_path.parent.mkdir(parents=True, exist_ok=True)
        svg_path.write_text(render_skill_card_svg(bundle), encoding="utf-8")

    if fmt == "json":
        rendered_json = json.dumps(bundle.to_dict(), indent=2, ensure_ascii=False)
        if output_dir is not None:
            if output_dir.suffix.lower() == ".json":
                out_file = output_dir
            else:
                output_dir.mkdir(parents=True, exist_ok=True)
                out_file = output_dir / f"{bundle.skill_name}.json"
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(rendered_json + "\n", encoding="utf-8")
            print(f"Wrote compiled JSON bundle to {out_file}")
        else:
            print(rendered_json)
        return 0

    if fmt == "markdown":
        if output_dir is not None:
            if output_dir.suffix.lower() == ".md":
                out_file = output_dir
            else:
                output_dir.mkdir(parents=True, exist_ok=True)
                out_file = output_dir / f"{bundle.skill_name}.md"
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(bundle.standalone_markdown, encoding="utf-8")
            print(f"Wrote macro-expanded KaTeX Markdown to {out_file}")
        else:
            print(bundle.standalone_markdown, end="")
        return 0

    # Default format == "skill"
    if output_dir is None and install_dir is None:
        # Print SKILL.md directly to stdout with concise telemetry summary on stderr
        print(bundle.skill_md, end="")
        m = bundle.metrics
        print(
            f"[tex2skill] Compiled '{bundle.skill_name}' | "
            f"macros={len(bundle.document.macros)} eqs={len(bundle.document.equations)} "
            f"tables={len(bundle.document.tables)} | "
            f"startup={m.skill_entry_tokens:,} tok vs raw={m.raw_tex_tokens:,} tok "
            f"(-{m.startup_reduction_pct:.1f}%)",
            file=sys.stderr,
        )
        return 0

    dest_dir = resolve_skill_output_dir(
        output_dir,
        install_dir=install_dir,
        target=target,
        slug=bundle.skill_name,
    )
    written = write_skill_bundle(bundle, dest_dir)
    m = bundle.metrics
    print(
        f"Compiled '{bundle.document.title}' -> {dest_dir} ({len(written)} files, "
        f"-{m.startup_reduction_pct:.1f}% startup token reduction: "
        f"{m.raw_tex_tokens:,} -> {m.skill_entry_tokens:,} tokens)"
    )
    return 0


def _load_local_or_demo_document(path: Path | None, use_demo: bool) -> PaperDocument:
    if use_demo:
        return load_demo_paper()
    if path is None:
        raise ValueError("Specify a LaTeX source PATH (.tex, directory, or .tar.gz) or pass --demo.")
    cfg = load_config(path)
    return parse_latex_source(
        path,
        max_macro_depth=cfg.max_macro_depth,
        max_expanded_chars=cfg.max_expanded_chars,
        max_archive_files=cfg.max_archive_files,
        max_archive_bytes=cfg.max_archive_bytes,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Entrypoint for the `tex2skill` CLI."""
    raw_args = list(sys.argv[1:] if argv is None else argv)

    # Allow shorthand `tex2skill --demo ...` or `tex2skill path/to/paper.tex ...`
    if (
        raw_args
        and raw_args[0] not in _SUBCOMMANDS
        and raw_args[0] not in {"-h", "--help", "-V", "--version"}
    ):
        raw_args = ["compile", *raw_args]

    parser = build_parser()
    if not raw_args:
        parser.print_help()
        return 0

    ns = parser.parse_args(raw_args)

    try:
        if ns.command == "mcp":
            return serve_mcp_stdio()

        if ns.command == "compile":
            cfg = load_config(ns.path if isinstance(ns.path, Path) and ns.path.exists() else Path("."))
            target = ns.target or cfg.target
            doc = _load_local_or_demo_document(ns.path, bool(ns.demo))
            bundle = compile_skill_bundle(doc, target=target)
            return _emit_compiled_output(
                bundle,
                fmt=ns.format,
                output_dir=ns.output_dir,
                install_dir=ns.install_dir,
                target=target,
                svg_path=ns.svg,
            )

        if ns.command == "from-arxiv":
            cfg = load_config(Path("."))
            target = ns.target or cfg.target
            bundle = compile_from_arxiv(
                ns.arxiv_id,
                target=target,
                timeout_sec=float(ns.timeout),
            )
            return _emit_compiled_output(
                bundle,
                fmt=ns.format,
                output_dir=ns.output_dir,
                install_dir=ns.install_dir,
                target=target,
                svg_path=ns.svg,
            )

        if ns.command == "studio":
            use_demo = bool(ns.demo) or ns.path is None
            doc = _load_local_or_demo_document(ns.path, use_demo)
            bundle = compile_skill_bundle(doc, target="generic")
            if ns.export_html is not None:
                out_html = export_studio_html(bundle, ns.export_html)
                print(f"Exported standalone interactive Web Studio HTML to {out_html}")
                return 0
            return run_studio_server(
                bundle,
                host=str(ns.host),
                port=int(ns.port),
                open_browser=not bool(ns.no_browser),
            )

        parser.print_help()
        return 0
    except Exception as exc:
        print(f"tex2skill error: {exc}", file=sys.stderr)
        return 1
