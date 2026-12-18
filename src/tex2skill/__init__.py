"""tex2skill — Compile arXiv & LaTeX paper sources into verified AI coding-agent SKILL.md bundles."""

from __future__ import annotations

from tex2skill.cli import __version__
from tex2skill.demo_paper import load_demo_paper, materialize_demo_paper
from tex2skill.latex_parser import (
    ArchiveSecurityError,
    parse_bibtex_text,
    parse_latex_source,
    parse_latex_text,
    safe_extract_archive,
    strip_latex_comments,
)
from tex2skill.macro_expander import MacroSecurityError, expand_macros, extract_macros
from tex2skill.models import (
    AlgorithmBlock,
    BibEntry,
    CompiledSkillBundle,
    EquationBlock,
    MacroDef,
    PaperDocument,
    SectionNode,
    TableBlock,
    TheoremBlock,
    TokenMetrics,
)
from tex2skill.skill_compiler import (
    compile_from_arxiv,
    compile_skill_bundle,
    fetch_arxiv_eprint,
    normalize_arxiv_id,
    render_skill_card_svg,
    write_skill_bundle,
)

__all__ = [
    "__version__",
    "AlgorithmBlock",
    "ArchiveSecurityError",
    "BibEntry",
    "CompiledSkillBundle",
    "EquationBlock",
    "MacroDef",
    "MacroSecurityError",
    "PaperDocument",
    "SectionNode",
    "TableBlock",
    "TheoremBlock",
    "TokenMetrics",
    "compile_from_arxiv",
    "compile_skill_bundle",
    "expand_macros",
    "extract_macros",
    "fetch_arxiv_eprint",
    "load_demo_paper",
    "materialize_demo_paper",
    "normalize_arxiv_id",
    "parse_bibtex_text",
    "parse_latex_source",
    "parse_latex_text",
    "render_skill_card_svg",
    "safe_extract_archive",
    "strip_latex_comments",
    "write_skill_bundle",
]
