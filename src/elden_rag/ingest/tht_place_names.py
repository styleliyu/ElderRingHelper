"""Verify that a location name differs only by a catalog disambiguation label."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

from elden_rag.domain.dataset import Publication
from elden_rag.ingest.convergence import TextRow
from elden_rag.ingest.knowledge import Writer, encode
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, _make_source_ref
from elden_rag.ingest.tht_audit import DATASET_ID, MOD_VERSION, file_sha256
from elden_rag.ingest.tht_placeholders import is_placeholder_text


_BUNDLE = "item_dlc02.msgbnd.dcx"
_DIRECTORY = "item_dlc02-msgbnd-dcx"
_LOCAL_USAGE = ("local-only", "仅限用户个人学习和本地 RAG；不得重新分发游戏文本。")
_REGION = re.compile(r"（[\u3400-\u9fff]+(?:·第[1-9]\d*处)?）")
Texts = dict[tuple[str, str], TextRow]


@dataclass(frozen=True)
class _Messages:
    audit_digest: str
    zh_digest: str
    en_digest: str
    mod_files: dict[str, str]


def _base_digest(checks: list[dict], language: str, directory: Path) -> str:
    check, = (c for c in checks if c["check_id"] == f"msg_{language}_item")
    digest = file_sha256(directory / _BUNDLE)
    if check["exact_match"] is not True or check["repo_sha256"] != digest or check["mod_sha256"] != digest:
        raise ValueError("unverified vanilla text bundle")
    return digest


def _verified_messages(base: Writer, mod: Writer, root: Path, zh: Path, en: Path) -> _Messages | None:
    """Require the paired standard-mode audit, including proof of the absent English override."""
    if (not isinstance(base.pub, Publication) or base.pub.identity.dataset != "eldenring"
            or base.pub.identity.release != "1.17.1" or mod.pub.baseline != base.pub.identity
            or mod.pub.identity.dataset != DATASET_ID or mod.pub.identity.release != THT_RELEASE_VERSION
            or mod.pub.scope != "overlay" or (root / "msg/engus").exists()
            or root.name != "standard" or root.parent.name != "decoded"):
        return None
    try:
        payload = (root.parent.parent / "audit-manifest.json").read_bytes()
        audit = json.loads(payload)
        baseline, mode = audit["baseline"], audit["standard_mode"]
        extraction = audit["extraction"]
        if (audit["schema_version"] != 1 or audit["status"] != "passed" or audit["dataset_id"] != DATASET_ID
                or audit["mod"]["mode"] != "standard" or audit["mod"]["version"] != MOD_VERSION
                or audit["mod"]["licensing"]["permitted_uses"] != ["local"]
                or audit["randomizer_isolation"]["contaminated"] is not False
                or baseline["target_vanilla_release"] != base.pub.identity.model_dump()
                or baseline["exact_match"] is not True
                or mode["active_regulation_matches_backup"] is not True
                or mode["active_regulation_matches_randomizer_backup"] is not False
                or mode["active_regulation_sha256"] != file_sha256(root / "regulation.bin")
                or mode["languages_present_in_mod_msg"] != ["zhocn", "zhotw"]
                or extraction["standard_regulation_version"] != "11711000"
                or extraction["vanilla_regulation_version"] != "11711000"):
            return None
        active = audit["active_files"]
        if any(not isinstance(f["relative_path"], str)
               or f["relative_path"].replace("\\", "/").casefold().startswith("mod/msg/engus/") for f in active):
            return None
        item, = (f for f in active if f["relative_path"] == "mod/msg/zhocn/" + _BUNDLE)
        if item["sha256"] != file_sha256(root / "msg/zhocn" / _BUNDLE):
            return None
        inventory = extraction["msg_inventory"]["zhocn"]["item"]
        files = {f["file"]: f["sha256"] for f in inventory}
        if len(files) != len(inventory):
            return None
        return _Messages(
            sha256(payload).hexdigest(),
            _base_digest(baseline["checks"], "zhocn", zh),
            _base_digest(baseline["checks"], "engus", en), files,
        )
    except (OSError, KeyError, TypeError, ValueError):
        # Old or incomplete input trees retain the conservative name comparison.
        return None


def _candidates(base: Writer, mod: Writer) -> sqlite3.Cursor:
    return mod.db.execute("""
        SELECT b.id, b.game_id, b.proof AS base_proof, m.proof AS mod_proof,
               zh.value AS base_zh, en.value AS base_en, translated.value AS mod_zh
        FROM entities b
        JOIN entities m ON m.id=b.id AND m.game_id=b.game_id
        JOIN names zh ON zh.release=b.release AND zh.entity=b.id AND zh.role='display' AND zh.language='zh'
        JOIN names en ON en.release=b.release AND en.entity=b.id AND en.role='display' AND en.language='en'
        JOIN names translated ON translated.release=m.release AND translated.entity=m.id
                              AND translated.role='display' AND translated.language='zh'
        WHERE b.release=? AND m.release=? AND b.kind='location' AND m.kind='location'
              AND b.verification='verified_by_game_id' AND m.verification='verified_source_record_identity'
              AND NOT EXISTS (SELECT 1 FROM names WHERE release=m.release AND entity=m.id
                              AND role='display' AND language='en')
        GROUP BY b.id HAVING count(*)=1 AND zh.value!=translated.value
    """, (base.key, mod.key))


def _sources(writer: Writer, proof: str) -> list[dict]:
    return [json.loads(row[0]) for row in writer.db.execute("""
        SELECT s.metadata FROM evidence_sources e JOIN sources s ON s.release=e.release AND s.digest=e.source
        WHERE e.release=? AND e.bundle=?
    """, (writer.key, proof))]


def _bound_base(refs: list[dict], audit: _Messages) -> bool:
    for language, digest in (("zh", audit.zh_digest), ("en", audit.en_digest)):
        matched = [r for r in refs if r.get("source_id") == f"local_game_{language}_text"]
        if len(matched) != 1:
            return False
        ref = matched[0]
        if (ref.get("kind") != "fact" or ref.get("revision") != "sha256:" + digest
                or not ref.get("license") or ref.get("usage_restrictions") not in _LOCAL_USAGE):
            return False
    return True


def _same_raw_names(row: sqlite3.Row, zh: TextRow, en: TextRow, mod: TextRow) -> bool:
    name = row["mod_zh"]
    if (not en.text or zh.text != mod.text or name != mod.text or en.text != row["base_en"]
            or not name.strip() or not en.text.strip() or is_placeholder_text(name) or is_placeholder_text(en.text)
            or zh.layer != en.layer or zh.layer != mod.layer or zh.layer not in (0, 1, 2)):
        return False
    suffix = row["base_zh"].removeprefix(name)
    if not row["base_zh"].startswith(name) or not (_REGION.fullmatch(suffix) or suffix == f"（{en.text}）"):
        return False
    layer = f"_dlc0{zh.layer}" if zh.layer else ""
    expected = f"{_DIRECTORY}/PlaceName{layer}.fmg.xml"
    return zh.source_file == en.source_file == expected and mod.source_file == f"msg/zhocn/{expected}"


def reviewed_place_annotations(
    base: Writer, mod: Writer, *, root: Path, zh_dir: Path, en_dir: Path,
    zh: Texts, en: Texts, translated: Texts,
) -> dict[str, str]:
    """Return local evidence locators only for homonyms with a verified raw name in each source."""
    audit = _verified_messages(base, mod, root, zh_dir, en_dir)
    if audit is None:
        return {}
    counts = Counter(r.text for (family, _), r in zh.items() if family == "PlaceName" and r.text)
    verified: dict[str, str] = {}
    revisions: dict[str, str] = {}
    for row in _candidates(base, mod):
        if not row["id"].startswith("er:place:"):
            continue
        rid = row["id"].removeprefix("er:place:")
        if not rid.isdecimal() or row["game_id"] != f"Place:{rid}" or counts[row["mod_zh"]] < 2:
            continue
        key = ("PlaceName", rid)
        original, english, target = zh.get(key), en.get(key), translated.get(key)
        if not original or not english or not target or not _same_raw_names(row, original, english, target):
            continue
        path = target.source_file
        if path not in revisions:
            revisions[path] = file_sha256(root / path)
        if revisions[path] != audit.mod_files.get(Path(path).name):
            continue
        source = _make_source_ref(
            source_id=f"{DATASET_ID}:PlaceName:{rid}:L{target.layer}", path=path,
            revision="sha256:" + revisions[path], table="PlaceName", record_id=rid,
        )
        titles = [s for s in _sources(mod, row["mod_proof"]) if s.get("table") == "PlaceName"]
        if titles != [source] or not _bound_base(_sources(base, row["base_proof"]), audit):
            continue
        evidence = encode([audit.audit_digest, dict(row), original.row_index, english.row_index, target.row_index])
        verified[row["id"]] = f"PlaceName:{rid}:L{target.layer}|sha256:{sha256(evidence.encode()).hexdigest()}"
    return verified
