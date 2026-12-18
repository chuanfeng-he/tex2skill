"""Unit tests for deterministic LaTeX macro extraction and bounded expansion."""

from __future__ import annotations

import pytest

from tex2skill.macro_expander import MacroSecurityError, expand_macros, extract_macros


def test_zero_arg_macros_and_token_boundaries() -> None:
    src = r"""
    \newcommand{\loss}{\mathcal{L}_{\text{VLA}}}
    \newcommand{\alphavar}{\alpha}
    Equation: \loss + \losstotal + \loss{} + \alphavar{}x + \alphavar y
    """
    macros, body = extract_macros(src)
    assert "loss" in macros
    assert "alphavar" in macros
    expanded = expand_macros(body, macros)
    assert r"\mathcal{L}_{\text{VLA}} + \losstotal + \mathcal{L}_{\text{VLA}}" in expanded
    # \alphavar{}x must preserve control-word space before 'x' so \alpha doesn't turn into \alphax
    assert r"\alpha x + \alpha y" in expanded


def test_parameterized_and_nested_brace_macros() -> None:
    src = r"""
    \newcommand{\vfield}[2]{v_{\theta}(#1, #2)}
    \newcommand*{\normsq}[1]{\left\| #1 \right\|_{2}^{2}}
    \normsq{\vfield{\frac{x_t}{2}}{o_{t-1}}}
    """
    macros, body = extract_macros(src)
    expanded = expand_macros(body, macros).strip()
    assert expanded == r"\left\| v_{\theta}(\frac{x_t}{2}, o_{t-1}) \right\|_{2}^{2}"


def test_optional_default_argument_macro() -> None:
    src = r"""
    \newcommand{\expect}[2][\mathcal{D}]{\mathbb{E}_{#1}\left[#2\right]}
    Default: \expect{f(x)} | Custom: \expect[q_{\phi}(z \mid x)]{g(z)}
    """
    macros, body = extract_macros(src)
    expanded = expand_macros(body, macros)
    assert r"Default: \mathbb{E}_{\mathcal{D}}\left[f(x)\right]" in expanded
    assert r"Custom: \mathbb{E}_{q_{\phi}(z \mid x)}\left[g(z)\right]" in expanded


def test_def_and_declare_math_operator() -> None:
    src = r"""
    \def\chunk#1#2{\mathbf{A}_{#1:#2}}
    \DeclareMathOperator{\kl}{KL}
    \DeclareMathOperator*{\argmin}{arg\,min}
    \argmin_{\theta} \kl(\chunk{t}{t+H})
    """
    macros, body = extract_macros(src)
    expanded = expand_macros(body, macros).strip()
    assert expanded == r"\operatorname*{arg\,min}_{\theta} \operatorname{KL}(\mathbf{A}_{t:t+H})"


def test_single_pass_param_substitution_prevents_double_capture() -> None:
    src = r"""
    \newcommand{\pair}[2]{(#1, #2)}
    \pair{literal #2 token}{second}
    """
    macros, body = extract_macros(src)
    expanded = expand_macros(body, macros).strip()
    assert expanded == "(literal #2 token, second)"


def test_cyclic_macro_recursion_guard() -> None:
    src = r"""
    \newcommand{\foo}{\bar}
    \newcommand{\bar}{\foo}
    \foo
    """
    macros, body = extract_macros(src)
    # Non-strict mode terminates deterministically at max_depth without hanging
    bounded = expand_macros(body, macros, max_depth=6, strict=False).strip()
    assert bounded in {r"\foo", r"\bar"}

    # Strict mode raises MacroSecurityError
    with pytest.raises(MacroSecurityError, match="max_depth"):
        expand_macros(body, macros, max_depth=6, strict=True)


def test_exponential_macro_bomb_guard() -> None:
    src = r"""
    \newcommand{\bomb}{\bomb\bomb\bomb\bomb}
    \bomb
    """
    macros, body = extract_macros(src)
    with pytest.raises(MacroSecurityError, match="maximum output budget"):
        expand_macros(body, macros, max_depth=24, max_expanded_chars=2_000)
