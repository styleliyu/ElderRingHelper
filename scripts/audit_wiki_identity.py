"""Build a private D01 review queue from the selected ten-library registry.

    uv run --offline --no-sync python scripts/audit_wiki_identity.py --registry REGISTRY --output NEW.json

Use prepare_comparisons.py discover for individual legacy hints and audit for
NPC instance membership. This report joins their catalog endpoints with exact
nonempty display titles (each language separately), byte-identical primary
detail files and the runtime's directed replacement claims. Signal counts
overlap. Collision flags mean the matching value is shared by multiple
articles within either of the two datasets. Mod pairs use direct signals only.
Supply a separately pinned comparison package to inventory visible decisions.
The report cannot be used as a ComparisonReview or a source of approval.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack, closing
from dataclasses import dataclass
from hashlib import file_digest
from itertools import combinations
import json
from pathlib import Path
from typing import Any

from elden_rag.application.catalog import CatalogService
from elden_rag.application.dataset_comparison import ComparisonService
from elden_rag.application.mod_replacements import replacement_claim
from elden_rag.domain.dataset import Address
from elden_rag.evaluation.atlas_release import regular
from elden_rag.evaluation.comparison_inventory import Snapshot, inventory, snapshots
from elden_rag.evaluation.player_coverage import require_ignored, write_new
from elden_rag.evaluation.wiki_inventory import ROOT, _guide_source, _image_store, selections
from elden_rag.storage.comparison_source import ComparisonSource
from elden_rag.storage.comparison_store import ComparisonStore
from elden_rag.storage.mod_items import check_mod_sources, read_mod_items

if __package__:
    from ._private_output import staged_output
else:
    from _private_output import staged_output


BASE = "eldenring"
Endpoint = tuple[str, str]
Pair = tuple[Endpoint, Endpoint]


@dataclass(frozen=True)
class Article:
    zh: str
    en: str | None
    detail_sha256: str | None


def _sha(path: Path) -> str:
    with regular(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _catalogs(registry: Path) -> tuple[dict[str, Snapshot], dict[Endpoint, Article], set[Pair], list[Endpoint], dict]:
    selected = {s.name: s for s in selections(registry)}
    stores = snapshots(registry, selected[BASE].root / "detail")
    if selected.keys() != stores.keys():
        raise ValueError("changed registry")
    articles: dict[Endpoint, Article] = {}
    digests: dict[Path, str] = {}
    replacements: set[Pair] = set()
    unbound = []
    bindings = {}
    base_images = None
    with ExitStack() as stack:
        for dataset, snapshot in stores.items():
            sel = selected[dataset]
            if sel.publication != snapshot.publication or sel.root / "detail" != snapshot.root:
                raise ValueError("foreign snapshot")
            images = _image_store(sel, base_images)
            repo = stack.enter_context(ComparisonSource.open_current(sel.root / "detail"))
            catalog = stack.enter_context(closing(CatalogService(repo)))
            if (catalog.build_id != sel.detail or catalog.article_names.keys() != snapshot.articles
                    or repo.manifest["database_sha256"] != sel.publication.detail_sha256):
                raise ValueError("changed detail")
            if dataset == BASE:
                base, base_images = catalog, images
            binding = bindings[dataset] = dict(
                publication=sel.publication.model_dump(), items_sha256=sel.items_sha,
                images_sha256=images.manifest_sha256 if images else None,
                mapping_sha256=images.mapping_sha256 if images else None,
                articles=len(snapshot.articles), illustrated=0,
            )
            for eid, zh in catalog.article_names.items():
                picture = images.get(eid, build_id=sel.detail) if images else None
                digest = None
                if picture:
                    path = images.detail_path(picture)
                    if not path:
                        raise ValueError("missing primary detail")
                    if path not in digests:
                        digests[path] = _sha(path)
                    digest = digests[path]
                    binding["illustrated"] += 1
                articles[dataset, eid] = Article(zh, catalog.article_names_en.get(eid), digest)
            if not sel.items_sha:
                continue
            cards = read_mod_items(
                sel.root.parent / "mod-items.json", digest=sel.items_sha, dataset=dataset,
                edition=sel.publication.identity.release, rag_build=sel.rag, detail_build=sel.detail,
                article_ids=snapshot.articles, images=images,
            )
            check_mod_sources(cards, sel.publication.identity, repo)
            binding["guide"] = _guide_source(sel.root.parent, dataset, sel.publication.identity.release, cards)
            claims = {eid for eid, item in cards.items()
                      if replacement_claim(eid.split(":")[1], eid.split(":")[2].removeprefix(dataset + "-"), item)}
            bound = {eid: original for eid, original in base.replacements_for(dataset, cards).items()
                     if catalog.article_names.get(eid) and catalog.article_names_en.get(eid)}
            replacements.update(((BASE, original), (dataset, eid)) for eid, original in bound.items())
            unbound.extend((dataset, eid) for eid in sorted(claims - bound.keys()))
            binding.update(parsed_replacements=len(claims), bound_replacements=len(bound))
    return stores, articles, replacements, unbound, bindings


def _decisions(stores: dict[str, Snapshot], root: Path | None, pin: str | None) -> tuple[set[Pair], set[Endpoint], dict]:
    if (root is None) != (pin is None):
        raise ValueError("provide both package and independent manifest pin")
    if root is None:
        return set(), set(), {"status": "not_supplied"}
    publications = {name: s.publication for name, s in stores.items()}
    forward: set[Pair] = set()
    reverse: set[Pair] = set()
    removed: set[Endpoint] = set()
    with closing(ComparisonStore(regular(root.absolute(), directory=True), pin, publications)) as package:
        def exists(address: Address) -> bool:
            return address.entity in stores[address.owner.dataset].articles

        service = ComparisonService(package.reader, exists, set(package.manifest.slots))
        for dataset, release in package.owners.items():
            for eid in stores[dataset].articles:
                for result in service.compare(Address(owner=release, entity=eid)):
                    mod = result.target.owner.dataset
                    if result.status == "removed":
                        if (dataset != BASE or result.target.entity in stores[mod].entities
                                or result.target_link is not None):
                            raise ValueError("invalid removal")
                        removed.add((mod, result.original.entity))
                    else:
                        pair = (BASE, result.original.entity), (mod, result.target.entity)
                        (forward if dataset == BASE else reverse).add(pair)
        if forward != reverse:
            raise ValueError("asymmetric visible comparison")
        return forward, removed, dict(status="checked", manifest_sha256=pin, active=sorted(package.owners))


def _signals(articles: dict[Endpoint, Article], stores: dict[str, Snapshot], legacy: dict) -> dict[Pair, set[str]]:
    signals: dict[Pair, set[str]] = defaultdict(set)
    for field in ("zh", "en", "detail_sha256"):
        index = defaultdict(list)
        for endpoint, article in articles.items():
            value = getattr(article, field)
            if value and value.strip():
                index[value].append(endpoint)
        for group in index.values():
            ordered = sorted(group, key=lambda x: (x[0] != BASE, x))
            for left, right in combinations(ordered, 2):
                if left[0] != right[0]:
                    signals[left, right].add(f"same_{field}")

    for row in legacy["rows"]:
        if row["status"] != "candidate":
            continue
        dataset = row["dataset"]
        if row["both_in_catalog"]:
            signals[(BASE, row["original"]), (dataset, row["target"])].add(
                "legacy_reciprocal" if row["reciprocal"] else "legacy_mod_only")
        else:
            review = row["catalog_review"]
            if review["original_article"] and review["target_article"]:
                signals[(BASE, review["original_article"]), (dataset, review["target_article"])].add(
                    "member_review")
    for eid, hint in stores[BASE].hints.items():
        pair = (BASE, eid), (hint["peer"], hint["entity"])
        if (hint["peer"] != BASE and all(end in articles for end in pair)
                and "legacy_reciprocal" not in signals[pair]):
            signals[pair].add("legacy_base_only")
    return signals


def review_queue(
    stores: dict[str, Snapshot], articles: dict[Endpoint, Article], replacements: set[Pair],
    matched: set[Pair], removed: set[Endpoint],
) -> dict[str, Any]:
    legacy = inventory(stores)
    signals = _signals(articles, stores, legacy)
    for pair in replacements | matched:
        signals.setdefault(pair, set())
    repeated = Counter(
        (dataset, field, getattr(article, field))
        for (dataset, _), article in articles.items() for field in ("zh", "en", "detail_sha256")
    )
    legacy_targets = Counter((row["dataset"], row["original"]) for row in legacy["rows"]
                             if row["both_in_catalog"])
    visible_targets = Counter((target[0], source) for source, target in matched)
    visible_origins = Counter(target for _, target in matched)
    counts = Counter()
    by_pair = {f"{left}/{right}": Counter() for left, right in combinations(
        sorted(stores, key=lambda ds: (ds != BASE, ds)), 2)}
    rows = []
    for (left, right), evidence in sorted(signals.items()):
        a, b = left
        c, d = right
        if left not in articles or right not in articles:
            raise ValueError("unlisted endpoint")
        flags = set(evidence)
        if {"same_zh", "same_en"} <= evidence:
            flags.add("bilingual_title")
        for field in ("zh", "en", "detail_sha256"):
            if f"same_{field}" in evidence and any(
                repeated[dataset, field, getattr(articles[left], field)] > 1 for dataset in (a, c)
            ):
                flags.add("picture_collision" if field == "detail_sha256" else "title_collision")
        if (left, right) in replacements:
            flags.add("replaced_by")
        if {"legacy_reciprocal", "legacy_mod_only"} & evidence and legacy_targets[c, b] > 1:
            flags.add("multiple_legacy_targets")
        if (left, right) in matched:
            flags.add("matched")
            if visible_targets[c, left] > 1 or visible_origins[right] > 1:
                flags.add("multiple_matches")
        if a == BASE and (c, b) in removed:
            flags.add("removal_for_original")
        if len(flags & {"replaced_by", "matched", "removal_for_original"}) > 1:
            flags.add("conflict")
        if not ({"replaced_by", "matched", "removal_for_original"} & flags):
            flags.add("unverified")
            if evidence == {"same_detail_sha256"}:
                flags.add("picture_only")
        first, second = stores[a].article_types.get(b), stores[c].article_types.get(d)
        if first and second and set(first).isdisjoint(second):
            flags.add("different_categories")
        rows.append(dict(left=left, right=right, signals=sorted(flags)))
        for counter in (counts, by_pair[f"{a}/{c}"]):
            counter["pairs"] += 1
            counter.update(flags)
    return dict(
        totals=dict(counts, visible_matches=len(matched), visible_removals=len(removed),
                    directed_replacements=len(replacements)),
        by_dataset_pair=by_pair, legacy=legacy["summary"], rows=rows,
        removals=[dict(dataset=ds, original=eid) for ds, eid in sorted(removed)],
    )


def audit(registry: Path, output: Path, package: Path | None = None, pin: str | None = None) -> dict:
    target = output.absolute()
    if (target.resolve() != target or not target.is_relative_to(ROOT / "artifacts/rag")
            or target.exists() or target.suffix != ".json"):
        raise ValueError("expected a new private report")
    require_ignored(target, ROOT)
    registry = regular(registry.absolute())
    digest = _sha(registry)
    stores, articles, replacements, unbound, bindings = _catalogs(registry)
    matched, removed, comparison = _decisions(stores, package, pin)
    result = review_queue(stores, articles, replacements, matched, removed)
    result.update(schema="wiki-identity-audit-v1", purpose="private-review-only", authorization="not_assessed",
                  registry_sha256=digest, bindings=bindings, comparison=comparison, unbound_replacements=unbound)

    def verify() -> None:
        if _sha(registry) != digest:
            raise ValueError("changed registry")
        if target.resolve() != target or target.is_symlink():
            raise ValueError("expected a new private report")
        require_ignored(target, ROOT)

    target.parent.mkdir(parents=True, exist_ok=True)
    with staged_output(target, verify=verify) as candidate:
        write_new(candidate, result)
    return {"comparison": comparison["status"], "unbound_replacements": len(unbound), **result["totals"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--comparison-root", type=Path)
    parser.add_argument("--comparison-sha256")
    args = parser.parse_args(argv)
    try:
        summary = audit(args.registry, args.output, args.comparison_root, args.comparison_sha256)
    except Exception as exc:
        print(json.dumps({"error": "identity_audit_incomplete", "reason": type(exc).__name__}))
        return 2
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
