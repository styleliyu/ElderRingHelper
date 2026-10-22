# Repository Guidelines

## Project Structure & Module Organization

- `src/elden_rag/` contains the Python package: `domain`, `ingest`, `storage`, `retrieval`, `evaluation`, and the `interfaces` CLI.
- `tests/` contains pytest tests; current RAG coverage is under `tests/rag/`, while root tests cover P0/data workflows.
- `config/rag/` holds runtime and ranking TOML files; `config/` holds P0 mappings. Design notes live in `docs/project/`.
- `evals/p1/` contains development and acceptance JSONL sets. `scripts/` contains legacy data-build utilities. Generated output belongs under ignored `artifacts/rag/`; local inputs under `data/` are not commit targets.

## Build, Test, and Development Commands

Use Python 3.11 with `uv`:

```powershell
uv sync
uv run pytest -q
uv run pytest tests/rag -q
uv run elden-rag build
uv run elden-rag benchmark-fts
uv run elden-rag benchmark-retrieval
uv run elden-rag --help
```

`build` validates inputs before publishing SQLite. Benchmarks write reports below `artifacts/rag/`. For a syntax check, run `uv run python -m compileall -q src tests/rag`.

## Coding Style & Naming Conventions

Target Python 3.11, use four spaces, UTF-8, type hints, and small explicit functions. Use `snake_case` for modules, functions, and variables; `PascalCase` for classes; uppercase for constants. Keep retrieval channels and local/public fallbacks explicit. Match existing TOML/JSON schemas and justify new dependencies.

## Testing Guidelines

Pytest runs with strict settings from `pyproject.toml`. Name files `test_*.py` and tests `test_<behavior>`. Add focused regression tests beside the affected component, then run the full suite. Use `evals/p1/dev.jsonl` for comparisons; keep acceptance data out of tuning. No coverage threshold is enforced.

## Commit & Pull Request Guidelines

The history uses short conventional-style subjects (for example, `chore: organize local Elden Ring RAG dataset`). Follow `<type>: <imperative summary>` and keep commits focused. A pull request should explain scope and data/config impact, list validation commands and results, link the relevant issue or task, and update docs when behavior changes. Do not commit generated artifacts, game dumps, credentials, or ignored local configuration; include screenshots only for visual changes.

## Security & Data Hygiene

Runtime supports only `local-full`, with explicit `ELDEN_RAG_DATA_ROOT` and index paths. Synthetic fixtures under `tests/fixtures/` are for tests and offline audits, never a runtime fallback. Treat proprietary text, paths, secrets, and generated reports as local unless approved for publication.
