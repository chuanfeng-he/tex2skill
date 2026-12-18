"""End-to-end CLI and TOML configuration tests for tex2skill."""

from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from tex2skill.cli import main
from tex2skill.config import load_config
from tex2skill.demo_paper import materialize_demo_paper


def test_cli_demo_shorthand_and_svg_card(tmp_path: Path) -> None:
    out_dir = tmp_path / "demo_skill"
    svg_path = tmp_path / "card.svg"

    rc = main(["--demo", "-o", str(out_dir), "--svg", str(svg_path)])
    assert rc == 0
    assert (out_dir / "SKILL.md").is_file()
    assert (out_dir / "references" / "equations.md").is_file()
    assert svg_path.is_file()
    assert "<svg" in svg_path.read_text(encoding="utf-8")


def test_cli_compile_directory_with_toml_config_and_install_dir(tmp_path: Path) -> None:
    src_dir = materialize_demo_paper(tmp_path / "paper_src")
    (src_dir / "tex2skill.toml").write_text(
        'target = "cursor"\nmax_macro_depth = 18\n',
        encoding="utf-8",
    )
    cfg = load_config(src_dir)
    assert cfg.target == "cursor"
    assert cfg.max_macro_depth == 18

    workspace = tmp_path / "agent_ws"
    rc = main(["compile", str(src_dir), "--install-dir", str(workspace)])
    assert rc == 0
    installed = list((workspace / ".cursor" / "skills").glob("*/SKILL.md"))
    assert len(installed) == 1


def test_cli_markdown_and_json_formats(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    json_file = tmp_path / "bundle.json"
    md_file = tmp_path / "bundle.md"

    assert main(["compile", "--demo", "--format", "json", "-o", str(json_file)]) == 0
    parsed = json.loads(json_file.read_text(encoding="utf-8"))
    assert parsed["skill_name"].startswith("flow-matched-action-chunking")

    assert main(["compile", "--demo", "--format", "markdown", "-o", str(md_file)]) == 0
    md_text = md_file.read_text(encoding="utf-8")
    assert "# Complete Mathematical Reference" in md_text

    # Stdout streaming mode when -o is omitted
    _ = capsys.readouterr()
    assert main(["compile", "--demo", "--format", "json"]) == 0
    captured = capsys.readouterr()
    stdout_json = json.loads(captured.out)
    assert stdout_json["metrics"]["startup_reduction_pct"] >= 70.0


def test_cli_studio_export_html_and_from_arxiv_mock(tmp_path: Path) -> None:
    studio_html = tmp_path / "exported_studio.html"
    assert main(["studio", "--demo", "--export-html", str(studio_html)]) == 0
    assert studio_html.is_file()

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tex_bytes = (
            rb"\documentclass{article}\newcommand{\op}{\Omega_0}"
            rb"\title{CLI ArXiv Paper}\begin{document}\begin{equation}\op = 2\end{equation}\end{document}"
        )
        ti = tarfile.TarInfo("paper.tex")
        ti.size = len(tex_bytes)
        tf.addfile(ti, io.BytesIO(tex_bytes))

    class _MockResp(io.BytesIO):
        def __enter__(self) -> _MockResp:
            return self

        def __exit__(self, *args: Any) -> None:
            self.close()

    arxiv_out = tmp_path / "arxiv_out"
    with patch("urllib.request.urlopen", return_value=_MockResp(buf.getvalue())):
        assert main(["from-arxiv", "2312.00001", "-o", str(arxiv_out)]) == 0

    assert (arxiv_out / "SKILL.md").is_file()
    assert r"\Omega_0 = 2" in (arxiv_out / "SKILL.md").read_text(encoding="utf-8")


def test_cli_missing_source_returns_nonzero(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["compile", "/nonexistent/tex2skill/missing.tex"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "tex2skill error:" in err
