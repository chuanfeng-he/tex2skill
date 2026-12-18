"""Deterministic LaTeX math macro parser and bounded expander (\\newcommand, \\def, \\DeclareMathOperator)."""

from __future__ import annotations

import re

from tex2skill.models import MacroDef

MAX_MACRO_EXPANSION_DEPTH = 24
MAX_EXPANDED_CHARS = 250_000

_NEWCOMMAND_HEAD_RE = re.compile(
    r"\\(?P<kind>newcommand|renewcommand|providecommand)\*?\s*",
)
_DECLAREMATHOP_HEAD_RE = re.compile(
    r"\\DeclareMathOperator(?P<star>\*?)\s*",
)
_DEF_HEAD_RE = re.compile(
    r"\\(?:e|g|x)?def\s*\\(?P<name>[A-Za-z@]+)",
)
_CONTROL_WORD_RE = re.compile(r"\\([A-Za-z@]+)(?![A-Za-z@])")


class MacroSecurityError(ValueError):
    """Raised when macro expansion exceeds bounded recursion depth or output size limits."""


def skip_spaces(text: str, pos: int) -> int:
    """Advance pos past ASCII whitespace."""
    n = len(text)
    while pos < n and text[pos] in " \t\r\n":
        pos += 1
    return pos


def _is_escaped(text: str, index: int) -> bool:
    """Return True if character at index is escaped by an odd number of backslashes."""
    backslashes = 0
    cursor = index - 1
    while cursor >= 0 and text[cursor] == "\\":
        backslashes += 1
        cursor -= 1
    return (backslashes % 2) == 1


def read_braced_group(text: str, pos: int) -> tuple[str, int] | None:
    """Read a balanced {...} group starting at pos, returning (inner_text, next_pos)."""
    n = len(text)
    if pos >= n or text[pos] != "{" or _is_escaped(text, pos):
        return None
    depth = 1
    idx = pos + 1
    while idx < n and depth > 0:
        ch = text[idx]
        if ch == "{" and not _is_escaped(text, idx):
            depth += 1
        elif ch == "}" and not _is_escaped(text, idx):
            depth -= 1
            if depth == 0:
                return (text[pos + 1 : idx], idx + 1)
        idx += 1
    return None


def read_bracket_group(text: str, pos: int) -> tuple[str, int] | None:
    """Read an optional [...] group starting at pos, respecting nested {...} groups."""
    n = len(text)
    if pos >= n or text[pos] != "[" or _is_escaped(text, pos):
        return None
    brace_depth = 0
    bracket_depth = 1
    idx = pos + 1
    while idx < n and bracket_depth > 0:
        ch = text[idx]
        if not _is_escaped(text, idx):
            if ch == "{":
                brace_depth += 1
            elif ch == "}" and brace_depth > 0:
                brace_depth -= 1
            elif ch == "[" and brace_depth == 0:
                bracket_depth += 1
            elif ch == "]" and brace_depth == 0:
                bracket_depth -= 1
                if bracket_depth == 0:
                    return (text[pos + 1 : idx], idx + 1)
        idx += 1
    return None


def read_macro_name_token(text: str, pos: int) -> tuple[str, int] | None:
    """Read either {\\foo} or \\foo starting at pos, returning ('foo', next_pos)."""
    pos = skip_spaces(text, pos)
    if pos >= len(text):
        return None
    if text[pos] == "{":
        grp = read_braced_group(text, pos)
        if grp is None:
            return None
        inner, next_pos = grp
        inner = inner.strip()
        if inner.startswith("\\") and len(inner) > 1 and inner[1:].replace("@", "a").isalpha():
            return (inner[1:], next_pos)
        return None
    if text[pos] == "\\":
        m = re.match(r"\\([A-Za-z@]+)", text[pos:])
        if m:
            return (m.group(1), pos + m.end())
    return None


def read_latex_argument(text: str, pos: int) -> tuple[str, int] | None:
    """Read a mandatory TeX macro argument: either {...}, a control sequence \\cmd, or single char."""
    pos = skip_spaces(text, pos)
    n = len(text)
    if pos >= n:
        return None
    if text[pos] == "{":
        return read_braced_group(text, pos)
    if text[pos] == "\\":
        m = re.match(r"\\(?:[A-Za-z@]+|.)", text[pos:])
        if m:
            return (m.group(0), pos + m.end())
    return (text[pos], pos + 1)


# Core standard math commands that should never be overridden by accidental \providecommand
_PROTECTED_PRIMITIVES: frozenset[str] = frozenset(
    {
        "begin",
        "end",
        "frac",
        "sqrt",
        "sum",
        "prod",
        "int",
        "left",
        "right",
        "text",
        " mathbf",
        "mathbf",
        "mathcal",
        "mathbb",
        "mathrm",
        "operatorname",
        "label",
        "ref",
        "eqref",
        "cite",
        "section",
        "subsection",
        "caption",
    }
)


def extract_macros(latex_text: str) -> tuple[dict[str, MacroDef], str]:
    """Extract custom \\newcommand, \\def, and \\DeclareMathOperator definitions and return cleaned text.

    Returns (macros_by_name, text_without_macro_declarations).
    """
    macros: dict[str, MacroDef] = {}
    cleaned_chunks: list[str] = []
    pos = 0
    n = len(latex_text)

    while pos < n:
        idx = latex_text.find("\\", pos)
        if idx == -1:
            cleaned_chunks.append(latex_text[pos:])
            break

        if _is_escaped(latex_text, idx):
            cleaned_chunks.append(latex_text[pos : idx + 1])
            pos = idx + 1
            continue

        # 1. Check \newcommand / \renewcommand / \providecommand
        m_nc = _NEWCOMMAND_HEAD_RE.match(latex_text, idx)
        if m_nc:
            kind = m_nc.group("kind")
            cursor = m_nc.end()
            tok = read_macro_name_token(latex_text, cursor)
            if tok is not None:
                name, cursor = tok
                cursor = skip_spaces(latex_text, cursor)
                num_args = 0
                default_arg: str | None = None
                opt_n = read_bracket_group(latex_text, cursor)
                if opt_n is not None:
                    raw_n, cursor = opt_n
                    raw_n_clean = raw_n.strip()
                    if raw_n_clean.isdigit():
                        num_args = int(raw_n_clean)
                        cursor = skip_spaces(latex_text, cursor)
                        opt_def = read_bracket_group(latex_text, cursor)
                        if opt_def is not None:
                            default_arg, cursor = opt_def
                    else:
                        tok = None
                if tok is not None:
                    cursor = skip_spaces(latex_text, cursor)
                    body_grp = read_braced_group(latex_text, cursor)
                    if body_grp is not None:
                        body, end_pos = body_grp
                        cleaned_chunks.append(latex_text[pos:idx])
                        if name not in _PROTECTED_PRIMITIVES and (
                            kind != "providecommand" or name not in macros
                        ):
                            macros[name] = MacroDef(
                                name=name,
                                num_args=min(max(num_args, 0), 9),
                                body=body.strip(),
                                default_arg=default_arg,
                                source_kind=kind,
                            )
                        pos = end_pos
                        continue

        # 2. Check \DeclareMathOperator / \DeclareMathOperator*
        m_op = _DECLAREMATHOP_HEAD_RE.match(latex_text, idx)
        if m_op:
            star = m_op.group("star")
            cursor = m_op.end()
            tok = read_macro_name_token(latex_text, cursor)
            if tok is not None:
                name, cursor = tok
                cursor = skip_spaces(latex_text, cursor)
                body_grp = read_braced_group(latex_text, cursor)
                if body_grp is not None:
                    op_body, end_pos = body_grp
                    cleaned_chunks.append(latex_text[pos:idx])
                    if name not in _PROTECTED_PRIMITIVES:
                        op_cmd = "\\operatorname*" if star == "*" else "\\operatorname"
                        macros[name] = MacroDef(
                            name=name,
                            num_args=0,
                            body=f"{op_cmd}{{{op_body.strip()}}}",
                            default_arg=None,
                            source_kind="DeclareMathOperator*" if star == "*" else "DeclareMathOperator",
                        )
                    pos = end_pos
                    continue

        # 3. Check \def\name#1#2{body}
        m_def = _DEF_HEAD_RE.match(latex_text, idx)
        if m_def:
            name = m_def.group("name")
            cursor = m_def.end()
            # Parse parameter template like #1#2 before opening brace
            param_spec_end = latex_text.find("{", cursor)
            if param_spec_end != -1 and (param_spec_end - cursor) <= 32:
                param_spec = latex_text[cursor:param_spec_end]
                # Only accept clean positional parameter templates (#1, #1#2, or empty whitespace)
                if "\n\n" not in param_spec and re.fullmatch(r"[\s#1-9]*", param_spec):
                    param_nums = [int(d) for d in re.findall(r"#([1-9])", param_spec)]
                    expected = list(range(1, len(param_nums) + 1))
                    if param_nums == expected:
                        body_grp = read_braced_group(latex_text, param_spec_end)
                        if body_grp is not None:
                            body, end_pos = body_grp
                            cleaned_chunks.append(latex_text[pos:idx])
                            if name not in _PROTECTED_PRIMITIVES:
                                macros[name] = MacroDef(
                                    name=name,
                                    num_args=len(param_nums),
                                    body=body.strip(),
                                    default_arg=None,
                                    source_kind="def",
                                )
                            pos = end_pos
                            continue

        cleaned_chunks.append(latex_text[pos : idx + 1])
        pos = idx + 1

    return (macros, "".join(cleaned_chunks))


def _substitute_params(body: str, args: list[str]) -> str:
    """Single-pass substitution of #1..#9 without re-scanning substituted argument values."""

    def _repl(match: re.Match[str]) -> str:
        token = match.group(0)
        if token == "##":
            return "#"
        idx = int(token[1]) - 1
        if 0 <= idx < len(args):
            return args[idx]
        return token

    return re.sub(r"##|#[1-9]", _repl, body)


def _expand_once(text: str, macros: dict[str, MacroDef], max_expanded_chars: int) -> tuple[str, bool]:
    """Perform a single left-to-right macro expansion pass."""
    if not macros or "\\" not in text:
        return (text, False)

    out: list[str] = []
    out_len = 0
    changed = False
    pos = 0
    n = len(text)

    for match in _CONTROL_WORD_RE.finditer(text):
        start = match.start()
        if start < pos:
            continue
        if _is_escaped(text, start):
            continue

        name = match.group(1)
        macro = macros.get(name)
        if macro is None:
            continue

        cursor = match.end()
        args: list[str] = []
        aborted = False

        if macro.num_args == 0:
            # Consume explicit empty disambiguator braces \macro{}
            if cursor + 1 < n and text[cursor : cursor + 2] == "{}":
                cursor += 2
            replacement = macro.body
        else:
            remaining = macro.num_args
            if macro.default_arg is not None:
                peek = skip_spaces(text, cursor)
                opt_grp = read_bracket_group(text, peek)
                if opt_grp is not None:
                    opt_val, cursor = opt_grp
                    args.append(opt_val)
                else:
                    args.append(macro.default_arg)
                remaining -= 1

            for _ in range(remaining):
                arg_res = read_latex_argument(text, cursor)
                if arg_res is None:
                    aborted = True
                    break
                arg_val, cursor = arg_res
                args.append(arg_val)

            if aborted:
                continue
            replacement = _substitute_params(macro.body, args)

        # Preserve control-word token boundary if replacement ends in \<letters> and next char is a letter
        if (
            replacement
            and cursor < n
            and text[cursor].isalpha()
            and re.search(r"\\[A-Za-z@]+$", replacement) is not None
        ):
            replacement = replacement + " "

        prefix = text[pos:start]
        out.append(prefix)
        out.append(replacement)
        out_len += len(prefix) + len(replacement)
        if out_len > max_expanded_chars:
            raise MacroSecurityError(
                f"Macro expansion exceeded maximum output budget ({max_expanded_chars:,} chars); "
                "possible exponential LaTeX macro bomb."
            )
        pos = cursor
        changed = True

    if not changed:
        return (text, False)

    tail = text[pos:]
    out_len += len(tail)
    if out_len > max_expanded_chars:
        raise MacroSecurityError(
            f"Macro expansion exceeded maximum output budget ({max_expanded_chars:,} chars)."
        )
    out.append(tail)
    return ("".join(out), True)


def expand_macros(
    text: str,
    macros: dict[str, MacroDef],
    *,
    max_depth: int = MAX_MACRO_EXPANSION_DEPTH,
    max_expanded_chars: int = MAX_EXPANDED_CHARS,
    strict: bool = False,
) -> str:
    """Deterministically expand custom LaTeX macros with bounded recursion depth and bomb protection.

    Args:
        text: Input LaTeX fragment or equation.
        macros: Mapping of macro name (without leading backslash) to MacroDef.
        max_depth: Maximum iterative expansion passes (guards against self/mutual recursion cycles).
        max_expanded_chars: Maximum expanded character length (guards against Billion-Laughs bombs).
        strict: If True, raise MacroSecurityError when expansion fails to converge within max_depth.
    """
    if not text or not macros:
        return text
    if len(text) > max_expanded_chars:
        raise MacroSecurityError(
            f"Input text ({len(text):,} chars) exceeds max_expanded_chars ({max_expanded_chars:,})."
        )

    current = text
    for _ in range(max_depth):
        current, changed = _expand_once(current, macros, max_expanded_chars=max_expanded_chars)
        if not changed:
            return current

    if strict:
        raise MacroSecurityError(
            f"Macro expansion did not converge within max_depth={max_depth} (cyclic macro definition)."
        )
    return current
