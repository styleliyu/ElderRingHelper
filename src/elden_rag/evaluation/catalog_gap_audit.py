"""Read a versioned local catalog, paired detail and image releases for offline review."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from typing import Any

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.search_service import SearchService
from elden_rag.domain.dataset import Publication
from elden_rag.evaluation.catalog_gaps import audit_acquisitions, catalog_gaps, is_global_merchant, sample_gaps
from elden_rag.evaluation.player_coverage import sha256
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.entry_images import EntryImageStore


def _catalog_rows(catalog: CatalogService) -> list[dict]:
    rows: list[dict] = []
    while True:
        page = catalog.browse(CatalogQuery(offset=len(rows), limit=100))
        if page["build_id"] != catalog.build_id or page["total"] != len(catalog.article_names):
            raise ValueError("inconsistent catalog build or total")
        rows.extend(page["items"])
        if len(rows) == page["total"]:
            return rows
        if not page["items"] or len(rows) > page["total"]:
            raise ValueError("incomplete catalog page")


def _image_bindings(
    catalog: CatalogService, images: EntryImageStore, original: EntryImageStore | None,
) -> tuple[set[str], int]:
    imaged: set[str] = set()
    urls: set[str] = set()
    if catalog.build_id not in images.build_ids:
        raise ValueError("image store is not bound to this detail build")
    for entity in catalog.article_names:
        image = images.get(entity, build_id=catalog.build_id)
        if not image:
            continue
        imaged.add(entity)
        for variant in (image, *image.alternatives):
            for resource, kind in ((variant.thumbnail, "thumb"), (variant.detail, "detail")):
                version, actual, filename = resource.url.split("/")[-3:]
                owner = images if version == images.version else original
                path = owner.file(version, kind, filename) if owner and actual == kind else None
                if not path:
                    raise ValueError("catalog asset missing from the approved image manifest")
                if resource.url not in urls:
                    if not path.is_file() or not path.stat().st_size:
                        raise ValueError("missing or empty catalog image file")
                    urls.add(resource.url)
    return imaged, len(urls)


def _review_detail(detail: EntryDetailService, entity: str) -> dict:
    response = detail.get_detail(entity)
    sections = {s.kind: s for s in response.sections}
    acquisition = sections.get("acquisition")
    geo = sections.get("geography")
    geography = geo.data if geo else None
    return {
        "acquisition": acquisition.availability if acquisition else "not_applicable",
        "clue_sources": sorted({r.source_id for r in acquisition.source_refs})
        if acquisition and acquisition.availability == "partial" else [],
        "location_links": sum(link.relation == "location" for link in geography.links) if geography else 0,
        "map_images": len(geography.map_images) + int(geography.map_image is not None) if geography else 0,
        "drops": sections["drops"].availability if "drops" in sections else None,
    }


def _dataset_report(
    repo: DetailReadOnlyRepository, publication: Publication, images: EntryImageStore,
    base_images: EntryImageStore | None, sample_size: int, review_all: bool,
) -> dict[str, Any]:
    dataset = publication.identity.dataset
    source = repo.manifest["rag_baseline"]
    if (repo.manifest["database_sha256"] != publication.detail_sha256
            or source["database_sha256"] != publication.rag_sha256
            or source["build_id"] != images.rag_build_id):
        raise ValueError("publication or RAG pairing mismatch")
    if images.mapping_meta and (images.mapping_meta["target_release"] != publication.identity.release
                                or repo.build_id not in images.mapping_build_ids):
        raise ValueError("image mapping publication mismatch")
    with closing(CatalogService(repo)) as catalog, closing(SearchService(repo, defer_retrieval=True)) as search:
        search.serving_dataset_id = dataset
        detail = EntryDetailService(search)
        rows = _catalog_rows(catalog)
        imaged, checked = _image_bindings(catalog, images, base_images)
        gaps = catalog_gaps(rows, imaged)
        audit = audit_acquisitions(
            repo.iter_acquisitions(), catalog.member_ids, dataset=dataset,
            build_id=repo.build_id, project=detail.project_acquisition,
        )
        filtered = audit.filtered_articles
        types = {r["id"]: r["type"] for r in rows if r["id"] in filtered}
        sample = sample_gaps(types, limit=sample_size)
        reviewed = sorted(filtered) if review_all else sample
        details = {key: _review_detail(detail, key) for key in reviewed}
        return {
            "publication": publication.model_dump(mode="json"), "detail_build": repo.build_id,
            "rag_build": source["build_id"], "images": {
                "version": images.version, "manifest_sha256": images.manifest_sha256,
                "mapping_sha256": images.mapping_sha256, "checked_urls": checked,
            },
            "catalog": gaps, "acquisitions": audit.report(),
            "fully_filtered_entity_ids": sorted(audit.filtered_entities),
            "fully_filtered_articles": {key: {"type": types[key], "routes": audit.review[key]}
                                        for key in sorted(filtered)},
            "review": {
                "every_filtered_article": len(details) == len(filtered), "sample": sample,
                "by_type": Counter(types[key] for key in sample),
                "acquisition": Counter(r["acquisition"] for r in details.values()),
                "details": details,
            },
        }


def _standard_routes(source: Path, pub: Publication) -> int:
    manifest = json.loads((source.parent / "overlay-manifest.json").read_bytes())
    hashes = manifest["artifacts"]
    if (manifest["dataset"] != pub.identity.dataset or manifest["release"] != pub.identity.release
            or hashes["rag_database_sha256"] != pub.rag_sha256
            or hashes["detail_database_sha256"] != pub.detail_sha256
            or hashes["standard_sqlite_sha256"] != sha256(source)):
        raise ValueError("unbound standard catalog")
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        release, = conn.execute(
            "SELECT id FROM releases WHERE game=? AND dataset=? AND version=?",
            (pub.identity.game, pub.identity.dataset, pub.identity.release),
        )
        count = 0
        for key, method, param, locator in conn.execute("SELECT release,method,param_row,record FROM routes"):
            if key != release[0] or is_global_merchant(method, param, locator):
                raise ValueError("foreign or global merchant standard route")
            count += 1
        return count


def _check_shop_layers(entry: dict, root: Path, pub: Publication, standard: Path | None, detail_count: int) -> dict:
    with ReadOnlyRepository.open_current(root / entry["rag_root"]) as repo:
        if repo.build_id != entry["rag_build_id"] or repo.manifest["database_sha256"] != pub.rag_sha256:
            raise ValueError("unbound RAG catalog")
        count = 0
        for row in repo.iter_acquisitions():
            if is_global_merchant(row["acquisition_type"], row.get("local_param_row_id"), row.get("source_record_id")):
                raise ValueError("unexpected global merchant item in RAG")
            count += 1
    return {
        "standard": _standard_routes(standard, pub) if standard else None,
        "rag": count, "detail": detail_count,
    }


def audit_publications(
    *, registry: Path, base_detail: Path, base_images: Path,
    sample_size: int, review_all: bool, tht_standard: Path | None = None,
) -> dict:
    """Inspect only the specified local inputs. Missing layers never count as checked."""
    manifest = json.loads(registry.read_bytes())
    if manifest["schema_version"] != 2:
        raise ValueError("a versioned registry is required")
    root = registry.parent
    pub = Publication.model_validate(manifest["base"])
    if pub.identity.dataset != "eldenring":
        raise ValueError("original dataset required")
    with DetailReadOnlyRepository.open_current(base_detail) as repo:
        original = EntryImageStore(base_images, rag_build_id=repo.manifest["rag_baseline"]["build_id"])
        results = {"eldenring": _dataset_report(repo, pub, original, None, sample_size, review_all)}
    for entry in manifest["datasets"]:
        pub = Publication.model_validate(entry["publication"])
        dataset = pub.identity.dataset
        if dataset != entry["id"] or dataset in results:
            raise ValueError("duplicate or inconsistent dataset")
        mapping = entry.get("image_mapping_manifest")
        images = EntryImageStore(
            root / entry["images_root"] if entry.get("images_root") else None,
            rag_build_id=entry["rag_build_id"], dataset_id=dataset, api_prefix=f"/datasets/{dataset}",
            mapping_manifest_path=root / mapping if mapping else None, source_stores={"eldenring": original},
        )
        with DetailReadOnlyRepository.open_current(root / entry["detail_root"]) as repo:
            if repo.build_id != entry["detail_build_id"]:
                raise ValueError("detail build does not match registry")
            report = _dataset_report(repo, pub, images, original, sample_size, review_all)
        if dataset == "the-hollow-throne":
            report["checked_for_global_merchant"] = _check_shop_layers(
                entry, root, pub, tht_standard, report["acquisitions"]["totals"]["rows"],
            )
        results[dataset] = report
    if tht_standard and "the-hollow-throne" not in results:
        raise ValueError("unregistered standard source")
    return {"schema_version": 1, "purpose": "private-review-only", "datasets": results}
