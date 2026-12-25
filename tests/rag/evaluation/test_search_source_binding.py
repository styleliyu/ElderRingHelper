"""Moving a search stage out of the service must not drop it from the experiment digest."""
import ast
from pathlib import Path

from elden_rag.evaluation.search_sources import SEARCH_CODE_PATHS


ROOT = Path(__file__).resolve().parents[3]


def test_search_fingerprints_cover_application_dependencies_and_shared_contracts():
    declared = set(SEARCH_CODE_PATHS)
    assert len(declared) == len(SEARCH_CODE_PATHS)
    assert all((ROOT / name).is_file() for name in declared)
    pending = {"elden_rag.application.search_service"}
    visited = set()
    while pending:
        module = pending.pop()
        visited.add(module)
        relative = f"src/{module.replace('.', '/')}.py"
        assert relative in declared
        source = ast.parse((ROOT / relative).read_text(encoding="utf-8"))
        for item in ast.walk(source):
            if isinstance(item, ast.ImportFrom) and (item.module or "").startswith("elden_rag.application."):
                if item.module not in visited:
                    pending.add(item.module)
    assert {
        "src/elden_rag/domain/search.py",
        "src/elden_rag/domain/acquisition.py",
        "src/elden_rag/retrieval/admission.py",
        "src/elden_rag/retrieval/route_query.py",
    } <= declared


def test_experiment_bindings_include_each_stage_once():
    from elden_rag.evaluation import p2_freeze, p21_freeze, p22_freeze

    for paths in (p2_freeze._P2_CODE_PATHS, p21_freeze._CODE_PATHS, p22_freeze._CODE_PATHS):
        assert all(paths.count(stage) == 1 for stage in SEARCH_CODE_PATHS)
