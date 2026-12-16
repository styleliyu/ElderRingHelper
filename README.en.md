<div align="center">

# ⚔️ ElderRingHelper

**An evidence-first, local-first RAG & read-only MCP knowledge engine for *Elden Ring* (Base + DLC) and *The Convergence Mod* — with parameter-level cross-mod diffs, condition-aware hybrid retrieval, citation auditing, and a dual-theme Web UI.**

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-REST%20%2B%20SSR-009688?logo=fastapi&logoColor=white)](src/elden_rag/interfaces/api.py)
[![MCP Ready](https://img.shields.io/badge/MCP-stdio%20%7C%20Streamable%20HTTP-6E40C9)](docs/guides/MCP.md)
[![Vite + TypeScript](https://img.shields.io/badge/Web-Vite%20%2B%20TypeScript-646CFF?logo=vite&logoColor=white)](web/)
[![Datasets](https://img.shields.io/badge/Datasets-Base%2BDLC%20(3%2C951)%20%7C%20Convergence%20(5%2C754)-C8A45D)](docs/project/CURRENT-STATE.md)

[简体中文](README.md) · **English**

[Live Web App (Base Game · EN)](https://rag.still-fantasy.com/ui/?lang=en) · [Live Web App (Convergence Mod · EN)](https://rag.still-fantasy.com/ui/?dataset=convergence&lang=en) · [Clean SSR Directory (EN)](https://rag.still-fantasy.com/entries/?lang=en) · [MCP Guide](docs/guides/MCP.md) · [Evaluation](evals/README.md)

<br />

<img src="docs/assets/showcase-dual-theme.png" alt="ElderRingHelper Dual-Theme UI and Cross-Dataset Parameter Diff Showcase" width="100%" />

<sub>Top-left: Base Game gold theme catalog & search · Top-right: Structured entry detail with WebP artwork · Bottom-left: Convergence Mod emerald theme & cross-dataset jump · Bottom-right: Parameter-level Base vs. Convergence diff table</sub>

</div>

---

## ✨ Why ElderRingHelper?

Traditional wikis require exact item names and rarely track major overhaul mods in structured form, while naive chunk-based RAG causes LLMs to hallucinate stats, mix up homonyms, conflate vanilla vs. modded behavior, or invent nonexistent items.

**ElderRingHelper** treats unpacked game parameters and verified guides as an **immutable, evidence-bound knowledge base** for both players and AI agents:

| Pillar | What It Delivers |
|---|---|
| **Dual-Dataset & Parameter-Level Mod Diff** | Isolates **Base + Shadow of the Erdtree (3,951 entries)** and **The Convergence Mod (5,754 entries)** under one engine. Computes exact cross-dataset diffs across 8 core parameter tables (**3,704 Mod additions/changes**), with **907/907** single-item guides bound and **581/581** starting-class guide links resolved. |
| **Evidence-First Hybrid Retrieval & Anti-Hallucination** | Scope-first filtering + Exact + Structured numeric/exclusion predicates + SQLite FTS5 BM25 + optional NumPy mmap ONNX vector RRF. Strictly distinguishes `0` from `unknown`, refuses fabricated item names instead of returning weak matches, and enforces `EvidenceBundle` citation auditing with structured fallback. |
| **Drop-In Read-Only MCP Server** | Native **Model Context Protocol (MCP)** over both `stdio` and Streamable HTTP (`/mcp`), exposing **6 read-only tools** and **2 JSON/Schema resources** behind a unified `KnowledgeFacade`, with a hard **64 KiB** output budget and path/secret redaction. |
| **Dual-Theme Web UI + Crawler-Ready SSR** | Vite + TypeScript frontend (Gilded Gold / Emerald Green design tokens, weapon comparison, bookmarks, encyclopedia-style questlines) paired with zero-JS FastAPI SSR pages (`/entries/`, `/datasets/convergence/entries/`), Schema.org JSON-LD, dynamic `/sitemap.xml`, and `/llms.txt`. |

---

## 🔌 Connect to Your LLM via MCP in 30 Seconds

Supports both **local `stdio`** and **Streamable HTTP (`http://127.0.0.1:8000/mcp`)**.

### Claude Desktop / Cursor / MCP Client (`stdio`)

```json
{
  "mcpServers": {
    "elden-rag-knowledge": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/ElderRingHelper", "elden-rag", "mcp-stdio", "--config", "config/rag/local-full.toml"],
      "env": { "ELDEN_RAG_DATA_ROOT": "/path/to/ElderRingHelper/data" }
    }
  }
}
```

### Exposed Read-Only Tools & Resources

- **6 Tools**:
  - `search_knowledge` — scope-first hybrid & structured-condition search
  - `get_entry_detail` — typed stats, acquisition, skills, questlines & cross-dataset diff
  - `get_entry_graph` — entity relationship neighborhood
  - `get_crafting_links` — crafting recipes & ingredient graph
  - `answer_question` — evidence-constrained QA with citation audit & safe fallback
  - `get_service_status` — health, profile & build diagnostics
- **2 Resources**: `eldenring://entries/{entity_id}` (`application/json`) and `eldenring://schema/entry-detail` (`application/schema+json`).

See [docs/guides/MCP.md](docs/guides/MCP.md) for full configuration and transport details.

---

## 🏗️ Architecture

```text
Web UI / REST / CLI / MCP (stdio & Streamable HTTP)
        │
        ▼
  KnowledgeFacade  ───► CatalogService (full-catalog pagination & scope predicates)
        │          ───► SearchService (Exact + Structured + FTS5 BM25 + optional ONNX Vector RRF)
        │          ───► EntryDetailService / RelationGraph / Crafting
        │          ───► AnswerService (EvidenceBundle budget + citation audit + fallback)
        ▼
  Read-only SQLite Projections (Search + Detail v2) + optional NumPy mmap Sidecar + WebP Media
```

---

## 🚀 Local Setup

Requires **Python 3.11** (`uv`) and **Node.js** (see `web/package.json`). Running the full knowledge base requires locally prepared game data and built SQLite/detail indexes; cloning this repository does not bundle proprietary game text or prebuilt private indexes.

```powershell
uv sync
npm --prefix web ci
npm --prefix web run build
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\data).Path
uv run elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

- Interactive Web UI: `http://127.0.0.1:8000/ui/`
- Clean SSR Catalog & Sitemap: `http://127.0.0.1:8000/entries/` · `http://127.0.0.1:8000/sitemap.xml`
- Read-Only MCP Endpoint: `http://127.0.0.1:8000/mcp`

Run tests and frontend checks:

```powershell
uv run pytest -q
npm --prefix web run verify
```

---

## 🗺️ Roadmap (Multi-Source Ecosystem)

- [x] Base Game + *Shadow of the Erdtree* + Tarnished Edition catalog & detail engine
- [x] *The Convergence Mod* isolated dataset, dual-theme UI & 8-table parameter diff
- [x] Read-only MCP (`stdio` / HTTP), zero-JS SSR entry pages, dynamic `/sitemap.xml` & `/llms.txt`
- [ ] **More Overhaul Mods** (e.g., *Elden Ring Reforged* — reusing the cross-dataset parameter diff pipeline for multi-mod side-by-side comparison)
- [ ] ***Elden Ring: Nightreign*** as an isolated dataset with dedicated schema support
- [ ] **MCP Registry Listings & Public Lightweight Demo Fixture**

---

## 📄 Data Hygiene & Legal Notice

This repository open-sources the **engine, retrieval & diff pipelines, evaluation harnesses, Web UI, and MCP/REST interfaces only**. It does **not** redistribute proprietary game text dumps, unpacked parameter binaries, private model weights, user feedback databases, or credentials. All runtime data paths are explicitly supplied via `ELDEN_RAG_DATA_ROOT`; synthetic fixtures under `tests/fixtures/` exist solely for offline automated tests.

Further documentation (Chinese): [Project Overview](docs/PROJECT.md) · [Docs Index](docs/README.md) · [Current State](docs/project/CURRENT-STATE.md) · [Architecture](docs/architecture/OVERVIEW.md) · [Linux Deployment](docs/deployment-linux.md).
