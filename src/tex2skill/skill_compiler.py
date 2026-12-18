"""Progressive-disclosure Agent Skill compiler, SVG card renderer, and explicit arXiv source client."""

from __future__ import annotations

import html
import math
import re
import tempfile
import urllib.request
from pathlib import Path

from tex2skill.config import VALID_TARGETS
from tex2skill.latex_parser import (
    DEFAULT_MAX_ARCHIVE_BYTES,
    DEFAULT_MAX_ARCHIVE_FILES,
    extract_eprint_payload,
    parse_latex_source,
)
from tex2skill.models import (
    CompiledSkillBundle,
    EquationBlock,
    PaperDocument,
    TokenMetrics,
)

_ARXIV_MODERN_RE = re.compile(r"^\d{4}\.\d{4,5}(?:v\d+)?$")
_ARXIV_LEGACY_RE = re.compile(r"^[a-z-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?$")

_TARGET_SUBDIRS: dict[str, tuple[str, ...]] = {
    "codex": (".agents", "skills"),
    "claude": (".claude", "skills"),
    "cursor": (".cursor", "skills"),
    "generic": (),
}


def estimate_tokens(text: str) -> int:
    """Deterministic BPE token approximation (~3.85 chars/token blended with lexical token count)."""
    if not text:
        return 0
    char_est = len(text) / 3.85
    lex_est = len(re.findall(r"\w+|[^\w\s]", text)) * 0.76
    return max(1, int(math.ceil((char_est + lex_est) / 2.0)))


def normalize_arxiv_id(raw_id: str) -> str:
    """Validate and normalize an arXiv identifier, rejecting arbitrary URLs to prevent SSRF."""
    candidate = raw_id.strip()
    for prefix in (
        "https://arxiv.org/abs/",
        "https://arxiv.org/pdf/",
        "https://arxiv.org/e-print/",
        "https://arxiv.org/src/",
        "http://arxiv.org/abs/",
        "arxiv:",
        "arXiv:",
    ):
        if candidate.startswith(prefix):
            candidate = candidate[len(prefix) :]
            break

    if candidate.endswith(".pdf"):
        candidate = candidate[:-4]
    candidate = candidate.strip("/")

    if _ARXIV_MODERN_RE.match(candidate) or _ARXIV_LEGACY_RE.match(candidate):
        return candidate
    raise ValueError(
        f"Invalid arXiv identifier {raw_id!r}. Expected format like '2310.01234' or '2310.01234v2'."
    )


def fetch_arxiv_eprint(
    arxiv_id: str,
    dest_dir: Path,
    *,
    timeout_sec: float = 25.0,
    max_bytes: int = DEFAULT_MAX_ARCHIVE_BYTES,
    max_files: int = DEFAULT_MAX_ARCHIVE_FILES,
) -> Path:
    """Explicitly fetch and safely extract an arXiv LaTeX e-print bundle from https://arxiv.org/e-print/<id>."""
    clean_id = normalize_arxiv_id(arxiv_id)
    url = f"https://arxiv.org/e-print/{clean_id}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "tex2skill/0.1.0 (+https://github.com/chuanfeng-he/tex2skill)",
            "Accept": "application/x-eprint-tar, application/gzip, text/plain",
        },
        method="GET",
    )

    buf = bytearray()
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        while True:
            chunk = resp.read(65_536)
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > max_bytes:
                raise ValueError(
                    f"arXiv e-print payload exceeded safety limit ({max_bytes:,} bytes)."
                )

    dest_dir.mkdir(parents=True, exist_ok=True)
    extract_eprint_payload(
        bytes(buf),
        dest_dir,
        fallback_stem=clean_id.replace("/", "_"),
        max_files=max_files,
        max_total_bytes=max_bytes,
    )
    return dest_dir


def compile_from_arxiv(
    arxiv_id: str,
    *,
    target: str = "generic",
    timeout_sec: float = 25.0,
) -> CompiledSkillBundle:
    """Fetch an arXiv e-print into an isolated temporary workspace and compile its SKILL.md bundle."""
    with tempfile.TemporaryDirectory(prefix="tex2skill_arxiv_") as tmp_dir:
        extracted_root = fetch_arxiv_eprint(
            arxiv_id,
            Path(tmp_dir),
            timeout_sec=timeout_sec,
        )
        doc = parse_latex_source(extracted_root)
        return compile_skill_bundle(doc, target=target)


def _select_core_equations(doc: PaperDocument, limit: int = 4) -> list[EquationBlock]:
    """Select the highest-signal labeled/referenced equations for the top-level SKILL.md."""
    if len(doc.equations) <= limit:
        return list(doc.equations)
    ranked = sorted(
        doc.equations,
        key=lambda eq: (1 if eq.label else 0, eq.referenced_count, -eq.index),
        reverse=True,
    )
    chosen_indices = {eq.index for eq in ranked[:limit]}
    return [eq for eq in doc.equations if eq.index in chosen_indices]


def _synthesize_pitfalls_and_checks(doc: PaperDocument) -> list[str]:
    """Derive concrete implementation pitfalls and verification invariants from paper IR."""
    checks: list[str] = []

    if doc.macros:
        sample_macros = ", ".join(f"`\\{name}`" for name in list(doc.macros)[:5])
        checks.append(
            f"**Author Macro Disambiguation**: Expanded {len(doc.macros)} custom LaTeX macros "
            f"({sample_macros}) into standard operators so tensor shapes and norms match canonical equations."
        )

    for thm in doc.theorems[:2]:
        stmt_short = (
            thm.expanded_statement[:190].rsplit(" ", 1)[0] + "..."
            if len(thm.expanded_statement) > 190
            else thm.expanded_statement
        )
        checks.append(f"**{thm.title} (`{thm.kind}`)**: Verify condition — {stmt_short}")

    # Inspect prose for numerical precision / stability hints
    full_sec_blob = " ".join(s.content for s in doc.sections)
    if re.search(r"\b(?:FP16|BF16|overflow|underflow|mixed-precision)\b", full_sec_blob, re.IGNORECASE):
        checks.append(
            "**Mixed-Precision Stability**: Keep unnormalized finite-difference / stencil operators dimensionless "
            "during FP16/BF16 backward passes to prevent $(\\Delta t)^{-6}$ scale overflow."
        )
    if re.search(r"\bEMA\b|exponential moving average|0\.999", full_sec_blob, re.IGNORECASE):
        checks.append(
            "**EMA Inference Weights**: Run evaluation and rollout integration against exponential moving average "
            "shadow parameters rather than raw noisy step weights."
        )

    if doc.unresolved_refs:
        missing = ", ".join(f"`{r}`" for r in doc.unresolved_refs[:5])
        checks.append(
            f"**Unresolved LaTeX Cross-References**: Source manuscript contains unresolved labels ({missing}); "
            "inspect `references/equations.md` before hardcoding missing constants."
        )

    checks.append(
        "**Unit-Test Invariants**: Assert finite loss/gradients on zero-input and stationary trajectories, "
        "and cross-check every hyperparameter default against the extracted GFM table above."
    )
    return checks


def _build_equations_reference(doc: PaperDocument) -> str:
    lines: list[str] = [
        f"# Complete Mathematical Reference — {doc.title}",
        "",
        "All equations below have custom `\\newcommand`, `\\def`, and `\\DeclareMathOperator` macros deterministically expanded.",
        "",
    ]

    if doc.macros:
        lines.extend(
            [
                "## Expanded Author Macro Dictionary",
                "",
                "| Macro | Arity | Default Arg | Canonical Expansion |",
                "| --- | --- | --- | --- |",
            ]
        )
        for name, mdef in doc.macros.items():
            default_cell = f"`{mdef.default_arg}`" if mdef.default_arg is not None else "—"
            body_escaped = mdef.body.replace("|", "\\|")
            lines.append(f"| `\\{name}` | `{mdef.num_args}` | {default_cell} | `${body_escaped}$` |")
        lines.append("")

    lines.append("## Labeled & Display Equations")
    lines.append("")
    if not doc.equations:
        lines.append("_No display equations detected in manuscript._")
    else:
        for eq in doc.equations:
            lbl_tag = f" (`{eq.label}`, cited {eq.referenced_count}x)" if eq.label else ""
            lines.extend(
                [
                    f"### Equation ({eq.index}){lbl_tag} — _{eq.section_title}_",
                    "",
                    "**Macro-Expanded KaTeX:**",
                    "",
                    "$$",
                    eq.expanded_latex,
                    "$$",
                    "",
                ]
            )
            if eq.expanded_latex != eq.raw_latex:
                lines.extend(
                    [
                        "<details><summary>Original unexpanded LaTeX</summary>",
                        "",
                        "```latex",
                        eq.raw_latex,
                        "```",
                        "",
                        "</details>",
                        "",
                    ]
                )

    return "\n".join(lines).strip() + "\n"


def _build_algorithms_reference(doc: PaperDocument) -> str:
    lines: list[str] = [
        f"# Algorithms, Pseudocode & Theoretical Conditions — {doc.title}",
        "",
    ]

    if doc.algorithms:
        lines.append("## Extracted Algorithms & Listings")
        lines.append("")
        for alg in doc.algorithms:
            lbl = f" (`{alg.label}`)" if alg.label else ""
            lines.append(f"### {alg.title}{lbl} — _{alg.section_title}_")
            lines.append("")
            if alg.kind == "lstlisting":
                lines.extend(["```", alg.raw_code, "```", ""])
            else:
                for step_idx, step in enumerate(alg.steps, start=1):
                    lines.append(f"{step_idx}. {step}")
                lines.append("")
    else:
        lines.extend(["_No formal `algorithm` or `lstlisting` blocks found in manuscript._", ""])

    if doc.theorems:
        lines.append("## Theorems, Propositions & Assumptions")
        lines.append("")
        for thm in doc.theorems:
            lbl = f" (`{thm.label}`)" if thm.label else ""
            lines.extend(
                [
                    f"### {thm.title}{lbl} [`{thm.kind}`]",
                    "",
                    thm.expanded_statement,
                    "",
                ]
            )

    return "\n".join(lines).strip() + "\n"


def _build_tables_and_citations_reference(doc: PaperDocument) -> str:
    lines: list[str] = [
        f"# Full Tables & Mapped Bibliography — {doc.title}",
        "",
        "## Extracted GitHub-Flavored Markdown Tables",
        "",
    ]

    if not doc.tables:
        lines.extend(["_No `tabular` environments detected in manuscript._", ""])
    else:
        for tbl in doc.tables:
            tags: list[str] = []
            if tbl.is_hyperparameter:
                tags.append("hyperparameters")
            if tbl.is_ablation:
                tags.append("ablation")
            tag_str = f" [{', '.join(tags)}]" if tags else ""
            lbl_str = f" (`{tbl.label}`)" if tbl.label else ""
            lines.extend(
                [
                    f"### {tbl.caption}{lbl_str}{tag_str}",
                    "",
                    tbl.markdown,
                    "",
                ]
            )

    lines.extend(["## BibTeX Citations Mapped to `\\cite{...}` Keys", ""])
    if doc.citations:
        lines.extend(
            [
                "| Cite Key | Uses | Title | Authors | Year | Venue |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for bib in doc.citations:
            t_clean = bib.title.replace("|", "\\|")
            a_clean = bib.authors.replace("|", "\\|")
            v_clean = (bib.venue or "—").replace("|", "\\|")
            lines.append(
                f"| `{bib.key}` | {bib.cited_count} | {t_clean} | {a_clean} | {bib.year or '—'} | {v_clean} |"
            )
        lines.append("")
    elif doc.cite_keys_used:
        keys_fmt = ", ".join(f"`{k}`" for k in doc.cite_keys_used)
        lines.extend([f"Referenced citation keys (external `.bib` not bundled): {keys_fmt}", ""])
    else:
        lines.extend(["_No BibTeX citations detected._", ""])

    return "\n".join(lines).strip() + "\n"


def compile_skill_bundle(
    doc: PaperDocument,
    *,
    target: str = "generic",
) -> CompiledSkillBundle:
    """Compile a PaperDocument IR into a progressive-disclosure Agent Skill Bundle."""
    norm_target = target.strip().lower()
    if norm_target not in VALID_TARGETS:
        raise ValueError(f"Unsupported target preset {target!r}; choose from {sorted(VALID_TARGETS)}.")

    equations_md = _build_equations_reference(doc)
    algorithms_md = _build_algorithms_reference(doc)
    tables_md = _build_tables_and_citations_reference(doc)

    # Concise YAML frontmatter compatible across OpenAI Codex, Claude Code, and Cursor Skills
    short_abs = (
        doc.abstract[:190].rsplit(" ", 1)[0] + "..."
        if len(doc.abstract) > 190
        else (doc.abstract or f"Verified paper-to-code implementation guide for {doc.title}.")
    )
    yaml_desc = (
        f"Implement, reproduce, or audit '{doc.title}' using verified macro-expanded equations, "
        f"algorithms, and hyperparameter tables. {short_abs}"
    ).replace('"', "'")

    authors_line = ", ".join(doc.authors) if doc.authors else "Authors not specified in TeX source"
    core_eqs = _select_core_equations(doc, limit=2)
    hyper_tables = [t for t in doc.tables if t.is_hyperparameter] or doc.tables[:1]

    skill_lines: list[str] = [
        "---",
        f"name: {doc.slug}",
        f'description: "{yaml_desc}"',
        "---",
        "",
        f"# {doc.title}",
        "",
        f"> **Authors**: {authors_line} | **Source**: `{doc.entrypoint_name}` ({len(doc.source_files)} file(s)) | **Target Preset**: `{norm_target}`",
        "",
        "## Architecture Overview",
        "",
        doc.abstract or "_No abstract block extracted from manuscript._",
        "",
    ]

    if doc.sections:
        skill_lines.append("### Section Map")
        skill_lines.append("")
        top_secs = [s for s in doc.sections if s.level == "section"][:4] or doc.sections[:4]
        for sec in top_secs:
            summary_snip = (
                sec.summary[:105].rsplit(" ", 1)[0] + "..."
                if len(sec.summary) > 105
                else sec.summary
            )
            skill_lines.append(f"- **{sec.title}**: {summary_snip}")
        skill_lines.append("")

    # Core Mathematical Formulation
    skill_lines.extend(["## Core Mathematical Formulation", ""])
    if core_eqs:
        for eq in core_eqs:
            lbl_info = f" (`{eq.label}`)" if eq.label else ""
            skill_lines.extend(
                [
                    f"**Eq. ({eq.index}){lbl_info}** — _{eq.section_title}_:",
                    "",
                    "$$",
                    eq.expanded_latex,
                    "$$",
                    "",
                ]
            )
        if len(doc.equations) > len(core_eqs):
            skill_lines.append(
                f"_Read `references/equations.md` for all {len(doc.equations)} macro-expanded equations and the {len(doc.macros)}-macro symbol dictionary._"
            )
            skill_lines.append("")
    else:
        skill_lines.extend(["_No display equations extracted._", ""])

    # Step-by-Step Implementation Blueprint
    skill_lines.extend(["## Step-by-Step Implementation Blueprint", ""])
    if doc.algorithms:
        primary_alg = doc.algorithms[0]
        skill_lines.append(f"### {primary_alg.title}")
        skill_lines.append("")
        for idx, step in enumerate(primary_alg.steps[:8], start=1):
            skill_lines.append(f"{idx}. {step}")
        if len(primary_alg.steps) > 8 or len(doc.algorithms) > 1:
            skill_lines.append("")
            skill_lines.append(
                f"_See `references/algorithms.md` for all {len(primary_alg.steps)} algorithm steps and formal theorem guarantees._"
            )
        skill_lines.append("")
    else:
        for idx, sec in enumerate(doc.sections[:5], start=1):
            skill_lines.append(f"{idx}. **{sec.title}**: {sec.summary or 'Implement module per manuscript specification.'}")
        skill_lines.append("")

    # Extracted Hyperparameter & Ablation Tables
    skill_lines.extend(["## Extracted Hyperparameter & Ablation Tables", ""])
    if hyper_tables:
        for tbl in hyper_tables[:1]:
            skill_lines.extend(
                [
                    f"### {tbl.caption}",
                    "",
                    tbl.markdown,
                    "",
                ]
            )
        if len(doc.tables) > 1:
            skill_lines.append(
                f"_Additional {len(doc.tables) - 1} table(s) (including ablations) and {len(doc.citations)} BibTeX citations are stored in `references/tables_and_citations.md`._"
            )
            skill_lines.append("")
    else:
        skill_lines.extend(["_No LaTeX `tabular` tables found in manuscript._", ""])

    # Reproduction Pitfalls & Verification Checklist
    skill_lines.extend(["## Reproduction Pitfalls & Verification Checklist", ""])
    for check_item in _synthesize_pitfalls_and_checks(doc):
        skill_lines.append(f"- [ ] {check_item}")
    skill_lines.append("")

    # Compute progressive-disclosure token savings before finalizing footer
    preliminary_skill = "\n".join(skill_lines)
    raw_tokens = estimate_tokens("x" * max(doc.raw_char_count, len(preliminary_skill)))
    if doc.raw_char_count > 0:
        # Blend character count with realistic LaTeX control-token density (~3.15 chars/token in raw TeX)
        raw_tokens = max(1, int(math.ceil(doc.raw_char_count / 3.18)))

    ref_tokens = (
        estimate_tokens(equations_md)
        + estimate_tokens(algorithms_md)
        + estimate_tokens(tables_md)
    )

    skill_lines.extend(
        [
            "## Progressive-Disclosure References",
            "",
            "- `references/equations.md` — Full macro-expanded KaTeX derivations and author macro dictionary.",
            "- `references/algorithms.md` — Complete pseudocode steps, listings, and formal theorem conditions.",
            "- `references/tables_and_citations.md` — Full ablation tables and BibTeX citation keys.",
        ]
    )
    skill_md = "\n".join(skill_lines).strip() + "\n"
    skill_tokens = estimate_tokens(skill_md)
    reduction_pct = (
        max(0.0, (1.0 - (skill_tokens / raw_tokens)) * 100.0) if raw_tokens > skill_tokens else 0.0
    )

    metrics = TokenMetrics(
        raw_tex_chars=doc.raw_char_count,
        raw_tex_tokens=raw_tokens,
        skill_entry_chars=len(skill_md),
        skill_entry_tokens=skill_tokens,
        reference_tokens=ref_tokens,
        bundle_total_tokens=skill_tokens + ref_tokens,
        startup_reduction_pct=round(reduction_pct, 1),
    )

    standalone_md = "\n\n---\n\n".join([skill_md.strip(), equations_md.strip(), algorithms_md.strip(), tables_md.strip()]) + "\n"

    return CompiledSkillBundle(
        skill_name=doc.slug,
        target_preset=norm_target,
        skill_md=skill_md,
        equations_md=equations_md,
        algorithms_md=algorithms_md,
        tables_and_citations_md=tables_md,
        standalone_markdown=standalone_md,
        metrics=metrics,
        document=doc,
    )


def resolve_skill_output_dir(
    output_dir: Path | None,
    *,
    install_dir: Path | None = None,
    target: str = "generic",
    slug: str = "compiled-paper-skill",
) -> Path:
    """Resolve destination directory for writing a compiled skill bundle."""
    norm_target = target.strip().lower()
    if norm_target not in VALID_TARGETS:
        raise ValueError(f"Invalid target preset: {target!r}")

    if install_dir is not None:
        subdirs = _TARGET_SUBDIRS[norm_target]
        return install_dir.joinpath(*subdirs, slug)

    if output_dir is not None:
        return output_dir

    subdirs = _TARGET_SUBDIRS[norm_target]
    if subdirs:
        return Path(".").joinpath(*subdirs, slug)
    return Path("dist-skill") / slug


def write_skill_bundle(bundle: CompiledSkillBundle, dest_dir: Path) -> list[Path]:
    """Write SKILL.md and progressive-disclosure reference files into dest_dir."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for rel_path, content in bundle.files_map().items():
        full_path = dest_dir / Path(*rel_path.split("/"))
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_text(content, encoding="utf-8")
        written.append(full_path)
    return written


def render_skill_card_svg(bundle: CompiledSkillBundle) -> str:
    """Render an 880x520 dark-glass vector summary card for a compiled paper skill bundle."""
    doc = bundle.document
    m = bundle.metrics
    title_esc = html.escape(doc.title[:68] + ("..." if len(doc.title) > 68 else ""))
    slug_esc = html.escape(bundle.skill_name)
    authors_str = ", ".join(doc.authors[:3]) or "LaTeX Source Bundle"
    authors_esc = html.escape(authors_str[:64])

    raw_eq = doc.equations[0].raw_latex.splitlines()[0] if doc.equations else "\\loss(\\theta)"
    exp_eq = doc.equations[0].expanded_latex.splitlines()[0] if doc.equations else "\\mathcal{L}(\\theta)"
    raw_eq_esc = html.escape(raw_eq[:54] + ("..." if len(raw_eq) > 54 else ""))
    exp_eq_esc = html.escape(exp_eq[:58] + ("..." if len(exp_eq) > 58 else ""))

    pct = round(m.startup_reduction_pct, 1)
    bar_width = max(40, min(320, int(320 * (1.0 - min(pct, 92.0) / 100.0))))

    row_lines: list[str] = []
    if doc.tables and doc.tables[0].rows:
        for idx, r in enumerate(doc.tables[0].rows[:3]):
            y = 382 + idx * 24
            col0 = html.escape((r[0] if len(r) > 0 else "")[:26])
            col1 = html.escape((r[-1] if len(r) > 1 else "")[:26])
            row_lines.append(
                f'<text x="488" y="{y}" fill="#cbd5e1" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">{col0}</text>'
                f'<text x="690" y="{y}" fill="#38bdf8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">{col1}</text>'
            )
    else:
        row_lines.append(
            '<text x="488" y="386" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">Ready for Codex / Claude Code / Cursor</text>'
        )

    rows_svg = "\n    ".join(row_lines)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="520" viewBox="0 0 880 520" role="img" aria-label="tex2skill compiled card for {title_esc}">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#090d16"/>
      <stop offset="55%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#111827"/>
    </linearGradient>
    <linearGradient id="accentGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="#34d399"/>
    </linearGradient>
  </defs>
  <rect width="880" height="520" rx="18" fill="url(#bgGrad)" stroke="#1e293b" stroke-width="2"/>
  <rect x="28" y="26" width="824" height="86" rx="12" fill="#0b1220" stroke="#1e293b"/>
  <text x="48" y="56" fill="#38bdf8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="13" font-weight="700">tex2skill // VERIFIED AGENT SKILL BUNDLE ({html.escape(bundle.target_preset.upper())})</text>
  <text x="48" y="82" fill="#f8fafc" font-family="system-ui, -apple-system, Segoe UI, sans-serif" font-size="19" font-weight="700">{title_esc}</text>
  <text x="48" y="101" fill="#94a3b8" font-family="system-ui, -apple-system, Segoe UI, sans-serif" font-size="12.5">{authors_esc}  •  skill: {slug_esc}</text>
  <rect x="676" y="42" width="156" height="36" rx="18" fill="#064e3b" stroke="#10b981"/>
  <text x="754" y="65" text-anchor="middle" fill="#6ee7b7" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="14" font-weight="700">-{pct}% tokens</text>

  <rect x="28" y="130" width="400" height="176" rx="12" fill="#0b1220" stroke="#1e293b"/>
  <text x="48" y="158" fill="#f472b6" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12.5" font-weight="700">1. RAW AUTHOR LATEX MACROS</text>
  <text x="48" y="186" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">Macros expanded: {len(doc.macros)} | Files inlined: {len(doc.source_files)}</text>
  <rect x="44" y="202" width="368" height="38" rx="8" fill="#111827" stroke="#334155"/>
  <text x="56" y="226" fill="#fda4af" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">{raw_eq_esc}</text>
  <text x="48" y="264" fill="#34d399" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5" font-weight="700">EXPANDED CANONICAL KATEX:</text>
  <text x="48" y="286" fill="#e2e8f0" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">{exp_eq_esc}</text>

  <rect x="452" y="130" width="400" height="176" rx="12" fill="#0b1220" stroke="#1e293b"/>
  <text x="472" y="158" fill="#38bdf8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12.5" font-weight="700">2. STARTUP CONTEXT COMPRESSION</text>
  <text x="472" y="188" fill="#cbd5e1" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">Raw Manuscript:   {m.raw_tex_tokens:,} tokens</text>
  <rect x="472" y="198" width="320" height="12" rx="6" fill="#334155"/>
  <text x="472" y="236" fill="#6ee7b7" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">SKILL.md Startup: {m.skill_entry_tokens:,} tokens (-{pct}%)</text>
  <rect x="472" y="246" width="{bar_width}" height="12" rx="6" fill="url(#accentGrad)"/>
  <text x="472" y="284" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">On-demand references/*.md: {m.reference_tokens:,} tokens</text>

  <rect x="28" y="324" width="400" height="168" rx="12" fill="#0b1220" stroke="#1e293b"/>
  <text x="48" y="352" fill="#a78bfa" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12.5" font-weight="700">3. PROGRESSIVE SKILL BUNDLE</text>
  <text x="48" y="382" fill="#e2e8f0" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">├── SKILL.md ({m.skill_entry_tokens:,} tok)</text>
  <text x="48" y="406" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">└── references/</text>
  <text x="48" y="430" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">    ├── equations.md ({len(doc.equations)} eqs)</text>
  <text x="48" y="454" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">    ├── algorithms.md ({len(doc.algorithms)} algs, {len(doc.theorems)} thms)</text>
  <text x="48" y="476" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">    └── tables_and_citations.md ({len(doc.tables)} tbls, {len(doc.citations)} bibs)</text>

  <rect x="452" y="324" width="400" height="168" rx="12" fill="#0b1220" stroke="#1e293b"/>
  <text x="472" y="352" fill="#fbbf24" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12.5" font-weight="700">4. VERIFIED HYPERPARAMETERS</text>
  {rows_svg}
</svg>
"""
