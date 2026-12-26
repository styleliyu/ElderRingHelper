"""Build a private, searchable Mod collection from a first edition or an existing guide.

The input is a directory of reviewed bilingual cards and optional pictures. This
tool has no network or deployment step. Existing packages remain untouched.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import ExitStack
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
from os.path import samestat
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator

from elden_rag.domain.dataset import Digest
from elden_rag.domain.mod_items import AcquisitionType, ModAcquisition, ModItem, ModItemManifest
from elden_rag.domain.p0 import EntityType, StrictModel
from elden_rag.evaluation.build.guide_vector_reuse import GuideVectorCache
from elden_rag.evaluation.build.mod_guide import build_guide, check_guide
from elden_rag.evaluation.build.package import require_private_output
from elden_rag.ingest.mod_guide import (
    GUIDE_BODY_LIMIT, GuideEntry, GuideLink, GuideManifest, LinkText, Slug, Text, load_guide, normalized,
)
from elden_rag.ingest.review_input import parse_review
from elden_rag.retrieval.embedding import BUILD_CPU_THREADS, validate_build_cpu_threads


class FirstEdition(StrictModel):
    dataset: Text
    label: Text
    label_en: Text
    source_hosts: tuple[Text, ...] = Field(min_length=1)
    license: Text
    uses: tuple[Literal["local", "display"], ...]
    reviewed: Literal[True]


class ReviewedIcon(StrictModel):
    slug: Slug
    image: str
    image_url: str
    sha256: Digest


class ReviewedAcquisition(StrictModel):
    slug: Slug
    method: AcquisitionType
    evidence_zh: LinkText
    evidence_en: LinkText


class ReviewedAliasMove(StrictModel):
    slug: Slug
    alias: Text
    target_slug: Slug


class ReviewedReplacement(StrictModel):
    previous: GuideLink
    replacement: GuideLink


class Card(ModItem):
    slug: Slug
    kind: EntityType
    zh: Text
    en: Text
    aliases: tuple[Text, ...] = Field(default=(), max_length=64)
    image: str | None = None

    @model_validator(mode="after")
    def paired_image(self) -> Card:
        if bool(self.image) != bool(self.image_url):
            raise ValueError("a local picture and its public attribution must be supplied together")
        if self.image and self.kind in {"location", "character", "creature", "npc", "boss"}:
            raise ValueError("only independent menu icons can be illustrated")
        return self

    @property
    def display(self) -> ModItem:
        return ModItem.model_validate(self.model_dump(include=set(ModItem.model_fields)))


def _write(path: Path, value: object) -> str:
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def _review_lines(folder: Path, name: str, *, required: bool = False) -> list[bytes]:
    path = folder / name
    if path.is_symlink() or path.resolve().parent != folder.resolve():
        raise ValueError("review data outside the specified folder")
    if not required and not path.exists():
        return []
    return path.read_bytes().splitlines()


def _cited(card: Card | GuideEntry, zh: str, en: str) -> bool:
    if zh in card.summary_zh and en in card.summary_en:
        return True
    return isinstance(card, Card) and any(zh in f.value_zh and en in f.value_en for f in card.facts)


def _read_cards(folder: Path, originals: dict[str, GuideEntry] | None) -> dict[str, Card]:
    cards: dict[str, Card] = {}
    for name in ("items.jsonl", "extras.jsonl"):
        for number, line in enumerate(_review_lines(folder, name, required=name == "items.jsonl"), 1):
            card = parse_review(line, Card, f"{name}:{number}")
            if card.acquisition_types or card.acquisition_evidence:
                raise ValueError(f"{name}:{number}: supply acquisition evidence separately")
            prior = originals.get(card.slug) if originals is not None else None
            added = originals is not None and prior is None
            if card.slug in cards or added != (name == "extras.jsonl"):
                raise ValueError(f"{name}:{number}: duplicate or misplaced slug {card.slug}")
            if prior and (card.kind, card.zh, card.en) != (prior.kind, prior.zh, prior.en):
                raise ValueError(f"{name}:{number}: changed item identity {card.slug}")
            cards[card.slug] = card
    if not cards:
        raise ValueError("empty collection")
    methods: dict[str, list[AcquisitionType]] = defaultdict(list)
    routes: dict[str, list[ModAcquisition]] = defaultdict(list)
    for number, line in enumerate(_review_lines(folder, "reviewed-acquisitions.jsonl"), 1):
        tag = parse_review(line, ReviewedAcquisition, f"acquisitions:{number}")
        card = cards.get(tag.slug)
        if not card or not _cited(card, tag.evidence_zh, tag.evidence_en):
            raise ValueError(f"acquisitions:{number}: missing bilingual card evidence")
        if tag.method in methods[tag.slug]:
            raise ValueError(f"acquisitions:{number}: duplicate acquisition method")
        methods[tag.slug].append(tag.method)
        routes[tag.slug].append(ModAcquisition(method=tag.method, evidence_zh=tag.evidence_zh, evidence_en=tag.evidence_en))
    for slug, tags in methods.items():
        cards[slug] = cards[slug].model_copy(update={
            "acquisition_types": tuple(tags), "acquisition_evidence": tuple(routes[slug]),
        })
    return cards


def _reviewed_icons(folder: Path, cards: dict[str, Card]) -> dict[str, ReviewedIcon]:
    expected = {card.slug: card for card in cards.values() if card.image}
    icons: dict[str, ReviewedIcon] = {}
    for number, line in enumerate(_review_lines(folder, "reviewed-icons.jsonl"), 1):
        icon = parse_review(line, ReviewedIcon, f"icons:{number}")
        card = expected.get(icon.slug)
        if not card or icon.slug in icons or (card.image, card.image_url) != (icon.image, icon.image_url):
            raise ValueError(f"icons:{number}: duplicate icon or wrong item, file or source")
        icons[icon.slug] = icon
    if expected.keys() != icons.keys():
        raise ValueError("pictures require individual approval in reviewed-icons.jsonl")
    return icons


def _search_text(card: Card, lang: str, quotes: list[str]) -> str:
    # Keep the exact bilingual evidence for existing links. Facts are searchable
    # prose only, never eligible for numeric game-parameter filters.
    result = getattr(card, f"summary_{lang}")
    for quote in dict.fromkeys(quotes):
        if quote not in result:
            result += " " + quote
    for fact in card.facts:
        value = getattr(fact, f"value_{lang}")
        label = getattr(fact, f"label_{lang}")
        if value not in result:
            result += f" {label} {value}."
    if len(result) > GUIDE_BODY_LIMIT:
        raise ValueError(f"{card.slug}: {lang} search content exceeds {GUIDE_BODY_LIMIT} characters")
    return result


def _move_aliases(folder: Path, entries: dict[str, GuideEntry], cards: dict[str, Card]) -> None:
    """Retire a former family alias only when its own reviewed entry now answers it."""
    for number, line in enumerate(_review_lines(folder, "reviewed-aliases.jsonl"), 1):
        move = parse_review(line, ReviewedAliasMove, f"aliases:{number}")
        prior, source, target = entries.get(move.slug), cards.get(move.slug), cards.get(move.target_slug)
        if not prior or not source or not target or move.slug == move.target_slug or move.alias not in prior.aliases:
            raise ValueError(f"aliases:{number}: missing prior alias or separate reviewed items")
        key = normalized(move.alias)
        if key in map(normalized, (source.zh, source.en, *source.aliases)):
            raise ValueError(f"aliases:{number}: alias is still claimed by the original item")
        if key not in map(normalized, (target.zh, target.en, *target.aliases)):
            raise ValueError(f"aliases:{number}: alias must be searchable on the target item")
        kept = tuple(alias for alias in prior.aliases if alias != move.alias)
        entries[move.slug] = prior.model_copy(update={"aliases": kept})


def _replace_links(folder: Path, links: list[GuideLink], cards: dict[str, Card]) -> None:
    """Require an exact match of the superseded record, including its old evidence."""
    replaced: set[int] = set()
    for number, line in enumerate(_review_lines(folder, "reviewed-replacements.jsonl"), 1):
        change = parse_review(line, ReviewedReplacement, f"replacements:{number}")
        old, new = change.previous, change.replacement
        if old == new or (old.from_slug, old.to_slug) != (new.from_slug, new.to_slug):
            raise ValueError(f"replacements:{number}: expected a revision of the same endpoints")
        if old not in links or links.index(old) in replaced:
            raise ValueError(f"replacements:{number}: stale or already replaced link")
        witness = cards.get(new.evidence_slug)
        if not witness or not _cited(witness, new.evidence_zh, new.evidence_en):
            raise ValueError(f"replacements:{number}: missing bilingual card evidence")
        index = links.index(old)
        links[index] = new
        replaced.add(index)


def _prepare_source(guide_dir: Path | None, cards_dir: Path, out: Path, edition: str,
                    captured_at: date | None = None) -> dict[str, Card]:
    guide = load_guide(guide_dir) if guide_dir is not None else None
    entries = {r.slug: r for r in guide.rows} if guide else {}
    if guide:
        spec = guide.manifest
        if edition == spec.edition:
            raise ValueError("use a fresh collection edition")
    else:
        raw = b"\n".join(_review_lines(cards_dir, "collection.json", required=True))
        spec = parse_review(raw, FirstEdition, "collection.json")
    cards = _read_cards(cards_dir, entries if guide else None)
    evidence: dict[tuple[str, str], list[str]] = defaultdict(list)
    links = list(guide.links) if guide else []
    _move_aliases(cards_dir, entries, cards)
    _replace_links(cards_dir, links, cards)
    for number, line in enumerate(_review_lines(cards_dir, "reviewed-links.jsonl"), 1):
        link = parse_review(line, GuideLink, f"links:{number}")
        witness = cards.get(link.evidence_slug) or entries.get(link.evidence_slug)
        if not witness or not _cited(witness, link.evidence_zh, link.evidence_en):
            raise ValueError(f"links:{number}: missing bilingual evidence in endpoint")
        links.append(link)
    for link in links:
        for lang in ("zh", "en"):
            evidence[link.evidence_slug, lang].append(getattr(link, "evidence_" + lang))
    for slug, card in cards.items():
        existing = entries.get(slug)
        prior_sources = [s.model_dump() for s in existing.sources] if existing else []
        sources = [s.model_dump() for s in card.sources]
        sources.extend(s for s in prior_sources if s not in sources)
        aliases = list(existing.aliases) if existing else []
        for alias in card.aliases:
            if normalized(alias) not in map(normalized, [card.zh, card.en, *aliases]):
                aliases.append(alias)
        entries[slug] = GuideEntry(
            slug=slug, kind=card.kind, zh=card.zh, en=card.en, aliases=tuple(aliases), sources=tuple(sources),
            summary_zh=_search_text(card, "zh", evidence[slug, "zh"]),
            summary_en=_search_text(card, "en", evidence[slug, "en"]),
        )
    records = "".join(r.model_dump_json() + "\n" for r in entries.values()).encode()
    raw_links = "".join(link.model_dump_json(exclude_none=True) + "\n" for link in links).encode()
    hosts = {urlsplit(s.url).hostname for r in entries.values() for s in r.sources}
    if not guide and hosts != set(spec.source_hosts):
        raise ValueError("first edition sources must match the reviewed hosts")
    manifest = spec.model_dump(mode="json")
    manifest.update(format="mod-guide-v1", edition=edition, purpose="evaluation", source_hosts=sorted(hosts),
                    label=spec.label.removesuffix(" · 玩法指南").removesuffix(" · Mod 图鉴") + " · Mod 图鉴",
                    label_en=spec.label_en.removesuffix(" · Gameplay Guide").removesuffix(" · Mod Compendium") + " · Mod Compendium",
                    captured_at=(captured_at or date.today()).isoformat(),
                    links_sha256=sha256(raw_links).hexdigest() if links else None,
                    entries_sha256=sha256(records).hexdigest())
    GuideManifest.model_validate(manifest)
    out.mkdir(parents=True, exist_ok=False)
    (out / "entries.jsonl").write_bytes(records)
    if links:
        (out / "links.jsonl").write_bytes(raw_links)
    _write(out / "manifest.json", manifest)
    load_guide(out)
    return {f"er:{c.kind}:{spec.dataset}-{c.slug}": c for c in cards.values()}


def _webp(folder: Path, icon: ReviewedIcon) -> dict[str, tuple[bytes, int, int]]:
    from PIL import Image

    path = (folder / icon.image).resolve(strict=True)
    if Path(icon.image).is_absolute() or not path.is_relative_to(folder.resolve()) or not path.is_file():
        raise ValueError("image outside card folder")
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("icon file too large")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != icon.sha256:
        raise ValueError(f"{icon.slug}: image changed after review")
    encoded = {}
    with Image.open(BytesIO(raw), formats=["PNG", "WEBP"]) as image:
        if image.width * image.height > 24_000_000 or getattr(image, "is_animated", False):
            raise ValueError("expected a bounded still picture")
        rgba = image.convert("RGBA")
        low, high = rgba.getchannel("A").getextrema()
        if low != 0 or high == 0:
            raise ValueError(f"{icon.slug}: icon must have visible content and a transparent background")
        for variant, limit in (("detail", 1280), ("thumb", 320)):
            rgba.thumbnail((limit, limit), Image.Resampling.LANCZOS)
            buf = BytesIO()
            rgba.save(buf, "WEBP", lossless=True, method=3)
            encoded[variant] = (buf.getvalue(), rgba.width, rgba.height)
    return encoded


def _images(cards: dict[str, Card], folder: Path, out: Path, report: dict) -> str | None:
    icons = _reviewed_icons(folder, cards)
    pictures = [(eid, icons[c.slug]) for eid, c in sorted(cards.items()) if c.image]
    if not pictures:
        return None
    tmp = out / "encoding"
    for variant in ("thumb", "detail"):
        (tmp / variant).mkdir(parents=True)
    signature = sha256()
    records = {}
    for index, (eid, icon) in enumerate(pictures, 1):
        signature.update(eid.encode())
        resources = {}
        for variant, (data, width, height) in _webp(folder, icon).items():
            relative = f"{variant}/{index:05d}.webp"
            (tmp / relative).write_bytes(data)
            signature.update(sha256(data).digest())
            resources["thumbnail" if variant == "thumb" else "detail"] = dict(
                url=relative, width=width, height=height)
        records[eid] = resources
    version = "ei-" + signature.hexdigest()[:16]
    tmp.rename(out / version)
    for resources in records.values():
        for resource in resources.values():
            resource["url"] = f"/media/entry-images/{version}/" + resource["url"]
    return _write(out / "manifest.json", dict(schema_version=1, asset_version=version,
        rag_build_id=report["rag_build_id"], detail_build_ids=[report["detail_build_id"]], entries=records))


def _assemble(guide: Path | None, cards: Path, destination: Path, edition: str, vector_config: Path,
              runtime: Path, captured_at: date | None, *, published: Path,
              vector_cache: GuideVectorCache | None = None) -> dict:
    source, package = destination / "source", destination / "package"
    rows = _prepare_source(guide, cards, source, edition, captured_at)
    _reviewed_icons(cards, rows)
    vectors = json.loads(vector_config.read_text(encoding="utf8"))
    vectors["selection"] = {"runtime_manifest_path": str(runtime.resolve(strict=True))}
    report = build_guide(source, package, vectors=vectors, vector_cache=vector_cache)
    publication = check_guide(package, source).publication
    images = _images(rows, cards, destination / "images", report)
    items = ModItemManifest(
        format="mod-items-v1", dataset=publication.identity.dataset, edition=edition,
        rag_build_id=report["rag_build_id"], detail_build_id=report["detail_build_id"],
        images_sha256=images, items={eid: card.display for eid, card in rows.items()},
    )
    path = destination / "mod-items.json"
    digest = _write(path, items.model_dump(mode="json"))
    published_package = published / "package"
    rag = published_package / "rag"
    record = dict(
        id=publication.identity.dataset, version=edition, label=load_guide(source).manifest.label,
        publication=publication.model_dump(mode="json"),
        data_root=str(published_package), rag_root=str(rag), detail_root=str(published_package / "detail"),
        rag_build_id=items.rag_build_id, detail_build_id=items.detail_build_id,
        vector_manifest_path=str(rag / items.rag_build_id / "hybrid/vector-manifest.json"),
        runtime_manifest_path=str(runtime.resolve()), mod_items_manifest=str(published / path.name), mod_items_sha256=digest,
        images_root=str(published / "images") if images else None,
    )
    _write(destination / "registration.json", record)
    return dict(dataset=items.dataset, edition=edition, total=report["entities"], cards=len(rows),
                illustrated=sum(bool(c.image) for c in rows.values()), links=report.get("links", 0),
                with_acquisition=sum(bool(c.acquisition_types) for c in rows.values()), purpose="evaluation")


def _staging(stack: ExitStack, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = stack.enter_context(TemporaryDirectory(dir=destination.parent, prefix=".guide-build-"))
    return Path(temp) / "staged"


def _publish(staged: Path, destination: Path, cache: GuideVectorCache, target: Path | None) -> None:
    # Clients may discover the collection as soon as its directory exists.
    # Publish that directory last and roll back our own cache on a later failure.
    identity = None
    if target is not None and cache.output is not None:
        require_private_output(target)
        identity = cache.output.stat()
        cache.output.rename(target)
    try:
        require_private_output(destination)
        staged.rename(destination)
    except BaseException:
        if (identity and target and cache.output and target.is_dir() and not target.is_symlink()
                and samestat(identity, target.stat())):
            target.rename(cache.output)
        raise


def prepare(guide: Path | None, cards: Path, output: Path, edition: str, vector_config: Path, runtime: Path,
            captured_at: date | None = None, *, vector_cache_in: Path | None = None,
            vector_cache_out: Path | None = None, vector_cache_progress: Path | None = None,
            build_cpu_threads: int = 1) -> dict:
    validate_build_cpu_threads(build_cpu_threads)
    require_private_output(output)
    destination = output.resolve()
    if any(destination.is_relative_to(p.resolve()) for p in (guide, cards) if p is not None):
        raise ValueError("keep outputs outside original and reviewed inputs")
    if vector_cache_in is None and vector_cache_out is None and vector_cache_progress is None and build_cpu_threads == 1:
        return _assemble(guide, cards, destination, edition, vector_config, runtime, captured_at,
                         published=destination)

    request = GuideVectorCache(source=vector_cache_in, output=vector_cache_out, progress=vector_cache_progress,
                               build_cpu_threads=build_cpu_threads)
    request.require_separate(guide, cards, destination)
    if request.output is not None:
        require_private_output(request.output)
    with ExitStack() as stack:
        staged = _staging(stack, destination)
        cache = GuideVectorCache(source=request.source, progress=request.progress, build_cpu_threads=build_cpu_threads,
                                 output=_staging(stack, request.output) if request.output else None)
        report = _assemble(guide, cards, staged, edition, vector_config, runtime, captured_at,
                           published=destination, vector_cache=cache)
        _publish(staged, destination, cache, request.output)
        return dict(report, vector_cache=cache.stats)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--guide", type=Path, help="Expand a verified existing guide")
    mode.add_argument("--new", action="store_const", const=None, dest="guide",
                      help="First edition with reviewed collection.json and items.jsonl")
    for field in ("cards", "output", "vector-config", "runtime"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--edition", required=True)
    parser.add_argument("--captured-at", type=date.fromisoformat)
    parser.add_argument("--vector-cache-in", type=Path,
                        help="Read exact batches from a previously exported same-guide cache")
    parser.add_argument("--vector-cache-out", type=Path,
                        help="Export batches to a new separate private directory under artifacts/rag")
    parser.add_argument("--vector-cache-progress", type=Path,
                        help="Keep complete batches for retries in a dedicated private directory under artifacts/rag")
    parser.add_argument("--build-cpu-threads", type=int, choices=BUILD_CPU_THREADS, default=1,
                        help="CPU threads in the single offline ONNX session for uncached batches (default 1)")
    print(json.dumps(prepare(**vars(parser.parse_args(argv))), ensure_ascii=False))


if __name__ == "__main__":
    main()
