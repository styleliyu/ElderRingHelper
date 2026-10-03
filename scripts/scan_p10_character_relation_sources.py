"""Index local narrative source mentions for the frozen P10 character candidates.

Matches are review leads only. They never become relationship edges or a
per-candidate coverage decision without checking the source context.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import unicodedata
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "artifacts/rag/p10/p3/character-directory-v6/candidates.jsonl"
ENTITIES = ROOT / "data/p0/entities.jsonl"
EN_ITEM = ROOT / "data/sources/eldenring-local-game-en/engus/item_dlc02-msgbnd-dcx"
ZH_ITEM = ROOT / "data/sources/eldenring-local-game/zhocn/item_dlc02-msgbnd-dcx"
ZH_MENU = ROOT / "data/sources/eldenring-local-game/zhocn/menu_dlc02-msgbnd-dcx"
OUTPUT = ROOT / "artifacts/rag/p10/p3/character-relation-scan-v1"
SEARCH_TERMS = ROOT / "config/p10_character_relation_search_terms.json"
MENU_FAMILIES = (
    "EventTextForMap", "EventTextForTalk", "LoadingText", "MovieSubtitle", "TalkMsg"
)


def canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalise(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip()


def usable_term(value: str) -> bool:
    term = normalise(value)
    if not term or "%null%" in term or term == "someone yet unseen":
        return False
    letters = [char for char in term if char.isalnum()]
    if any("\u3400" <= char <= "\u9fff" for char in term):
        return len(letters) >= 2
    return len(letters) >= 4


def term_in_original_name(term: str, name: str) -> bool:
    normalized_term = normalise(term)
    normalized_name = normalise(name)
    if any("\u3400" <= char <= "\u9fff" for char in normalized_term):
        # Reviewed Chinese fragments are the proper-name suffix, not prefixes
        # of another actor's longer name (e.g. 玛格 versus 玛格纳斯).
        return normalized_name.endswith(normalized_term)
    return re.search(r"(?<![a-z])" + re.escape(normalized_term) + r"(?![a-z])", normalized_name) is not None


def narrative_files() -> tuple[Path, ...]:
    files = [*EN_ITEM.glob("*Caption*.fmg.xml"), *ZH_ITEM.glob("*Caption*.fmg.xml")]
    for family in MENU_FAMILIES:
        files.extend(ZH_MENU.glob(f"{family}*.fmg.xml"))
    return tuple(sorted(files))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, default=CANDIDATES)
    parser.add_argument("--entities", type=Path, default=ENTITIES)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--search-terms", type=Path, default=None)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error(f"output already exists: {output}")

    candidates = [
        json.loads(line) for line in args.candidates.read_text(encoding="utf-8").splitlines()
        if line
    ]
    ids = {row["entity_id"] for row in candidates}
    if len(candidates) != 484 or len(ids) != 484:
        parser.error("candidate snapshot is not the frozen 484-ID set")
    entities = {
        row["entity_id"]: row
        for line in args.entities.read_text(encoding="utf-8").splitlines()
        if (row := json.loads(line))["entity_id"] in ids
    }
    if set(entities) != ids:
        parser.error("P0 entity names do not cover frozen candidates")

    term_ids: dict[str, set[str]] = defaultdict(set)
    extra_terms: list[str] = []
    if args.search_terms is not None:
        terms_manifest = json.loads(args.search_terms.read_text(encoding="utf-8"))
        if terms_manifest.get("schema_version") != 1 or not isinstance(terms_manifest.get("terms"), list):
            parser.error("invalid review search term manifest")
        extra_terms = terms_manifest["terms"]
        if any(not isinstance(value, str) or not usable_term(value) for value in extra_terms):
            parser.error("review search terms must be usable original name fragments")
        actor_names = [
            normalise(str(entity.get(field) or ""))
            for entity in entities.values() for field in ("name_zh", "name_en")
        ]
        if any(not any(term_in_original_name(term, name) for name in actor_names) for term in extra_terms):
            parser.error("review search term is not a fragment of any original candidate name")
    for candidate in candidates:
        entity = entities[candidate["entity_id"]]
        values = [
            entity.get("name_zh"), entity.get("name_en"),
            *(entity.get("aliases") or []),
            *(entity.get("shared_aliases") or []),
            *(entity.get("form_aliases") or []),
            *(term for term in extra_terms if any(
                term_in_original_name(term, str(entity.get(field) or ""))
                for field in ("name_zh", "name_en")
            )),
        ]
        for value in values:
            if isinstance(value, str) and usable_term(value):
                term_ids[normalise(value)].add(candidate["entity_id"])

    # The combined expression scans each game record once; repeated names remain
    # mapped to every original ID and are flagged as ambiguous review leads.
    terms = sorted(term_ids, key=lambda value: (-len(value), value))
    pattern = re.compile(
        r"(?<![a-z])(?:" + "|".join(re.escape(term) for term in terms) + r")(?![a-z])"
    )
    hits: dict[str, list[dict[str, object]]] = {entity_id: [] for entity_id in ids}
    source_counts: Counter[str] = Counter()
    source_hashes: dict[str, str] = {}
    for path in narrative_files():
        source_key = path.relative_to(ROOT).as_posix()
        source_counts[source_key] = 0
        source_hashes[source_key] = hashlib.sha256(path.read_bytes()).hexdigest()
        for entry in ET.parse(path).findall("./entries/text"):
            if not entry.text or entry.text == "%null%":
                continue
            found = {match.group() for match in pattern.finditer(normalise(entry.text))}
            if not found:
                continue
            source_counts[source_key] += 1
            locator = f"{path.relative_to(ROOT).as_posix()}:{entry.attrib['id']}"
            for term in sorted(found):
                ambiguous = len(term_ids[term]) > 1
                for entity_id in term_ids[term]:
                    hits[entity_id].append({
                        "source_record": locator,
                        "matched_term": term,
                        "ambiguous_identity": ambiguous,
                    })

    review_rows = []
    for candidate in candidates:
        entity_id = candidate["entity_id"]
        entity_hits = sorted(
            hits[entity_id],
            key=lambda hit: (str(hit["source_record"]), str(hit["matched_term"])),
        )
        review_rows.append({
            "entity_id": entity_id,
            "classification": candidate["classification"],
            "relation_review": "pending",
            "hit_count": len(entity_hits),
            "ambiguous_hit_count": sum(bool(hit["ambiguous_identity"]) for hit in entity_hits),
            "source_hits": entity_hits,
        })

    summary = {
        "schema_version": "p10-character-relation-source-scan-v1",
        "candidate_snapshot_sha256": hashlib.sha256(args.candidates.read_bytes()).hexdigest(),
        "p0_entities_sha256": hashlib.sha256(args.entities.read_bytes()).hexdigest(),
        "candidate_count": len(review_rows),
        "source_file_count": len(source_counts),
        "candidate_with_match_count": sum(row["hit_count"] > 0 for row in review_rows),
        "candidate_without_match_count": sum(row["hit_count"] == 0 for row in review_rows),
        "ambiguous_candidate_count": sum(row["ambiguous_hit_count"] > 0 for row in review_rows),
        "total_candidate_hits": sum(row["hit_count"] for row in review_rows),
        "source_record_counts": dict(sorted(source_counts.items())),
        "source_file_sha256": dict(sorted(source_hashes.items())),
        "note": "Exact name and alias matches are leads, not semantic relationship decisions. Zero matches do not prove no relationship.",
    }
    if args.search_terms is not None:
        summary["search_terms_sha256"] = hashlib.sha256(args.search_terms.read_bytes()).hexdigest()
    output.mkdir(parents=True)
    (output / "candidates.jsonl").write_text(
        "".join(canonical(row) + "\n" for row in review_rows), encoding="utf-8"
    )
    summary["scan_rows_sha256"] = hashlib.sha256((output / "candidates.jsonl").read_bytes()).hexdigest()
    (output / "summary.json").write_text(canonical(summary) + "\n", encoding="utf-8")
    print(canonical({key: value for key, value in summary.items() if key not in {"source_record_counts", "source_file_sha256"}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
