"""Build a private, read-only Wiki review desk from the current local snapshots.

    python scripts/build_wiki_review_desk.py --registry REGISTRY --identity QUEUE \
        --output artifacts/rag/wiki-review/run/desk.html

For a continued queue, supply --previous OLD_QUEUE as well. The output contains
private identifiers. Open it locally, never copy it to the web site.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath

from elden_rag.evaluation.atlas_release import read_object, regular
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.evaluation.wiki_inventory import ROOT

if __package__:
    from . import audit_wiki_guide_gaps as guides
    from . import audit_wiki_identity as identity
    from . import prepare_wiki_identity_review as review
    from ._private_output import staged_output
else:
    import audit_wiki_guide_gaps as guides
    import audit_wiki_identity as identity
    import prepare_wiki_identity_review as review
    from _private_output import staged_output


def _candidate_snapshot(files: dict[str, Path], pins: dict[str, str]) -> dict:
    report = read_object(files["identity"])
    review._previous(report)
    sources = report["sources"]
    if (sources.get("registry_sha256") != pins["registry"]
            or sources.get("previous_sha256") != pins.get("previous")
            or not review.DIGEST.fullmatch(sources.get("audit_sha256", ""))):
        raise ValueError("unbound registry or previous queue")
    previous = read_object(files["previous"]) if "previous" in files else None
    stores, articles, replacements, _, bindings = identity._catalogs(files["registry"])
    signals = identity.review_queue(stores, articles, replacements, set(), set())
    # Re-derive state, endpoints, member hints and changes. A valid queue hash alone
    # does not establish that a candidate still exists on both sides.
    current = review.review_queue(
        stores, articles, signals["rows"], previous=previous, withdraw=report["withdrawn"],
        bindings=bindings, sources=sources,
    )
    if current["content_sha256"] != report["content_sha256"]:
        raise ValueError("stale identity candidates")
    return current


def _candidate(row: dict) -> dict:
    return {
        "original": row["original"]["entity"], "target": row["target"]["entity"],
        **{key: row[key] for key in (
            "pair_id", "article_types", "state", "change", "flags", "legacy_state",
            "evidence_sha256", "original_sha256", "target_sha256",
        )},
        "members": [{key: hint[key] for key in ("original", "target", "legacy_state")}
                    for hint in row["member_hints"]],
    }


def _snapshot(files: dict[str, Path], pins: dict[str, str]) -> dict:
    pairs = _candidate_snapshot(files, pins)
    # Re-running the projection also checks the underlying bilingual source rows.
    # The two historical JSONL files contain no independent digest of their own.
    summary, queue, withdrawal = guides.audit(files["registry"])
    if summary["registry_sha256"] != pins["registry"] or summary["authorization"] != "not_assessed":
        raise ValueError("guide edition changed")
    sources = {
        (entry["dataset"], entry["release"], entry["source_key"]): entry
        for entry in withdrawal if entry["issue_article_ids"]
    }
    citations = []
    for row in queue:
        groups = []
        for group in row["source_groups"]:
            records = []
            for key in group["source_keys"]:
                entry = sources[row["dataset"], row["release"], key]
                if entry["origin_key"] != group["origin_key"] or row["entity_id"] not in entry["issue_article_ids"]:
                    raise ValueError("unbound guide reference")
                records.append({k: entry[k] for k in ("source_key", "article_ids", "link_review_article_ids")})
            groups.append(dict(origin=group["origin_key"], issue=group["issue"], records=records))
        citations.append(dict(groups=groups, **{key: row[key] for key in (
            "dataset", "release", "entity_id", "evidence_sha256", "failures", "issues",
            "restricted_languages", "local_link_review_article_ids",
        )}))
    candidates = [_candidate(row) for row in pairs["rows"]]
    candidates.sort(key=lambda row: (row["state"] != "blocked", not row["members"], row["original"]))
    citations.sort(key=lambda row: ("revision_not_displayable" not in row["issues"], row["dataset"], row["entity_id"]))
    return {
        "registry": pins["registry"], "queue": pins["identity"],
        "releases": [pub["identity"]["release"] for pub in (pairs["base"], *pairs["mods"])],
        "citations": citations, "candidates": candidates,
        "withdrawn": pairs["withdrawn"], "invalidated": pairs["invalidated"],
        "totals": {k: summary["totals"][k] for k in (
            "rejected_pages", "flagged_source_revisions", "withdrawal_articles", "additional_link_review_articles",
            "restricted_articles", "restricted_pages", "revision_issue_articles", "restricted_revision_articles",
            "local_link_review_articles",
        )},
    }


def _render(snapshot: dict) -> str:
    template = Path(__file__).with_name("wiki_review_desk.html").read_text(encoding="utf-8")
    for tag in ("script", "style"):
        body = template.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
        pin = b64encode(sha256(body.encode()).digest()).decode("ascii")
        template = template.replace(f"{{{{{tag}}}}}", pin)
    data = json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return template.replace("{{records}}", data.replace("<", "\\u003c"))


def _target(path: Path) -> Path:
    target = path.absolute()
    if (not target.is_relative_to(ROOT / "artifacts/rag") or target.suffix != ".html"
            or any(":" in part or part == ".." or PureWindowsPath(part).is_reserved() for part in target.parts[1:])
            or target.resolve() != target or target.exists() or target.is_symlink()):
        raise ValueError("expected a new local HTML file under artifacts/rag")
    require_ignored(target, ROOT)
    return target


def build(registry: Path, identity_queue: Path, output: Path, previous: Path | None = None) -> dict:
    target = _target(output)
    files = {"registry": regular(registry.absolute()), "identity": regular(identity_queue.absolute())}
    if previous is not None:
        files["previous"] = regular(previous.absolute())
    pins = {name: identity._sha(path) for name, path in files.items()}
    data = _snapshot(files, pins)
    html = _render(data)

    def verify() -> None:
        if any(identity._sha(path) != pins[name] for name, path in files.items()):
            raise ValueError("inputs changed during review")
        _target(target)

    _target(target).parent.mkdir(parents=True, exist_ok=True)
    with staged_output(target, verify=verify) as candidate:
        with candidate.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(html)
    return dict(citations=len(data["citations"]), candidates=len(data["candidates"]),
                blocked=sum(row["state"] == "blocked" for row in data["candidates"]), **data["totals"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--identity", type=Path, required=True, dest="identity_queue")
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    try:
        result = build(**vars(parser.parse_args(argv)))
    except Exception as exc:
        print(json.dumps({"error": "review_desk_incomplete", "reason": type(exc).__name__}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
