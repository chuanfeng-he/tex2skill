"""Unit tests for safe archive extraction, comment stripping, recursive \\input, tables, and BibTeX."""

from __future__ import annotations

import gzip
import io
import tarfile
from pathlib import Path

import pytest

from tex2skill.latex_parser import (
    ArchiveSecurityError,
    extract_eprint_payload,
    parse_latex_source,
    parse_latex_text,
    safe_extract_tar_bytes,
    strip_latex_comments,
)


def _make_tar_gz(entries: dict[str, bytes], *, symlink: tuple[str, str] | None = None) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in entries.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        if symlink is not None:
            link_info = tarfile.TarInfo(name=symlink[0])
            link_info.type = tarfile.SYMTYPE
            link_info.linkname = symlink[1]
            tf.addfile(link_info)
    return buf.getvalue()


def test_strip_latex_comments_preserves_escaped_percent_and_lstlisting() -> None:
    raw = (
        "Accuracy reaches 94.5\\% on test set. % trailing comment\n"
        "% full line comment\n"
        "Line break\\\\% comment right after escaped newline\n"
        "\\begin{lstlisting}\n"
        "x = y % not a latex comment inside listing\n"
        "\\end{lstlisting}\n"
    )
    cleaned = strip_latex_comments(raw)
    assert "94.5\\%" in cleaned
    assert "trailing comment" not in cleaned
    assert "full line comment" not in cleaned
    assert "comment right after escaped newline" not in cleaned
    assert "Line break\\\\" in cleaned
    assert "x = y % not a latex comment inside listing" in cleaned


def test_multifile_input_discovery_and_traversal_guard(tmp_path: Path) -> None:
    paper_dir = tmp_path / "paper"
    sec_dir = paper_dir / "sections"
    sec_dir.mkdir(parents=True)

    (paper_dir / "helper_notes.tex").write_text("Auxiliary fragment without documentclass.", encoding="utf-8")
    (sec_dir / "method.tex").write_text(
        r"""
        \section{Method}
        \begin{equation}\label{eq:main}
        \myop{x} = x^2
        \end{equation}
        As shown in \eqref{eq:main}, quadratic scaling holds \cite{smith2024flow}.
        """,
        encoding="utf-8",
    )
    (paper_dir / "main.tex").write_text(
        r"""
        \documentclass{article}
        \newcommand{\myop}[1]{\operatorname{Sq}(#1)}
        \title{Multi-File Test Manuscript}
        \author{Dana Sterling \and Leo Park}
        \begin{document}
        \begin{abstract}Clean multi-file test.\end{abstract}
        \input{sections/method}
        \end{document}
        """,
        encoding="utf-8",
    )
    (paper_dir / "refs.bib").write_text(
        r"""
        @inproceedings{smith2024flow,
          title={Quadratic Scaling Flows},
          author={Jordan Smith},
          booktitle={ICML},
          year={2024}
        }
        """,
        encoding="utf-8",
    )

    doc = parse_latex_source(paper_dir)
    assert doc.entrypoint_name == "main.tex"
    assert doc.title == "Multi-File Test Manuscript"
    assert doc.authors == ["Dana Sterling", "Leo Park"]
    assert len(doc.equations) == 1
    assert doc.equations[0].expanded_latex == r"\operatorname{Sq}(x) = x^2"
    assert doc.equations[0].referenced_count == 1
    assert "Eq. (1)" in doc.sections[0].summary
    assert len(doc.citations) == 1
    assert doc.citations[0].cited_count == 1

    # Verify \input path traversal outside root_dir is blocked
    secret_outside = tmp_path / "outside.tex"
    secret_outside.write_text("SECRET", encoding="utf-8")
    bad_dir = tmp_path / "bad_paper"
    bad_dir.mkdir()
    (bad_dir / "main.tex").write_text(
        r"\documentclass{article}\begin{document}\input{../outside}\end{document}",
        encoding="utf-8",
    )
    with pytest.raises(ArchiveSecurityError, match="path-traversal"):
        parse_latex_source(bad_dir)


@pytest.mark.parametrize(
    "malicious_name",
    [
        "../escape.tex",
        "sections/../../escape.tex",
        "/etc/passwd",
        "\\Windows\\system.ini",
        "C:\\Users\\public\\evil.tex",
    ],
)
def test_tar_extraction_blocks_path_traversal_and_absolute_paths(
    tmp_path: Path,
    malicious_name: str,
) -> None:
    payload = _make_tar_gz({malicious_name: b"malicious"})
    with pytest.raises(ArchiveSecurityError):
        safe_extract_tar_bytes(payload, tmp_path / "out")


def test_tar_extraction_blocks_symlinks_and_oversized_bombs(tmp_path: Path) -> None:
    sym_payload = _make_tar_gz({"main.tex": b"ok"}, symlink=("link.tex", "/etc/hosts"))
    with pytest.raises(ArchiveSecurityError, match="link"):
        safe_extract_tar_bytes(sym_payload, tmp_path / "sym_out")

    big_payload = _make_tar_gz({"main.tex": b"A" * 4096})
    with pytest.raises(ArchiveSecurityError, match="byte"):
        safe_extract_tar_bytes(big_payload, tmp_path / "bomb_out", max_total_bytes=1024)


def test_archive_and_single_gzip_eprint_parsing(tmp_path: Path) -> None:
    tex_bytes = (
        rb"\documentclass{article}\newcommand{\foo}{\beta_0}"
        rb"\title{Tarball Paper}\begin{document}\begin{equation}\foo = 1\end{equation}\end{document}"
    )
    tar_path = tmp_path / "bundle.tar.gz"
    tar_path.write_bytes(_make_tar_gz({"main.tex": tex_bytes}))
    doc_tar = parse_latex_source(tar_path)
    assert doc_tar.title == "Tarball Paper"
    assert doc_tar.equations[0].expanded_latex == r"\beta_0 = 1"

    # Single gzipped .tex stream (common arXiv format for 1-file papers)
    gz_bytes = gzip.compress(tex_bytes)
    gz_dir = tmp_path / "gz_extracted"
    files = extract_eprint_payload(gz_bytes, gz_dir, fallback_stem="2401_99999")
    assert len(files) == 1
    assert files[0].suffix == ".tex"

    # Reject raw PDF streams clearly
    with pytest.raises(ValueError, match="PDF"):
        extract_eprint_payload(b"%PDF-1.7 fake binary pdf", tmp_path / "pdf_out")


def test_tabular_multicolumn_algorithms_theorems_and_unresolved_refs() -> None:
    tex = r"""
    \documentclass{article}
    \newcommand{\lr}{\eta_{\text{max}}}
    \title{Structured Blocks Paper}
    \begin{document}
    \section{Training Setup}
    See missing Equation \eqref{eq:does_not_exist}.

    \begin{theorem}[Convergence Bound]\label{thm:conv}
    Under step size $\lr \le 10^{-3}$, iterates converge linearly.
    \end{theorem}

    \begin{algorithm}
    \caption{Projected Update}
    \label{alg:proj}
    \begin{algorithmic}[1]
    \Require Step rate $\lr$
    \FOR{$t = 1$ to $T$}
      \STATE $w_{t} \leftarrow w_{t-1} - \lr g_t$
    \ENDFOR
    \RETURN $w_T$
    \end{algorithmic}
    \end{algorithm}

    \begin{table}[h]
    \caption{Hyperparameter Configuration}
    \label{tab:hp}
    \begin{tabular}{lcc}
    \toprule
    \multicolumn{3}{c}{\textbf{Training Settings}} \\
    \midrule
    Parameter & Symbol & Value \\
    \midrule
    Learning Rate & $\lr$ & $3 \times 10^{-4}$ \\
    Dropout & $p$ & 10\% \\
    \bottomrule
    \end{tabular}
    \end{table}
    \end{document}
    """
    doc = parse_latex_text(tex)
    assert doc.unresolved_refs == ["eq:does_not_exist"]
    assert len(doc.theorems) == 1
    assert r"\eta_{\text{max}}" in doc.theorems[0].expanded_statement
    assert len(doc.algorithms) == 1
    assert any(r"\eta_{\text{max}}" in step for step in doc.algorithms[0].steps)
    assert len(doc.tables) == 1
    tbl = doc.tables[0]
    assert tbl.is_hyperparameter is True
    assert tbl.headers == ["Parameter", "Symbol", "Value"]
    assert r"$\eta_{\text{max}}$" in tbl.markdown
    assert "10%" in tbl.markdown
