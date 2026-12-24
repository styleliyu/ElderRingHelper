"""Read-only public probes, plus optional checks against a private registry."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.request import Request, urlopen

from elden_rag.evaluation.catalog_release import (
    available_versions,
    check_registry,
    expectations,
)


def smoke(
    base_url: str,
    *,
    catalog_version: str = "player-v3",
    check_images: bool = False,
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

    spec = expectations(catalog_version)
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
        search = request_json(prefix + "/v1/search", {"query": "Moonveil"})
        if (
            catalog["total"] != spec[name]["total"]
            or catalog["build_id"] != spec[name]["detail"][0]
            or search["build_id"] != spec[name]["rag"][0]
        ):
            raise ValueError(f"{name}: API binding mismatch")
        if search.get("degraded_reason"):
            raise ValueError(f"{name}: degraded search ({search['degraded_reason']})")
        detail = request_json(prefix + "/v1/entries/er:weapon:9060000/detail")
        if detail.get("entry", {}).get("entity_id") != "er:weapon:9060000":
            raise ValueError(f"{name}: detail identity mismatch")
        image_ok = None
        if check_images:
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
    parser.add_argument(
        "--catalog-version", choices=available_versions(), default="player-v3"
    )
    parser.add_argument("--check-images", action="store_true")
    args = parser.parse_args()
    if args.registry:
        check_registry(args.registry, catalog_version=args.catalog_version)
    smoke(
        args.base_url,
        catalog_version=args.catalog_version,
        check_images=args.check_images,
    )
