"""Safe archive extractor, recursive LaTeX parser, tabular-to-GFM converter, and BibTeX mapper."""

from __future__ import annotations

import gzip
import io
import re
import tarfile
import tempfile
from pathlib import Path, PurePosixPath, PureWindowsPath

from tex2skill.macro_expander import (
    MAX_EXPANDED_CHARS,
    MAX_MACRO_EXPANSION_DEPTH,
    expand_macros,
    extract_macros,
    read_braced_group,
    read_bracket_group,
    skip_spaces,
)
from tex2skill.models import (
    AlgorithmBlock,
    BibEntry,
    EquationBlock,
    MacroDef,
    PaperDocument,
    SectionNode,
    TableBlock,
    TheoremBlock,
)

DEFAULT_MAX_ARCHIVE_FILES = 500
DEFAULT_MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
MAX_INCLUDE_DEPTH = 16

_VERBATIM_ENV_RE = re.compile(
    r"(\\begin\{(?:lstlisting|verbatim|minted)\}.*?\\end\{(?:lstlisting|verbatim|minted)\})",
    re.DOTALL,
)
_INPUT_CMD_RE = re.compile(r"\\(?P<cmd>input|include)\s*(?:\{(?P<braced>[^{}]+)\}|(?P<bare>[^\s%{}]+))")
_SECTION_RE = re.compile(
    r"\\(?P<level>section|subsection|subsubsection)\*?\s*(?:\[[^\]]*\]\s*)?\{",
)
_CITE_RE = re.compile(
    r"\\cite(?:p|t|alp|alt|author|year|num)?\*?\s*(?:\[[^\]]*\]\s*)*\{([^{}]+)\}"
)
_REF_RE = re.compile(r"\\(?:eq)?ref\{([^{}]+)\}")
_LABEL_RE = re.compile(r"\\label\{([^{}]+)\}")
_INLINE_MATH_RE = re.compile(r"\$([^$\n]+)\$")

_EQUATION_ENVS: tuple[str, ...] = (
    "equation",
    "equation*",
    "align",
    "align*",
    "gather",
    "gather*",
    "multline",
    "multline*",
    "eqnarray",
    "eqnarray*",
)
_THEOREM_ENVS: tuple[str, ...] = (
    "theorem",
    "lemma",
    "proposition",
    "assumption",
    "definition",
    "corollary",
    "remark",
)


class ArchiveSecurityError(ValueError):
    """Raised when an archive violates path-traversal, symlink, or decompression-bomb guards."""


def _validate_archive_member_path(member_name: str, dest_root: Path) -> Path:
    """Validate an archive member path against traversal, absolute roots, and drive letters."""
    cleaned = member_name.strip()
    if not cleaned or "\x00" in cleaned:
        raise ArchiveSecurityError("Archive contains empty or null-byte member name.")

    if cleaned.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", cleaned):
        raise ArchiveSecurityError(f"Archive contains disallowed absolute/drive path: {member_name!r}")

    posix_parts = PurePosixPath(cleaned).parts
    win_parts = PureWindowsPath(cleaned).parts
    if ".." in posix_parts or ".." in win_parts:
        raise ArchiveSecurityError(f"Archive contains path traversal segment '..': {member_name!r}")

    rel_parts = [p for p in posix_parts if p not in {"", "."}]
    if not rel_parts:
        return dest_root

    dest_resolved = dest_root.resolve()
    target = (dest_resolved / Path(*rel_parts)).resolve()
    if not target.is_relative_to(dest_resolved):
        raise ArchiveSecurityError(f"Archive member escapes destination directory: {member_name!r}")
    return target


def safe_extract_tar_bytes(
    raw_bytes: bytes,
    dest_dir: Path,
    *,
    max_files: int = DEFAULT_MAX_ARCHIVE_FILES,
    max_total_bytes: int = DEFAULT_MAX_ARCHIVE_BYTES,
) -> list[Path]:
    """Safely extract a tar/tar.gz byte buffer into dest_dir with strict traversal & bomb guards."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    total_written = 0
    file_count = 0

    try:
        with tarfile.open(fileobj=io.BytesIO(raw_bytes), mode="r:*") as tf:
            for member in tf.getmembers():
                target = _validate_archive_member_path(member.name, dest_dir)
                if (
                    member.issym()
                    or member.islnk()
                    or member.isdev()
                    or member.isfifo()
                    or member.ischr()
                    or member.isblk()
                ):
                    raise ArchiveSecurityError(
                        f"Archive contains disallowed link or special device entry: {member.name!r}"
                    )

                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue

                if not member.isfile():
                    raise ArchiveSecurityError(
                        f"Archive contains unsupported member type for {member.name!r}"
                    )

                file_count += 1
                if file_count > max_files:
                    raise ArchiveSecurityError(
                        f"Archive exceeds maximum file count limit ({max_files})."
                    )
                if member.size < 0 or (total_written + member.size) > max_total_bytes:
                    raise ArchiveSecurityError(
                        f"Archive exceeds maximum uncompressed byte limit ({max_total_bytes:,} bytes)."
                    )

                src_stream = tf.extractfile(member)
                if src_stream is None:
                    continue

                target.parent.mkdir(parents=True, exist_ok=True)
                with src_stream, target.open("wb") as out_f:
                    while True:
                        chunk = src_stream.read(65_536)
                        if not chunk:
                            break
                        total_written += len(chunk)
                        if total_written > max_total_bytes:
                            raise ArchiveSecurityError(
                                f"Archive stream exceeded byte budget ({max_total_bytes:,} bytes)."
                            )
                        out_f.write(chunk)
                extracted.append(target)
    except tarfile.TarError as exc:
        raise ArchiveSecurityError(f"Invalid or corrupted tar archive: {exc}") from exc

    return extracted


def safe_extract_archive(
    archive_path: Path,
    dest_dir: Path,
    *,
    max_files: int = DEFAULT_MAX_ARCHIVE_FILES,
    max_total_bytes: int = DEFAULT_MAX_ARCHIVE_BYTES,
) -> list[Path]:
    """Extract a .tar.gz / .tgz / .tar archive or single gzipped .tex stream safely into dest_dir."""
    if not archive_path.is_file():
        raise FileNotFoundError(f"Archive not found: {archive_path}")
    if archive_path.stat().st_size > max_total_bytes:
        raise ArchiveSecurityError(
            f"Compressed archive size exceeds maximum budget ({max_total_bytes:,} bytes)."
        )

    raw_bytes = archive_path.read_bytes()
    return extract_eprint_payload(
        raw_bytes,
        dest_dir,
        fallback_stem=archive_path.stem.replace(".tar", ""),
        max_files=max_files,
        max_total_bytes=max_total_bytes,
    )


def extract_eprint_payload(
    raw_bytes: bytes,
    dest_dir: Path,
    *,
    fallback_stem: str = "main",
    max_files: int = DEFAULT_MAX_ARCHIVE_FILES,
    max_total_bytes: int = DEFAULT_MAX_ARCHIVE_BYTES,
) -> list[Path]:
    """Extract either a tar/tar.gz bundle or a single gzipped/plain .tex payload (arXiv e-print format)."""
    dest_dir.mkdir(parents=True, exist_ok=True)

    # 1. Try tar archive first (handles .tar, .tar.gz, .tar.bz2, .tar.xz)
    is_tar = False
    try:
        with tarfile.open(fileobj=io.BytesIO(raw_bytes), mode="r:*") as probe:
            _ = probe.getmembers()
            is_tar = True
    except tarfile.TarError:
        is_tar = False

    if is_tar:
        return safe_extract_tar_bytes(
            raw_bytes,
            dest_dir,
            max_files=max_files,
            max_total_bytes=max_total_bytes,
        )

    # 2. Try single-file gzip stream (many single-file arXiv e-prints are raw gzipped .tex)
    if raw_bytes[:2] == b"\x1f\x8b":
        decompressed = bytearray()
        with gzip.GzipFile(fileobj=io.BytesIO(raw_bytes), mode="rb") as gz:
            while True:
                chunk = gz.read(65_536)
                if not chunk:
                    break
                decompressed.extend(chunk)
                if len(decompressed) > max_total_bytes:
                    raise ArchiveSecurityError(
                        f"Gzip payload exceeded maximum uncompressed limit ({max_total_bytes:,} bytes)."
                    )
        safe_stem = re.sub(r"[^A-Za-z0-9._-]", "_", fallback_stem).strip("._") or "main"
        if not safe_stem.endswith(".tex"):
            safe_stem = f"{safe_stem}.tex"
        out_path = _validate_archive_member_path(safe_stem, dest_dir)
        out_path.write_bytes(bytes(decompressed))
        return [out_path]

    # 3. Reject PDF-only e-prints with a clear actionable error
    if raw_bytes.startswith(b"%PDF-"):
        raise ValueError(
            "Payload is a compiled PDF rather than LaTeX source; tex2skill requires LaTeX e-print sources."
        )

    # 4. Plain UTF-8 .tex source payload
    text_sample = raw_bytes[:4096].decode("utf-8", errors="ignore")
    if "\\documentclass" in text_sample or "\\begin{document}" in text_sample:
        out_path = _validate_archive_member_path("main.tex", dest_dir)
        out_path.write_bytes(raw_bytes)
        return [out_path]

    raise ArchiveSecurityError("Unrecognized archive or LaTeX payload format.")


def strip_latex_comments(text: str) -> str:
    """Strip unescaped % LaTeX comments while preserving \\% and verbatim/lstlisting blocks."""
    parts = _VERBATIM_ENV_RE.split(text)
    cleaned_parts: list[str] = []

    for idx, part in enumerate(parts):
        # Odd segments are matched verbatim environments
        if idx % 2 == 1:
            cleaned_parts.append(part)
            continue

        out_lines: list[str] = []
        for line in part.splitlines(keepends=True):
            cut_at: int | None = None
            for pos, ch in enumerate(line):
                if ch == "%":
                    backslashes = 0
                    k = pos - 1
                    while k >= 0 and line[k] == "\\":
                        backslashes += 1
                        k -= 1
                    if backslashes % 2 == 0:
                        cut_at = pos
                        break
            if cut_at is None:
                out_lines.append(line)
            else:
                newline = "\n" if line.endswith("\n") else ""
                prefix = line[:cut_at]
                # Skip pure comment lines completely to avoid introducing blank paragraph breaks
                if prefix.strip() == "" and cut_at == 0:
                    continue
                out_lines.append(prefix.rstrip(" \t") + newline)
        cleaned_parts.append("".join(out_lines))

    return "".join(cleaned_parts)


def discover_main_tex(root_dir: Path) -> Path:
    """Auto-discover the primary LaTeX entrypoint inside root_dir."""
    tex_files = sorted(p for p in root_dir.rglob("*.tex") if p.is_file())
    if not tex_files:
        raise FileNotFoundError(f"No .tex files found inside {root_dir.name}")

    best_score = -1
    best_file = tex_files[0]
    preferred_stems = {"main", "paper", "ms", "article", "manuscript", "root"}

    for candidate in tex_files:
        raw = candidate.read_text(encoding="utf-8", errors="replace")
        stripped = strip_latex_comments(raw)
        score = 0
        if "\\documentclass" in stripped:
            score += 10
        if "\\begin{document}" in stripped:
            score += 10
        if "\\title" in stripped:
            score += 3
        if candidate.stem.lower() in preferred_stems:
            score += 2
        # Prefer shallower paths on ties
        depth_penalty = len(candidate.relative_to(root_dir).parts)
        effective = score * 10 - depth_penalty
        if effective > best_score:
            best_score = effective
            best_file = candidate

    return best_file


def inline_tex_includes(
    entry_tex: Path,
    root_dir: Path,
    *,
    _active_stack: frozenset[Path] | None = None,
    _depth: int = 0,
    _visited_order: list[str] | None = None,
) -> tuple[str, list[str]]:
    """Recursively inline \\input{...} and \\include{...} relative to entry_tex directory."""
    if _depth > MAX_INCLUDE_DEPTH:
        return ("", _visited_order or [])

    root_resolved = root_dir.resolve()
    entry_resolved = entry_tex.resolve()
    if not entry_resolved.is_relative_to(root_resolved):
        raise ArchiveSecurityError(
            f"LaTeX include escapes workspace root: {entry_tex.name!r}"
        )

    stack = _active_stack or frozenset()
    if entry_resolved in stack:
        return ("", _visited_order or [])

    visited = _visited_order if _visited_order is not None else []
    rel_label = entry_resolved.relative_to(root_resolved).as_posix()
    if rel_label not in visited:
        visited.append(rel_label)

    raw = entry_resolved.read_text(encoding="utf-8", errors="replace")
    stripped = strip_latex_comments(raw)
    next_stack = stack | {entry_resolved}

    def _replace_include(match: re.Match[str]) -> str:
        target_raw = (match.group("braced") or match.group("bare") or "").strip().strip("\"'")
        if not target_raw:
            return ""
        # Normalize forward/backward slashes safely across platforms
        norm_rel = target_raw.replace("\\", "/")
        candidates = [
            entry_resolved.parent / norm_rel,
            entry_resolved.parent / f"{norm_rel}.tex",
            root_resolved / norm_rel,
            root_resolved / f"{norm_rel}.tex",
        ]
        for cand in candidates:
            if cand.is_file():
                cand_resolved = cand.resolve()
                if not cand_resolved.is_relative_to(root_resolved):
                    raise ArchiveSecurityError(
                        f"Disallowed path-traversal in \\{match.group('cmd')}{{{target_raw}}}"
                    )
                inlined_text, _ = inline_tex_includes(
                    cand_resolved,
                    root_resolved,
                    _active_stack=next_stack,
                    _depth=_depth + 1,
                    _visited_order=visited,
                )
                return f"\n{inlined_text}\n"
        return match.group(0)

    merged = _INPUT_CMD_RE.sub(_replace_include, stripped)
    return (merged, visited)


def slugify(title: str) -> str:
    """Convert a paper title into a clean kebab-case Agent Skill identifier."""
    ascii_clean = re.sub(r"\\[A-Za-z@]+", " ", title)
    ascii_clean = re.sub(r"[{}~$^_]", " ", ascii_clean)
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_clean.lower()).strip("-")
    if not slug:
        return "compiled-paper-skill"
    # Keep skill names concise (<= 56 chars on word boundary)
    if len(slug) > 56:
        parts = slug[:56].rstrip("-").split("-")
        slug = "-".join(parts[:-1]) if len(parts) > 2 else slug[:56].rstrip("-")
    return slug or "compiled-paper-skill"


def _extract_command_arg(text: str, cmd: str) -> str:
    """Extract first balanced {...} argument of \\cmd (with optional [...]) from text."""
    pattern = re.compile(rf"\\{re.escape(cmd)}\*?\s*")
    for m in pattern.finditer(text):
        cursor = skip_spaces(text, m.end())
        opt = read_bracket_group(text, cursor)
        if opt is not None:
            _, cursor = opt
            cursor = skip_spaces(text, cursor)
        grp = read_braced_group(text, cursor)
        if grp is not None:
            return grp[0].strip()
    return ""


def _strip_subcommand_With_arg(text: str, cmd: str) -> str:
    """Remove all occurrences of \\cmd{...} (such as \\thanks{...}) from a snippet."""
    pattern = re.compile(rf"\\{re.escape(cmd)}\*?\s*")
    out: list[str] = []
    pos = 0
    while True:
        m = pattern.search(text, pos)
        if m is None:
            out.append(text[pos:])
            break
        cursor = skip_spaces(text, m.end())
        grp = read_braced_group(text, cursor)
        if grp is not None:
            out.append(text[pos : m.start()])
            pos = grp[1]
        else:
            out.append(text[pos : m.end()])
            pos = m.end()
    return "".join(out)


def clean_latex_inline(
    text: str,
    macros: dict[str, MacroDef] | None = None,
    eq_number_by_label: dict[str, int] | None = None,
) -> str:
    """Convert inline LaTeX markup into clean KaTeX-compatible Markdown prose."""
    if not text:
        return ""
    s = text

    # Expand macros inside inline $...$ math spans
    if macros:
        s = _INLINE_MATH_RE.sub(
            lambda m: f"${expand_macros(m.group(1), macros).strip()}$",
            s,
        )

    # Resolve equation cross-references
    if eq_number_by_label:
        def _resolve_eqref(m: re.Match[str]) -> str:
            lbl = m.group(1).strip()
            num = eq_number_by_label.get(lbl)
            if num is not None:
                return f"Eq. ({num})"
            return f"(`{lbl}`)"

        s = re.sub(r"\\eqref\{([^{}]+)\}", _resolve_eqref, s)
        s = re.sub(
            r"\\ref\{(eq:[^{}]+)\}",
            lambda m: (
                f"Eq. ({eq_number_by_label[m.group(1).strip()]})"
                if m.group(1).strip() in eq_number_by_label
                else f"`{m.group(1).strip()}`"
            ),
            s,
        )

    # Replace inline formatting commands outside math
    for cmd, wrapper in (
        ("textbf", "**"),
        ("textit", "*"),
        ("emph", "*"),
        ("texttt", "`"),
    ):
        s = _replace_inline_formatting(s, cmd, wrapper)

    # Clean citations into readable [key1, key2] tags
    s = _CITE_RE.sub(
        lambda m: "[" + ", ".join(k.strip() for k in m.group(1).split(",") if k.strip()) + "]",
        s,
    )
    s = re.sub(r"\\ref\{([^{}]+)\}", r"`\1`", s)
    s = _LABEL_RE.sub("", s)

    # Unescape common LaTeX punctuation outside math
    s = s.replace("\\%", "%").replace("\\&", "&").replace("\\$", "$")
    s = s.replace("``", '"').replace("''", '"').replace("~", " ")
    s = s.replace("---", "—").replace("--", "–")
    s = re.sub(r"\\(?:noindent|centering|small|footnotesize|scriptsize|large|Large)\b\s*", "", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _replace_inline_formatting(text: str, cmd: str, wrapper: str) -> str:
    """Replace \\cmd{inner} with wrapper + inner + wrapper using balanced brace parsing."""
    pattern = re.compile(rf"\\{re.escape(cmd)}\s*\{{")
    out: list[str] = []
    pos = 0
    while True:
        m = pattern.search(text, pos)
        if m is None:
            out.append(text[pos:])
            break
        brace_pos = m.end() - 1
        grp = read_braced_group(text, brace_pos)
        if grp is None:
            out.append(text[pos : m.end()])
            pos = m.end()
        else:
            inner, end_pos = grp
            out.append(text[pos : m.start()])
            out.append(f"{wrapper}{inner.strip()}{wrapper}")
            pos = end_pos
    return "".join(out)


def _parse_authors(raw_author: str) -> list[str]:
    if not raw_author:
        return []
    cleaned = raw_author
    for noisy_cmd in ("thanks", "affiliation", "affil", "inst", "email", "orcid", "footnote"):
        cleaned = _strip_subcommand_With_arg(cleaned, noisy_cmd)
    cleaned = re.sub(r"\$\^\{?[^{}$]*\}?\$", "", cleaned)
    cleaned = re.sub(r"\\textsuperscript\{[^{}]*\}", "", cleaned)
    parts = re.split(r"\\and\b|\\\\", cleaned)
    authors: list[str] = []
    for chunk in parts:
        for sub in chunk.split(","):
            name = clean_latex_inline(sub)
            name = re.sub(r"[{}]", "", name).strip(" *†‡§0123456789")
            # Filter institutional affiliation fragments
            low = name.lower()
            if (
                not name
                or "@" in name
                or any(
                    kw in low
                    for kw in (
                        "university",
                        "institute",
                        "department",
                        "laboratory",
                        "school of",
                        "college of",
                        "research",
                    )
                )
            ):
                continue
            if len(name) >= 2 and name not in authors:
                authors.append(name)
    return authors


def _extract_abstract(body: str, macros: dict[str, MacroDef]) -> str:
    m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", body, re.DOTALL)
    raw_abs = m.group(1).strip() if m else _extract_command_arg(body, "abstract")
    if not raw_abs:
        return ""
    cleaned = clean_latex_inline(raw_abs, macros=macros)
    return " ".join(cleaned.split())


def _build_section_map(body: str, macros: dict[str, MacroDef]) -> tuple[list[SectionNode], list[tuple[int, str]]]:
    """Extract hierarchical sections and return (SectionNode list, [(char_offset, section_title)])."""
    matches: list[tuple[int, int, str, str]] = []
    for m in _SECTION_RE.finditer(body):
        brace_pos = m.end() - 1
        grp = read_braced_group(body, brace_pos)
        if grp is None:
            continue
        raw_title, end_pos = grp
        clean_title = clean_latex_inline(raw_title, macros=macros)
        clean_title = re.sub(r"[{}]", "", clean_title).strip()
        matches.append((m.start(), end_pos, m.group("level"), clean_title))

    sections: list[SectionNode] = []
    offsets: list[tuple[int, str]] = []

    for idx, (start_pos, content_start, level, title) in enumerate(matches):
        content_end = matches[idx + 1][0] if (idx + 1) < len(matches) else len(body)
        chunk = body[content_start:content_end]
        m_lbl = _LABEL_RE.search(chunk[:180])
        label = m_lbl.group(1).strip() if m_lbl else ""

        # Strip heavy environments when building a concise section prose summary
        prose = re.sub(
            r"\\begin\{(?:equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?|table\*?|figure\*?|algorithm\*?|algorithmic|lstlisting|tabular\*?|tabularx)\}.*?\\end\{(?:equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?|table\*?|figure\*?|algorithm\*?|algorithmic|lstlisting|tabular\*?|tabularx)\}",
            " ",
            chunk,
            flags=re.DOTALL,
        )
        prose_clean = " ".join(clean_latex_inline(prose, macros=macros).split())
        summary = prose_clean[:280].rsplit(" ", 1)[0] + "..." if len(prose_clean) > 280 else prose_clean

        sections.append(
            SectionNode(
                level=level,
                title=title,
                label=label,
                summary=summary,
                content=chunk.strip(),
            )
        )
        offsets.append((start_pos, title))

    return (sections, offsets)


def _section_at_offset(offset: int, section_offsets: list[tuple[int, str]]) -> str:
    current = "Preamble / Overview"
    for sec_off, sec_title in section_offsets:
        if sec_off <= offset:
            current = sec_title
        else:
            break
    return current


def _extract_equations(
    body: str,
    macros: dict[str, MacroDef],
    section_offsets: list[tuple[int, str]],
    ref_counts: dict[str, int],
    max_macro_depth: int,
    max_expanded_chars: int,
) -> list[EquationBlock]:
    env_union = "|".join(re.escape(e) for e in _EQUATION_ENVS)
    pattern = re.compile(
        rf"\\begin\{{(?P<env>{env_union})\}}(?P<body>.*?)\\end\{{(?P=env)\}}"
        rf"|\\\[(?P<bracket_body>.*?)\\\]",
        re.DOTALL,
    )

    equations: list[EquationBlock] = []
    for m in pattern.finditer(body):
        env = m.group("env") or "displaymath"
        inner = (m.group("body") if m.group("env") else m.group("bracket_body")) or ""
        labels = [lbl.strip() for lbl in _LABEL_RE.findall(inner) if lbl.strip()]
        primary_label = labels[0] if labels else ""

        # Strip \label{...} and \nonumber for clean KaTeX rendering
        raw_math = _LABEL_RE.sub("", inner)
        raw_math = re.sub(r"\\(?:nonumber|notag)\b", "", raw_math).strip()
        if not raw_math:
            continue

        expanded_math = expand_macros(
            raw_math,
            macros,
            max_depth=max_macro_depth,
            max_expanded_chars=max_expanded_chars,
        ).strip()

        ref_total = sum(ref_counts.get(lbl, 0) for lbl in labels)
        sec_title = _section_at_offset(m.start(), section_offsets)
        equations.append(
            EquationBlock(
                index=len(equations) + 1,
                env=env,
                label=primary_label,
                raw_latex=raw_math,
                expanded_latex=expanded_math,
                section_title=sec_title,
                referenced_count=ref_total,
            )
        )
    return equations


def _parse_algorithmic_steps(raw_alg: str, macros: dict[str, MacroDef]) -> list[str]:
    """Convert LaTeX algorithmic / algpseudocode directives into structured readable steps."""
    # Remove outer \begin{algorithmic}[1] ... \end{algorithmic} wrapper if present
    m_inner = re.search(
        r"\\begin\{algorithmic\}(?:\[[^\]]*\])?(.*?)\\end\{algorithmic\}",
        raw_alg,
        re.DOTALL,
    )
    source = m_inner.group(1) if m_inner else raw_alg

    # Remove caption/label lines when parsing bare algorithm body
    source = _LABEL_RE.sub("", source)
    source = _strip_subcommand_With_arg(source, "caption")

    # Normalize inline comments \COMMENT{...} / \Comment{...}
    source = _replace_inline_formatting(source, "Comment", "// ")
    source = _replace_inline_formatting(source, "COMMENT", "// ")

    steps: list[str] = []
    indent = 0

    # Split either by explicit algorithmic tokens or newlines
    token_split = re.split(
        r"(?=\\(?:Require|Ensure|Input|Output|STATE|State|FOR|For|FORALL|ForAll|ENDFOR|EndFor|IF|If|ELSIF|ElsIf|ELSE|Else|ENDIF|EndIf|WHILE|While|ENDWHILE|EndWhile|REPEAT|Repeat|UNTIL|Until|RETURN|Return)\b)",
        source,
    )

    for raw_chunk in token_split:
        chunk = " ".join(raw_chunk.strip().split())
        if not chunk:
            continue

        low_cmd_m = re.match(r"\\([A-Za-z]+)\b\s*(.*)", chunk)
        if not low_cmd_m:
            cleaned_free = clean_latex_inline(chunk, macros=macros)
            if cleaned_free:
                steps.append(f"{'  ' * indent}{cleaned_free}")
            continue

        cmd = low_cmd_m.group(1)
        rest = low_cmd_m.group(2).strip()
        cmd_low = cmd.lower()

        if cmd_low in {"endfor", "endif", "endwhile"}:
            indent = max(0, indent - 1)
            continue

        if cmd_low in {"require", "input"}:
            steps.append(f"Input: {clean_latex_inline(rest, macros=macros)}")
        elif cmd_low in {"ensure", "output"}:
            steps.append(f"Output: {clean_latex_inline(rest, macros=macros)}")
        elif cmd_low in {"for", "forall"}:
            cond_grp = read_braced_group(rest, 0) if rest.startswith("{") else None
            cond = cond_grp[0] if cond_grp else rest
            steps.append(f"{'  ' * indent}for {clean_latex_inline(cond, macros=macros)} do")
            indent += 1
        elif cmd_low == "while":
            cond_grp = read_braced_group(rest, 0) if rest.startswith("{") else None
            cond = cond_grp[0] if cond_grp else rest
            steps.append(f"{'  ' * indent}while {clean_latex_inline(cond, macros=macros)} do")
            indent += 1
        elif cmd_low == "if":
            cond_grp = read_braced_group(rest, 0) if rest.startswith("{") else None
            cond = cond_grp[0] if cond_grp else rest
            steps.append(f"{'  ' * indent}if {clean_latex_inline(cond, macros=macros)} then")
            indent += 1
        elif cmd_low == "elsif":
            indent = max(0, indent - 1)
            cond_grp = read_braced_group(rest, 0) if rest.startswith("{") else None
            cond = cond_grp[0] if cond_grp else rest
            steps.append(f"{'  ' * indent}else if {clean_latex_inline(cond, macros=macros)} then")
            indent += 1
        elif cmd_low == "else":
            indent = max(0, indent - 1)
            steps.append(f"{'  ' * indent}else")
            indent += 1
        elif cmd_low == "repeat":
            steps.append(f"{'  ' * indent}repeat")
            indent += 1
        elif cmd_low == "until":
            indent = max(0, indent - 1)
            cond_grp = read_braced_group(rest, 0) if rest.startswith("{") else None
            cond = cond_grp[0] if cond_grp else rest
            steps.append(f"{'  ' * indent}until {clean_latex_inline(cond, macros=macros)}")
        elif cmd_low == "return":
            steps.append(f"{'  ' * indent}return {clean_latex_inline(rest, macros=macros)}")
        elif cmd_low == "state":
            steps.append(f"{'  ' * indent}{clean_latex_inline(rest, macros=macros)}")
        else:
            cleaned_line = clean_latex_inline(chunk, macros=macros)
            if cleaned_line:
                steps.append(f"{'  ' * indent}{cleaned_line}")

    return [s for s in steps if s.strip()]


def _extract_algorithms(
    body: str,
    macros: dict[str, MacroDef],
    section_offsets: list[tuple[int, str]],
) -> list[AlgorithmBlock]:
    algorithms: list[AlgorithmBlock] = []
    consumed_spans: list[tuple[int, int]] = []

    # 1. Outer \begin{algorithm}...\end{algorithm}
    for m in re.finditer(r"\\begin\{algorithm\*?\}(.*?)\\end\{algorithm\*?\}", body, re.DOTALL):
        consumed_spans.append((m.start(), m.end()))
        inner = m.group(1)
        raw_cap = _extract_command_arg(inner, "caption")
        title = clean_latex_inline(raw_cap, macros=macros) or f"Algorithm {len(algorithms) + 1}"
        m_lbl = _LABEL_RE.search(inner)
        label = m_lbl.group(1).strip() if m_lbl else ""
        steps = _parse_algorithmic_steps(inner, macros=macros)
        algorithms.append(
            AlgorithmBlock(
                index=len(algorithms) + 1,
                title=title,
                label=label,
                kind="algorithm",
                steps=steps,
                raw_code=inner.strip(),
                section_title=_section_at_offset(m.start(), section_offsets),
            )
        )

    # 2. Standalone \begin{algorithmic} not already inside \begin{algorithm}
    for m in re.finditer(r"\\begin\{algorithmic\}(?:\[[^\]]*\])?(.*?)\\end\{algorithmic\}", body, re.DOTALL):
        if any(s <= m.start() and m.end() <= e for s, e in consumed_spans):
            continue
        inner = m.group(0)
        steps = _parse_algorithmic_steps(inner, macros=macros)
        algorithms.append(
            AlgorithmBlock(
                index=len(algorithms) + 1,
                title=f"Algorithm {len(algorithms) + 1}",
                label="",
                kind="algorithmic",
                steps=steps,
                raw_code=inner.strip(),
                section_title=_section_at_offset(m.start(), section_offsets),
            )
        )

    # 3. Code listings \begin{lstlisting}...\end{lstlisting}
    for m in re.finditer(r"\\begin\{lstlisting\}(?:\[(?P<opts>[^\]]*)\])?(?P<code>.*?)\\end\{lstlisting\}", body, re.DOTALL):
        opts = m.group("opts") or ""
        code = (m.group("code") or "").strip("\r\n")
        cap_m = re.search(r"caption\s*=\s*(?:\{([^{}]*)\}|([^,\]]+))", opts)
        lbl_m = re.search(r"label\s*=\s*(?:\{([^{}]*)\}|([^,\]]+))", opts)
        caption = (cap_m.group(1) or cap_m.group(2) or "").strip() if cap_m else f"Listing {len(algorithms) + 1}"
        label = (lbl_m.group(1) or lbl_m.group(2) or "").strip() if lbl_m else ""
        steps = [line.rstrip() for line in code.splitlines() if line.strip()]
        algorithms.append(
            AlgorithmBlock(
                index=len(algorithms) + 1,
                title=clean_latex_inline(caption, macros=macros),
                label=label,
                kind="lstlisting",
                steps=steps,
                raw_code=code,
                section_title=_section_at_offset(m.start(), section_offsets),
            )
        )

    return algorithms


def _split_top_level(text: str, delimiter: str) -> list[str]:
    """Split LaTeX snippet by delimiter ('\\\\' or '&') only at brace depth 0."""
    items: list[str] = []
    buf: list[str] = []
    depth = 0
    i = 0
    n = len(text)
    dlen = len(delimiter)

    while i < n:
        if delimiter == "\\\\":
            # Respect nested aligned/cases environments inside cells
            if text.startswith("\\begin{", i):
                depth += 1
            elif text.startswith("\\end{", i) and depth > 0:
                depth -= 1

        ch = text[i]
        if ch == "{" and (i == 0 or text[i - 1] != "\\"):
            depth += 1
            buf.append(ch)
            i += 1
        elif ch == "}" and (i == 0 or text[i - 1] != "\\") and depth > 0:
            depth -= 1
            buf.append(ch)
            i += 1
        elif depth == 0 and text.startswith(delimiter, i):
            if delimiter == "&" and i > 0 and text[i - 1] == "\\":
                buf.append(ch)
                i += 1
                continue
            items.append("".join(buf))
            buf = []
            i += dlen
        else:
            buf.append(ch)
            i += 1

    items.append("".join(buf))
    return items


def _clean_table_cell(raw_cell: str, macros: dict[str, MacroDef]) -> list[str]:
    """Clean a single LaTeX tabular cell, expanding \\multicolumn{N}{align}{content} into N cells."""
    cell = raw_cell.strip()
    m_mc = re.match(r"\\multicolumn\s*\{\s*(\d+)\s*\}\s*", cell)
    if m_mc:
        span = max(1, min(int(m_mc.group(1)), 20))
        cursor = skip_spaces(cell, m_mc.end())
        align_grp = read_braced_group(cell, cursor)
        if align_grp is not None:
            _, cursor = align_grp
            cursor = skip_spaces(cell, cursor)
            content_grp = read_braced_group(cell, cursor)
            if content_grp is not None:
                cleaned = _format_cell_text(content_grp[0], macros)
                return [cleaned] + [""] * (span - 1)

    m_mr = re.match(r"\\multirow\s*(?:\[[^\]]*\]\s*)?\{[^{}]*\}\s*\{[^{}]*\}\s*", cell)
    if m_mr:
        grp = read_braced_group(cell, skip_spaces(cell, m_mr.end()))
        if grp is not None:
            cell = grp[0]

    return [_format_cell_text(cell, macros)]


def _format_cell_text(text: str, macros: dict[str, MacroDef]) -> str:
    cleaned = clean_latex_inline(text, macros=macros)
    # Unescape \_ outside math spans
    segments = cleaned.split("$")
    for idx in range(0, len(segments), 2):
        segments[idx] = segments[idx].replace("\\_", "_")
    merged = "$".join(segments)
    merged = merged.replace("|", "\\|")
    return " ".join(merged.split()).strip()


def _parse_tabular_body(tabular_src: str, macros: dict[str, MacroDef]) -> tuple[list[str], list[list[str]]]:
    """Parse inner body of \\begin{tabular}{cols} ... \\end{tabular} into (headers, rows)."""
    cursor = skip_spaces(tabular_src, 0)
    # Optional [pos] or {width} for tabular* / tabularx
    opt = read_bracket_group(tabular_src, cursor)
    if opt is not None:
        _, cursor = opt
        cursor = skip_spaces(tabular_src, cursor)

    first_grp = read_braced_group(tabular_src, cursor)
    if first_grp is not None:
        _, cursor = first_grp
        cursor = skip_spaces(tabular_src, cursor)
        # tabular* / tabularx have a second braced group {col_spec} after {width}
        if tabular_src[cursor : cursor + 1] == "{":
            second_grp = read_braced_group(tabular_src, cursor)
            if second_grp is not None:
                _, cursor = second_grp

    body = tabular_src[cursor:]
    raw_rows = _split_top_level(body, "\\\\")

    parsed_rows: list[list[str]] = []
    rule_re = re.compile(
        r"\\(?:toprule|midrule|bottomrule|hline|hlineB\{[^{}]*\}|cline\{[^{}]*\}|cmidrule(?:\([^)]*\))?\{[^{}]*\}|addlinespace(?:\[[^\]]*\])?)\s*"
    )

    for raw_row in raw_rows:
        row_text = raw_row.strip()
        # Strip optional row spacing like [2pt] right after \\
        if row_text.startswith("["):
            opt_sp = read_bracket_group(row_text, 0)
            if opt_sp is not None:
                row_text = row_text[opt_sp[1] :].strip()

        row_text = rule_re.sub(" ", row_text).strip()
        if not row_text:
            continue

        raw_cells = _split_top_level(row_text, "&")
        expanded_cells: list[str] = []
        for rc in raw_cells:
            expanded_cells.extend(_clean_table_cell(rc, macros))

        if any(c != "" for c in expanded_cells):
            parsed_rows.append(expanded_cells)

    if not parsed_rows:
        return ([], [])

    col_count = max(len(r) for r in parsed_rows)
    normalized = [r + [""] * (col_count - len(r)) for r in parsed_rows]

    # If row 0 is a full-width \multicolumn title banner and row 1 has real multi-column headers,
    # promote row 1 to the GFM header row so column names are preserved cleanly.
    if (
        len(normalized) >= 2
        and col_count >= 2
        and sum(1 for c in normalized[0] if c) == 1
        and sum(1 for c in normalized[1] if c) >= 2
    ):
        normalized = normalized[1:]

    headers = [h if h else f"Col {idx + 1}" for idx, h in enumerate(normalized[0])]
    return (headers, normalized[1:])


def _render_gfm_table(headers: list[str], rows: list[list[str]]) -> str:
    if not headers:
        return ""
    header_line = "| " + " | ".join(headers) + " |"
    sep_line = "| " + " | ".join("---" for _ in headers) + " |"
    body_lines = [
        "| " + " | ".join(row[: len(headers)] + [""] * max(0, len(headers) - len(row))) + " |"
        for row in rows
    ]
    return "\n".join([header_line, sep_line, *body_lines])


def _classify_table(caption: str, headers: list[str], rows: list[list[str]]) -> tuple[bool, bool]:
    blob = " ".join([caption, *headers, *(c for r in rows[:8] for c in r)]).lower()
    is_hyper = any(
        kw in blob
        for kw in (
            "hyperparameter",
            "learning rate",
            "batch size",
            "optimizer",
            "weight decay",
            "warmup",
            "horizon",
            "training setup",
            "configuration",
            "schedule",
        )
    )
    is_ablation = any(
        kw in blob
        for kw in (
            "ablation",
            "w/o ",
            "without ",
            "variant",
            "component analysis",
            "baseline vs",
        )
    )
    return (is_hyper, is_ablation)


def _extract_tables(
    body: str,
    macros: dict[str, MacroDef],
    section_offsets: list[tuple[int, str]],
) -> list[TableBlock]:
    tables: list[TableBlock] = []
    consumed_spans: list[tuple[int, int]] = []
    tabular_re = re.compile(
        r"\\begin\{(?P<tenv>tabularx|tabular\*|tabular)\}(?P<tbody_inner>.*?)\\end\{(?P=tenv)\}",
        re.DOTALL,
    )

    # 1. Floating \begin{table} / \begin{table*}
    for m in re.finditer(r"\\begin\{table\*?\}(?:\[[^\]]*\])?(.*?)\\end\{table\*?\}", body, re.DOTALL):
        consumed_spans.append((m.start(), m.end()))
        outer = m.group(1)
        caption = clean_latex_inline(_extract_command_arg(outer, "caption"), macros=macros)
        m_lbl = _LABEL_RE.search(outer)
        label = m_lbl.group(1).strip() if m_lbl else ""

        for t_idx, tm in enumerate(tabular_re.finditer(outer)):
            headers, rows = _parse_tabular_body(tm.group("tbody_inner"), macros=macros)
            if not headers:
                continue
            md = _render_gfm_table(headers, rows)
            eff_cap = caption if t_idx == 0 else f"{caption} (Part {t_idx + 1})"
            if not eff_cap:
                eff_cap = f"Table {len(tables) + 1}"
            is_hyper, is_ablation = _classify_table(eff_cap, headers, rows)
            tables.append(
                TableBlock(
                    index=len(tables) + 1,
                    caption=eff_cap,
                    label=label if t_idx == 0 else "",
                    headers=headers,
                    rows=rows,
                    markdown=md,
                    is_hyperparameter=is_hyper,
                    is_ablation=is_ablation,
                    section_title=_section_at_offset(m.start(), section_offsets),
                )
            )

    # 2. Standalone tabular blocks outside floating \begin{table}
    for tm in tabular_re.finditer(body):
        if any(s <= tm.start() and tm.end() <= e for s, e in consumed_spans):
            continue
        headers, rows = _parse_tabular_body(tm.group("tbody_inner"), macros=macros)
        if not headers:
            continue
        md = _render_gfm_table(headers, rows)
        eff_cap = f"Table {len(tables) + 1}"
        is_hyper, is_ablation = _classify_table(eff_cap, headers, rows)
        tables.append(
            TableBlock(
                index=len(tables) + 1,
                caption=eff_cap,
                label="",
                headers=headers,
                rows=rows,
                markdown=md,
                is_hyperparameter=is_hyper,
                is_ablation=is_ablation,
                section_title=_section_at_offset(tm.start(), section_offsets),
            )
        )

    return tables


def _extract_theorems(
    body: str,
    macros: dict[str, MacroDef],
    section_offsets: list[tuple[int, str]],
    eq_number_by_label: dict[str, int],
) -> list[TheoremBlock]:
    env_union = "|".join(_THEOREM_ENVS)
    pattern = re.compile(
        rf"\\begin\{{(?P<kind>{env_union})\}}(?P<rest>.*?)\\end\{{(?P=kind)\}}",
        re.DOTALL,
    )
    theorems: list[TheoremBlock] = []

    for m in pattern.finditer(body):
        kind = m.group("kind")
        rest = m.group("rest").lstrip()
        title = ""
        if rest.startswith("["):
            opt = read_bracket_group(rest, 0)
            if opt is not None:
                title = clean_latex_inline(opt[0], macros=macros)
                rest = rest[opt[1] :]

        m_lbl = _LABEL_RE.search(rest)
        label = m_lbl.group(1).strip() if m_lbl else ""
        raw_stmt = _LABEL_RE.sub("", rest).strip()
        expanded_stmt = clean_latex_inline(
            expand_macros(raw_stmt, macros),
            macros=macros,
            eq_number_by_label=eq_number_by_label,
        )
        theorems.append(
            TheoremBlock(
                index=len(theorems) + 1,
                kind=kind,
                title=title or f"{kind.capitalize()} {len(theorems) + 1}",
                label=label,
                statement=raw_stmt,
                expanded_statement=" ".join(expanded_stmt.split()),
                section_title=_section_at_offset(m.start(), section_offsets),
            )
        )

    return theorems


def parse_bibtex_text(bib_text: str, cite_counts: dict[str, int] | None = None) -> list[BibEntry]:
    """Parse BibTeX entries (@article, @inproceedings, etc.) with nested brace/quote values."""
    entries: list[BibEntry] = []
    counts = cite_counts or {}
    head_re = re.compile(r"@([A-Za-z]+)\s*\{\s*([^,\s{}]+)\s*,")
    pos = 0
    n = len(bib_text)

    while pos < n:
        m = head_re.search(bib_text, pos)
        if m is None:
            break
        entry_type = m.group(1).lower()
        if entry_type in {"comment", "preamble", "string"}:
            pos = m.end()
            continue

        key = m.group(2).strip()
        brace_start = bib_text.find("{", m.start())
        grp = read_braced_group(bib_text, brace_start)
        if grp is None:
            pos = m.end()
            continue

        entry_inner, end_pos = grp
        pos = end_pos
        comma_idx = entry_inner.find(",")
        fields_blob = entry_inner[comma_idx + 1 :] if comma_idx != -1 else ""
        fields = _parse_bib_fields(fields_blob)

        title = re.sub(r"[{}]", "", clean_latex_inline(fields.get("title", "")))
        authors = re.sub(r"[{}]", "", clean_latex_inline(fields.get("author", "")))
        year = re.sub(r"[^0-9]", "", fields.get("year", ""))[:4]
        venue = re.sub(
            r"[{}]",
            "",
            clean_latex_inline(
                fields.get("booktitle")
                or fields.get("journal")
                or fields.get("archiveprefix")
                or ""
            ),
        )
        entries.append(
            BibEntry(
                key=key,
                entry_type=entry_type,
                title=title or key,
                authors=authors,
                year=year,
                venue=venue,
                cited_count=counts.get(key, 0),
            )
        )

    return entries


def _parse_bib_fields(fields_blob: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    field_re = re.compile(r"([A-Za-z0-9_:-]+)\s*=\s*")
    pos = 0
    n = len(fields_blob)

    while pos < n:
        m = field_re.search(fields_blob, pos)
        if m is None:
            break
        fname = m.group(1).lower()
        cursor = skip_spaces(fields_blob, m.end())
        if cursor >= n:
            break

        if fields_blob[cursor] == "{":
            grp = read_braced_group(fields_blob, cursor)
            if grp is None:
                break
            val, pos = grp
        elif fields_blob[cursor] == '"':
            end_q = cursor + 1
            while end_q < n:
                if fields_blob[end_q] == '"' and fields_blob[end_q - 1] != "\\":
                    break
                end_q += 1
            val = fields_blob[cursor + 1 : end_q]
            pos = end_q + 1
        else:
            end_tok = fields_blob.find(",", cursor)
            if end_tok == -1:
                end_tok = n
            val = fields_blob[cursor:end_tok].strip()
            pos = end_tok + 1

        fields[fname] = " ".join(val.split())
    return fields


def parse_latex_text(
    latex_source: str,
    *,
    bib_source: str = "",
    entrypoint_name: str = "main.tex",
    source_files: list[str] | None = None,
    raw_char_override: int | None = None,
    max_macro_depth: int = MAX_MACRO_EXPANSION_DEPTH,
    max_expanded_chars: int = MAX_EXPANDED_CHARS,
) -> PaperDocument:
    """Parse an in-memory LaTeX document string (and optional BibTeX string) into a PaperDocument IR."""
    # Also extract inline \begin{filecontents*}{*.bib} if embedded inside the manuscript
    inline_bibs: list[str] = []
    for fm in re.finditer(
        r"\\begin\{filecontents\*?\}\{[^{}]*\.bib\}(.*?)\\end\{filecontents\*?\}",
        latex_source,
        re.DOTALL,
    ):
        inline_bibs.append(fm.group(1))
    combined_bib = "\n".join([bib_source, *inline_bibs]).strip()

    stripped = strip_latex_comments(latex_source)
    macros, without_macro_defs = extract_macros(stripped)

    # Split preamble and document body if \begin{document} exists
    doc_start = without_macro_defs.find("\\begin{document}")
    doc_end = without_macro_defs.rfind("\\end{document}")
    if doc_start != -1:
        body = without_macro_defs[
            doc_start + len("\\begin{document}") : (doc_end if doc_end != -1 else len(without_macro_defs))
        ]
    else:
        body = without_macro_defs

    raw_title = _extract_command_arg(without_macro_defs, "title")
    title = re.sub(r"[{}]", "", clean_latex_inline(raw_title, macros=macros)).replace("\\\\", " ")
    title = " ".join(title.split()) or "Untitled LaTeX Manuscript"

    raw_author = _extract_command_arg(without_macro_defs, "author")
    authors = _parse_authors(raw_author)
    abstract = _extract_abstract(without_macro_defs, macros=macros)

    # Collect all defined \label{...} and all referenced \ref{...}/\eqref{...}
    defined_labels = {lbl.strip() for lbl in _LABEL_RE.findall(body) if lbl.strip()}
    ref_counts: dict[str, int] = {}
    for rm in _REF_RE.finditer(body):
        rk = rm.group(1).strip()
        if rk:
            ref_counts[rk] = ref_counts.get(rk, 0) + 1

    unresolved_refs = sorted(rk for rk in ref_counts if rk not in defined_labels)

    # Collect citation keys in order of appearance
    cite_counts: dict[str, int] = {}
    cite_order: list[str] = []
    for cm in _CITE_RE.finditer(body):
        for raw_key in cm.group(1).split(","):
            ck = raw_key.strip()
            if not ck:
                continue
            if ck not in cite_counts:
                cite_order.append(ck)
                cite_counts[ck] = 0
            cite_counts[ck] += 1

    sections, section_offsets = _build_section_map(body, macros=macros)
    equations = _extract_equations(
        body,
        macros=macros,
        section_offsets=section_offsets,
        ref_counts=ref_counts,
        max_macro_depth=max_macro_depth,
        max_expanded_chars=max_expanded_chars,
    )
    eq_number_by_label = {eq.label: eq.index for eq in equations if eq.label}

    # Resolve \eqref cross-references inside section summaries now that equation indices are known
    for sec in sections:
        if sec.summary:
            sec.summary = clean_latex_inline(
                sec.summary,
                macros=macros,
                eq_number_by_label=eq_number_by_label,
            )

    algorithms = _extract_algorithms(body, macros=macros, section_offsets=section_offsets)
    tables = _extract_tables(body, macros=macros, section_offsets=section_offsets)
    theorems = _extract_theorems(
        body,
        macros=macros,
        section_offsets=section_offsets,
        eq_number_by_label=eq_number_by_label,
    )
    citations = parse_bibtex_text(combined_bib, cite_counts=cite_counts) if combined_bib else []

    raw_total_chars = (
        raw_char_override
        if raw_char_override is not None
        else (len(latex_source) + len(combined_bib))
    )
    preview = latex_source.strip()[:2400]

    return PaperDocument(
        title=title,
        slug=slugify(title),
        authors=authors,
        abstract=abstract,
        entrypoint_name=entrypoint_name,
        source_files=list(source_files or [entrypoint_name]),
        macros=macros,
        sections=sections,
        equations=equations,
        algorithms=algorithms,
        tables=tables,
        theorems=theorems,
        citations=citations,
        cite_keys_used=cite_order,
        unresolved_refs=unresolved_refs,
        raw_char_count=raw_total_chars,
        raw_source_preview=preview,
    )


def parse_latex_source(
    source_path: Path,
    *,
    max_macro_depth: int = MAX_MACRO_EXPANSION_DEPTH,
    max_expanded_chars: int = MAX_EXPANDED_CHARS,
    max_archive_files: int = DEFAULT_MAX_ARCHIVE_FILES,
    max_archive_bytes: int = DEFAULT_MAX_ARCHIVE_BYTES,
) -> PaperDocument:
    """Parse a single .tex file, a multi-file LaTeX directory, or a .tar.gz / .gz archive."""
    if not source_path.exists():
        raise FileNotFoundError(f"LaTeX source path does not exist: {source_path}")

    # Case 1: Archive (.tar.gz, .tgz, .tar, .gz)
    lower_name = source_path.name.lower()
    if source_path.is_file() and lower_name.endswith((".tar.gz", ".tgz", ".tar", ".tar.bz2", ".tar.xz", ".gz")):
        with tempfile.TemporaryDirectory(prefix="tex2skill_extract_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            safe_extract_archive(
                source_path,
                tmp_path,
                max_files=max_archive_files,
                max_total_bytes=max_archive_bytes,
            )
            return _parse_directory_tree(
                tmp_path,
                max_macro_depth=max_macro_depth,
                max_expanded_chars=max_expanded_chars,
            )

    # Case 2: Single .tex file
    if source_path.is_file():
        root_dir = source_path.parent
        merged_tex, visited = inline_tex_includes(source_path, root_dir)
        bib_files = sorted(root_dir.glob("*.bib"))
        bib_blob = "\n\n".join(bf.read_text(encoding="utf-8", errors="replace") for bf in bib_files)
        raw_chars = sum(
            (root_dir / rel).stat().st_size for rel in visited if (root_dir / rel).is_file()
        ) + len(bib_blob)
        source_list = visited + [bf.name for bf in bib_files if bf.name not in visited]
        return parse_latex_text(
            merged_tex,
            bib_source=bib_blob,
            entrypoint_name=source_path.name,
            source_files=source_list,
            raw_char_override=raw_chars,
            max_macro_depth=max_macro_depth,
            max_expanded_chars=max_expanded_chars,
        )

    # Case 3: Multi-file LaTeX directory
    return _parse_directory_tree(
        source_path,
        max_macro_depth=max_macro_depth,
        max_expanded_chars=max_expanded_chars,
    )


def _parse_directory_tree(
    root_dir: Path,
    *,
    max_macro_depth: int,
    max_expanded_chars: int,
) -> PaperDocument:
    entry = discover_main_tex(root_dir)
    merged_tex, visited = inline_tex_includes(entry, root_dir)
    bib_files = sorted(p for p in root_dir.rglob("*.bib") if p.is_file())
    bib_blob = "\n\n".join(bf.read_text(encoding="utf-8", errors="replace") for bf in bib_files)

    all_tex_and_bib = [
        p for p in root_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".tex", ".bib", ".sty"}
    ]
    raw_total_chars = sum(
        len(p.read_text(encoding="utf-8", errors="replace")) for p in all_tex_and_bib
    )
    bib_rels = [bf.relative_to(root_dir).as_posix() for bf in bib_files]
    source_files = visited + [b for b in bib_rels if b not in visited]

    return parse_latex_text(
        merged_tex,
        bib_source=bib_blob,
        entrypoint_name=entry.relative_to(root_dir).as_posix(),
        source_files=source_files,
        raw_char_override=max(raw_total_chars, len(merged_tex) + len(bib_blob)),
        max_macro_depth=max_macro_depth,
        max_expanded_chars=max_expanded_chars,
    )
