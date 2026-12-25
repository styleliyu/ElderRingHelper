"""Static checks for the package boundary tests. Never import the modules under inspection."""
from __future__ import annotations

import ast
from collections.abc import Iterator
from importlib.util import resolve_name


def _symbol(node: ast.AST, aliases: dict[str, str]) -> str:
    if isinstance(node, ast.Name):
        return aliases.get(node.id, "")
    if isinstance(node, ast.Attribute):
        parent = _symbol(node.value, aliases)
        return f"{parent}.{node.attr}" if parent else ""
    if isinstance(node, ast.Call) and _symbol(node.func, aliases) == "logging.getLogger":
        return "logging.Logger"
    return ""


def _bindings(tree: ast.AST) -> dict[str, str]:
    aliases = {key: f"builtins.{key}" for key in ("__import__", "open", "input", "print")}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                # An unaliased dotted import binds its top-level package.
                root = item.name.split(".")[0]
                aliases[item.asname or root] = item.name if item.asname else root
        elif isinstance(node, ast.ImportFrom) and not node.level:
            for item in node.names:
                aliases[item.asname or item.name] = f"{node.module}.{item.name}"
        elif isinstance(node, ast.Assign) and (value := _symbol(node.value, aliases)):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    aliases[target.id] = value
    return aliases


def _arg(call: ast.Call, position: int, key: str) -> ast.expr | None:
    if len(call.args) > position:
        return call.args[position]
    return next((keyword.value for keyword in call.keywords if keyword.arg == key), None)


def _string(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _loaded_modules(call: ast.Call, loader: str, package: str) -> Iterator[str]:
    name = _string(_arg(call, 0, "name"))
    if name is None:
        return
    if loader == "importlib.import_module":
        parent = _arg(call, 1, "package")
        anchor = _string(parent)
        if name.startswith(".") and parent is not None and anchor is None:
            if not (isinstance(parent, ast.Name) and parent.id == "__package__"):
                return
        yield resolve_name(name, anchor or package)
    elif loader == "builtins.__import__":
        level = _arg(call, 4, "level")
        if isinstance(level, ast.Constant) and type(level.value) is int and level.value > 0:
            name = resolve_name("." * level.value + name, package)
        yield name
        items = _arg(call, 3, "fromlist")
        if name == "elden_rag" and isinstance(items, (ast.List, ast.Tuple)):
            for item in items.elts:
                if symbol := _string(item):
                    yield f"{name}.{symbol}"


def import_sites(tree: ast.AST, package: str) -> Iterator[tuple[str, ast.AST]]:
    aliases = _bindings(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, node
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            if module == "elden_rag":
                for alias in node.names:
                    yield f"{module}.{alias.name}", node
            else:
                yield module, node
        elif isinstance(node, ast.Call):
            loader = _symbol(node.func, aliases)
            if loader in {"builtins.__import__", "importlib.import_module"}:
                for name in _loaded_modules(node, loader, package):
                    yield name, node


def restricted_import_issues(
    tree: ast.Module, package: str, module: str, names: frozenset[str], scope: tuple[str, ...],
) -> list[str]:
    """Check names and direct statement placement as well as the module edge."""
    body = tree.body
    for part in scope:
        owners = [node for node in body if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name == part]
        if len(owners) != 1:
            return [f"expected one direct scope {'.'.join(scope)}"]
        body = owners[0].body
    imported = []
    issues = []
    for name, node in import_sites(tree, package):
        if name != module and not name.startswith(module + "."):
            continue
        if not (
            isinstance(node, ast.ImportFrom) and node in body
            and not node.level and node.module == module
        ):
            issues.append(f"unexpected import of {name} at line {node.lineno}")
            continue
        imported.extend((alias.name, alias.asname) for alias in node.names)
    if sorted(key for key, _ in imported) != sorted(names) or any(alias for _, alias in imported):
        issues.append(f"expected exactly {sorted(names)}, got {imported}")
    return issues


def root_side_effects(tree: ast.Module) -> list[int]:
    """Only a docstring and literal constants may run before all other layers."""
    unexpected = []
    for index, node in enumerate(tree.body):
        if index == 0 and isinstance(node, ast.Expr) and _string(node.value) is not None:
            continue
        if isinstance(node, ast.Assign) and all(isinstance(t, ast.Name) for t in node.targets):
            value = node.value
        elif (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
              and isinstance(node.annotation, ast.Name) and node.value is not None):
            value = node.value
        else:
            unexpected.append(node.lineno)
            continue
        try:
            ast.literal_eval(value)
        except (TypeError, ValueError):
            unexpected.append(node.lineno)
        else:
            if any(isinstance(child, ast.Call) for child in ast.walk(value)):
                unexpected.append(node.lineno)
    return unexpected


_FORBIDDEN = {
    "os", "pathlib", "sqlite3", "socket", "subprocess", "requests", "httpx",
    "shutil", "tempfile", "urllib.request", "http.client", "httpx2", "importlib",
    "builtins.open", "builtins.input", "builtins.print", "builtins.__import__",
    "io.open", "io.open_code", "io.FileIO", "sys.stdin", "sys.stdout", "sys.stderr",
    "pydantic.parse_file_as", "elden_rag.config",
}
_LOG_METHODS = {"log", "debug", "info", "warning", "warn", "error", "critical", "exception"}


def _forbidden(symbol: str) -> bool:
    return any(symbol == name or symbol.startswith(name + ".") for name in _FORBIDDEN)


def domain_io(tree: ast.AST, package: str = "elden_rag.domain") -> list[str]:
    aliases = _bindings(tree)
    issues = [name for name, _ in import_sites(tree, package) if _forbidden(name)]
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for item in node.names:
                name = f"{node.module}.{item.name}"
                if _forbidden(name):
                    issues.append(f"{name} at line {node.lineno}")
        if not isinstance(node, ast.Call):
            continue
        symbol = _symbol(node.func, aliases)
        owner, _, method = symbol.rpartition(".")
        if _forbidden(symbol) or (owner in {"logging", "logging.Logger"} and method in _LOG_METHODS):
            issues.append(f"{symbol} at line {node.lineno}")
        elif isinstance(node.func, ast.Attribute) and node.func.attr in {
            "open", "read_bytes", "read_text", "write_bytes", "write_text", "urlopen",
            "__import__", "FileIO", "parse_file",
        }:
            issues.append(f"{node.func.attr} at line {node.lineno}")
    return issues
