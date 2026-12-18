"""Structured intermediate representation (IR) models for LaTeX papers and compiled skills."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class MacroDef:
    """A custom LaTeX macro extracted from \\newcommand, \\def, or \\DeclareMathOperator."""

    name: str
    num_args: int
    body: str
    default_arg: str | None = None
    source_kind: str = "newcommand"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "num_args": self.num_args,
            "default_arg": self.default_arg,
            "body": self.body,
            "source_kind": self.source_kind,
        }


@dataclass(slots=True)
class SectionNode:
    """Hierarchical section extracted from a LaTeX manuscript."""

    level: str
    title: str
    label: str
    summary: str
    content: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "title": self.title,
            "label": self.label,
            "summary": self.summary,
        }


@dataclass(slots=True)
class EquationBlock:
    """A mathematical environment with raw LaTeX, macro-expanded KaTeX, and cross-reference counts."""

    index: int
    env: str
    label: str
    raw_latex: str
    expanded_latex: str
    section_title: str = ""
    referenced_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "env": self.env,
            "label": self.label,
            "raw_latex": self.raw_latex,
            "expanded_latex": self.expanded_latex,
            "section_title": self.section_title,
            "referenced_count": self.referenced_count,
        }


@dataclass(slots=True)
class AlgorithmBlock:
    """An algorithm, algorithmic pseudocode block, or code listing."""

    index: int
    title: str
    label: str
    kind: str
    steps: list[str]
    raw_code: str
    section_title: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "title": self.title,
            "label": self.label,
            "kind": self.kind,
            "steps": list(self.steps),
            "raw_code": self.raw_code,
            "section_title": self.section_title,
        }


@dataclass(slots=True)
class TableBlock:
    """A LaTeX tabular converted into clean GitHub-Flavored Markdown."""

    index: int
    caption: str
    label: str
    headers: list[str]
    rows: list[list[str]]
    markdown: str
    is_hyperparameter: bool = False
    is_ablation: bool = False
    section_title: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "caption": self.caption,
            "label": self.label,
            "headers": list(self.headers),
            "rows": [list(r) for r in self.rows],
            "markdown": self.markdown,
            "is_hyperparameter": self.is_hyperparameter,
            "is_ablation": self.is_ablation,
            "section_title": self.section_title,
        }


@dataclass(slots=True)
class TheoremBlock:
    """A theorem, lemma, proposition, assumption, definition, or corollary."""

    index: int
    kind: str
    title: str
    label: str
    statement: str
    expanded_statement: str
    section_title: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "kind": self.kind,
            "title": self.title,
            "label": self.label,
            "statement": self.statement,
            "expanded_statement": self.expanded_statement,
            "section_title": self.section_title,
        }


@dataclass(slots=True)
class BibEntry:
    """A BibTeX entry mapped to manuscript \\cite{...} usage."""

    key: str
    entry_type: str
    title: str
    authors: str
    year: str
    venue: str = ""
    cited_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "entry_type": self.entry_type,
            "title": self.title,
            "authors": self.authors,
            "year": self.year,
            "venue": self.venue,
            "cited_count": self.cited_count,
        }


@dataclass(slots=True)
class TokenMetrics:
    """Token compression telemetry comparing raw LaTeX manuscript vs progressive SKILL.md startup."""

    raw_tex_chars: int
    raw_tex_tokens: int
    skill_entry_chars: int
    skill_entry_tokens: int
    reference_tokens: int
    bundle_total_tokens: int
    startup_reduction_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw_tex_chars": self.raw_tex_chars,
            "raw_tex_tokens": self.raw_tex_tokens,
            "skill_entry_chars": self.skill_entry_chars,
            "skill_entry_tokens": self.skill_entry_tokens,
            "reference_tokens": self.reference_tokens,
            "bundle_total_tokens": self.bundle_total_tokens,
            "startup_reduction_pct": round(self.startup_reduction_pct, 1),
        }


@dataclass(slots=True)
class PaperDocument:
    """Complete structured intermediate representation of a parsed LaTeX paper."""

    title: str
    slug: str
    authors: list[str]
    abstract: str
    entrypoint_name: str
    source_files: list[str] = field(default_factory=list)
    macros: dict[str, MacroDef] = field(default_factory=dict)
    sections: list[SectionNode] = field(default_factory=list)
    equations: list[EquationBlock] = field(default_factory=list)
    algorithms: list[AlgorithmBlock] = field(default_factory=list)
    tables: list[TableBlock] = field(default_factory=list)
    theorems: list[TheoremBlock] = field(default_factory=list)
    citations: list[BibEntry] = field(default_factory=list)
    cite_keys_used: list[str] = field(default_factory=list)
    unresolved_refs: list[str] = field(default_factory=list)
    raw_char_count: int = 0
    raw_source_preview: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "slug": self.slug,
            "authors": list(self.authors),
            "abstract": self.abstract,
            "entrypoint_name": self.entrypoint_name,
            "source_files": list(self.source_files),
            "macros": {k: v.to_dict() for k, v in self.macros.items()},
            "sections": [s.to_dict() for s in self.sections],
            "equations": [e.to_dict() for e in self.equations],
            "algorithms": [a.to_dict() for a in self.algorithms],
            "tables": [t.to_dict() for t in self.tables],
            "theorems": [th.to_dict() for th in self.theorems],
            "citations": [c.to_dict() for c in self.citations],
            "cite_keys_used": list(self.cite_keys_used),
            "unresolved_refs": list(self.unresolved_refs),
            "raw_char_count": self.raw_char_count,
            "raw_source_preview": self.raw_source_preview,
        }


@dataclass(slots=True)
class CompiledSkillBundle:
    """Compiled progressive-disclosure Agent Skill Bundle and token metrics."""

    skill_name: str
    target_preset: str
    skill_md: str
    equations_md: str
    algorithms_md: str
    tables_and_citations_md: str
    standalone_markdown: str
    metrics: TokenMetrics
    document: PaperDocument

    def files_map(self) -> dict[str, str]:
        """Return relative file map inside the skill directory."""
        return {
            "SKILL.md": self.skill_md,
            "references/equations.md": self.equations_md,
            "references/algorithms.md": self.algorithms_md,
            "references/tables_and_citations.md": self.tables_and_citations_md,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "skill_name": self.skill_name,
            "target_preset": self.target_preset,
            "metrics": self.metrics.to_dict(),
            "document": self.document.to_dict(),
            "files": self.files_map(),
            "standalone_markdown": self.standalone_markdown,
        }
