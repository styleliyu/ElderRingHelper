"""Explicit, offline migration of a full guide cache after reviewed native icon additions.

No inference or package publication. Any mismatch requires the ordinary build.
The previous package, cache, and native reviews are strictly read-only.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from elden_rag.domain.mod_items import ModItemManifest
from elden_rag.evaluation.build import guide_vector_reuse as cache
from elden_rag.evaluation.build.package import require_private_output
from elden_rag.ingest.mod_guide import Guide, load_guide

if __package__:
    from . import estimate_guide_vectors as estimate, prepare_mod_collection as prepare
else:
    import estimate_guide_vectors as estimate
    import prepare_mod_collection as prepare


def _require(condition: object, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _json(path: Path) -> dict:
    return cache._metadata(cache._local(path).read_bytes())


def _by_slug(folder: Path, filename: str) -> dict[str, dict]:
    result = {}
    for line in prepare._review_lines(folder, filename, required=True):
        row = cache._metadata(line)
        slug = row["slug"]
        _require(slug not in result, "duplicate native review record")
        result[slug] = row
    return result


def _same_guide(old: Guide, new: Guide) -> set[str]:
    fields = {"entries_sha256", "edition"}
    _require(old.manifest.edition != new.manifest.edition, "expected a new guide edition")
    _require(old.manifest.model_dump(exclude=fields) == new.manifest.model_dump(exclude=fields)
             and old.links == new.links, "changed guide scope, licensing or citations")
    additions = set()
    for prior, current in zip(old.rows, new.rows, strict=True):
        _require(prior.model_copy(update={"sources": current.sources}) == current,
                 "changed identity, text, aliases or entry order")
        if prior.sources != current.sources:
            _require(prior.sources == current.sources[:-1], "only one appended icon source is allowed")
            additions.add(current.slug)
    _require(additions, "no new icon sources")
    return additions


def _check_native(record: dict, decision: dict, item: dict, source: dict,
                  raw: dict, icon: prepare.ReviewedIcon, folder: Path, label: str) -> None:
    from PIL import Image

    key = record["review_key"]
    _require(key == cache._digest({k: v for k, v in record.items() if k != "review_key"})
             and decision["review_key"] == key and decision["approved"] is True
             and isinstance(decision["reason"], str) and len(decision["reason"].strip()) >= 10,
             "native review is missing, stale or unapproved")
    slug, number = icon.slug, record["icon_id"]
    family = {
        "weapon": "Weapon", "shield": "Weapon", "ammo": "Weapon",
        "armor": "Protector", "talisman": "Accessory", "ash_of_war": "Gem",
        "consumable": "Goods", "item": "Goods", "material": "Goods", "spirit_ash": "Goods",
        "sorcery": "Goods", "incantation": "Goods",
    }.get(raw["kind"])
    icon_fields = ("iconIdM", "iconIdF") if family == "Protector" else ("iconId",)
    _require(family and item["family"] == family + "Name" and item["table"] == "EquipParam" + family
             and item["status"] == "matching" and type(item["row_id"]) is int and item["row_id"] >= 0
             and all(type(item["fields"].get(k)) is int and item["fields"][k] == number for k in icon_fields)
             and item["param_file"] == f"params/EquipParam{family}.csv"
             and re.fullmatch(rf"fmg/engus/{family}Name(?:_dlc\d+)?\.csv", item["fmg_file"]),
             "wrong equipment table, native row or icon field")
    _require(type(number) is int and number > 0 and type(decision["icon_id"]) is int
             and number == decision["icon_id"] == item["icon_id"]
             and record["slug"] == decision["slug"] == slug == raw["slug"]
             and record["package"] == source["source_sha256"]
             and record["dataset"] == source["dataset"] and record["version"] == source["version"]
             and record["fmg_name"] == item["name"] == raw["en"] and item["language"] == "engus"
             and all(record[k] == item[k] for k in ("row_id", "param_file", "fmg_file"))
             and all(cache._SHA.fullmatch(record[k]) for k in ("package", "tpf", "dds", "item")),
             "native package, identity or icon number mismatch")
    _require(icon.image == f"images/{slug}.png" and icon.sha256 == record["png_sha256"]
             and icon.image_url == source["source_url"] == raw["sources"][-1]["url"]
             and re.fullmatch(r"SB_Icon_\d{2}(?:_dlc_[A-Z])?\.dds", record["file"]),
             "unbound native menu image")
    before = {k: v for k, v in raw.items() if k not in ("image", "image_url")}
    before["sources"] = before["sources"][:-1]
    _require(cache._digest(before) == record["card"], "changed native review input card")
    method = record["method"]
    if method in {"fingerprint", "shared-fingerprint", "night-pose-fingerprint"}:
        review = "ID fingerprint"
    elif method in {"identity-review", "staff-review"}:
        review = "model review"
    elif method in {"night-extra", "clever-item"}:
        review = "item review"
    else:
        raise ValueError("unrecognized native review method")
    x, y, right, bottom = record["box"]
    _require(all(type(v) is int and v >= 0 for v in record["box"])
             and record["xy"] == [x, y] and right - x == bottom - y == 160,
             "invalid native menu bounds")
    locator = (f"Native menu atlas · 01_common · {Path(record['fmg_file']).name} → "
               f"{Path(record['param_file']).name} / {record['row_id']} → {record['file']} · {review} · "
               f"iconId {number} · x={x}, y={y}, 160×160 px")
    added = raw["sources"][-1]
    _require(added["locator"] == locator and added["revision"] in {
        f"{title} · {source['version']} · local item identity and icon only" for title in (label, source["dataset"])
    }, "invalid native image location or version")
    path = folder / icon.image
    _require(not path.is_symlink() and path.resolve().parent == folder / "images", "nonlocal icon path")
    prepare._webp(folder, icon)
    data = path.read_bytes()
    _require(sha256(data).hexdigest() == icon.sha256, "changed reviewed PNG")
    with Image.open(BytesIO(data), formats=["PNG"]) as image:
        _require(image.mode == "RGBA" and image.size == (160, 160)
                 and sha256(image.tobytes()).hexdigest() == record["rgba_sha256"],
                 "reviewed native icon pixels differ")


def _icons(cards: Path, exports: Path, old: Guide, new: Guide, original: ModItemManifest,
           reviewed: dict[str, prepare.Card]) -> int:
    added = _same_guide(old, new)
    icons = prepare._reviewed_icons(cards, reviewed)
    decisions = _by_slug(cards.parent, "decisions.jsonl")
    candidates = _by_slug(cards.parent, "candidates.jsonl")
    _require(added == icons.keys() == decisions.keys() and added <= candidates.keys(),
             "added sources and reviewed icons differ")
    _require(original.items.keys() == reviewed.keys(), "changed collection membership")
    source = _json(exports / "source.json")
    _require(source["dataset"] == old.manifest.dataset and source["language"] == "engus"
             and source["source_url"] in {
        ref.url for entry in old.rows for ref in entry.sources
    } and all(spec.edition.startswith(source["version"] + "-guide-") for spec in (old.manifest, new.manifest)),
             "different native dataset, source URL or game version")
    wanted = {candidates[slug]["item"] for slug in added}
    index = {}
    for line in prepare._review_lines(exports, "items.jsonl", required=True):
        item = cache._metadata(line)
        key = cache._digest(item)
        if key in wanted:
            _require(key not in index, "ambiguous native item")
            index[key] = item
    _require(index.keys() == wanted and len(wanted) == len(added), "missing or shared native item")
    raw = _by_slug(cards, "items.jsonl")
    if (cards / "extras.jsonl").exists():
        raw.update(_by_slug(cards, "extras.jsonl"))
    pixels = set()
    for eid, card in reviewed.items():
        prior, current = original.items[eid], card.display
        _require(card.sources == prepare.Card.model_validate_json(cache._canonical(raw[card.slug])).sources,
                 "card changed during the review")
        if card.slug not in added:
            _require(current == prior, "changed non-illustrated card")
            continue
        _require(prior.image_url is None and current.sources[:-1] == prior.sources
                 and current.model_copy(update=dict(sources=prior.sources, image_url=None)) == prior,
                 "changed facts, acquisition evidence or existing sources")
        record = candidates[card.slug]
        _check_native(record, decisions[card.slug], index[record["item"]], source, raw[card.slug],
                      icons[card.slug], cards, old.manifest.label_en.removesuffix(" · Mod Compendium"))
        pixels.add(record["rgba_sha256"])
    _require(len(pixels) == len(added), "duplicate icon pixels across cards")
    return len(added)


def _migrate(old: Guide, new: Guide, config: dict, runtime: Path, source: Path, output: Path) -> dict:
    import numpy as np

    candidate = cache.EmbeddingCandidate.from_mapping(config["candidate"])
    protocol = cache.EmbeddingProtocol.from_mapping(config["protocol"])
    encoder, files = cache._encoder_binding(candidate, protocol, runtime, config["chunk_schema_sha256"])
    left, right = estimate._project(old), estimate._project(new)
    for a, b in zip(left, right, strict=True):
        _require({k: v for k, v in a.items() if k != "sources"} == {k: v for k, v in b.items() if k != "sources"}
                 and protocol.document_text(a) == protocol.document_text(b), "changed encoder input or chunk order")
    dataset = old.manifest.dataset
    original = cache._batches(left, dataset, protocol)
    target = cache._batches(right, dataset, protocol)
    _require([batch.rows for batch in original] == [batch.rows for batch in target],
             "changed batch layout, padding peers or row order")
    header = dict(format=cache._FORMAT, dataset=dataset, encoder_sha256=encoder,
                  dimension=candidate.embedding_dimension, batch_size=cache._BATCH_SIZE, dtype="<f4")
    matrix = np.empty((len(left), candidate.embedding_dimension), dtype=np.float32)
    hits = cache._restore(source, header, original, matrix)
    layout = _json(source / "manifest.json")["batches"]
    _require(len(hits) == len(original) and [(row["key"], row["count"]) for row in layout]
             == [(batch.key, len(batch.rows)) for batch in original], "not the full previous guide cache")
    cache._unchanged(files)
    cache._publish(output, header, target, matrix)
    return dict(dataset=dataset, rows=len(left), batches=len(target), encoded_rows=0)


def reuse(*, previous: Path, cards: Path, native_exports: Path, edition: str,
          vector_cache_in: Path, output: Path, guide: Path | None = None) -> dict:
    previous, cards, exports = map(cache._local, (previous, cards, native_exports))
    request = cache.GuideVectorCache(source=vector_cache_in, output=output)
    request.require_separate(previous, cards.parent, exports, guide)
    assert request.source and request.output
    require_private_output(request.output)
    old = load_guide(previous / "source")
    package = prepare.check_guide(previous / "package", previous / "source")
    registration = _json(previous / "registration.json")
    raw = cache._local(previous / "mod-items.json").read_bytes()
    _require(sha256(raw).hexdigest() == registration["mod_items_sha256"], "changed previous display records")
    original = ModItemManifest.model_validate_json(raw)
    _require(original.dataset == registration["id"] == old.manifest.dataset
             and original.edition == registration["version"] == old.manifest.edition
             and registration["publication"] == package.publication.model_dump(mode="json")
             and all(getattr(original, key) == registration[key] == package.report[key]
                     for key in ("rag_build_id", "detail_build_id")), "unbound previous guide")
    config = _json(previous / "package/rag" / original.rag_build_id / "hybrid/vector-manifest.json")
    runtime = cache._local(Path(registration["runtime_manifest_path"]))
    _require(config["build_id"] == original.rag_build_id
             and config["database_sha256"] == registration["publication"]["rag_sha256"]
             and config["selection"]["dataset_id"] == old.manifest.dataset
             and cache._local(Path(config["selection"]["runtime_manifest_path"])) == runtime,
             "foreign vector configuration")
    request.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=request.output.parent, prefix=".icon-review-") as temp:
        folder = Path(temp) / "source"
        reviewed = prepare._prepare_source(guide, cards, folder, edition, old.manifest.captured_at)
        new = load_guide(folder)
        count = _icons(cards, exports, old, new, original, reviewed)
        return dict(_migrate(old, new, config, runtime, request.source, request.output),
                    edition=edition, added_icons=count)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("previous", "cards", "native-exports", "vector-cache-in", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--edition", required=True)
    parser.add_argument("--guide", type=Path, help="Original input for base-guide expansions")
    try:
        print(json.dumps(reuse(**vars(parser.parse_args()))))
    except (ValueError, KeyError, TypeError, OSError, IndexError) as exc:
        parser.error(f"{exc}. Use the ordinary guide build instead.")


if __name__ == "__main__":
    main()
