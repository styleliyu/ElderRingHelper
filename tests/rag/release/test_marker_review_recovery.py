"""Keep the last usable text release while changing only local marker approvals."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from .test_wiki_recovery import (
    BASE, ENV, MARKERS, PICKER, ROUTES, SWORD, _assert_closed, _digest, _mount,
    _release, _write, opened_databases,
)

pytestmark = pytest.mark.synthetic_contract


def test_review_failures_and_cold_rollback_keep_text_and_latest_withdrawal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, opened_databases,
) -> None:
    pack = _release(tmp_path / "retained", "old")
    files = [pack.root / name for name in ("review.json", "points.json", "registry.json")]
    original = {path: _digest(path) for path in files}
    params = {"entity_id": SWORD, "route_id": pack.route}
    optional = frozenset({"images", "comparison"})

    def check(client, allowed: bool) -> None:
        picker = client.get(PICKER)
        route = client.get(ROUTES, params=params)
        points = client.get(MARKERS, params=params)
        assert picker.status_code == route.status_code == points.status_code == 200
        assert points.headers["cache-control"] == "private, no-store"
        caps = next(d["capabilities"] for d in picker.json()["datasets"] if d["id"] == BASE)
        assert caps["map_routes"] and caps["map_markers"] is allowed
        text = route.json()
        assert text["total"] == 1 and text["items"][0]["location"] == "Test tower"
        assert text["marker_status"] == ("verified_subset" if allowed else "no_verified_positions")
        doc = points.json()
        assert doc["build_id"] == pack.detail and bool(doc["sheets"]) is allowed
        if allowed:
            assert doc["sheets"][0]["source"]["markers"][0]["route_id"] == pack.route
        else:
            assert doc["availability"] == "no_data"

    with _mount(pack, withdrawn=optional) as client:
        check(client, True)
        # Valid pins alone cannot turn incompatible or withdrawn approvals into permission.
        for case in ("future", "truncated", "revoked"):
            report = json.loads(files[0].read_bytes())
            if case == "future":
                report["schema_version"] = "map-point-review-v2"
            elif case == "revoked":
                report["sheets"][0]["approvals"][0]["decision"] = "revoked"
            candidate = _write(tmp_path / f"{case}.json", report)
            if case == "truncated":
                candidate.write_bytes(candidate.read_bytes()[:20])
            with monkeypatch.context() as update:
                update.setenv(ENV[2], str(candidate))
                update.setenv(ENV[3], _digest(candidate))
                check(client, False)
            if case != "revoked":
                check(client, True)
    _assert_closed(opened_databases)

    # Restart with the retained package, applying the current withdrawal externally.
    with _mount(pack, withdrawn=optional | {"points"}) as client:
        check(client, False)
    _assert_closed(opened_databases)
    # Only a separate explicit reinstatement selects the original pair of approved files.
    with _mount(pack, withdrawn=optional) as client:
        check(client, True)
    _assert_closed(opened_databases)
    assert {path: _digest(path) for path in files} == original
