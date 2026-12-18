"""Unit tests for progressive-disclosure SKILL.md compilation, SVG cards, and mocked arXiv fetching."""

from __future__ import annotations

import io
import tarfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from tex2skill.demo_paper import load_demo_paper, materialize_demo_paper
from tex2skill.latex_parser import parse_latex_source
from tex2skill.skill_compiler import (
    compile_from_arxiv,
    compile_skill_bundle,
    normalize_arxiv_id,
    render_skill_card_svg,
    resolve_skill_output_dir,
    write_skill_bundle,
)


def test_demo_paper_loads_fast_and_achieves_70_to_85_pct_token_reduction(tmp_path: Path) -> None:
    t0 = time.perf_counter()
    doc = load_demo_paper()
    bundle = compile_skill_bundle(doc, target="claude")
    elapsed = time.perf_counter() - t0

    assert elapsed < 0.25
    assert len(doc.macros) >= 8
    assert len(doc.equations) == 4
    assert len(doc.algorithms) == 1
    assert len(doc.tables) == 2
    assert len(doc.theorems) == 3
    assert len(doc.citations) == 5

    # Verify progressive-disclosure startup token compression sits in the 70-85% target band
    assert 70.0 <= bundle.metrics.startup_reduction_pct <= 85.0

    # Verify valid YAML frontmatter and required sections in SKILL.md
    assert bundle.skill_md.startswith("---\nname: ")
    assert "\ndescription: \"" in bundle.skill_md
    for heading in (
        "## Architecture Overview",
        "## Core Mathematical Formulation",
        "## Step-by-Step Implementation Blueprint",
        "## Extracted Hyperparameter & Ablation Tables",
        "## Reproduction Pitfalls & Verification Checklist",
        "## Progressive-Disclosure References",
    ):
        assert heading in bundle.skill_md

    # Verify custom author macros are cleanly expanded inside equations
    assert r"\loss" not in bundle.equations_md.split("## Labeled & Display Equations", 1)[1].split("<details>", 1)[0]
    assert r"\mathcal{L}_{\text{spec}}" in bundle.skill_md

    # Verify materialized disk copy parses identically
    mat_dir = materialize_demo_paper(tmp_path / "demo_src")
    disk_doc = parse_latex_source(mat_dir)
    assert disk_doc.title == doc.title
    assert len(disk_doc.equations) == len(doc.equations)


def test_target_presets_and_bundle_disk_layout(tmp_path: Path) -> None:
    bundle = compile_skill_bundle(load_demo_paper(), target="codex")
    codex_dir = resolve_skill_output_dir(
        None,
        install_dir=tmp_path,
        target="codex",
        slug=bundle.skill_name,
    )
    assert codex_dir == tmp_path / ".agents" / "skills" / bundle.skill_name

    claude_dir = resolve_skill_output_dir(
        None,
        install_dir=tmp_path,
        target="claude",
        slug=bundle.skill_name,
    )
    assert claude_dir == tmp_path / ".claude" / "skills" / bundle.skill_name

    cursor_dir = resolve_skill_output_dir(
        None,
        install_dir=tmp_path,
        target="cursor",
        slug=bundle.skill_name,
    )
    assert cursor_dir == tmp_path / ".cursor" / "skills" / bundle.skill_name

    written = write_skill_bundle(bundle, claude_dir)
    assert len(written) == 4
    assert (claude_dir / "SKILL.md").is_file()
    assert (claude_dir / "references" / "equations.md").is_file()
    assert (claude_dir / "references" / "algorithms.md").is_file()
    assert (claude_dir / "references" / "tables_and_citations.md").is_file()


def test_svg_card_and_repo_svg_assets_are_valid_xml() -> None:
    bundle = compile_skill_bundle(load_demo_paper())
    svg_text = render_skill_card_svg(bundle)
    root = ET.fromstring(svg_text)
    assert root.attrib["width"] == "880"
    assert root.attrib["height"] == "520"

    repo_root = Path(__file__).resolve().parents[1]
    for asset_rel in ("assets/demo.svg", "assets/badge.svg"):
        asset_path = repo_root / asset_rel
        assert asset_path.is_file()
        parsed_svg = ET.fromstring(asset_path.read_text(encoding="utf-8"))
        assert parsed_svg.tag.endswith("svg")


def test_normalize_arxiv_id_and_ssrf_rejection() -> None:
    assert normalize_arxiv_id("2310.01234") == "2310.01234"
    assert normalize_arxiv_id("arXiv:2402.09876v3") == "2402.09876v3"
    assert normalize_arxiv_id("https://arxiv.org/abs/2310.01234v1") == "2310.01234v1"
    assert normalize_arxiv_id("https://arxiv.org/pdf/2310.01234.pdf") == "2310.01234"
    assert normalize_arxiv_id("cs.LG/0601001v2") == "cs.LG/0601001v2"

    for bad_id in (
        "https://evil.example.com/e-print/2310.01234",
        "../../etc/passwd",
        "2310.01234?token=secret",
        "file:///etc/hosts",
        "",
    ):
        with pytest.raises(ValueError, match="Invalid arXiv identifier"):
            normalize_arxiv_id(bad_id)


def test_compile_from_arxiv_offline_mock() -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tex_data = (
            rb"\documentclass{article}"
            rb"\newcommand{\risk}{\mathcal{R}_{\text{emp}}}"
            rb"\title{Mocked arXiv Flow Paper}"
            rb"\author{Alex Rivera}"
            rb"\begin{document}"
            rb"\begin{abstract}Offline mocked e-print verification.\end{abstract}"
            rb"\section{Objective}"
            rb"\begin{equation}\label{eq:risk}\risk(f) = \frac{1}{n}\sum_{i=1}^n \ell(f(x_i), y_i)\end{equation}"
            rb"\end{document}"
        )
        info = tarfile.TarInfo("main.tex")
        info.size = len(tex_data)
        tf.addfile(info, io.BytesIO(tex_data))
    tar_bytes = buf.getvalue()

    class _FakeHTTPResponse(io.BytesIO):
        def __enter__(self) -> _FakeHTTPResponse:
            return self

        def __exit__(self, *args: Any) -> None:
            self.close()

    with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(tar_bytes)) as mocked_open:
        bundle = compile_from_arxiv("arXiv:2405.12345v1", target="claude")
        assert mocked_open.call_count == 1
        req_obj = mocked_open.call_args[0][0]
        assert req_obj.full_url == "https://arxiv.org/e-print/2405.12345v1"

    assert bundle.document.title == "Mocked arXiv Flow Paper"
    assert r"\mathcal{R}_{\text{emp}}" in bundle.skill_md
