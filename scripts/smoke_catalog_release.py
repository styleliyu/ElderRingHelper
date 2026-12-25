"""Read-only public probes, plus optional checks against a private registry."""

from __future__ import annotations

import argparse
import base64
from collections.abc import Callable
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from elden_rag.evaluation.catalog_release import (
    available_versions,
    check_registry,
    expectations,
)


def verify_visual_api(
    request_json: Callable, row: dict, detail_build: str, mode: str,
) -> None:
    name = row["id"]
    prefix = row["api_prefix"]
    caps = row.get("capabilities") or {}
    if not caps.get("visual_search"):
        raise ValueError(f"{name}: visual search unavailable")

    def cards(endpoint: str, body: dict) -> list[dict]:
        response = request_json(prefix + "/v1/" + endpoint, {**body, "types": ["weapon"], "limit": 5})
        if response["dataset_id"] != name or response["build_id"] != detail_build:
            raise ValueError(f"{name}: visual binding mismatch")
        result = response["cards"]
        if any(e["type"] != "weapon" for card in result for e in card["entries"]):
            raise ValueError(f"{name}: unexpected visual category")
        return result

    result = cards("visual-search", {"query": "石像鬼大剑"})
    source = "er:weapon:3190000"
    if not result or not result[0]["entries"] or result[0]["entries"][0]["id"] != source:
        raise ValueError(f"{name}: icon name probe failed")
    if mode in {"similar", "upload"}:
        if not caps.get("similar_icons"):
            raise ValueError(f"{name}: similar icons unavailable")
        similar = cards("icon-search", {"entity_id": source})
        if not similar or any(
            card["thumbnail"] == result[0]["thumbnail"] or any(e["id"] == source for e in card["entries"])
            for card in similar
        ):
            raise ValueError(f"{name}: similar icon probe failed")
    if mode == "upload":
        blank = base64.b64encode(bytes(224 * 224 * 3)).decode("ascii")
        if not caps.get("icon_search") or cards("icon-search", {"rgb": blank}):
            raise ValueError(f"{name}: blank icon probe failed")


def verify_guide_api(row: dict, expected: dict, catalog: dict, search: dict, detail: dict) -> None:
    """A guide must return its own reviewed entry and support both display languages."""
    name, pub = row["id"], expected["publication"]
    caps = row.get("capabilities") or {}
    if (row.get("release") != pub["identity"] or row.get("version") != pub["identity"]["release"]
            or row.get("scope") != "excerpt" or row.get("baseline") is not None
            or row.get("languages") != pub["languages"] or row.get("label_en") != pub["label_en"]
            or row.get("label") != expected["label"]):
        raise ValueError(f"{name}: guide release mismatch")
    if (catalog.get("mod_diff_applicable") or detail.get("image")
            or any(not caps.get(key) for key in ("detail", "hybrid", "catalog"))
            or any(caps.get(key) for key in ("visual_search", "similar_icons", "icon_search", "dataset_comparison"))):
        raise ValueError(f"{name}: unexpected guide capabilities")
    sections = {s["kind"]: s for s in detail.get("sections") or []}
    entry = detail.get("entry") or {}
    if (expected["entity_id"] not in (search.get("ordered_result_ids") or [])[:3]
            or detail.get("build_id") != expected["detail"][0]
            or entry.get("name_zh") != expected["query"] or not entry.get("name_en")
            or not entry.get("description") or entry.get("subcategory") != "mod_guide"
            or "dataset_diff" in sections):
        raise ValueError(f"{name}: missing guide entry or description")
    refs = (sections.get("overview") or {}).get("source_refs") or []
    evidence = ((sections.get("evidence") or {}).get("data") or {}).get("items") or []
    if (not refs or not all((ref.get("url") or "").startswith("https://") and ref.get("revision") for ref in refs)
            or not any(item.get("language") == "en" and item.get("text")
                       and item.get("owner_entity_id") == expected["entity_id"] for item in evidence)):
        raise ValueError(f"{name}: guide translation or source missing")


def smoke(
    base_url: str,
    *,
    catalog_version: str = "player-v3",
    check_images: bool = False,
    check_visual: str | None = None,
    guide_pins: tuple[Path, ...] = (),
) -> dict:
    base = base_url.rstrip("/")

    def request_json(path: str, body: dict | None = None) -> dict:
        req = Request(
            base + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=60) as response:
            return json.load(response)

    spec = expectations(catalog_version, guide_pins=guide_pins)
    spec.pop("baseline", None)
    mounted = request_json("/v1/datasets")["datasets"]
    if len(mounted) != len(spec) or {row["id"] for row in mounted} != set(spec):
        raise ValueError("missing or duplicate dataset")
    summary: dict[str, dict] = {}
    for row in mounted:
        name = row["id"]
        prefix = "" if name == "eldenring" else "/datasets/" + name
        if not row["available"] or row["api_prefix"] != prefix:
            raise ValueError(f"{name}: unavailable or incorrect prefix")
        catalog = request_json(prefix + "/v1/catalog", {"limit": 1})
        expected = spec[name]
        guide = "publication" in expected
        query = expected["query"] if guide else "Moonveil"
        search = request_json(prefix + "/v1/search", {"query": query})
        if (
            catalog["total"] != spec[name]["total"]
            or catalog["build_id"] != spec[name]["detail"][0]
            or search["build_id"] != spec[name]["rag"][0]
        ):
            raise ValueError(f"{name}: API binding mismatch")
        if search.get("degraded_reason"):
            raise ValueError(f"{name}: degraded search ({search['degraded_reason']})")
        scope_cap = (row.get("capabilities") or {}).get("content_scope")
        if not isinstance(scope_cap, dict) or "supported" not in scope_cap:
            raise ValueError(f"{name}: missing content_scope capability in /v1/datasets")
        if not scope_cap["supported"]:
            fb_cat = request_json(prefix + "/v1/catalog", {"scope": "dlc", "limit": 1})
            if fb_cat.get("effective_scope") != "all" or not fb_cat.get("scope_adjusted"):
                raise ValueError(f"{name}: unscoped dataset did not report scope fallback")
            try:
                request_json(prefix + "/v1/catalog", {"scope": "dlc", "strict_scope": True, "limit": 1})
                raise ValueError(f"{name}: strict_scope=True unexpectedly succeeded on unsupported scope")
            except HTTPError as err:
                if err.code != 422:
                    raise ValueError(f"{name}: strict_scope=True expected HTTP 422, got {err.code}") from None
        entity_id = expected["entity_id"] if guide else "er:weapon:9060000"
        detail = request_json(f"{prefix}/v1/entries/{entity_id}/detail")
        if detail.get("entry", {}).get("entity_id") != entity_id:
            raise ValueError(f"{name}: detail identity mismatch")
        image_ok = None
        if guide:
            verify_guide_api(row, expected, catalog, search, detail)
        if check_images and not guide:
            img_url = (
                (detail.get("image") or {}).get("detail") or {}
            ).get("url")
            if not isinstance(img_url, str) or not img_url:
                raise ValueError(f"{name}: missing detail image url")
            with urlopen(base + img_url, timeout=30) as img_resp:
                raw = img_resp.read(16)
                if img_resp.status != 200 or raw[:4] != b"RIFF":
                    raise ValueError(f"{name}: invalid webp response for {img_url}")
            image_ok = True
        if check_visual and not guide:
            verify_visual_api(request_json, row, catalog["build_id"], check_visual)
        summary[name] = {
            "total": catalog["total"],
            "detail_build_id": catalog["build_id"],
            "rag_build_id": search["build_id"],
            "image_ok": image_ok,
        }
        print(
            name, catalog["total"], catalog["build_id"], search["build_id"], flush=True
        )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--guide-pin", action="append", type=Path, default=[])
    parser.add_argument(
        "--catalog-version", choices=available_versions(), default="player-v3"
    )
    parser.add_argument("--check-images", action="store_true")
    parser.add_argument("--check-visual", choices=("text", "similar", "upload"))
    args = parser.parse_args()
    if args.registry:
        check_registry(args.registry, catalog_version=args.catalog_version, guide_pins=tuple(args.guide_pin))
    smoke(
        args.base_url,
        catalog_version=args.catalog_version,
        check_images=args.check_images,
        check_visual=args.check_visual,
        guide_pins=tuple(args.guide_pin),
    )
