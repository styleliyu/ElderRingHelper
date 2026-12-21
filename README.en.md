<div align="center">

# ⚔️ ElderRingHelper

**Bilingual search and a read-only MCP server for Elden Ring, Shadow of the Erdtree, The Convergence and The Hollow Throne (standard mode).**

[v0.3.1 is live](docs/releases/v0.3.1/EXECUTION.md) with 3,951 base game entries, 5,754 Convergence entries and 4,479 entries for The Hollow Throne in standard mode.

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![MCP Ready](https://img.shields.io/badge/MCP-stdio%20%7C%20HTTP-6E40C9)](docs/guides/MCP.md)
[![Datasets](https://img.shields.io/badge/Datasets-Base%2BDLC%20(3%2C951)%20%7C%20Convergence%20(5%2C754)%20%7C%20The%20Hollow%20Throne%20(4%2C479)-C8A45D)](https://rag.still-fantasy.com/ui/?lang=en)

[简体中文](README.md) · **English**

[Live Web App (Base Game)](https://rag.still-fantasy.com/ui/?lang=en) · [Live Web App (Convergence Mod)](https://rag.still-fantasy.com/ui/?dataset=convergence&lang=en) · [The Hollow Throne](https://rag.still-fantasy.com/ui/?dataset=the-hollow-throne&lang=en) · [MCP Setup](docs/guides/MCP.md)

<br />

<img src="docs/assets/showcase-dual-theme.png" alt="ElderRingHelper Dual-Theme UI and Vanilla vs. Convergence Mod Diff" width="100%" />

<sub>Base Game gold theme search & entry details · Convergence Mod emerald theme & parameter-level diff table</sub>

</div>

---

## ✨ Highlights

- **Base Game + Convergence Mod with Exact Parameter Diffs**: Covers **Base + Shadow of the Erdtree (3,951 entries)** and **The Convergence Mod (5,754 entries, 27 starting classes, 907 item guides)** with instant dual-theme switching (Gilded Gold / Emerald Green) and **3,704 tracked Mod additions & stat changes**.
- **Search by Effect, Stats, or Description**: Find weapons, talismans, spells, and items without memorizing exact names. Includes homonym disambiguation, side-by-side weapon upgrade comparison, starting-class guides, bookmarks, and random discovery.
- **Bilingual UI (English & Chinese)**: One-click `EN` / `中文` toggle in the header (or direct `?lang=en` link) with English entry names prioritized in English mode.
- **Drop-In Read-Only MCP Server for LLMs**: Connect Claude Desktop, Cursor, or any MCP client via `stdio` or Streamable HTTP (`/mcp`) to look up stats, acquisition clues, crafting chains, and mod differences. Check generated answers against the linked entries.

---

## 🔌 Connect to Your LLM via MCP

Supports both local `stdio` and Streamable HTTP (`http://127.0.0.1:8000/mcp`). Example config for Claude Desktop / Cursor:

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

Exposes 6 read-only tools: `search_knowledge`, `get_entry_detail`, `get_entry_graph`, `get_crafting_links`, `answer_question`, and `get_service_status`. See [docs/guides/MCP.md](docs/guides/MCP.md) for details.

---

## 🚀 Local Setup

Requires Python 3.11 (`uv`) and Node.js. This repository contains the application and web source code only; proprietary game data and built indexes must be supplied locally via `ELDEN_RAG_DATA_ROOT`:

```powershell
uv sync
npm --prefix web ci
npm --prefix web run build
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\data).Path
uv run elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/ui/?lang=en` (MCP endpoint: `http://127.0.0.1:8000/mcp`).

---

## Local evaluation and credits

The [metrics report in Chinese](docs/METRICS.md) covers both datasets. In local v0.2.11 checks, all 879 replayed requests matched the previous version after excluding timings. Descriptions can miss relevant items, invented names can produce unrelated results, and some English details still contain Chinese text. The [local v0.3.0 checks](docs/archive/releases/v0.3.0/STANDARD.md) cover a synthetic third dataset and rollback. The [new host limits](docs/project/SERVER-CAPACITY.md) were verified separately. No deployment or public latency test was performed.

This is a personal project. The maintainer sets player use cases, release scope, and acceptance criteria. AI tools including Gemini and Codex contributed to localization, retrieval code, tests, and documentation. Game and mod content belongs to its respective rights holders. Vector search uses BAAI’s bge-small-zh-v1.5 and ONNX Runtime. Generative answers require a separately configured model and were not evaluated here.

## 🗺️ Roadmap

- [x] Base Game + *Shadow of the Erdtree* + Tarnished Edition catalog & details
- [x] *The Convergence Mod* dataset, dual-theme UI & parameter-level vanilla diffs
- [x] Bilingual EN / ZH web UI & read-only MCP integration
- [ ] Additional major overhaul mods (e.g. *Elden Ring Reforged*) for multi-mod comparison
- A dedicated *Nightreign* dataset is on hold. See the [version roadmap in Chinese](docs/ROADMAP.md).

---

## 📄 Notice

This repository open-sources the search engine, data pipelines, Web UI, and MCP interfaces only. It does not redistribute proprietary game text, unpacked parameter files, model weights, or credentials.
