"""Read a pinned local extension of one specific guide build."""
from __future__ import annotations

from collections.abc import Collection
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any, get_args

from elden_rag.domain.dataset import Evidence, Release
from elden_rag.domain.guide import guide_id
from elden_rag.domain.mod_items import ModItem, ModItemManifest, ModItemSource
from elden_rag.domain.p0 import EntityType
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.entry_images import EntryImageStore


_ENTITY_PREFIXES = frozenset(f"er:{kind}" for kind in get_args(EntityType))


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate mod item manifest key")
    return obj


def _check_icons(manifest: ModItemManifest, images: EntryImageStore | None) -> None:
    illustrated = {key for key, item in manifest.items.items() if item.image_url}
    if images is None:
        if illustrated or manifest.images_sha256:
            raise ValueError("missing declared mod images")
        return
    if (not illustrated or not images.version or manifest.images_sha256 != images.manifest_sha256
            or images.native_build_ids != {manifest.rag_build_id, manifest.detail_build_id}
            or images.dataset_id != manifest.dataset or images.rag_build_id != manifest.rag_build_id
            or illustrated != images.images.keys() or images.mapping_meta or images.mapped_images):
        raise ValueError("mod images do not match their attributed entries")

    # The release tag commits to the actual two WebP files for every reviewed ID.
    # A manifest digest alone cannot detect swapped or overwritten image files.
    signature = sha256()
    prefix = f"/datasets/{manifest.dataset}/media/entry-images/{images.version}"
    for key in sorted(illustrated):
        signature.update(key.encode())
        image = images.images[key]
        if image.alternatives:
            raise ValueError("unattributed mod image variant")
        for kind, resource in (("detail", image.detail), ("thumb", image.thumbnail)):
            filename = resource.url.rsplit("/", 1)[-1]
            path = images.file(images.version, kind, filename)
            if path is None or resource.url != f"{prefix}/{kind}/{filename}":
                raise ValueError("unscoped mod image resource")
            signature.update(sha256(path.read_bytes()).digest())
    if images.version != "ei-" + signature.hexdigest()[:16]:
        raise ValueError("mod image content does not match the registered release")


def _matches_source(owner: Release, source: ModItemSource, ref: dict[str, Any]) -> bool:
    if ref.get("url") != source.url or ref.get("revision") != source.revision:
        return False
    # Runtime sources retain the digest of the full review, including the locator
    # and release. Both orderings of the required usage permissions are valid.
    for uses in (("local", "display"), ("display", "local")):
        proof = Evidence(owner=owner, source=source.url, revision=source.revision, locator=source.locator,
                         license=ref["license"], reviewed=True, uses=uses)
        raw = json.dumps(proof.model_dump(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        if ref.get("source_id") == f"{owner.dataset}:{sha256(raw.encode()).hexdigest()}":
            return True
    return False


def check_mod_sources(
    items: dict[str, ModItem], owner: Release, repository: DetailReadOnlyRepository,
) -> None:
    if repository.public_only or not repository.is_mod_guide or repository.guide_dataset_id != owner.dataset:
        raise ValueError("mod items require an independent local guide")
    records = repository.get_entities_many(items)
    chunks = repository.chunks_for_entities(items, limit=2)
    for eid, card in items.items():
        record = records.get(eid)
        if (not record or record.get("subcategory") != "mod_guide"
                or record.get("entity_type") != eid.split(":")[1]
                or not (record.get("description") or "").startswith(card.summary_zh)
                or not any(chunk.get("language") == "en" and chunk.get("rule_version") == "mod-guide-v1"
                           and chunk["text"].startswith(record["name_en"] + "\n\n" + card.summary_en)
                           for chunk in chunks.get(eid, ()))):
            raise ValueError("mod item does not match its bilingual guide entry")
        refs = record.get("source_refs") or []
        if (not refs or any(ref.get("dataset") != owner.dataset or ref.get("table") != "mod_guide"
                            or ref.get("record_ids") != [eid] for ref in refs)
                or not all(any(_matches_source(owner, source, ref) for ref in refs) for source in card.sources)):
            raise ValueError("mod item does not match its reviewed sources")


def read_mod_items(
    path: Path, *, digest: str, dataset: str, edition: str, rag_build: str,
    detail_build: str, article_ids: Collection[str], images: EntryImageStore | None,
) -> dict[str, ModItem]:
    guide_id(dataset)
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("mod item manifest digest mismatch")
    manifest = ModItemManifest.model_validate(json.loads(raw, object_pairs_hook=_unique))
    if (manifest.dataset, manifest.edition, manifest.rag_build_id, manifest.detail_build_id) != (
            dataset, edition, rag_build, detail_build):
        raise ValueError("mod item manifest does not match registered guide")
    for key in manifest.items:
        prefix, _, slug = key.rpartition(":")
        if (key not in article_ids or prefix not in _ENTITY_PREFIXES or not slug.startswith(dataset + "-")
                or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug[len(dataset) + 1:])
                or len(slug) > len(dataset) + 81):
            raise ValueError("unbound mod item")
    _check_icons(manifest, images)
    return manifest.items
