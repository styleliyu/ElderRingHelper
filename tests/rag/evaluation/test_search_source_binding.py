"""Moving a search stage out of the service must not drop it from the experiment digest."""
import ast
from importlib.util import resolve_name
from pathlib import Path

from elden_rag.evaluation.search_sources import SEARCH_CODE_PATHS


ROOT = Path(__file__).resolve().parents[3]


def _source_path(module: str) -> str:
    base = "src/" + module.replace(".", "/")
    return base + ("/__init__.py" if (ROOT / base).is_dir() else ".py")


def _search_imports(relative: str) -> set[str]:
    package = ".".join(Path(relative).parts[1:-1])
    source = ast.parse((ROOT / relative).read_text(encoding="utf-8"))
    modules = set()
    for item in ast.walk(source):
        if isinstance(item, ast.Import):
            modules.update(alias.name for alias in item.names)
        elif isinstance(item, ast.ImportFrom):
            module = resolve_name("." * item.level + (item.module or ""), package)
            modules.add(module)
            # "from . import helper" names the package rather than its child.
            if module.startswith("elden_rag.") and _source_path(module).endswith("/__init__.py"):
                for alias in item.names:
                    child = f"{module}.{alias.name}"
                    if (ROOT / _source_path(child)).is_file():
                        modules.add(child)
    return {
        module for module in modules
        if module.startswith(("elden_rag.application.", "elden_rag.retrieval.", "elden_rag.domain."))
        or module in {"elden_rag.retrieval", "elden_rag.config.lexical"}
    }


def test_search_fingerprints_cover_application_dependencies_and_shared_contracts():
    declared = set(SEARCH_CODE_PATHS)
    assert len(declared) == len(SEARCH_CODE_PATHS)
    assert all((ROOT / name).is_file() for name in declared)
    pending = {
        "elden_rag.application.search_service",
        "elden_rag.retrieval.planner",
        "elden_rag.retrieval.conditions",
        "elden_rag.retrieval.pagination",
        "elden_rag.retrieval.tokenization",
    }
    visited = set()
    while pending:
        module = pending.pop()
        visited.add(module)
        relative = _source_path(module)
        assert relative in declared, f"Missing search source in SEARCH_CODE_PATHS: {relative}"
        # Stop at shared domain contracts. Tokenization is executable search
        # logic behind the retrieval package's compatibility export.
        if module.startswith("elden_rag.domain.") and module != "elden_rag.domain.tokenization":
            continue
        pending.update(_search_imports(relative) - visited)
    assert {
        "src/elden_rag/domain/search.py",
        "src/elden_rag/domain/acquisition.py",
        "src/elden_rag/domain/search_scope.py",
        "src/elden_rag/domain/tokenization.py",
        "src/elden_rag/retrieval/admission.py",
        "src/elden_rag/retrieval/route_query.py",
    } <= declared


def test_experiment_bindings_include_each_stage_once():
    from elden_rag.evaluation import p2_freeze, p21_freeze, p22_freeze, p23_feasibility, p24_warm_path, p25_repair

    probes = (p23_feasibility, p24_warm_path, p25_repair)
    for module in (p2_freeze, p21_freeze, p22_freeze, *probes):
        paths = module._P2_CODE_PATHS if module is p2_freeze else module._CODE_PATHS
        assert len(paths) == len(set(paths)), module.__name__
        assert set(SEARCH_CODE_PATHS) <= set(paths), module.__name__
        assert f"src/{module.__name__.replace('.', '/')}.py" in paths
        assert all((ROOT / path).is_file() for path in paths)
    for module in probes:
        assert set(module._code_binding()["files"]) == set(module._CODE_PATHS)
