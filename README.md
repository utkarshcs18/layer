# Layer

**Repository-aware GenAI assistant with syntax-level indexing, hybrid retrieval, architecture mapping, and verified line citations.**

Layer connects to any public GitHub repository, parses source files into logical syntax units using Tree-sitter, indexes them locally with zero LLM token cost, and answers architectural or implementation questions with clickable, server-verified file and line-range citations.

---

## Core Capabilities

- **Syntax-Aware Code Ingestion (Zero LLM Cost)** — Uses **Tree-sitter** AST parsing (Python, JavaScript, TypeScript/TSX) and heading-based Markdown segmentation to chunk code by functions, classes, and methods rather than arbitrary character windows.
- **Hybrid Retrieval + Second-Stage Reranking** — Combines exact symbol/keyword matching (**BM25**) with 384-d semantic vectors, fused via **Reciprocal Rank Fusion (RRF)** and refined with a symbol/path/token-coverage reranker.
- **Server-Verified Line Citations & Structured Output** — Every `[file_path:start-end]` reference is validated on the backend against indexed chunks. Unverified line numbers are stripped, responses carry an honest confidence badge (`supported`, `partial`, or `no_evidence`), and citations render as clickable pills directly beneath each paragraph.
- **Static Architecture Mapping (Layer 2.0)** — Extracts module imports, entry points, and dependency edges across Python and JS/TS files without executing any repository code.
- **Agentic Read-Only Investigation (Layer 3.0)** — Optional multi-step investigation mode (`search_code`, `open_file`, `find_symbol`, `list_directory`, `trace_imports`) with strict read-only tool sandboxing.
- **Multi-Provider BYOK (Bring Your Own Key)** — Supports **OpenAI**, **Google Gemini**, **Anthropic**, and **Custom** OpenAI-compatible endpoints. Select one provider; keys live strictly in browser React memory, travel over `X-LLM-API-Key`, and are never persisted.
- **Persistent Workspace & Token-Budget Control** — SQLite-backed repository history, preserved chat/file state across navigation, and a strict `6,000`-char context budget + trimmed chat history to minimize LLM token burn.
- **Security-First Design** — Enforces `https://github.com` SSRF validation, `.env`/private-key exclusion, pre-indexing secret-pattern scanning, `<repository_context>` prompt-injection delimiters, signed `HttpOnly` tenant session cookies, GitHub webhook HMAC-SHA256 verification, strict CORS, and per-IP rate limiting.

---

## Architecture Overview

```
┌───────────────────────────┐        HTTPS / JSON + X-LLM-API-Key        ┌─────────────────────────────┐
│   Next.js + Tailwind UI   │ ─────────────────────────────────────────▶ │       FastAPI Backend       │
│  • Persistent Repo History│                                            │  • SSRF-Safe GitHub Client  │
│  • Structured Ref Pills   │ ◀───────────────────────────────────────── │  • Tree-Sitter AST Chunker  │
│  • Architecture & Viewer  │     Answer + Verified Citations + Graph    │  • Hybrid BM25 + RRF + Rerank│
└───────────────────────────┘                                            │  • Agent 3.0 Read-Only Tools│
                                                                         │  • BYOK + Custom Adapters   │
                                                                         └─────────────────────────────┘
```

---

## Quick Start

### 1. Configure Environment Variables

Copy the example environment files (both are git-ignored):

```powershell
copy backend\.env.example backend\.env
copy frontend\.env.example frontend\.env.local
```

Optionally set `LAYER_GITHUB_TOKEN` in `backend/.env` to raise the GitHub API rate limit from 60 to 5,000 requests/hour, and set a strong `LAYER_SESSION_SECRET` for production.

### 2. Start the FastAPI Backend

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### 3. Start the Next.js Frontend

```powershell
cd frontend
npm.cmd run dev
```

Open **`http://localhost:3000`**, click **Connect GitHub**, enter a public repository URL (e.g. `https://github.com/fastapi/fastapi`), and configure your chosen provider in **BYOK** settings.

### Docker Deployment

```powershell
docker compose up --build
```

---

## Verification & Evaluation

Run the security, ingestion, citation, tenant-isolation, and agent-tool test suite:

```powershell
$env:PYTHONPATH="backend"
.\backend\.venv\Scripts\python.exe -m pytest tests -v
```

Run the offline retrieval, abstention, and prompt-injection benchmark:

```powershell
.\backend\.venv\Scripts\python.exe evaluation\run_eval.py
```

---

## Practical Tips to Save Even More Tokens

`Use RAG mode (default) for normal questions; switch to Agent 3.0 only for multi-file tracing.`

`Use New chat when switching topics so old context isn't re-sent.`

`Use fast, low-cost models like gemini-2.5-flash or gpt-4o-mini in BYOK Settings.`
