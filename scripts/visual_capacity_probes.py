"""Local ASGI requests with release-specific checks. Do not record any response text or images."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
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


def expected_models(spec: dict, mode: str, pins: dict[str, str]) -> dict[str, list[str]]:
    names = sorted(spec.keys() - {"baseline"})
    main = [name for name in names if "publication" not in spec[name]]
    return {
        "intent": names if "intent" in pins else [],
        "scaling": main if "scaling" in pins else [],
        "encoder_layout": main if "encoder_layout" in pins and "text" in selected(mode) else [],
    }


def _check_intent(service: Any, classifier: Any, pin: str | None) -> None:
    if not pin or classifier.sha256 != pin:
        raise ValueError("loaded intent classifier differs from approval")
    if classifier.features == "text-bge":
        from elden_rag.retrieval.intent_classifier import BGE_MODEL, BGE_REVISION, DIMENSIONS

        adapter = getattr(service.vector_retriever, "adapter", None)
        candidate = getattr(adapter, "candidate", None)
        if (getattr(candidate, "model_id", None) != BGE_MODEL
                or candidate.revision != BGE_REVISION or candidate.embedding_dimension != DIMENSIONS):
            raise ValueError("loaded classifier cannot use the mounted embedding model")


def loaded_models(app: Any, bundle: Path, spec: dict, pins: dict[str, str]) -> dict[str, list[str]]:
    """Observe the services that serve searches, including optional fallback paths."""
    children = app.state.dataset_apps
    if children.keys() != spec.keys() - {"eldenring", "baseline"}:
        raise ValueError("unexpected application mounts for model checks")
    loaded: dict[str, list[str]] = {"intent": [], "scaling": [], "encoder_layout": []}
    for name, active in sorted({"eldenring": app, **children}.items()):
        service = active.state.search_service
        if service is None:
            raise ValueError(f"{name}: search service unavailable")
        classifier = service.intent_classifier
        if classifier is not None:
            _check_intent(service, classifier, pins.get("intent"))
            loaded["intent"].append(name)
        detail = service.quest_projection_repository
        index = getattr(detail, "_scaling_index", None)
        if index is not None:
            build, source = spec[name]["detail"]
            if (index._db is None or index._path != bundle / "scaling" / (source + ".sqlite3")
                    or detail.build_id != build or index._repository_db is not detail._connection):
                raise ValueError(f"{name}: unexpected scaling index binding")
            loaded["scaling"].append(name)
        visual = active.state.visual_search
        if visual is not None and visual.encoders.layout_sha256 is not None:
            if (visual.encoders.layout_sha256 != pins.get("encoder_layout")
                    or visual.encoder_root != bundle / "encoder"):
                raise ValueError(f"{name}: unexpected visual encoder layout")
            loaded["encoder_layout"].append(name)
    return loaded


def requests_for(mode: str, sample: str, *, gate: bool = False, guide: dict | None = None) -> dict[str, Probe]:
    entity = guide["entity_id"] if guide is not None else SOURCE
    requests = {
        "search": Probe("search", {"query": guide["query"] if guide is not None else "Moonveil"}, 200),
        "catalog": Probe("catalog", {"limit": 1}, 200),
        "detail": Probe(f"entries/{entity}/detail", None, 200),
    }
    if guide is not None:
        return requests
    active = selected(mode)
    for label, query in (
        ("text", {"query": "石像鬼大剑"}),
        ("similar", {"entity_id": SOURCE}),
        ("upload", {"rgb": sample}),
    ):
        if gate or label in active:
            path = "visual-search" if label == "text" else "icon-search"
            requests[label] = Probe(path, {**query, "limit": 5, "types": ["weapon"]}, 200 if label in active else 503)
    return requests


def mounted(client: Any, names: set[str], mode: str, *, guides: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    response = client.get("/v1/datasets", follow_redirects=False)
    if response.status_code != 200:
        raise ValueError("dataset discovery failed")
    rows = response.json()["datasets"]
    if len(rows) != len(names) or {row["id"] for row in rows} != names:
        raise ValueError("unexpected dataset registry")
    for row in rows:
        caps = row["capabilities"]
        prefix = "" if row["id"] == "eldenring" else "/datasets/" + row["id"]
        guide = row["id"] in guides
        active = set() if guide else set(selected(mode))
        if (not row["available"] or prefix != row["api_prefix"]
                or not all(caps.get(key) for key in ("catalog", "detail", "hybrid"))
                or (guide and caps.get("dataset_comparison"))
                or {key for key, cap in CAPABILITIES.items() if caps.get(cap)} != active):
            raise ValueError(f"wrong capabilities for {row['id']}")
    return rows


def verify_first(client: Any, rows: list[dict], spec: dict, mode: str, samples: dict[str, dict]) -> None:
    from scripts.smoke_catalog_release import verify_guide_api, verify_visual_api

    def api(path: str, payload: dict) -> dict:
        response = client.post(path, json=payload, follow_redirects=False)
        if response.status_code != 200:
            raise ValueError("visual smoke failed")
        return response.json()

    for row in rows:
        name = row["id"]
        expected = spec[name]
        if "publication" in expected:
            verify_guide_api(row, expected, **samples[name])
        elif mode != "off":
            verify_visual_api(api, row, expected["detail"][0], mode)


def _valid_ids(values: Any) -> bool:
    return isinstance(values, list) and bool(values) and all(isinstance(v, str) and v.strip() for v in values)


def _projection(doc: dict[str, Any], name: str, spec: dict, kind: str) -> Any:
    if doc.get("dataset_id", name) != name:
        raise ValueError("wrong dataset")
    if doc["build_id"] != spec["rag" if kind == "search" else "detail"][0]:
        raise ValueError("wrong build")
    guide = "publication" in spec
    if kind == "catalog":
        if type(doc["total"]) is not int or doc["total"] != spec["total"]:
            raise ValueError("catalog size mismatch")
        if guide or "items" in doc:
            items = doc["items"]
            if not isinstance(items, list) or len(items) != 1 or not _valid_ids([items[0]["id"]]):
                raise ValueError("invalid catalog page")
        if guide:
            if doc.get("mod_diff_applicable") or items[0].get("image") is not None:
                raise ValueError("invalid guide catalog")
            return [doc["total"], items[0]["id"]]
        return doc["total"]
    if kind == "search":
        if (doc.get("degraded_reason") or doc["status"] not in ("ok", "ambiguous")
                or type(doc["total"]) is not int or doc["total"] < 1):
            raise ValueError("search unavailable")
        hits = [hit for group in doc["groups"] for hit in group["results"]]
        ids = [hit["entity_id"] for hit in hits]
        if not _valid_ids(ids):
            raise ValueError("search returned no strong match")
        ordered = doc.get("ordered_result_ids")
        if ordered is not None and not _valid_ids(ordered):
            raise ValueError("invalid result order")
        if guide:
            if (not ordered or spec["entity_id"] not in ids or spec["entity_id"] not in ordered[:3]
                    or any(hit.get("image") is not None for hit in hits + doc.get("weak_results", []))):
                raise ValueError("invalid guide search")
        return [doc["total"], ids, ordered]
    if kind == "detail":
        entity = spec["entity_id"] if guide else SOURCE
        if doc["entry"]["entity_id"] != entity:
            raise ValueError("wrong detail")
        if guide and (doc.get("image") is not None
                      or any(s["kind"] == "dataset_diff" for s in doc.get("sections", []))):
            raise ValueError("unexpected guide images or comparison")
        return entity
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


def execute(client: Any, name: str, spec: dict, kind: str, probe: Probe,
            *, capture: dict[str, dict] | None = None) -> dict[str, Any]:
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
        doc = res.json()
        if probe.status == 503:
            from elden_rag.domain.search import API_SCHEMA_VERSION

            if (not isinstance(doc, dict) or doc.keys() != {"schema_version", "code", "message", "build_id"}
                    or doc["schema_version"] != API_SCHEMA_VERSION or doc["code"] != "index_not_ready"
                    or doc["build_id"] != spec["rag"][0] or not isinstance(doc["message"], str)
                    or not doc["message"].strip()):
                row["error"] = "invalid_denial"
                return row
        else:
            value = _projection(doc, name, spec, kind)
            row["signature"] = sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
            if capture is not None:
                capture[kind] = doc
        row["ok"] = True
    except Exception as exc:
        row.setdefault("ms", round((perf_counter() - start) * 1000, 3))
        row["error"] = type(exc).__name__
    return row
