"""Verify original catalog labels against paired, release-scoped local message evidence."""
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
from elden_rag.ingest.original_skill_names import (
    BUNDLE, DIRECTORY, bound_original_messages, bound_text_source, stable_titles,
)
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, _make_source_ref
from elden_rag.ingest.tht_audit import DATASET_ID, MOD_VERSION, file_sha256
from elden_rag.ingest.tht_placeholders import is_placeholder_text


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
    digest = file_sha256(directory / BUNDLE)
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
        item, = (f for f in active if f["relative_path"] == "mod/msg/zhocn/" + BUNDLE)
        if item["sha256"] != file_sha256(root / "msg/zhocn" / BUNDLE):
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


def _candidates(base: Writer, mod: Writer, kind: str) -> sqlite3.Cursor:
    verification = "verified_source_record_identity" if kind == "location" else "verified_by_game_id"
    return mod.db.execute("""
        SELECT b.id, b.game_id, m.game_id AS mod_game_id, b.proof AS base_proof, m.proof AS mod_proof,
               zh.value AS base_zh, en.value AS base_en, translated.value AS mod_zh
        FROM entities b
        JOIN entities m ON m.id=b.id AND m.kind=b.kind
        JOIN names zh ON zh.release=b.release AND zh.entity=b.id AND zh.role='display' AND zh.language='zh'
        JOIN names en ON en.release=b.release AND en.entity=b.id AND en.role='display' AND en.language='en'
        JOIN names translated ON translated.release=m.release AND translated.entity=m.id
                              AND translated.role='display' AND translated.language='zh'
        WHERE b.release=? AND m.release=? AND b.kind=?
              AND b.verification='verified_by_game_id' AND m.verification=?
              AND NOT EXISTS (SELECT 1 FROM names WHERE release=m.release AND entity=m.id
                              AND role='display' AND language='en')
        GROUP BY b.id HAVING count(*)=1
    """, (base.key, mod.key, kind, verification))


def _sources(writer: Writer, proof: str) -> list[dict]:
    return [json.loads(row[0]) for row in writer.db.execute("""
        SELECT s.metadata FROM evidence_sources e JOIN sources s ON s.release=e.release AND s.digest=e.source
        WHERE e.release=? AND e.bundle=?
    """, (writer.key, proof))]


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
    expected = f"{DIRECTORY}/PlaceName{layer}.fmg.xml"
    return zh.source_file == en.source_file == expected and mod.source_file == f"msg/zhocn/{expected}"


def _place_annotations(
    base: Writer, mod: Writer, *, root: Path, audit: _Messages,
    zh: Texts, en: Texts, translated: Texts,
) -> dict[str, str]:
    """Return local evidence locators only for homonyms with a verified raw name in each source."""
    counts = Counter(r.text for (family, _), r in zh.items() if family == "PlaceName" and r.text)
    verified: dict[str, str] = {}
    revisions: dict[str, str] = {}
    for row in _candidates(base, mod, "location"):
        if (not row["id"].startswith("er:place:") or row["base_zh"] == row["mod_zh"]
                or row["mod_game_id"] != row["game_id"]):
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
        refs = _sources(base, row["base_proof"])
        if titles != [source] or not bound_original_messages(refs, audit.zh_digest, audit.en_digest):
            continue
        evidence = encode([audit.audit_digest, dict(row), original.row_index, english.row_index, target.row_index])
        verified[row["id"]] = f"PlaceName:{rid}:L{target.layer}|sha256:{sha256(evidence.encode()).hexdigest()}"
    return verified


@dataclass(frozen=True)
class RecoveredEnglish:
    name: str
    locator: str


def _skill_titles(
    base: Writer, mod: Writer, *, audit: _Messages, root: Path, zh_dir: Path, en_dir: Path,
    direct_skills: set[str],
) -> dict[str, RecoveredEnglish]:
    rows = [row for row in _candidates(base, mod, "skill")
            if row["id"] in direct_skills and row["base_en"].casefold() in {"dummy", "dlc dummy"}]
    if not rows:
        return {}
    chinese, english = stable_titles(zh_dir / DIRECTORY), stable_titles(en_dir / DIRECTORY)
    target = stable_titles(root / "msg/zhocn" / DIRECTORY)
    param = "regulation-bin/SwordArtsParam.param.xml"
    param_digest = file_sha256(root / param)
    recovered: dict[str, RecoveredEnglish] = {}
    for row in rows:
        rid = row["id"].removeprefix("er:skill:")
        if (row["game_id"] != f"SwordArts:{rid}" or row["mod_game_id"] != f"Arts:{rid}"
                or rid not in chinese or rid not in english or rid not in target):
            continue
        zh, en, local = chinese[rid], english[rid], target[rid]
        if (not en.dummy_layer or row["base_en"] != en.dummy_text
                or not (row["mod_zh"] == local.name == row["base_zh"] == zh.name)
                or any(audit.mod_files.get(key) != value for key, value in local.files.items())):
            continue
        refs = _sources(base, row["base_proof"])
        prior = f"original-ui-en:ArtsName:{rid}:{en.dummy_layer}"
        if (not bound_original_messages(refs, audit.zh_digest, audit.en_digest)
                or not bound_text_source(refs, prior, en.patch_digest)):
            continue
        expected = [
            _make_source_ref(
                source_id=f"{DATASET_ID}:ArtsName:{rid}:L0", table="ArtsName", record_id=rid,
                path=f"msg/zhocn/{DIRECTORY}/ArtsName.fmg.xml", revision="sha256:" + local.files["ArtsName.fmg.xml"],
            ),
            _make_source_ref(
                source_id=f"{DATASET_ID}:SwordArtsParam:{rid}", table="SwordArtsParam", record_id=rid,
                path=param, revision="sha256:" + param_digest,
            ),
        ]
        sources = _sources(mod, row["mod_proof"])
        if not all([s for s in sources if s.get("table") == ref["table"]] == [ref] for ref in expected):
            continue
        payload = encode([audit.audit_digest, dict(row), zh.files, en.files, en.name])
        locator = f"ArtsName:{rid}:L0|sha256:{sha256(payload.encode()).hexdigest()}"
        recovered[row["id"]] = RecoveredEnglish(en.name, locator)
    return recovered


def reviewed_catalog_names(
    base: Writer, mod: Writer, *, root: Path, zh_dir: Path, en_dir: Path,
    zh: Texts, en: Texts, translated: Texts, direct_skills: set[str], excluded: set[str],
) -> tuple[dict[str, str], dict[str, RecoveredEnglish]]:
    audit = _verified_messages(base, mod, root, zh_dir, en_dir)
    if audit is None:
        return {}, {}
    places = _place_annotations(base, mod, root=root, audit=audit, zh=zh, en=en, translated=translated)
    skills = _skill_titles(
        base, mod, root=root, audit=audit, zh_dir=zh_dir, en_dir=en_dir, direct_skills=direct_skills - excluded,
    )
    return {k: v for k, v in places.items() if k not in excluded}, skills
