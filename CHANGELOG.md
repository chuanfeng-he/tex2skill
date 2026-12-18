# Changelog

All notable changes to `tex2skill` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-18

### Added

- **Deterministic LaTeX Macro Expander (`tex2skill.macro_expander`)**:
  - Full support for zero-arg and parameterized (`[1]`..`[9]`, optional `[default]`) `\newcommand`, `\renewcommand`, `\providecommand`, `\def`, and `\DeclareMathOperator` / `\DeclareMathOperator*`.
  - Bounded recursion depth (`max_depth=24`) and Billion-Laughs output budget (`max_expanded_chars=250,000`) guards.
- **Recursive LaTeX & BibTeX Parser (`tex2skill.latex_parser`)**:
  - Safe `.tar.gz` / `.tgz` / `.tar` / `.gz` extraction with path-traversal, symlink/device, file-count, and byte-budget guards.
  - Main `.tex` entrypoint auto-discovery, recursive `\input` / `\include` inlining, and `%` comment stripping preserving `\%` and `lstlisting`.
  - Structured extraction of hierarchical sections, labeled equations with resolved `\eqref` cross-references, `algorithm` / `algorithmic` / `lstlisting` blocks, `tabular` (including `\multicolumn` and booktabs) to clean GitHub-Flavored Markdown tables, theorems/assumptions, and `.bib` citations mapped to `\cite{...}` counts.
- **Progressive-Disclosure Skill Compiler (`tex2skill.skill_compiler`)**:
  - Emits valid `SKILL.md` plus on-demand `references/equations.md`, `references/algorithms.md`, and `references/tables_and_citations.md` (~70–85% startup token reduction vs. raw manuscripts).
  - Target ecosystem presets (`generic`, `codex`, `claude`, `cursor`), `--install-dir` support, dark-glass 880x520 SVG card export (`--svg`), and explicit `tex2skill from-arxiv <ARXIV_ID>` fetcher.
- **Offline Synthetic Research Paper (`tex2skill.demo_paper`)**:
  - Built-in 6-file LaTeX manuscript (*Flow-Matched Action Chunking with Spectral Jerk Regularization*) for instant `<5ms` offline `--demo` verification.
- **Interactive Paper-to-Skill Web Studio (`tex2skill.studio_server`)**:
  - Localhost (`127.0.0.1`) dark-glass workbench with side-by-side raw `.tex` vs. expanded KaTeX equations, GFM hyperparameter tables, token compression meter, live `/api/compile` editor, and standalone `--export-html` export.
- **Model Context Protocol (`stdio`) Server (`tex2skill.mcp_server`)**:
  - Dual NDJSON and `Content-Length` framed JSON-RPC 2.0 server exposing `paper_inspect_structure`, `paper_extract_equations_and_tables`, and `paper_compile_skill`.
