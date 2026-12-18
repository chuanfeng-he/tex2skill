# Contributing to `tex2skill`

Thank you for helping make scientific Paper-to-Code workflows reliable, deterministic, and token-efficient for AI coding agents!

## Development Setup

`tex2skill` targets Python `>=3.10` with zero runtime dependencies on Python 3.11+ (`tomli` backport on Python 3.10 only).

```bash
git clone https://github.com/chuanfeng-he/tex2skill.git
cd tex2skill
python -m pip install -e ".[dev]"
```

## Pre-PR Verification Checklist

Every pull request must pass all quality, strict-typing, and cross-platform test gates locally before submission:

```bash
ruff check src tests
mypy --strict --python-version 3.10 -p tex2skill
pytest -v
```

## Design Principles

1. **Zero External Runtime Dependencies**: Use only the Python standard library (`tomllib` on Python 3.11+, `tomli` fallback on Python 3.10).
2. **Offline & Deterministic Unit Tests**: Never make live HTTP requests to `arxiv.org` or external servers inside `tests/`; mock `urllib.request.urlopen` with deterministic in-memory `.tar.gz` or `.gz` fixtures.
3. **Security First on Untrusted `.tex` / `.tar.gz` Inputs**: Any change to archive extraction, `\input` resolution, or macro expansion must include negative regression tests for path traversal and recursion bombs.
4. **Zero Workstation Leakage**: Keep all source files, fixtures, SVGs, and docs completely free of local workstation home paths, usernames, hostnames, or personal email addresses.
