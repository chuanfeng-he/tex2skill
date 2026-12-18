# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.1.x` | Yes |

## Built-In Security Boundaries

Because research paper `.tar.gz` e-prints and external `.tex` manuscripts are untrusted third-party inputs, `tex2skill` enforces five deterministic defense-in-depth boundaries out of the box:

1. **Safe Tar & Gzip Extraction Guard (`CVE-2007-4559` Mitigation)**:
   - `safe_extract_tar_bytes` and `safe_extract_archive` (`src/tex2skill/latex_parser.py`) validate every member path before touching disk.
   - Rejects leading `/` or `\`, Windows drive prefixes (`C:...`), null bytes, and any `..` path traversal segment across both POSIX and Windows path semantics, followed by a `Path.resolve().is_relative_to(...)` containment verification.
   - Rejects symbolic links, hard links, FIFOs, character devices, and block devices (`issym()`, `islnk()`, `isdev()`, `isfifo()`).
   - Enforces streamed decompression caps (`max_files = 500`, `max_total_bytes = 50 MiB`) to block zip/tar decompression bombs even when archive headers forge small declared sizes.
2. **Bounded `\input` / `\include` Containment**:
   - Recursive `\input{...}` and `\include{...}` resolution verifies that every included `.tex` file resolves strictly inside the manuscript root directory and enforces `MAX_INCLUDE_DEPTH = 16` with active-cycle tracking.
3. **Bounded Macro Recursion & Billion-Laughs Bomb Protection**:
   - `expand_macros` (`src/tex2skill/macro_expander.py`) caps iterative macro expansion passes at `MAX_MACRO_EXPANSION_DEPTH = 24` (preventing infinite loops on cyclic definitions such as `\def\a{\b}\def\b{\a}`) and enforces `MAX_EXPANDED_CHARS = 250,000` on every intermediate expansion buffer, raising `MacroSecurityError` immediately on exponential `\newcommand{\bomb}{\bomb\bomb}` payloads.
4. **SSRF-Safe arXiv Identifier Validation**:
   - Network access is never performed automatically; `fetch_arxiv_eprint` is strictly gated to explicit `tex2skill from-arxiv <ARXIV_ID>` commands and validates identifiers against a strict regex allowlist (`^\d{4}\.\d{4,5}(?:v\d+)?$` or legacy category IDs) before constructing `https://arxiv.org/e-print/<id>`.
5. **Localhost-Only Studio & XSS-Safe JSON Embedding**:
   - `tex2skill studio` binds to `127.0.0.1` by default, caps `POST /api/compile` bodies at `2 MiB`, sets `X-Content-Type-Options: nosniff`, escapes `</` sequences in embedded `<script type="application/json">` blobs, and renders extracted text via DOM `textContent` / escaped helpers.

## Reporting a Vulnerability

Please report security issues privately via [GitHub Security Advisories](https://github.com/chuanfeng-he/tex2skill/security/advisories/new) rather than opening a public issue. Include a minimal reproduction archive or `.tex` snippet and expected vs. observed behavior.
