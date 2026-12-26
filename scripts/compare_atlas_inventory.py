"""Compare two prepared Mod guide folders locally, without opening databases or images.

Supply the corresponding reviewed-icons.jsonl files to compare original artwork.
Prepared image manifests identify the WebP release, not the original files.
Only aggregate counts, release identifiers and bounded entity ID samples are printed.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any, Iterable, get_args

from elden_rag.domain.entry_images import EntryImage
from elden_rag.domain.guide import guide_id
from elden_rag.domain.mod_items import ModItemManifest
from elden_rag.domain.p0 import EntityType
from elden_rag.ingest.mod_guide import Guide, GuideEntry, GuideLink, load_guide


class InventoryError(ValueError):
    """Only fixed error codes may be emitted by the CLI."""


class Unsupported(InventoryError):
    pass


def _unique(pairs: list[tuple[str, Any]]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise InventoryError("duplicate_json_key")
    return obj


def _object(raw: bytes) -> dict:
    data = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(data, dict):
        raise Unsupported("expected_json_object")
    return data


def _local(path: Path) -> Path:
    if path.drive.startswith("\\\\") or path.is_symlink():
        raise InventoryError("expected_local_input")
    return path.resolve(strict=True)


def _child(root: Path, name: str) -> Path:
    path = _local(root / name)
    if path.parent != root:
        raise InventoryError("input_outside_collection")
    return path


def _require(value: object, pattern: str, reason: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise InventoryError(reason)
    return value


def _entries(guide: Guide) -> dict[str, GuideEntry]:
    return {f"er:{row.kind}:{guide.manifest.dataset}-{row.slug}": row for row in guide.rows}


def _read_source(root: Path, cards: ModItemManifest) -> Guide | None:
    # Staged local-atlas bundles deliberately omit the reviewed source directory.
    if not (root / "source").exists() and not (root / "source").is_symlink():
        return None
    folder = _child(root, "source")
    if _object(_child(folder, "manifest.json").read_bytes()).get("format") != "mod-guide-v1":
        raise Unsupported("guide_format")
    try:
        guide = load_guide(folder)
    except ValueError:
        raise InventoryError("invalid_guide_source") from None
    if (guide.manifest.dataset, guide.manifest.edition) != (cards.dataset, cards.edition):
        raise InventoryError("guide_identity_mismatch")
    rows = _entries(guide)
    for eid, card in cards.items.items():
        row = rows.get(eid)
        if (not row or not row.summary_zh.startswith(card.summary_zh)
                or not row.summary_en.startswith(card.summary_en)
                or not {(s.url, s.revision, s.locator) for s in card.sources}.issubset(
                    {(s.url, s.revision, s.locator) for s in row.sources})):
            raise InventoryError("unbound_guide_card")
    return guide


def _image_version(root: Path, cards: ModItemManifest, icons: dict[str, str]) -> str | None:
    if not cards.images_sha256:
        if icons or (root / "images" / "manifest.json").exists():
            raise InventoryError("unbound_icons")
        return None
    raw = _child(_child(root, "images"), "manifest.json").read_bytes()
    if sha256(raw).hexdigest() != cards.images_sha256:
        raise InventoryError("images_digest_mismatch")
    obj = _object(raw)
    if obj.get("schema_version") != 1:
        raise Unsupported("images_format")
    version = _require(obj["asset_version"], r"ei-[0-9a-f]{16}", "invalid_asset_version")
    if (obj.get("rag_build_id") != cards.rag_build_id
            or obj.get("detail_build_ids") != [cards.detail_build_id]
            or not icons or obj["entries"].keys() != icons.keys()):
        raise InventoryError("images_identity_mismatch")
    for value in obj["entries"].values():
        image = EntryImage.model_validate(value, strict=True)
        prefix = f"/media/entry-images/{version}/"
        if (image.alternatives or not image.detail.url.startswith(prefix + "detail/")
                or not image.thumbnail.url.startswith(prefix + "thumb/")):
            raise InventoryError("invalid_icon_resource")
    return version


def _originals(path: Path | None, owners: dict[str, str], icons: dict[str, str]) -> dict[str, str]:
    # The review file is supplied by the caller. Neither 'image' nor 'image_url'
    # is a file to read. Require the exact slug set and the corresponding attribution.
    result: dict[str, str] = {}
    if path is not None:
        for raw in _local(path).read_bytes().splitlines():
            row = _object(raw)
            if not {"slug", "sha256", "image_url"} <= row.keys():
                raise Unsupported("reviewed_icons_format")
            eid = owners.get(row["slug"])
            if eid not in icons or eid in result or row["image_url"] != icons[eid]:
                raise InventoryError("reviewed_icon_identity_mismatch")
            result[eid] = _require(row["sha256"], r"[0-9a-f]{64}", "invalid_original_sha256")
        if result.keys() != icons.keys():
            raise InventoryError("incomplete_reviewed_icons")
    return result


@dataclass(frozen=True)
class Inventory:
    cards: ModItemManifest
    asset_version: str | None
    icons: dict[str, str]
    originals: dict[str, str]
    guide: Guide | None

    def versions(self) -> dict:
        return dict(edition=self.cards.edition, rag_build_id=self.cards.rag_build_id,
                    detail_build_id=self.cards.detail_build_id, asset_version=self.asset_version)

    def counts(self) -> dict[str, int | None]:
        items = self.cards.items.values()
        return dict(
            cards=len(items), illustrated=len(self.icons), reviewed_icon_hashes=len(self.originals),
            facts=sum(len(item.facts) for item in items),
            card_sources=sum(len(item.sources) for item in items),
            with_acquisition=sum(bool(item.acquisition_types) for item in items),
            acquisition_types=sum(len(item.acquisition_types) for item in items),
            acquisition_evidence=sum(len(item.acquisition_evidence) for item in items),
            entries=len(self.guide.rows) if self.guide else None,
            entry_sources=sum(len(row.sources) for row in self.guide.rows) if self.guide else None,
            links=len(self.guide.links) if self.guide else None,
        )


def read_inventory(directory: Path, reviewed_icons: Path | None = None) -> Inventory:
    root = _local(directory)
    if not (root / "registration.json").is_file():
        raise Unsupported("expected_prepared_collection")
    record = _object(_child(root, "registration.json").read_bytes())
    if not record.get("mod_items_sha256"):
        raise Unsupported("missing_mod_inventory")
    key = guide_id(record["id"])
    edition = _require(record["version"], r"[a-zA-Z0-9][a-zA-Z0-9.+_-]{0,199}", "invalid_edition")
    rag = _require(record["rag_build_id"], r"p1-[0-9a-f]{16}", "invalid_rag_build")
    detail = _require(record["detail_build_id"], r"p5-[0-9a-f]{16}", "invalid_detail_build")
    if record["publication"]["identity"] != dict(dataset=key, release=edition, game="eldenring"):
        raise InventoryError("publication_identity_mismatch")

    # A copied registration may contain absolute paths into another release.
    # The fixed sibling files are the only inputs used for the comparison.
    raw = _child(root, "mod-items.json").read_bytes()
    if sha256(raw).hexdigest() != record["mod_items_sha256"]:
        raise InventoryError("cards_digest_mismatch")
    data = _object(raw)
    if data.get("format") != "mod-items-v1":
        raise Unsupported("mod_items_format")
    cards = ModItemManifest.model_validate(data)
    if (cards.dataset, cards.edition, cards.rag_build_id, cards.detail_build_id) != (key, edition, rag, detail):
        raise InventoryError("cards_identity_mismatch")
    owners: dict[str, str] = {}
    icons: dict[str, str] = {}
    for eid, item in cards.items.items():
        match = re.fullmatch(rf"er:([a-z_]+):{key}-([a-z0-9]+(?:-[a-z0-9]+)*)", eid)
        if (not match or match[1] not in get_args(EntityType) or len(match[2]) > 80
                or match[2] in owners):
            raise InventoryError("invalid_or_ambiguous_card_id")
        owners[match[2]] = eid
        if item.image_url:
            icons[eid] = item.image_url
    return Inventory(cards, _image_version(root, cards, icons), icons,
                     _originals(reviewed_icons, owners, icons), _read_source(root, cards))


def _delta(before: int | None, after: int | None) -> dict:
    return dict(before=before, after=after, delta=None if None in (before, after) else after - before)


def _links(guide: Guide, entries: dict[str, GuideEntry]) -> dict[tuple[str, str, str], GuideLink]:
    ids = {entry.slug: eid for eid, entry in entries.items()}
    return {(ids[link.from_slug], ids[link.to_slug], link.kind): link for link in guide.links}


def compare(before: Inventory, after: Inventory, examples: int = 3) -> dict:
    if before.cards.dataset != after.cards.dataset:
        raise InventoryError("different_datasets")
    if not 0 <= examples <= 20:
        raise InventoryError("examples_out_of_range")

    def sample(ids: Iterable[str]) -> dict:
        values = list(ids)
        return dict(count=len(values), examples=sorted(set(values))[:examples])

    old, new = before.cards.items, after.cards.items
    common = old.keys() & new.keys()
    shared_icons = before.icons.keys() & after.icons.keys()
    known = before.originals.keys() & after.originals.keys()
    lost = before.icons.keys() - after.icons.keys()
    changes = dict(
        cards_added=sample(new.keys() - old.keys()), cards_removed=sample(old.keys() - new.keys()),
        icons_added=sample(after.icons.keys() - before.icons.keys()),
        icons_lost=sample(lost), icons_lost_on_retained_cards=sample(lost & common),
        icon_attribution_changed=sample(e for e in shared_icons if before.icons[e] != after.icons[e]),
        original_sha256_unknown=sample(shared_icons - known),
        original_sha256_changed=(sample(e for e in known if before.originals[e] != after.originals[e])
                                 if known == shared_icons else None),
        summary_changed=sample(e for e in common if (old[e].summary_zh, old[e].summary_en)
                               != (new[e].summary_zh, new[e].summary_en)),
    )
    for field in ("facts", "sources", "acquisition_types", "acquisition_evidence"):
        changes[field + "_changed"] = sample(e for e in common if getattr(old[e], field) != getattr(new[e], field))

    unsupported = []
    for name, inv in (("before", before), ("after", after)):
        if inv.icons and not inv.originals:
            unsupported.append(name + ".original_sha256")
        if not inv.guide:
            unsupported.append(name + ".guide_source")
        if not any("acquisition_evidence" in card.model_fields_set for card in inv.cards.items.values()):
            unsupported.append(name + ".embedded_acquisition_evidence")
    by_kind = None
    if before.guide and after.guide:
        prior, current = _entries(before.guide), _entries(after.guide)
        retained = prior.keys() & current.keys()
        changes.update(
            entries_added=sample(current.keys() - prior.keys()), entries_removed=sample(prior.keys() - current.keys()),
            entry_names_changed=sample(e for e in retained if (prior[e].zh, prior[e].en)
                                       != (current[e].zh, current[e].en)),
            entry_aliases_changed=sample(e for e in retained if prior[e].aliases != current[e].aliases),
            entry_sources_changed=sample(e for e in retained if prior[e].sources != current[e].sources),
        )
        a, b = _links(before.guide, prior), _links(after.guide, current)
        counts_a, counts_b = (Counter(key[2] for key in links) for links in (a, b))
        by_kind = {k: _delta(counts_a[k], counts_b[k]) for k in sorted(counts_a.keys() | counts_b.keys())}
        # Count directed edges. Multiple changed edges may share a source ID.
        changes.update(
            links_added=sample(key[0] for key in b.keys() - a.keys()),
            links_removed=sample(key[0] for key in a.keys() - b.keys()),
            link_evidence_changed=sample(key[0] for key in a.keys() & b.keys() if a[key] != b[key]),
        )
    counts_before, counts_after = before.counts(), after.counts()
    return dict(status="ok", dataset=before.cards.dataset, before=before.versions(), after=after.versions(),
                totals={k: _delta(v, counts_after[k]) for k, v in counts_before.items()},
                link_kinds=by_kind, changes=changes, unsupported=unsupported)


def _text(report: dict) -> str:
    if report["status"] != "ok":
        return f"{report['status']} {report['reason']}"
    lines = [report["dataset"]]
    for key, value in report["before"].items():
        lines.append(f"{key}  {value or '-'} -> {report['after'][key] or '-'}")
    for name, row in (report["totals"] | (report["link_kinds"] or {})).items():
        delta = f"{row['delta']:+d}" if row["delta"] is not None else "unsupported"
        lines.append(f"{name}  {row['before']} -> {row['after']}  ({delta})")
    for name, row in report["changes"].items():
        if row is None:
            lines.append(name + "  unsupported")
        elif row["count"] or name in {"cards_added", "cards_removed", "icons_lost", "original_sha256_changed"}:
            lines.append(f"{name}  {row['count']}  {' '.join(row['examples'])}".rstrip())
    if report["unsupported"]:
        lines.append("unsupported  " + ", ".join(report["unsupported"]))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("before", "after"):
        parser.add_argument(option, type=Path, help="prepared collection directory")
        parser.add_argument(f"--{option}-icons", type=Path, help="matching reviewed-icons.jsonl")
    parser.add_argument("--json", action="store_true", help="print a single JSON object")
    parser.add_argument("--examples", default=3, type=int, help="example IDs per change, from 0 to 20")
    args = parser.parse_args(argv)
    try:
        report = compare(read_inventory(args.before, args.before_icons),
                         read_inventory(args.after, args.after_icons), args.examples)
    except InventoryError as exc:
        report = dict(status="unsupported" if isinstance(exc, Unsupported) else "error", reason=str(exc))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        report = dict(status="error", reason="invalid_or_unreadable_inventory")
    print(json.dumps(report, sort_keys=True) if args.json else _text(report))
    return 0 if report["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
