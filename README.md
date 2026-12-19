# tex2skill
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-chuanfeng-he-tex2skill-083ea732/badge.svg)](https://www.tensorblock.co/mcp/servers/github-chuanfeng-he-tex2skill-083ea732)


<p align="left">
  <img src="assets/badge.svg" alt="tex2skill verified SKILL.md badge" />
  <a href="README.zh-CN.md">简体中文文档</a> •
  <a href="SECURITY.md">Security Policy</a> •
  <a href="https://github.com/chuanfeng-he/tex2skill">GitHub</a>
</p>

> **Compile arXiv & LaTeX paper sources (`.tex`, `.bib`, `.tar.gz`) into verified AI coding-agent `SKILL.md` bundles, macro-expanded KaTeX Markdown, hyperparameter tables, an interactive Paper-to-Code Web Studio, and a `stdio` MCP Server — zero PDF OCR corruption.**

<p align="center">
  <img src="assets/demo.svg" width="880" alt="tex2skill Paper-to-Skill compiler showcase" />
</p>

---

## Why `tex2skill`?

When AI coding agents (Claude Code, OpenAI Codex, Cursor, Copilot) try to implement a research paper from a raw PDF or uncompiled `.tex` dump, three failure modes routinely break reproduction:

1. **PDF OCR Math Corruption**: Two-column PDF extractors scramble subscripts (`v_θ(A^(τ), o_t)` becomes `v θ A τ ot`), drop matrix norms `||D_3 A||_F^2`, and mangle multi-column hyperparameter tables.
2. **Opaque Author `\newcommand` Macros**: Even when given `.tex` source directly, equations are written in idiosyncratic author macros (`\loss`, `\vfield{#1}{#2}`, `\jerk{\hat{A}}`) defined hundreds of lines earlier in a separate preamble file—causing LLMs to hallucinate operator definitions.
3. **Context Window Bloat**: Dumping a 25,000-character multi-file `.tex` + `.bib` archive into an agent's startup context burns **6,500–12,000 tokens every turn** on LaTeX layout boilerplate and appendix prose.

**`tex2skill` fixes all three deterministically in `<50 ms` with zero external runtime dependencies:**

- **Deterministic Macro Expander**: Parses zero-arg and parameterized (`[1]`..`[9]`, optional `[default]`) `\newcommand`, `\renewcommand`, `\def`, and `\DeclareMathOperator*` macros and expands them inside equations, algorithms, theorems, and table cells.
- **Multi-File AST & GFM Table Compiler**: Auto-discovers the main `.tex` entrypoint inside directories or `.tar.gz` archives (with strict `CVE-2007-4559` path-traversal guards), recursively inlines `\input` / `\include`, resolves `\eqref{eq:...}` cross-references, converts `tabular` (`\multicolumn`, `\toprule`/`\midrule`/`\bottomrule`) into clean GitHub-Flavored Markdown tables, and maps `.bib` citations to `\cite{...}` frequency counts.
- **Progressive-Disclosure `SKILL.md` Bundle (70–85% Startup Token Reduction)**: Emits a token-lean `SKILL.md` entrypoint paired with on-demand `references/equations.md`, `references/algorithms.md`, and `references/tables_and_citations.md` tailored for `claude`, `codex`, `cursor`, or `generic` workspaces.

---

## Installation

Requires **Python `>=3.10`** (zero third-party runtime dependencies on Python 3.11+; uses `tomli` only on Python 3.10).

```bash
pip install tex2skill
```

Or install directly from source:

```bash
git clone https://github.com/chuanfeng-he/tex2skill.git
cd tex2skill
python -m pip install -e ".[dev]"
```

---

## 30-Second Offline Quickstart

`tex2skill` ships with a rich 6-file synthetic robotics/ML research manuscript (*Flow-Matched Action Chunking with Spectral Jerk Regularization*) complete with custom `\newcommand` macros, theorems, `algorithmic` pseudocode, booktabs hyperparameter tables, and BibTeX references:

```bash
# 1. Compile the built-in multi-file paper into a verified SKILL.md bundle + SVG summary card
tex2skill compile --demo -o ./dist-skill --svg ./dist-skill/card.svg

# 2. Install directly into a Claude Code, OpenAI Codex, or Cursor workspace
tex2skill compile ./path/to/paper-source.tar.gz --target claude --install-dir .
tex2skill compile ./path/to/latex-dir --target codex --install-dir .
tex2skill compile ./path/to/main.tex --target cursor --install-dir .

# 3. Export single-file macro-expanded KaTeX Markdown or structured IR JSON
tex2skill compile --demo --format markdown -o ./paper.md
tex2skill compile --demo --format json -o ./paper.json

# 4. Explicitly fetch & compile an arXiv e-print source archive
tex2skill from-arxiv 2310.01234 -o ./arxiv-skill --target claude
```

### Generated Progressive-Disclosure Skill Layout

```text
.claude/skills/flow-matched-action-chunking-with-spectral-jerk/
├── SKILL.md                            # ~1,650 tokens (-75.4% vs raw .tex): YAML frontmatter, core math, blueprint, key hyperparameters & verification checklist
└── references/
    ├── equations.md                    # Complete macro-expanded KaTeX equations + 9-macro dictionary + raw LaTeX diffs
    ├── algorithms.md                   # Full step-by-step pseudocode listings + formal theorems & assumptions
    └── tables_and_citations.md         # All GFM hyperparameter/ablation tables + mapped BibTeX bibliography
```

---

## Interactive Paper-to-Skill Web Studio

Inspect raw `.tex` macros alongside expanded canonical equations, rendered hyperparameter tables, token compression bars, and a live **Paste-Your-Own-LaTeX** compiler (`/api/compile`):

```bash
# Launch dark-glass browser Studio on http://127.0.0.1:8765
tex2skill studio --demo

# Launch Studio on your own local paper directory or .tar.gz e-print
tex2skill studio ./paper-eprint.tar.gz --port 8765

# Or export a 100% standalone zero-server HTML artifact
tex2skill studio --demo --export-html ./studio.html
```

---

## Model Context Protocol (`stdio` MCP Server)

Give Claude Code, OpenAI Codex, Cursor, or any MCP client direct zero-OCR paper inspection tools (`tex2skill mcp` supports both **NDJSON** and **`Content-Length`** JSON-RPC 2.0 framing):

```json
{
  "mcpServers": {
    "tex2skill": {
      "command": "tex2skill",
      "args": ["mcp"]
    }
  }
}
```

### Exposed MCP Tools

| Tool Name | Purpose |
| --- | --- |
| `paper_inspect_structure` | Inspect `.tex`, directory, `.tar.gz`, inline `latex`, or `demo: true`; returns title, authors, section map, discovered `\newcommand` macros, unresolved refs, and token savings metrics. |
| `paper_extract_equations_and_tables` | Extract macro-expanded canonical KaTeX equations (with `\eqref` counts), algorithms, theorems, and GitHub-Flavored Markdown tables. |
| `paper_compile_skill` | Compile a paper source into a complete `SKILL.md` + `references/*.md` bundle (optionally writing directly to `output_dir` for `codex`, `claude`, `cursor`, or `generic`). |

---

## GitHub Action (`action.yml`)

Automatically compile a repository's `paper/` LaTeX manuscript into a fresh coding-agent skill bundle on every push:

```yaml
- name: Compile LaTeX paper into Claude Code SKILL.md
  uses: chuanfeng-he/tex2skill@v0.1.0
  with:
    source: "./paper"
    output-dir: ".claude/skills/project-paper"
    target: "claude"
    svg-card: "assets/paper-card.svg"
```

---

## Security & Determinism Guarantees

- **Zero PDF OCR**: Parses authentic LaTeX token streams directly.
- **Hardened Archive Extraction**: Blocks `../` path traversal, absolute paths, Windows drive roots, symlinks/hardlinks/devices, and decompression bombs (`500` files / `50 MiB` cap).
- **Bounded Macro Expansion**: Protects against cyclic `\def` recursion (`max_depth = 24`) and exponential Billion-Laughs LaTeX macro bombs (`max_expanded_chars = 250,000`).
- **Offline by Default**: Never makes background telemetry or automatic network calls (`fetch_arxiv_eprint` runs solely when the user explicitly invokes `tex2skill from-arxiv <ID>`).

---

## License

Released under the [MIT License](LICENSE).
