"""Zero-build Interactive Paper-to-Skill Web Studio (127.0.0.1 workbench + standalone --export-html)."""

from __future__ import annotations

import contextlib
import json
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from tex2skill.latex_parser import parse_latex_text
from tex2skill.models import CompiledSkillBundle
from tex2skill.skill_compiler import compile_skill_bundle

MAX_HTTP_PAYLOAD_BYTES = 2 * 1024 * 1024


def render_studio_html(bundle: CompiledSkillBundle) -> str:
    """Render a self-contained dark-glass HTML Paper-to-Skill Studio with XSS-safe embedded state."""
    safe_json = json.dumps(bundle.to_dict(), ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>tex2skill Studio — Paper-to-Agent-Skill Workbench</title>
  <style>
    :root {{
      --bg: #070b14;
      --panel: rgba(15, 23, 42, 0.84);
      --panel-alt: rgba(11, 18, 32, 0.94);
      --border: rgba(56, 189, 248, 0.2);
      --border-subtle: #1e293b;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --cyan: #38bdf8;
      --emerald: #34d399;
      --rose: #fb7185;
      --amber: #fbbf24;
      --violet: #a78bfa;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --sans: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: radial-gradient(circle at 12% 0%, #0f1f38 0%, var(--bg) 52%);
      color: var(--text);
      font-family: var(--sans);
      line-height: 1.5;
      min-height: 100vh;
    }}
    header {{
      border-bottom: 1px solid var(--border-subtle);
      background: rgba(7, 11, 20, 0.88);
      backdrop-filter: blur(12px);
      padding: 18px 28px;
      position: sticky;
      top: 0;
      z-index: 20;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 12px;
    }}
    .brand-badge {{
      background: linear-gradient(135deg, #0284c7, #10b981);
      color: #fff;
      font-family: var(--mono);
      font-weight: 700;
      font-size: 13px;
      padding: 5px 10px;
      border-radius: 8px;
      letter-spacing: 0.03em;
    }}
    .paper-meta h1 {{
      margin: 0;
      font-size: 18px;
      font-weight: 700;
      color: #f8fafc;
    }}
    .paper-meta p {{
      margin: 2px 0 0;
      font-size: 12.5px;
      color: var(--muted);
    }}
    .meter-card {{
      display: flex;
      align-items: center;
      gap: 16px;
      background: var(--panel-alt);
      border: 1px solid rgba(16, 185, 129, 0.35);
      border-radius: 12px;
      padding: 10px 16px;
    }}
    .saving-pill {{
      background: rgba(6, 78, 59, 0.9);
      border: 1px solid #10b981;
      color: #6ee7b7;
      font-family: var(--mono);
      font-weight: 700;
      font-size: 13.5px;
      padding: 4px 11px;
      border-radius: 999px;
      white-space: nowrap;
    }}
    .meter-bars {{
      min-width: 210px;
    }}
    .meter-label {{
      display: flex;
      justify-content: space-between;
      font-family: var(--mono);
      font-size: 11px;
      color: var(--muted);
      margin-bottom: 4px;
    }}
    .bar-track {{
      width: 100%;
      height: 8px;
      background: #1e293b;
      border-radius: 999px;
      overflow: hidden;
    }}
    .bar-fill {{
      height: 100%;
      background: linear-gradient(90deg, var(--cyan), var(--emerald));
      border-radius: 999px;
      transition: width 0.3s ease;
    }}
    main {{
      max-width: 1440px;
      margin: 0 auto;
      padding: 24px 28px 56px;
      display: grid;
      gap: 22px;
    }}
    .kpi-strip {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 12px;
    }}
    .kpi {{
      background: var(--panel);
      border: 1px solid var(--border-subtle);
      border-radius: 12px;
      padding: 12px 16px;
    }}
    .kpi .k-label {{
      font-size: 11.5px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--muted);
      font-family: var(--mono);
    }}
    .kpi .k-val {{
      font-size: 21px;
      font-weight: 700;
      margin-top: 2px;
      font-family: var(--mono);
      color: var(--cyan);
    }}
    .split-grid {{
      display: grid;
      grid-template-columns: 1fr 1.15fr;
      gap: 20px;
    }}
    @media (max-width: 1024px) {{
      .split-grid {{ grid-template-columns: 1fr; }}
    }}
    .card {{
      background: var(--panel);
      border: 1px solid var(--border-subtle);
      border-radius: 14px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
    }}
    .card-header {{
      padding: 13px 18px;
      background: rgba(11, 18, 32, 0.85);
      border-bottom: 1px solid var(--border-subtle);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }}
    .card-title {{
      font-family: var(--mono);
      font-size: 12.5px;
      font-weight: 700;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: #e2e8f0;
    }}
    .card-body {{
      padding: 16px 18px;
      overflow: auto;
      max-height: 540px;
    }}
    pre {{
      margin: 0;
      background: #090e1a;
      border: 1px solid #1e293b;
      border-radius: 10px;
      padding: 14px;
      font-family: var(--mono);
      font-size: 12px;
      color: #cbd5e1;
      overflow-x: auto;
      white-space: pre-wrap;
      word-break: break-word;
    }}
    .eq-card {{
      background: #090e1a;
      border: 1px solid #1e293b;
      border-radius: 10px;
      padding: 12px 14px;
      margin-bottom: 12px;
    }}
    .eq-head {{
      display: flex;
      justify-content: space-between;
      font-family: var(--mono);
      font-size: 11.5px;
      color: var(--muted);
      margin-bottom: 8px;
    }}
    .eq-raw {{
      font-family: var(--mono);
      font-size: 11.5px;
      color: var(--rose);
      background: rgba(251, 113, 133, 0.08);
      padding: 6px 9px;
      border-radius: 6px;
      margin-bottom: 8px;
      overflow-x: auto;
    }}
    .eq-exp {{
      font-family: var(--mono);
      font-size: 12.5px;
      color: var(--emerald);
      background: rgba(52, 211, 153, 0.08);
      border-left: 3px solid var(--emerald);
      padding: 8px 10px;
      border-radius: 6px;
      overflow-x: auto;
    }}
    table.gfm {{
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
      margin-bottom: 16px;
    }}
    table.gfm th, table.gfm td {{
      border: 1px solid #1e293b;
      padding: 8px 11px;
      text-align: left;
    }}
    table.gfm th {{
      background: #0f172a;
      color: var(--cyan);
      font-family: var(--mono);
      font-size: 12px;
    }}
    table.gfm tr:nth-child(even) td {{
      background: rgba(15, 23, 42, 0.45);
    }}
    .tabs {{
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
    }}
    button.btn, button.tab-btn {{
      background: #1e293b;
      color: #e2e8f0;
      border: 1px solid #334155;
      border-radius: 8px;
      padding: 6px 12px;
      font-family: var(--mono);
      font-size: 12px;
      cursor: pointer;
      transition: all 0.15s ease;
    }}
    button.btn:hover, button.tab-btn:hover {{
      border-color: var(--cyan);
      color: #fff;
    }}
    button.tab-btn.active {{
      background: rgba(56, 189, 248, 0.18);
      border-color: var(--cyan);
      color: var(--cyan);
      font-weight: 700;
    }}
    button.btn-primary {{
      background: linear-gradient(135deg, #0284c7, #059669);
      border: none;
      color: #fff;
      font-weight: 700;
      padding: 8px 16px;
    }}
    textarea {{
      width: 100%;
      min-height: 170px;
      background: #090e1a;
      color: #e2e8f0;
      border: 1px solid #334155;
      border-radius: 10px;
      padding: 12px;
      font-family: var(--mono);
      font-size: 12px;
      resize: vertical;
    }}
    .status-msg {{
      font-family: var(--mono);
      font-size: 12px;
      color: var(--emerald);
    }}
    .macro-chip {{
      display: inline-block;
      background: rgba(167, 139, 250, 0.12);
      border: 1px solid rgba(167, 139, 250, 0.35);
      color: #ddd6fe;
      font-family: var(--mono);
      font-size: 11.5px;
      padding: 3px 8px;
      border-radius: 6px;
      margin: 0 6px 6px 0;
    }}
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <span class="brand-badge">tex2skill</span>
      <div class="paper-meta">
        <h1 id="doc-title">Loading paper...</h1>
        <p id="doc-subtitle"></p>
      </div>
    </div>
    <div class="meter-card">
      <span class="saving-pill" id="saving-pill">-0% context overhead</span>
      <div class="meter-bars">
        <div class="meter-label">
          <span id="tok-startup">SKILL.md: 0 tok</span>
          <span id="tok-raw">Raw TeX: 0 tok</span>
        </div>
        <div class="bar-track"><div class="bar-fill" id="bar-fill" style="width: 22%"></div></div>
      </div>
    </div>
  </header>

  <main>
    <section class="kpi-strip">
      <div class="kpi"><div class="k-label">Expanded Macros</div><div class="k-val" id="kpi-macros">0</div></div>
      <div class="kpi"><div class="k-label">Verified Equations</div><div class="k-val" id="kpi-eqs">0</div></div>
      <div class="kpi"><div class="k-label">Markdown Tables</div><div class="k-val" id="kpi-tables">0</div></div>
      <div class="kpi"><div class="k-label">Algorithms &amp; Theorems</div><div class="k-val" id="kpi-algs">0</div></div>
      <div class="kpi"><div class="k-label">Mapped Citations</div><div class="k-val" id="kpi-bibs">0</div></div>
    </section>

    <section class="split-grid">
      <div class="card">
        <div class="card-header">
          <span class="card-title">1. Raw .tex Input &amp; Author Macros</span>
          <span class="status-msg" id="source-files-badge"></span>
        </div>
        <div class="card-body">
          <div id="macro-chips" style="margin-bottom: 12px;"></div>
          <pre id="raw-tex-preview"></pre>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <span class="card-title">2. Macro-Expanded Canonical Equations</span>
          <span class="status-msg">Zero PDF OCR Corruption</span>
        </div>
        <div class="card-body" id="equations-list"></div>
      </div>
    </section>

    <section class="split-grid">
      <div class="card">
        <div class="card-header">
          <span class="card-title">3. Extracted Hyperparameter &amp; Ablation Tables</span>
          <button class="btn" id="copy-tables-btn" type="button">Copy GFM Tables</button>
        </div>
        <div class="card-body" id="tables-container"></div>
      </div>

      <div class="card">
        <div class="card-header">
          <span class="card-title">4. Generated Agent Skill Bundle Preview</span>
          <div style="display:flex; gap:8px; align-items:center;">
            <div class="tabs" id="file-tabs"></div>
            <button class="btn" id="copy-skill-btn" type="button">Copy File</button>
          </div>
        </div>
        <div class="card-body">
          <pre id="skill-file-viewer"></pre>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-header">
        <span class="card-title">5. Live Paste-Your-Own-LaTeX Compiler (/api/compile)</span>
        <div style="display:flex; gap:10px; align-items:center;">
          <span class="status-msg" id="compile-status">Ready</span>
          <button class="btn btn-primary" id="run-compile-btn" type="button">Compile LaTeX Snippet</button>
        </div>
      </div>
      <div class="card-body">
        <textarea id="live-latex-input" spellcheck="false"></textarea>
      </div>
    </section>
  </main>

  <script id="initial-bundle" type="application/json">{safe_json}</script>
  <script>
    (function () {{
      let currentBundle = JSON.parse(document.getElementById("initial-bundle").textContent);
      let activeFileKey = "SKILL.md";

      function esc(str) {{
        const div = document.createElement("div");
        div.textContent = str == null ? "" : String(str);
        return div.innerHTML;
      }}

      function renderBundle(bundle) {{
        currentBundle = bundle;
        const doc = bundle.document;
        const m = bundle.metrics;

        document.getElementById("doc-title").textContent = doc.title;
        const authors = (doc.authors && doc.authors.length) ? doc.authors.join(", ") : "LaTeX Source";
        document.getElementById("doc-subtitle").textContent =
          authors + "  •  skill: " + bundle.skill_name + "  •  preset: " + bundle.target_preset;

        const pct = Number(m.startup_reduction_pct || 0).toFixed(1);
        document.getElementById("saving-pill").textContent = "-" + pct + "% context overhead";
        document.getElementById("tok-startup").textContent = "SKILL.md: " + m.skill_entry_tokens.toLocaleString() + " tok";
        document.getElementById("tok-raw").textContent = "Raw TeX: " + m.raw_tex_tokens.toLocaleString() + " tok";
        const ratio = Math.max(8, Math.min(100, Math.round(100 - Number(pct))));
        document.getElementById("bar-fill").style.width = ratio + "%";

        const macroKeys = Object.keys(doc.macros || {{}});
        document.getElementById("kpi-macros").textContent = String(macroKeys.length);
        document.getElementById("kpi-eqs").textContent = String((doc.equations || []).length);
        document.getElementById("kpi-tables").textContent = String((doc.tables || []).length);
        document.getElementById("kpi-algs").textContent =
          String((doc.algorithms || []).length + (doc.theorems || []).length);
        document.getElementById("kpi-bibs").textContent = String((doc.citations || []).length);

        document.getElementById("source-files-badge").textContent =
          (doc.source_files || []).length + " file(s) inlined";
        document.getElementById("raw-tex-preview").textContent = doc.raw_source_preview || "";

        const chipsHtml = macroKeys.map(function (k) {{
          const md = doc.macros[k];
          return '<span class="macro-chip">\\\\' + esc(k) +
            (md.num_args > 0 ? "[" + md.num_args + "]" : "") +
            " &rarr; " + esc(md.body) + "</span>";
        }}).join("");
        document.getElementById("macro-chips").innerHTML = chipsHtml;

        const eqContainer = document.getElementById("equations-list");
        if (!doc.equations || doc.equations.length === 0) {{
          eqContainer.innerHTML = "<p style='color:#94a3b8'>No display equations detected.</p>";
        }} else {{
          eqContainer.innerHTML = doc.equations.map(function (eq) {{
            const lbl = eq.label ? " (" + esc(eq.label) + ", refs: " + eq.referenced_count + ")" : "";
            return '<div class="eq-card">' +
              '<div class="eq-head"><span>Eq. (' + eq.index + ')' + lbl + '</span><span>' + esc(eq.section_title) + '</span></div>' +
              '<div class="eq-raw">RAW: ' + esc(eq.raw_latex) + '</div>' +
              '<div class="eq-exp">EXPANDED: ' + esc(eq.expanded_latex) + '</div>' +
              '</div>';
          }}).join("");
        }}

        const tblContainer = document.getElementById("tables-container");
        if (!doc.tables || doc.tables.length === 0) {{
          tblContainer.innerHTML = "<p style='color:#94a3b8'>No tabular blocks detected.</p>";
        }} else {{
          tblContainer.innerHTML = doc.tables.map(function (t) {{
            const badge = t.is_hyperparameter ? " [Hyperparameters]" : (t.is_ablation ? " [Ablation]" : "");
            const ths = (t.headers || []).map(function (h) {{ return "<th>" + esc(h) + "</th>"; }}).join("");
            const trs = (t.rows || []).map(function (r) {{
              return "<tr>" + r.map(function (c) {{ return "<td>" + esc(c) + "</td>"; }}).join("") + "</tr>";
            }}).join("");
            return "<div style='margin-bottom:18px'>" +
              "<div style='font-weight:700;margin-bottom:8px;font-size:13.5px;color:#f8fafc'>" +
              esc(t.caption) + "<span style='color:#38bdf8;font-family:var(--mono);font-size:11.5px'>" + esc(badge) + "</span></div>" +
              "<table class='gfm'><thead><tr>" + ths + "</tr></thead><tbody>" + trs + "</tbody></table>" +
              "</div>";
          }}).join("");
        }}

        const files = bundle.files || {{}};
        const fileKeys = Object.keys(files);
        if (!files[activeFileKey] && fileKeys.length > 0) {{
          activeFileKey = fileKeys[0];
        }}
        const tabsEl = document.getElementById("file-tabs");
        tabsEl.innerHTML = fileKeys.map(function (fk) {{
          const shortLabel = fk.replace("references/", "ref/");
          const cls = fk === activeFileKey ? "tab-btn active" : "tab-btn";
          return '<button type="button" class="' + cls + '" data-file="' + esc(fk) + '">' + esc(shortLabel) + '</button>';
        }}).join("");
        Array.from(tabsEl.querySelectorAll("button")).forEach(function (btn) {{
          btn.addEventListener("click", function () {{
            activeFileKey = btn.getAttribute("data-file");
            renderBundle(currentBundle);
          }});
        }});
        document.getElementById("skill-file-viewer").textContent = files[activeFileKey] || "";
      }}

      document.getElementById("copy-skill-btn").addEventListener("click", function () {{
        const txt = (currentBundle.files || {{}})[activeFileKey] || "";
        if (navigator.clipboard) navigator.clipboard.writeText(txt);
      }});

      document.getElementById("copy-tables-btn").addEventListener("click", function () {{
        const md = ((currentBundle.document || {{}}).tables || []).map(function (t) {{
          return "### " + t.caption + "\\n\\n" + t.markdown;
        }}).join("\\n\\n");
        if (navigator.clipboard) navigator.clipboard.writeText(md);
      }});

      const liveInput = document.getElementById("live-latex-input");
      liveInput.value = (currentBundle.document && currentBundle.document.raw_source_preview) || "";

      document.getElementById("run-compile-btn").addEventListener("click", async function () {{
        const statusEl = document.getElementById("compile-status");
        statusEl.textContent = "Compiling...";
        try {{
          const resp = await fetch("/api/compile", {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify({{ latex: liveInput.value, target: currentBundle.target_preset || "generic" }})
          }});
          if (!resp.ok) {{
            const errData = await resp.json().catch(function () {{ return {{ error: resp.statusText }}; }});
            throw new Error(errData.error || ("HTTP " + resp.status));
          }}
          const compiled = await resp.json();
          renderBundle(compiled);
          statusEl.textContent = "Compiled cleanly";
        }} catch (err) {{
          statusEl.textContent = "Live /api/compile requires `tex2skill studio` server (" + err.message + ")";
        }}
      }});

      renderBundle(currentBundle);
    }})();
  </script>
</body>
</html>
"""


def export_studio_html(bundle: CompiledSkillBundle, output_file: Path) -> Path:
    """Export a standalone zero-dependency interactive HTML Studio file."""
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(render_studio_html(bundle), encoding="utf-8")
    return output_file


def create_studio_server(
    initial_bundle: CompiledSkillBundle,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer serving the Paper-to-Skill Studio and /api/compile endpoint."""
    state: dict[str, CompiledSkillBundle] = {"bundle": initial_bundle}

    class StudioRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            # Keep terminal output quiet and deterministic
            return

        def _send_bytes(self, status: HTTPStatus, content_type: str, payload: bytes) -> None:
            self.send_response(int(status))
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(payload)

        def _send_json(self, status: HTTPStatus, obj: dict[str, Any]) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", raw)

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path in {"/", "/index.html"}:
                html_bytes = render_studio_html(state["bundle"]).encode("utf-8")
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html_bytes)
                return
            if path == "/api/bundle":
                self._send_json(HTTPStatus.OK, state["bundle"].to_dict())
                return
            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {"status": "ok", "skill": state["bundle"].skill_name})
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            if path != "/api/compile":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})
                return

            try:
                content_len = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                content_len = 0

            if content_len <= 0 or content_len > MAX_HTTP_PAYLOAD_BYTES:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": f"Invalid payload size (must be 1..{MAX_HTTP_PAYLOAD_BYTES} bytes)."},
                )
                return

            raw_body = self.rfile.read(content_len)
            try:
                req_data = json.loads(raw_body.decode("utf-8"))
            except Exception:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid UTF-8 JSON body."})
                return

            if not isinstance(req_data, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Expected JSON object body."})
                return

            latex_src = str(req_data.get("latex") or "").strip()
            bib_src = str(req_data.get("bib") or "").strip()
            target = str(req_data.get("target") or state["bundle"].target_preset or "generic")
            if not latex_src:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Field 'latex' must not be empty."})
                return

            try:
                doc = parse_latex_text(
                    latex_src,
                    bib_source=bib_src,
                    entrypoint_name="snippet.tex",
                )
                compiled = compile_skill_bundle(doc, target=target)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            state["bundle"] = compiled
            self._send_json(HTTPStatus.OK, compiled.to_dict())

    return ThreadingHTTPServer((host, port), StudioRequestHandler)


def run_studio_server(
    initial_bundle: CompiledSkillBundle,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = True,
) -> int:
    """Launch the interactive Paper-to-Skill Web Studio on 127.0.0.1 until interrupted."""
    server = create_studio_server(initial_bundle, host=host, port=port)
    bound_addr = server.server_address
    actual_port = int(bound_addr[1])
    url = f"http://{host}:{actual_port}"
    print(f"tex2skill Web Studio running at {url} (Ctrl+C to stop)")
    if open_browser:
        with contextlib.suppress(Exception):
            webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down tex2skill Web Studio.")
    finally:
        server.server_close()
    return 0
