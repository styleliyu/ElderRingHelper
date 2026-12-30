"""Prepare a private, unapproved original / Hollow Throne comparison worklist.

    uv run --offline --no-sync python scripts/prepare_wiki_identity_review.py \
        --registry REGISTRY --audit IDENTITY.json --output NEW.json

For the next pass provide --previous OLD.json --previous-sha256 PREVIOUS_FILE_SHA256.
Repeat --withdraw PAIR_ID to suppress specific earlier candidates across versions.
Keep the previous pin separately. Neither these checksums nor the queue constitute
approval. A reviewer must independently supply decisions and evidence in the
schema printed by prepare_comparisons.py schema.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Iterable
from hashlib import sha256
import json
from pathlib import Path
import re

from elden_rag.domain.comparison import ComparisonScope
from elden_rag.evaluation.atlas_release import read_object, regular
from elden_rag.evaluation.comparison_inventory import Snapshot, inventory
from elden_rag.evaluation.player_coverage import require_ignored, write_new
from elden_rag.evaluation.wiki_inventory import ROOT

if __package__:
    from . import audit_wiki_identity as audit
    from ._private_output import staged_output
else:
    import audit_wiki_identity as audit
    from _private_output import staged_output


BASE, MOD = audit.BASE, "the-hollow-throne"
HEADER = dict(schema="wiki-identity-review-v1", purpose="private-review-only", authorization="not_assessed")
DIGEST = re.compile("[0-9a-f]{64}")
REQUIRED = {"bilingual_title", "same_detail_sha256", "unverified"}
EXCLUDE = {"title_collision", "picture_collision", "different_categories", "multiple_legacy_targets"}


def _digest(value: object) -> str:
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(data.encode()).hexdigest()


def _pairs(rows: Iterable[dict]) -> dict[audit.Pair, set[str]]:
    """Coalesce exact repeats, never union conflicting evidence for a pair."""
    result = {}
    for row in rows:
        if (set(row) != {"left", "right", "signals"}
                or any(not isinstance(row[k], (list, tuple)) or len(row[k]) != 2
                       or not all(isinstance(part, str) and part for part in row[k]) for k in ("left", "right"))
                or not isinstance(row["signals"], list) or not all(isinstance(s, str) for s in row["signals"])):
            raise ValueError("unexpected audit fields")
        pair = tuple(row["left"]), tuple(row["right"])
        signals = set(row["signals"])
        if len(signals) != len(row["signals"]) or result.setdefault(pair, signals) != signals:
            raise ValueError("ambiguous identity audit")
    return result


def _pair_id(original: str, target: str) -> str:
    # Only the suppression key survives version changes. Evidence is versioned on both sides.
    return _digest([BASE, original, MOD, target])


def _previous(report: dict | None) -> tuple[dict[str, str], set[str]]:
    if report is None:
        return {}, set()
    if (any(report.get(k) != v for k, v in HEADER.items())
            or report.get("content_sha256") != _digest({k: v for k, v in report.items() if k != "content_sha256"})):
        raise ValueError("invalid previous worklist")
    scope = ComparisonScope(schema_version=1, base=report["base"], mods=report["mods"])
    if [m.identity.dataset for m in scope.mods] != [MOD]:
        raise ValueError("unrelated previous scope")
    withdrawn = set(report["withdrawn"])
    if len(withdrawn) != len(report["withdrawn"]) or any(not DIGEST.fullmatch(key) for key in withdrawn):
        raise ValueError("ambiguous withdrawal")
    prior = {}
    for row in report["rows"]:
        original, target = row["original"], row["target"]
        key = _pair_id(original["entity"], target["entity"])
        proof = {k: v for k, v in row.items() if k not in {"evidence_sha256", "change"}}
        if (key != row["pair_id"] or key in prior or key in withdrawn
                or original["owner"] != scope.base.identity.model_dump()
                or target["owner"] != scope.mods[0].identity.model_dump()
                or row["state"] not in ("pending", "blocked") or {"status", "proof"} & row.keys()
                or _digest(proof) != row["evidence_sha256"]):
            raise ValueError("invalid previous candidate")
        prior[key] = row["evidence_sha256"]
    return prior, withdrawn


def _fingerprint(store: Snapshot, article: audit.Article, entity: str, media: dict, peer: str) -> str:
    members = sorted({entity, *store.members.get(entity, ())})
    hints = {key: store.hints[key] for key in members if store.hints.get(key, {}).get("peer") == peer}
    return _digest(dict(
        publication=store.publication.model_dump(), media=media, entity=entity, members=members,
        types=sorted(store.article_types.get(entity, ())), hints=hints,
        zh=article.zh, en=article.en, image=article.detail_sha256,
    ))


def _candidate(
    stores: dict[str, Snapshot], articles: dict[audit.Endpoint, audit.Article], media: dict,
    pair: audit.Pair, signals: set[str], members: list[dict],
) -> dict:
    left, right = pair
    original, target = left[1], right[1]
    base, mod = stores[BASE], stores[MOD]
    hint = mod.hints[target]
    flags = {flag for item in members for flag in item["catalog_review"]["flags"]}
    if members:
        flags.add("member_review")
    if not base.article_types.get(original) or not mod.article_types.get(target):
        flags.add("missing_category")
    if not DIGEST.fullmatch(articles[left].detail_sha256 or ""):
        flags.add("invalid_image_digest")
    sources = [hint, *(item["hint"] for item in members)]
    reverse = base.hints.get(original)
    if reverse and reverse["peer"] == MOD:
        sources.append(reverse)
        if reverse["entity"] != target:
            flags.add("conflicting_reverse_hint")
        elif reverse["status"] != hint["status"]:
            flags.add("different_statuses")
    for source in sources:
        if not DIGEST.fullmatch(source.get("source_sha256") or ""):
            flags.add("missing_hint_digest")
        if source["status"] not in {"unchanged", "modified", "partial"}:
            flags.add("conflicting_hint")
    row = dict(
        pair_id=_pair_id(original, target),
        original=dict(owner=base.publication.identity.model_dump(), entity=original),
        target=dict(owner=mod.publication.identity.model_dump(), entity=target),
        original_sha256=_fingerprint(base, articles[left], original, media[BASE], MOD),
        target_sha256=_fingerprint(mod, articles[right], target, media[MOD], BASE),
        article_types=sorted(base.article_types.get(original, ())),
        legacy_state=hint["status"], legacy_sha256=hint.get("source_sha256"),
        member_hints=[dict(original=item["original"], target=item["target"],
                           legacy_state=item["hint"]["status"], legacy_sha256=item["hint"].get("source_sha256"))
                      for item in members],
        signals=sorted(signals), flags=sorted(flags), state="blocked" if flags - {"member_review"} else "pending",
    )
    row["evidence_sha256"] = _digest(row)
    return row


def review_queue(
    stores: dict[str, Snapshot], articles: dict[audit.Endpoint, audit.Article], rows: Iterable[dict],
    *, previous: dict | None = None, withdraw: Iterable[str] = (), bindings: dict | None = None,
    sources: dict | None = None,
) -> dict:
    """Re-derive the direct two-library signals and invalidate changed evidence."""
    stores = {ds: stores[ds] for ds in (BASE, MOD)}
    scope = ComparisonScope(schema_version=1, base=stores[BASE].publication, mods=(stores[MOD].publication,))
    if scope.mods[0].identity.dataset != MOD:
        raise ValueError("wrong comparison target")
    local = {key: value for key, value in articles.items() if key[0] in stores}
    if local.keys() != {(ds, eid) for ds, store in stores.items() for eid in store.articles}:
        raise ValueError("incomplete endpoints")
    actual = {pair: flags for pair, flags in _pairs(rows).items() if all(end[0] in stores for end in pair)}
    expected = audit.review_queue(stores, local, set(), set(), set())
    if actual != _pairs(expected["rows"]):
        raise ValueError("stale or unverified audit signals")
    media = {ds: {k: bindings[ds][k] for k in ("images_sha256", "mapping_sha256")} if bindings else {}
             for ds in stores}
    member_hints = defaultdict(list)
    for item in inventory(stores)["rows"]:
        grouped = item.get("catalog_review")
        if grouped:
            member_hints[grouped["original_article"], grouped["target_article"]].append(item)

    prior, suppressed = _previous(previous)
    requested = set(withdraw)
    if requested - prior.keys() - suppressed:
        raise ValueError("unknown withdrawal")
    suppressed.update(requested)
    selected = []
    excluded = Counter()
    priority = 0
    for pair, signals in sorted(actual.items()):
        if not REQUIRED <= signals or not signals & {"legacy_mod_only", "legacy_reciprocal"}:
            excluded["insufficient_signals"] += 1
            continue
        if signals & EXCLUDE:
            excluded["ambiguous_or_incompatible"] += 1
            continue
        priority += 1
        ids = pair[0][1], pair[1][1]
        if _pair_id(*ids) in suppressed:
            continue
        row = _candidate(stores, articles, media, pair, signals, member_hints[ids])
        old = prior.get(row["pair_id"])
        row["change"] = "added" if not old else "unchanged" if old == row["evidence_sha256"] else "changed"
        selected.append(row)
    current = {row["pair_id"]: row["evidence_sha256"] for row in selected}
    invalidated = [
        dict(pair_id=key, evidence_sha256=old, reason="withdrawn" if key in suppressed
             else "evidence_changed" if key in current else "no_longer_candidate")
        for key, old in sorted(prior.items()) if current.get(key) != old
    ]
    summary = dict(
        audited_pairs=len(actual), priority=priority, excluded=dict(excluded), rows=len(selected),
        states=dict(Counter(row["state"] for row in selected)),
        changes=dict(Counter(row["change"] for row in selected)),
        flags=dict(Counter(flag for row in selected for flag in row["flags"])),
        invalidated=dict(Counter(row["reason"] for row in invalidated)), withdrawn=len(suppressed),
    )
    report = dict(
        **HEADER, base=scope.base.model_dump(mode="json"), mods=[scope.mods[0].model_dump(mode="json")],
        media=media, sources=sources or {}, summary=summary, rows=selected,
        withdrawn=sorted(suppressed), invalidated=invalidated,
    )
    report["content_sha256"] = _digest(report)
    return report


def _private(path: Path, *, new: bool = False) -> Path:
    path = path.absolute()
    if (path.suffix != ".json" or not path.is_relative_to(ROOT / "artifacts/rag")
            or any(":" in part or part == ".." for part in path.parts[1:])
            or path.resolve() != path or path.is_symlink() or (new and path.exists())):
        raise ValueError("expected private JSON under artifacts/rag")
    require_ignored(path, ROOT)
    return path if new else regular(path)


def prepare(
    registry: Path, audit_path: Path, output: Path, *, previous: Path | None = None,
    previous_sha256: str | None = None, withdraw: Iterable[str] = (),
) -> dict:
    output = _private(output, new=True)
    if (previous is None) != (previous_sha256 is None):
        raise ValueError("supply previous queue and independently recorded pin together")
    inputs = {"registry": regular(registry.absolute()), "audit": _private(audit_path)}
    if previous:
        inputs["previous"] = _private(previous)
    pins = {name: audit._sha(path) for name, path in inputs.items()}
    if pins.get("previous") != previous_sha256:
        raise ValueError("previous queue pin mismatch")
    report = read_object(inputs["audit"])
    if (report.get("schema") != "wiki-identity-audit-v1" or report.get("purpose") != HEADER["purpose"]
            or report.get("authorization") != HEADER["authorization"]
            or report.get("comparison") != {"status": "not_supplied"}
            or report.get("registry_sha256") != pins["registry"]):
        raise ValueError("unbound audit or separate comparison package")
    stores, articles, replacements, unbound, bindings = audit._catalogs(inputs["registry"])
    expected = audit.review_queue(stores, articles, replacements, set(), set())
    expected.update(schema=report["schema"], purpose=HEADER["purpose"], authorization=HEADER["authorization"],
                    registry_sha256=pins["registry"], bindings=bindings, comparison={"status": "not_supplied"},
                    unbound_replacements=unbound)
    rows = report.pop("rows")
    if _pairs(rows) != _pairs(expected.pop("rows")) or _digest(report) != _digest(expected):
        raise ValueError("audit differs from current snapshot")
    result = review_queue(
        stores, articles, rows, previous=read_object(inputs["previous"]) if previous else None,
        withdraw=withdraw, bindings=bindings, sources={f"{key}_sha256": value for key, value in pins.items()},
    )

    def verify() -> None:
        if any(audit._sha(path) != pins[key] for key, path in inputs.items()):
            raise ValueError("changed inputs")
        _private(output, new=True)

    output.parent.mkdir(parents=True, exist_ok=True)
    with staged_output(output, verify=verify) as candidate:
        write_new(candidate, result)
    return dict(result["summary"], queue_sha256=audit._sha(output))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--audit", required=True, type=Path, dest="audit_path")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--previous-sha256")
    parser.add_argument("--withdraw", action="append", default=[])
    try:
        result = prepare(**vars(parser.parse_args(argv)))
    except Exception as exc:
        print(json.dumps({"error": "identity_review_incomplete", "reason": type(exc).__name__}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
