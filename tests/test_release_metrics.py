from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

spec = spec_from_file_location("metrics", Path("scripts/release_metrics.py"))
metrics = module_from_spec(spec)
spec.loader.exec_module(metrics)


@pytest.mark.parametrize("change", [
    {"response": "other"}, {"dataset": "other"}, {"degraded": "fallback"}, {"status": "error"},
])
def test_replay_rejects_business_drift(change):
    row = dict(dataset="original", response="digest", status="ok")
    with pytest.raises(ValueError):
        metrics.parity({"case": row}, {"case": row | change}, 1)


def test_replay_requires_same_cases_and_ignores_latency():
    row = dict(dataset="original", response="digest", status="ok")
    metrics.parity({"a": row}, {"a": row | {"ms": 10}}, 1)
    with pytest.raises(ValueError):
        metrics.parity({"a": row}, {"b": row}, 1)
    with pytest.raises(ValueError):
        metrics.parity({}, {}, 1)


def test_backend_comparison_distinguishes_causes_and_setup_errors():
    xml = b'<testsuite><testcase name="a"/><testcase name="b"><error>p1-4529453fc01e697b</error></testcase></testsuite>'
    counts, issues = metrics.test_counts(xml)
    assert counts == {"passed": 1, "error": 1}
    assert issues != metrics.test_counts(xml.replace(b"p1-", b"unexpected-"))[1]
    assert issues != metrics.test_counts(xml.replace(b"error", b"failure"))[1]


def test_quality_rejects_duplicate_questions():
    with pytest.raises(ValueError, match="duplicate"):
        metrics.quality([{"id": "a"}, {"id": "a"}])
