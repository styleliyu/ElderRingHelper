"""Guard module-level import cycles and offline dependencies in API and reader startup."""
from __future__ import annotations

import ast
from graphlib import CycleError, TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path

import pytest

from _architecture_guard import import_sites

ROOT = Path(__file__).resolve().parents[2] / "src"
ENTRYPOINTS = ("elden_rag.interfaces.api", "elden_rag.storage.repository", "elden_rag.storage.serving_reads")
pytestmark = pytest.mark.synthetic_contract


class _Eager(ast.NodeTransformer):
    """Keep decorators, class bodies and default expressions. Ignore function bodies."""

    def visit_FunctionDef(self, node):
        node.body = []
        return self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node):
        node.body = ast.Constant(None)
        return self.generic_visit(node)

    def visit_If(self, node):
        test = node.test
        inverted = isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not)
        if inverted:
            test = test.operand
        if (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING"
                or isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"):
            if inverted:
                node.orelse = []
            else:
                node.body = []
        return self.generic_visit(node)


def _edges(source: bytes | str, package: str, modules: set[str]) -> set[str]:
    tree = _Eager().visit(ast.parse(source))
    result = set()
    for target, node in import_sites(tree, package):
        if isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            for item in node.names:
                child = f"{base}.{item.name}"
                if child in modules:
                    result.add(child)
                elif base in modules:
                    result.add(base)
        elif target in modules:
            result.add(target)
    return result


def _graph(root: Path) -> dict[str, set[str]]:
    paths = sorted((root / "elden_rag").rglob("*.py"))
    files = {p: ".".join(p.relative_to(root).with_suffix("").parts).removesuffix(".__init__") for p in paths}
    modules = set(files.values())
    graph = {}
    for path, name in files.items():
        package = ".".join(path.parent.relative_to(root).parts)
        graph[name] = _edges(path.read_bytes(), package, modules) - {name}
    return graph


def _offline(graph: dict[str, set[str]], roots: tuple[str, ...]) -> set[str]:
    pending, reached = list(roots), set()
    while pending:
        name = pending.pop()
        if name in reached:
            continue
        reached.add(name)
        pending.extend(graph[name] - reached)
    return {name for name in reached if (
        name in ("elden_rag.ingest", "elden_rag.evaluation")
        or name.startswith(("elden_rag.ingest.", "elden_rag.evaluation."))
        or name.startswith("elden_rag.storage.") and name.endswith(("_builder", "_writer"))
    )}


@pytest.fixture(scope="module")
def imports():
    return _graph(ROOT)


def test_eager_module_dependencies_are_acyclic(imports):
    # Layer-level sorting alone cannot see a cycle entirely inside storage.
    TopologicalSorter(imports).prepare()


def test_api_and_readers_do_not_eagerly_load_offline_modules(imports):
    assert not _offline(imports, ENTRYPOINTS)


def test_same_layer_cycle_and_indirect_writer_are_detectable(tmp_path):
    root = tmp_path / "elden_rag/storage"
    root.mkdir(parents=True)
    (root / "a.py").write_text("from . import b", encoding="utf8")
    (root / "b.py").write_text("from .a import Reader\nfrom . import offline_builder", encoding="utf8")
    (root / "offline_builder.py").write_text("", encoding="utf8")
    graph = _graph(tmp_path)
    with pytest.raises(CycleError):
        TopologicalSorter(graph).prepare()
    assert _offline(graph, ("elden_rag.storage.a",)) == {"elden_rag.storage.offline_builder"}


@pytest.mark.parametrize("source, expected", [
    ("from . import loader", True),
    ("from .loader import Reader", True),
    ("class Reader:\n    from . import loader", True),
    ("if TYPE_CHECKING:\n    from . import loader", False),
    ("if not typing.TYPE_CHECKING:\n    from . import loader", True),
    ("if typing.TYPE_CHECKING:\n    pass\nelse:\n    from . import loader", True),
    ("async def install():\n    from . import loader", False),
    ("def install():\n    from . import loader", False),
    ("def install(module=__import__('elden_rag.storage.loader')):\n    pass", True),
    ("from importlib import import_module as load\nload('.loader', __package__)", True),
])
def test_startup_edges_distinguish_deferred_imports(source, expected):
    target = "elden_rag.storage.loader"
    assert (target in _edges(source, "elden_rag.storage", {target})) is expected
