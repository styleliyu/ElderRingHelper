<div align="center">

# ElderRingHelper · Lands Between Compendium

**Browse Elden Ring and mod entries by edition. Follow links between gear, places, characters and reading collections.**

[Open the app](https://rag.still-fantasy.com/ui/?lang=en) · [Browse entries](https://rag.still-fantasy.com/entries/?lang=en) · [MCP setup](docs/guides/MCP.md) · [简体中文](README.md)

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-stdio%20%7C%20HTTP-6E40C9)](docs/guides/MCP.md)

<img src="docs/assets/showcase-dual-theme.png" alt="Base game search and entry details alongside a comparison with The Convergence" width="100%" />

</div>

## Start with your dataset

A weapon can keep its name while its stats, skill or location change. Pick the version you play, then check the affinity, upgrade level and PvE or PvP context. Counts refer to catalog entries. Multiple weapon variants can share one entry.

| Dataset | Search and browse | Catalog entries in `player-v5` |
|---|---|---:|
| Elden Ring and Shadow of the Erdtree | [Search](https://rag.still-fantasy.com/ui/?lang=en) · [Directory](https://rag.still-fantasy.com/entries/?lang=en) | 3,961 |
| The Convergence | [Search](https://rag.still-fantasy.com/ui/?dataset=convergence&lang=en) · [Directory](https://rag.still-fantasy.com/datasets/convergence/entries/?lang=en) | 5,772 |
| The Hollow Throne, standard mode | [Search](https://rag.still-fantasy.com/ui/?dataset=the-hollow-throne&lang=en) · [Directory](https://rag.still-fantasy.com/datasets/the-hollow-throne/entries/?lang=en) | 4,301 |

**The ten libraries in v0.9.0 contain 17,608 entries.** The three game databases cover 14,034 entries and seven bilingual mod guides add 3,574. Check the [live registry](https://rag.still-fantasy.com/v1/datasets) for active editions.

**On the public site**, explore [four legendary collections and eight themed guides](https://rag.still-fantasy.com/ui/?dataset=eldenring&lang=en#/topic/collections) linking 144 distinct entries. If a library lacks a verified match, you can keep reading the original page. Where descriptions are unavailable, use catalog filters and related entries.

**With verified local data**, the reader also supports weapon and shield tables, interactive maps, boss phase comparisons and quest lookups. The examples below depend on the active library and its permissions. Game data and map tiles are excluded from the repository. See the [v0.9.0 release notes](docs/releases/v0.9.0/EXECUTION.md).

### Search across seven mod guides

Select one or more libraries in the header and choose **Apply**. Try [looking up the Dark Moon Greatsword in the base game and The Convergence](https://rag.still-fantasy.com/ui/?dataset=eldenring&datasets=eldenring,convergence&lang=en#/search?q=Dark%20Moon%20Greatsword). Each library keeps its own results. You can save or share entries separately, even when their names match. Leave the search box empty to browse.

| Guide | Bilingual entries | Entries with local icons |
|---|---:|---:|
| [ELDEN RING Reforged](https://rag.still-fantasy.com/ui/?dataset=reforged-guide&lang=en) | 2,233 | 610 |
| [Graceborne](https://rag.still-fantasy.com/ui/?dataset=graceborne-guide&lang=en) | 253 | 0 |
| [Clever’s Moveset Modpack](https://rag.still-fantasy.com/ui/?dataset=clever-guide&lang=en) | 115 | 47 |
| [Onimusha](https://rag.still-fantasy.com/ui/?dataset=onimusha-guide&lang=en) | 345 | 233 |
| [Golden Age](https://rag.still-fantasy.com/ui/?dataset=golden-age-guide&lang=en) | 324 | 0 |
| [Elden Ring Tainted Edition](https://rag.still-fantasy.com/ui/?dataset=erte-guide&lang=en) | 126 | 0 |
| [The Age of Night](https://rag.still-fantasy.com/ui/?dataset=age-of-night-guide&lang=en) | 178 | 32 |

The [mod guides](docs/guides/MOD-GUIDES.md) cite mod authors and community wikis. All seven public guides use text only. The 922 illustrated entries in the table refer to local checks. Their icons stay outside the source release.

## What can I look up?

| Goal | Where to start |
|---|---|
| Find an item by name | Search in English or Chinese. Check the location, source and prerequisites in the entry. Unconfirmed clues may require other steps |
| Compare gear | Add one weapon from each library and check its upgrade level and affinity. Automatic comparisons require reviewed links between entries |
| Trace a recipe or quest | Follow the links to crafting materials, related entries and NPCs. Save a local bookmark or share a link |

### Search and comparisons

- **Find by appearance.** Describe color, shape or material. If you remember a family name such as “Gargoyle”, include it. Narrow results by category when several entries share an icon.
- **Search by image.** Where enabled, crop a menu icon or open **Similar icons** from an entry. Full gameplay screenshots and character models have not been validated.
- **Look up names and skills.** Full names and aliases take priority in the selected dataset. Compare “Which weapons have Lion’s Claw by default?” with “Which weapons can equip Lion’s Claw?” Each question checks a different kind of record. A missing record leaves compatibility unknown.
- **Combine constraints.** Try `cold affinity +12 weapons with bleed >= 40`. Inspect the matching configuration to see which row meets every bound. Use “non-DLC” to narrow the search to the base game. Only the Elden Ring dataset has reliable base game and DLC labels. [Search examples](docs/guides/SEARCH-CONDITIONS.md) cover exclusions, ambiguity and acquisition routes.
- **Cite an entry.** The English and Chinese directories link to readable HTML pages. Include the dataset, indexed release and entry URL. For stats, specify the configuration too. See the [public page guide](docs/guides/PUBLIC-PAGES.md).

Visual and semantic matches are suggestions. With appearance descriptions alone, the target appeared in the first five results for 22 of 38 positive queries in an independent test. One of 12 negative queries returned a result. A name or alias can help when the artwork is ambiguous.

## Read-only MCP access

The local server supports `stdio` and Streamable HTTP at `http://127.0.0.1:8000/mcp`. For clients that launch a local process, replace the project and data paths in this example.

```json
{
  "mcpServers": {
    "elden-rag-knowledge": {
      "command": "uv",
      "args": ["run", "--group", "onnx", "--directory", "/path/to/ElderRingHelper", "elden-rag", "mcp-stdio", "--config", "config/rag/local-full.toml"],
      "env": { "ELDEN_RAG_DATA_ROOT": "/path/to/ElderRingHelper/data" }
    }
  }
}
```

The six read-only tools are `search_knowledge`, `get_entry_detail`, `get_entry_graph`, `get_crafting_links`, `answer_question` and `get_service_status`. Generative answers are disabled by default and require a separate provider. Verify numbers and locations against the cited entries. See the [MCP guide](docs/guides/MCP.md).

## Run locally

Use Python 3.11, uv and Node.js 22.12 or newer. Supply an authorized data directory and matching search, detail and vector indexes. Cloning the repository gives you the application code only. The server runs in `local-full` mode and requires the configured data.

```powershell
uv sync --group onnx
npm --prefix web ci
npm --prefix web run build
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\data).Path
uv run --group onnx elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/ui/?lang=en`. Set `ELDEN_RAG_DATASETS_CONFIG` to mount a multi-dataset registry. See [web setup](docs/guides/WEB.md), the [dataset contract](docs/plans/DATASET-CONTRACT.md) and [visual search checks](docs/guides/VISUAL-REHEARSAL.md).

## Development and maintenance

- [Roadmap](docs/ROADMAP.md) · [Current state](docs/project/CURRENT-STATE.md) · [Architecture](docs/architecture/OVERVIEW.md)
- [Catalog maintenance](docs/guides/CATALOG.md) · [Script index](scripts/README.md) · [Deployment preparation](docs/deployment-linux.md)
- [Search metrics](docs/METRICS.md) · [Answer and citation checks](docs/guides/ANSWER-QUALITY.md)

This is an unofficial, player-maintained project. The maintainer sets the scope and acceptance criteria. Codex and Gemini have assisted with development and testing. Game and mod content belongs to its respective owners. The repository provides software, data pipelines and synthetic tests. It excludes proprietary game text, original parameters, mod archives, private indexes, model weights and credentials.
