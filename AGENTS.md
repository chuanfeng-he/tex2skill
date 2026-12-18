# AGENTS.md — tex2skill

Canonical engineering instructions for AI coding agents (OpenAI Codex, Claude Code, Cursor, GitHub Copilot, Gemini).

## Project Overview

`tex2skill` is a zero-dependency Python (`>=3.10`) compiler, interactive Web Studio, GitHub Action, and Model Context Protocol (MCP) `stdio` server that compiles LaTeX & arXiv research paper sources (`.tex`, `.bib`, `.tar.gz`) into progressive-disclosure `SKILL.md` bundles:

1. **Macro Expander (`src/tex2skill/macro_expander.py`)**: Deterministically parses zero-argument and parameterized (`[1]`..`[9]`, optional `[default]`) `\newcommand`, `\renewcommand`, `\providecommand`, `\def`, and `\DeclareMathOperator` definitions with bounded recursion depth and output-size guards.
2. **LaTeX & BibTeX Parser (`src/tex2skill/latex_parser.py`)**: Safely extracts `.tar.gz` / `.gz` archives, auto-discovers the main `.tex` entrypoint, recursively inlines `\input` / `\include`, strips `%` comments while preserving `\%`, resolves `\eqref` cross-references, converts `tabular` blocks into GitHub-Flavored Markdown tables, and maps `.bib` entries to `\cite{...}` keys.
3. **Progressive-Disclosure Skill Compiler (`src/tex2skill/skill_compiler.py`, `src/tex2skill/demo_paper.py`)**: Emits a top-level skill entrypoint paired with on-demand reference guides for equations, algorithms, and tables/citations across `generic`, `codex`, `claude`, and `cursor` presets, plus dark-glass SVG summary cards.
4. **Web Studio & MCP Server (`src/tex2skill/studio_server.py`, `src/tex2skill/mcp_server.py`, `src/tex2skill/cli.py`)**: Serves a localhost (`127.0.0.1`) Paper-to-Code workbench with `/api/compile`, standalone `--export-html`, and an NDJSON + `Content-Length` framed JSON-RPC 2.0 MCP server.

## Verified Directory Layout

- `src/tex2skill/` — Core package modules, IR dataclasses, parser, macro expander, compiler, Studio, MCP server, and CLI.
- `tests/` — Cross-platform offline `pytest` suite covering macro expansion, archive traversal guards, compiler presets, Web Studio, MCP framing, and CLI commands.
- `assets/demo.svg` — Vector Paper-to-Skill compiler showcase graphic.
- `assets/badge.svg` — Project token-efficiency badge graphic.
- `action.yml` — Composite GitHub Action definition.
- `pyproject.toml` — PEP 621 package metadata, Ruff, Mypy (`--strict`, Python 3.10 target), and Pytest configuration.

## Verification Commands

```bash
ruff check src tests
mypy --strict --python-version 3.10 -p tex2skill
pytest -v
```

## Mandatory Guardrails

- **Zero Runtime Dependencies on Python 3.11+**: Keep runtime strictly on the Python standard library (`tomli` backport allowed only for Python `<3.11`).
- **Offline Unit Tests & Gated Network Calls**: Never invoke outbound network requests in automated tests or library constructors; `fetch_arxiv_eprint` is strictly gated to explicit `tex2skill from-arxiv <id>` invocations.
- **Archive & Macro Safety**: Always enforce path-traversal, symlink, and byte-budget guards during archive extraction, and bounded recursion depth during LaTeX macro expansion.
- **Strict Privacy Hygiene**: Never embed developer workstation home paths, local OS usernames, hostnames, internal IPs, or personal emails anywhere in source code, tests, fixtures, SVGs, HTML, or documentation.
