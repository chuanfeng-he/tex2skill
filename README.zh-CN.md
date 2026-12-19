# tex2skill（简体中文文档）
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-chuanfeng-he-tex2skill-083ea732/badge.svg)](https://www.tensorblock.co/mcp/servers/github-chuanfeng-he-tex2skill-083ea732)


<p align="left">
  <img src="assets/badge.svg" alt="tex2skill verified SKILL.md badge" />
  <a href="README.md">English README</a> •
  <a href="SECURITY.md">安全策略 (Security)</a> •
  <a href="https://github.com/chuanfeng-he/tex2skill">GitHub 仓库</a>
</p>

> **将 arXiv 与 LaTeX 论文源码（`.tex`、`.bib`、`.tar.gz`）确定性编译为 AI 编程智能体可直接加载的 `SKILL.md` 技能包、宏展开后的标准 KaTeX 数学公式、GitHub Markdown 超参数表格、交互式 Web Studio 工作台以及 `stdio` MCP 服务器——零第三方运行时依赖，彻底告别 PDF OCR 公式乱码。**

<p align="center">
  <img src="assets/demo.svg" width="880" alt="tex2skill Paper-to-Skill 编译器架构演示" />
</p>

---

## 为什么需要 `tex2skill`？

当使用 Claude Code、OpenAI Codex、Cursor 等 AI 编程智能体复现科研论文算法时，直接喂入 PDF 或原始 `.tex` 往往会遇到三大痛点：

1. **PDF OCR 数学符号损毁**：双栏 PDF 解析常导致上下标错位、范数符号丢失、跨列合并（`\multicolumn`）的超参数表格错行，直接引发代码张量维度与超参写错。
2. **晦涩的作者自定义宏（`\newcommand`）**：即便直接读取 `.tex` 源码，核心公式里也充斥着分散在导言区各处的自定义宏（如 `\loss`、`\vfield{#1}{#2}`、`\jerk{\hat{A}}`），导致大模型在写代码时误猜算子含义。
3. **上下文 Token 严重膨胀**：把包含多章节与附录的 `.tex` + `.bib` 全量塞进对话，每轮都会白白消耗 **6,500–12,000+ Tokens** 在排版宏与冗长证明文字上。

**`tex2skill` 使用纯 Python 标准库在 `<50 ms` 内一次性解决上述问题：**

- **确定性 LaTeX 数学宏展开引擎**：完整解析无参及带参（`[1]`..`[9]`、含可选默认值 `[opt]`）的 `\newcommand`、`\renewcommand`、`\def` 与 `\DeclareMathOperator*`，自动将公式、伪代码和表格中的私有宏还原为标准 KaTeX 数学表达式，并内置递归深度上限（`max_depth=24`）与宏炸弹防护。
- **多文件递归内联与 GFM 表格提取**：自动识别目录或 `.tar.gz` 压缩包中的主 `.tex` 入口（内置严格路径穿越与解压炸弹安全守卫），递归内联 `\input` / `\include`，保留 `\%` 的同时干净剥离 `%` 注释，解析 `\eqref` 公式交叉引用，将 `tabular`（含 `\multicolumn` 与三线表宏）转换为标准 GitHub-Flavored Markdown 表格，并将 `.bib` 文献条目与正文 `\cite{...}` 引用频次精确关联。
- **渐进式披露 `SKILL.md` 技能包（降低 70–85% 启动 Token 开销）**：顶层 `SKILL.md` 仅保留架构概览、核心展开公式、实现蓝图、核心超参数表与复现核查清单；完整公式推导、伪代码证明与全量消融表按需存放在 `references/` 子目录中。

---

## 安装

要求 **Python `>=3.10`**（在 Python 3.11+ 上完全零外部依赖；Python 3.10 下仅按需使用 `tomli`）。

```bash
pip install tex2skill
```

或从源码本地安装：

```bash
git clone https://github.com/chuanfeng-he/tex2skill.git
cd tex2skill
python -m pip install -e ".[dev]"
```

---

## 30 秒离线快速上手

`tex2skill` 内置了一篇完整的多文件合成学术论文（*Flow-Matched Action Chunking with Spectral Jerk Regularization*），包含 9 个自定义数学宏、定理假设、算法伪代码、三线表超参数与 `.bib` 参考文献，无需联网即可在 `0.05s` 内体验全流程：

```bash
# 1. 编译内置多文件示例论文，生成 SKILL.md 技能包与暗色玻璃风 SVG 概览卡片
tex2skill compile --demo -o ./dist-skill --svg ./dist-skill/card.svg

# 2. 按目标智能体生态（claude / codex / cursor / generic）一键安装到工作区
tex2skill compile ./paper-source.tar.gz --target claude --install-dir .
tex2skill compile ./latex-dir --target codex --install-dir .
tex2skill compile ./main.tex --target cursor --install-dir .

# 3. 导出单文件宏展开 KaTeX Markdown 或结构化 JSON IR
tex2skill compile --demo --format markdown -o ./paper.md
tex2skill compile --demo --format json -o ./paper.json

# 4. 显式从 arXiv 下载 LaTeX e-print 源码包并编译（仅在该命令被调用时才会发起网络请求）
tex2skill from-arxiv 2310.01234 -o ./arxiv-skill --target claude
```

---

## 交互式 Paper-to-Skill Web Studio 工作台

零前端构建依赖，启动本地 `127.0.0.1` 暗色玻璃工作台，左右分栏对比原始 `.tex` 宏源码与宏展开后的标准公式、Markdown 超参数表、`SKILL.md` 预览、Token 压缩仪表盘，并支持通过 `/api/compile` 实时粘贴任意 LaTeX 片段在线编译：

```bash
# 启动本地交互式工作台（默认 http://127.0.0.1:8765）
tex2skill studio --demo

# 导出单文件纯静态交互式 HTML 报告（无需后台服务即可浏览）
tex2skill studio --demo --export-html ./studio.html
```

---

## MCP 服务器接入（Claude Code / Codex / Cursor）

`tex2skill mcp` 提供基于 `stdio` 的 JSON-RPC 2.0 MCP 服务（同时兼容 **NDJSON** 与 **`Content-Length`** 两种帧协议）：

```json
{
  "mcpServers": {
    "tex2skill": {
      "command": "tex2skill",
      "args": ["mcp"]
    }
  }
}
```

内置 3 个高内聚工具：
- `paper_inspect_structure`：提取论文标题、作者、章节树、自定义 `\newcommand` 宏字典与 Token 压缩率指标。
- `paper_extract_equations_and_tables`：提取全部宏展开后的 KaTeX 公式（含 `\eqref` 引用计数）、算法步骤、定理与 GFM Markdown 超参数/消融表。
- `paper_compile_skill`：一键生成或落盘渐进式披露 `SKILL.md` + `references/*.md` 技能包。

---

## 开源许可

本项目采用 [MIT License](LICENSE) 许可协议发布。
