"""Local ASGI requests with release-specific checks. Do not record any response text or images."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from time import perf_counter
from typing import Any


SOURCE = "er:weapon:3190000"
CAPABILITIES = {"text": "visual_search", "similar": "similar_icons", "upload": "icon_search"}
MODES = ("off", *CAPABILITIES)


@dataclass(frozen=True)
class Probe:
    path: str
    payload: dict[str, Any] | None
    status: int


def selected(mode: str) -> tuple[str, ...]:
    return MODES[1:MODES.index(mode) + 1]


def requests_for(mode: str, sample: str, *, gate: bool = False) -> dict[str, Probe]:
    active = selected(mode)
    requests = {
        "search": Probe("search", {"query": "Moonveil"}, 200),
        "catalog": Probe("catalog", {"limit": 1}, 200),
        "detail": Probe(f"entries/{SOURCE}/detail", None, 200),
    }
    for label, query in (
        ("text", {"query": "石像鬼大剑"}),
        ("similar", {"entity_id": SOURCE}),
        ("upload", {"rgb": sample}),
    ):
        if gate or label in active:
            path = "visual-search" if label == "text" else "icon-search"
            requests[label] = Probe(path, {**query, "limit": 5, "types": ["weapon"]}, 200 if label in active else 503)
    return requests


def mounted(client: Any, names: set[str], mode: str) -> list[dict[str, Any]]:
    response = client.get("/v1/datasets", follow_redirects=False)
    if response.status_code != 200:
        raise ValueError("dataset discovery failed")
    rows = response.json()["datasets"]
    if len(rows) != len(names) or {row["id"] for row in rows} != names:
        raise ValueError("unexpected dataset registry")
    for row in rows:
        caps = row["capabilities"]
        prefix = "" if row["id"] == "eldenring" else "/datasets/" + row["id"]
        if (not row["available"] or prefix != row["api_prefix"]
                or not all(caps.get(key) for key in ("catalog", "detail", "hybrid"))
                or {key for key, cap in CAPABILITIES.items() if caps.get(cap)} != set(selected(mode))):
            raise ValueError(f"wrong capabilities for {row['id']}")
    return rows


def _projection(doc: dict[str, Any], name: str, spec: dict, kind: str) -> Any:
    if doc.get("dataset_id", name) != name:
        raise ValueError("wrong dataset")
    if doc["build_id"] != spec["rag" if kind == "search" else "detail"][0]:
        raise ValueError("wrong build")
    if kind == "catalog":
        if doc["total"] != spec["total"]:
            raise ValueError("catalog size mismatch")
        return doc["total"]
    if kind == "search":
        if doc.get("degraded_reason") or doc["status"] == "no_results":
            raise ValueError("search unavailable")
        ids = [hit["entity_id"] for group in doc["groups"] for hit in group["results"]]
        if not ids:
            raise ValueError("search returned no strong match")
        return [doc["total"], ids]
    if kind == "detail":
        if doc["entry"]["entity_id"] != SOURCE:
            raise ValueError("wrong detail")
        return SOURCE
    cards = doc["cards"]
    ids = [[item["id"] for item in card["entries"]] for card in cards]
    if (doc.get("dataset_id") != name or not cards or not all(ids)
            or any(entry["type"] != "weapon" for card in cards for entry in card["entries"])):
        raise ValueError("invalid visual result")
    if kind == "similar":
        if any(SOURCE in row for row in ids):
            raise ValueError("source icon returned as a neighbour")
    elif SOURCE not in ids[0]:
        raise ValueError("source icon not ranked first")
    return ids


def execute(client: Any, name: str, spec: dict, kind: str, probe: Probe) -> dict[str, Any]:
    prefix = "" if name == "eldenring" else "/datasets/" + name
    row = {"key": name + "/" + kind, "bytes": 0, "ok": False, "code": 0, "signature": None}
    start = perf_counter()
    try:
        kwargs = {"json": probe.payload} if probe.payload is not None else {}
        res = client.request("POST" if kwargs else "GET", prefix + "/v1/" + probe.path,
                             follow_redirects=False, **kwargs)
        row.update(ms=round((perf_counter() - start) * 1000, 3), bytes=len(res.content), code=res.status_code)
        if probe.status != res.status_code:
            return row
        if probe.status == 200:
            value = _projection(res.json(), name, spec, kind)
            row["signature"] = sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
        row["ok"] = True
    except Exception as exc:
        row.setdefault("ms", round((perf_counter() - start) * 1000, 3))
        row["error"] = type(exc).__name__
    return row
