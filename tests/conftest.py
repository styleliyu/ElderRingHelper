"""Report known missing archives separately while retaining pytest's failure exit."""

from collections import Counter
import json
from pathlib import Path

import pytest

FROZEN = json.loads(Path(__file__).with_name("frozen-inputs.json").read_bytes())
ROOT = Path(__file__).resolve().parents[1]
P1 = json.loads((ROOT / "evals/p2/manifest.json").read_bytes())["source_snapshot"][
    "p1_build_id"
]
FROZEN_NAMES = (P1, FROZEN["p9"])
MISSING_INPUT_EXCEPTION_NAMES = frozenset(
    {
        "BuildInputError",
        "RepositoryVersionError",
        "FinalAuditError",
        "P25RepairError",
    }
)


def _blocked_input_name(exc: BaseException) -> str | None:
    """Identify missing frozen P1/P9 archive errors without masking real assertion failures."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, FileNotFoundError) and current.filename:
            path = Path(current.filename).resolve()
            for name in FROZEN_NAMES:
                archive_dir = ROOT / "artifacts/rag" / name
                if not archive_dir.exists() and path.is_relative_to(archive_dir):
                    return name
        if type(current).__name__ in MISSING_INPUT_EXCEPTION_NAMES:
            normalized_msg = str(current).replace("\\", "/")
            for name in FROZEN_NAMES:
                archive_dir = ROOT / "artifacts/rag" / name
                if not archive_dir.exists() and f"artifacts/rag/{name}" in normalized_msg:
                    return name
        current = current.__cause__ or current.__context__
    return None


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "frozen_input: requires archived P1 or P9 inputs"
    )


def pytest_collection_modifyitems(items):
    frozen_nodes = set(FROZEN["nodes"])
    for item in items:
        if item.nodeid in frozen_nodes:
            item.add_marker(pytest.mark.frozen_input)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    if not call.excinfo or item.nodeid not in FROZEN["nodes"]:
        return
    name = _blocked_input_name(call.excinfo.value)
    if name:
        outcome.get_result().user_properties.append(("blocked", name))


def pytest_terminal_summary(terminalreporter):
    blocked = Counter(
        value
        for group in ("failed", "error")
        for rep in terminalreporter.stats.get(group, [])
        for key, value in getattr(rep, "user_properties", ())
        if key == "blocked"
    )
    if blocked:
        total = sum(blocked.values())
        terminalreporter.write_line(
            f"BLOCKED (included in failures/errors, total={total}): {dict(blocked)}"
        )
