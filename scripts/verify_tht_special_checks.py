"""Run Stage-4 special checks against the real The Hollow Throne standard store."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
from typing import Any

from fastapi.testclient import TestClient

from elden_rag.application import SearchService
from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.ingest.knowledge import Writer, create_store, release_id
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION
from elden_rag.ingest.tht_icons import audit_tht_icons, bind_tht_icons
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.knowledge_queries import Bound, configurations, routes

ROOT = Path(__file__).resolve().parents[1]


def _find_entity_by_zh(
    db: sqlite3.Connection,
    rel: str,
    name_zh: str,
    kind: str | tuple[str, ...] | None = None,
) -> list[str]:
    sql = (
        "SELECT e.id FROM entities e "
        "JOIN names n ON n.release=e.release AND n.entity=e.id "
        "WHERE e.release=? AND n.role='display' AND n.language='zh' AND n.value=? AND e.primary_flag=1"
    )
    params: list[Any] = [rel, name_zh]
    if isinstance(kind, tuple):
        placeholders = ",".join("?" for _ in kind)
        sql += f" AND e.kind IN ({placeholders})"
        params.extend(kind)
    elif kind is not None:
        sql += " AND e.kind=?"
        params.append(kind)
    sql += " ORDER BY e.id"
    return [str(r[0]) for r in db.execute(sql, params).fetchall()]


def _check_a_configurations_and_contexts(
    db: sqlite3.Connection,
    rel: str,
    review_manifest: dict[str, Any],
    *,
    release_version: str = THT_RELEASE_VERSION,
) -> dict[str, Any]:
    context_counts = {
        str(r[0]): int(r[1])
        for r in db.execute(
            "SELECT context, COUNT(*) FROM configurations WHERE release=? GROUP BY context ORDER BY context",
            (rel,),
        )
    }

    longsword_ids = _find_entity_by_zh(db, rel, "长剑", "weapon")
    assert longsword_ids, "missing primary weapon 长剑"
    longsword = longsword_ids[0]
    ls_rows = db.execute(
        "SELECT id, affinity, level, "
        "(SELECT magnitude FROM measurements m WHERE m.release=c.release AND m.configuration=c.id AND m.category='damage_types' AND m.attribute='physical') AS phys, "
        "(SELECT magnitude FROM measurements m WHERE m.release=c.release AND m.configuration=c.id AND m.category='scaling' AND m.attribute='strength') AS str_scale "
        "FROM configurations c WHERE c.release=? AND c.entity=? AND c.context='shared' "
        "ORDER BY affinity, level",
        (rel, longsword),
    ).fetchall()
    ls_standard = [r for r in ls_rows if r["affinity"] == "standard"]
    ls_heavy = [r for r in ls_rows if r["affinity"] == "heavy"]
    assert ls_standard and ls_heavy, "长剑 missing standard/heavy configurations"
    std_min = ls_standard[0]
    std_max = ls_standard[-1]
    hvy_max = ls_heavy[-1]

    # Same-configuration check: high physical from +25 standard must NOT combine with +0 level bound
    std_lvl0_high = configurations(
        db,
        rel,
        "shared",
        (Bound("damage_types", "physical", "attack_points", ">=", float(std_max["phys"]) - 0.1),),
        version=release_version,
        affinity="standard",
        level=int(std_min["level"]),
    )
    std_lvlmax_high = configurations(
        db,
        rel,
        "shared",
        (Bound("damage_types", "physical", "attack_points", ">=", float(std_max["phys"]) - 0.1),),
        version=release_version,
        affinity="standard",
        level=int(std_max["level"]),
    )
    assert all(eid != longsword for eid, _ in std_lvl0_high)
    assert any(eid == longsword for eid, _ in std_lvlmax_high)

    # Cross-affinity isolation: heavy scaling cannot be paired with standard physical inside one config
    cross_mix = [
        pair
        for pair in configurations(
            db,
            rel,
            "shared",
            (
                Bound("scaling", "strength", "factor", ">=", float(hvy_max["str_scale"]) - 0.01),
                Bound("damage_types", "physical", "attack_points", ">=", float(std_max["phys"]) - 0.1),
            ),
            version=release_version,
            affinity="standard",
        )
        if pair[0] == longsword
    ]
    assert cross_mix == []

    # PvP/PvE context isolation: querying pvp context never leaks shared-only rows
    pvp_hits = configurations(
        db,
        rel,
        "pvp",
        (Bound("damage_types", "physical", "attack_points", ">=", 1),),
        version=THT_RELEASE_VERSION,
    )
    assert len(pvp_hits) == context_counts.get("pvp", 0)

    # Golem Greatbow (魔像大弓) check for unlocked affinities
    golem_ids = _find_entity_by_zh(db, rel, "魔像大弓", "weapon")
    golem_affinities: list[str] = []
    if golem_ids:
        golem_affinities = [
            str(r[0])
            for r in db.execute(
                "SELECT DISTINCT affinity FROM configurations WHERE release=? AND entity=? ORDER BY affinity",
                (rel, golem_ids[0]),
            )
        ]

    # Indirect SpEffectParam talisman modifications recorded in Stage 3 review manifest
    review_entities = review_manifest.get("entities") or {}
    indirect_talismans: list[dict[str, str]] = []
    for eid, entry in sorted(review_entities.items()):
        if not eid.startswith("er:accessory:") or entry.get("diff_status") != "modified":
            continue
        diffs = entry.get("diff_items") or []
        if any("SpEffectParam" in str(d.get("field") or "") or "SpEffect" in str(d.get("label") or "") or "间接" in str(d.get("label") or "") for d in diffs):
            name_row = db.execute(
                "SELECT value FROM names WHERE release=? AND entity=? AND role='display' AND language='zh' LIMIT 1",
                (rel, eid),
            ).fetchone()
            indirect_talismans.append({"entity": eid, "name_zh": str(name_row[0]) if name_row else eid})
    assert len(indirect_talismans) >= 15, f"expected >=15 indirect SpEffect talismans, got {len(indirect_talismans)}"

    return {
        "passed": True,
        "context_counts": context_counts,
        "longsword_entity": longsword,
        "longsword_standard_levels": [int(r["level"]) for r in ls_standard],
        "longsword_heavy_levels": [int(r["level"]) for r in ls_heavy],
        "longsword_standard_min_physical": float(std_min["phys"]),
        "longsword_standard_max_physical": float(std_max["phys"]),
        "longsword_heavy_max_str_scaling": float(hvy_max["str_scale"]),
        "cross_affinity_mix_count": len(cross_mix),
        "pvp_context_leak_count": len(pvp_hits) - context_counts.get("pvp", 0),
        "golem_greatbow_entity": golem_ids[0] if golem_ids else None,
        "golem_greatbow_affinities": golem_affinities,
        "indirect_modified_talisman_count": len(indirect_talismans),
        "indirect_modified_talisman_samples": indirect_talismans[:8],
    }


def _check_b_skills_and_compatible_ashes(db: sqlite3.Connection, rel: str) -> dict[str, Any]:
    replaceable_counts = {
        "fixed": int(
            db.execute("SELECT COUNT(*) FROM defaults WHERE release=? AND replaceable=0", (rel,)).fetchone()[0]
        ),
        "replaceable": int(
            db.execute("SELECT COUNT(*) FROM defaults WHERE release=? AND replaceable=1", (rel,)).fetchone()[0]
        ),
    }
    violations = int(
        db.execute(
            "SELECT COUNT(*) FROM compatible_ashes ca "
            "JOIN defaults ds ON ds.release=ca.release AND ds.weapon=ca.weapon "
            "WHERE ca.release=? AND ds.replaceable=0",
            (rel,),
        ).fetchone()[0]
    )
    assert violations == 0, f"found {violations} fixed-skill weapons with compatible_ashes"

    fixed_probe_names = ["风暴王剑", "卡利亚骑士剑", "铁陨石刀", "大龙爪", "米凯拉骑士剑", "名刀月隐"]
    fixed_checks: list[dict[str, Any]] = []
    for name in fixed_probe_names:
        ids = _find_entity_by_zh(db, rel, name, "weapon")
        if not ids:
            fixed_checks.append({"name_zh": name, "found": False})
            continue
        eid = ids[0]
        row = db.execute(
            "SELECT ds.skill, ds.replaceable, "
            "(SELECT n.value FROM names n WHERE n.release=ds.release AND n.entity=ds.skill AND n.role='display' AND n.language='zh' LIMIT 1) AS skill_zh, "
            "(SELECT COUNT(*) FROM compatible_ashes ca WHERE ca.release=ds.release AND ca.weapon=ds.weapon) AS ash_count "
            "FROM defaults ds WHERE ds.release=? AND ds.weapon=?",
            (rel, eid),
        ).fetchone()
        assert row is not None and int(row["replaceable"]) == 0 and int(row["ash_count"]) == 0, (
            f"fixed check failed for {name}: {dict(row) if row else None}"
        )
        fixed_checks.append(
            {
                "name_zh": name,
                "found": True,
                "entity": eid,
                "skill": str(row["skill"]),
                "skill_zh": str(row["skill_zh"]),
                "replaceable": False,
                "compatible_ash_count": int(row["ash_count"]),
            }
        )

    replaceable_pairs = [
        ("长剑", "战灰：癫火侵袭"),
        ("打刀", "战灰：死亡一闪"),
        ("长弓", "战灰：白金射击"),
        ("大剑", "战灰：准备攻击"),
    ]
    pair_checks: list[dict[str, Any]] = []
    for wep_zh, ash_zh in replaceable_pairs:
        wep_ids = _find_entity_by_zh(db, rel, wep_zh, "weapon")
        ash_ids = _find_entity_by_zh(db, rel, ash_zh, "ash_of_war")
        if not ash_ids:
            ash_ids = _find_entity_by_zh(db, rel, ash_zh.removeprefix("战灰："), "ash_of_war")
        matched_rel = False
        if wep_ids and ash_ids:
            matched_rel = (
                db.execute(
                    "SELECT 1 FROM compatible_ashes WHERE release=? AND weapon=? AND ash=?",
                    (rel, wep_ids[0], ash_ids[0]),
                ).fetchone()
                is not None
            )
        pair_checks.append(
            {
                "weapon_zh": wep_zh,
                "weapon_entity": wep_ids[0] if wep_ids else None,
                "ash_zh": ash_zh,
                "ash_entity": ash_ids[0] if ash_ids else None,
                "derived_compatible": matched_rel,
            }
        )

    unlocked_probe = ["魔像大弓", "熔炉角盾", "龙爪盾", "蚂蚁头盾"]
    unlocked_checks: list[dict[str, Any]] = []
    for name in unlocked_probe:
        ids = _find_entity_by_zh(db, rel, name, ("weapon", "shield"))
        if not ids:
            unlocked_checks.append({"name_zh": name, "found": False})
            continue
        eid = ids[0]
        row = db.execute(
            "SELECT ds.replaceable, "
            "(SELECT COUNT(*) FROM compatible_ashes ca WHERE ca.release=ds.release AND ca.weapon=ds.weapon) AS ash_count "
            "FROM defaults ds WHERE ds.release=? AND ds.weapon=?",
            (rel, eid),
        ).fetchone()
        unlocked_checks.append(
            {
                "name_zh": name,
                "found": True,
                "entity": eid,
                "replaceable": bool(row["replaceable"]) if row else None,
                "compatible_ash_count": int(row["ash_count"]) if row else 0,
            }
        )

    assert all(item["found"] for item in fixed_checks), f"some fixed probes missing: {fixed_checks}"
    assert all(item["derived_compatible"] for item in pair_checks), f"some replaceable pairs failed: {pair_checks}"
    assert all(item["found"] and item["replaceable"] and item["compatible_ash_count"] > 0 for item in unlocked_checks), (
        f"unlocked probes failed: {unlocked_checks}"
    )

    return {
        "passed": True,
        "default_skills_split": replaceable_counts,
        "fixed_with_compatible_ashes_violations": violations,
        "total_compatible_ashes": int(
            db.execute("SELECT COUNT(*) FROM compatible_ashes WHERE release=?", (rel,)).fetchone()[0]
        ),
        "fixed_probes": fixed_checks,
        "replaceable_pairs": pair_checks,
        "unlocked_probes": unlocked_checks,
    }


def _check_c_acquisitions_crafts_drops_classes(db: sqlite3.Connection, rel: str) -> dict[str, Any]:
    method_counts = {
        str(r[0]): int(r[1])
        for r in db.execute(
            "SELECT method, COUNT(*) FROM routes WHERE release=? GROUP BY method ORDER BY method",
            (rel,),
        )
    }
    origin_counts = {
        str(r[0]): int(r[1])
        for r in db.execute(
            "SELECT kind, COUNT(*) FROM item_origins WHERE release=? GROUP BY kind ORDER BY kind",
            (rel,),
        )
    }

    assert method_counts.get("omnipotent_merchant", 0) == 0, "omnipotent_merchant must be dropped at ingest"
    assert method_counts.get("merchant", 0) > 0
    assert method_counts.get("dragon_communion_exchange", 0) > 0

    dual_row = db.execute(
        "SELECT r1.entity, r1.method AS m1, r1.id AS id1, r2.method AS m2, r2.id AS id2, "
        "c1.currency AS cur1, c1.quantity AS amt1 "
        "FROM routes r1 "
        "JOIN routes r2 ON r2.release=r1.release AND r2.entity=r1.entity AND r2.method != r1.method "
        "JOIN conditions c1 ON c1.release=r1.release AND c1.route=r1.id AND c1.kind='requirements' AND c1.currency IS NOT NULL "
        "WHERE r1.release=? "
        "LIMIT 1",
        (rel,),
    ).fetchone()
    dual_isolation: dict[str, Any] = {"tested": False}
    if dual_row is not None:
        ent = str(dual_row["entity"])
        hit_m1 = routes(
            db,
            rel,
            ent,
            method=str(dual_row["m1"]),
            price=(str(dual_row["cur1"]), int(dual_row["amt1"])),
        )
        bleed_m2 = routes(
            db,
            rel,
            ent,
            method=str(dual_row["m2"]),
            price=(str(dual_row["cur1"]), int(dual_row["amt1"])),
        )
        assert str(dual_row["id1"]) in hit_m1
        assert str(dual_row["id1"]) not in bleed_m2
        dual_isolation = {
            "tested": True,
            "entity": ent,
            "route_1": str(dual_row["id1"]),
            "route_2": str(dual_row["id2"]),
            "cross_route_bleed_count": int(str(dual_row["id1"]) in bleed_m2),
        }

    crafts_count = int(db.execute("SELECT COUNT(*) FROM crafts WHERE release=?", (rel,)).fetchone()[0])
    ingredients_count = int(db.execute("SELECT COUNT(*) FROM ingredients WHERE release=?", (rel,)).fetchone()[0])
    drops_count = int(db.execute("SELECT COUNT(*) FROM drops WHERE release=?", (rel,)).fetchone()[0])

    class_rows = db.execute(
        "SELECT entity, level, extras FROM classes WHERE release=? ORDER BY entity",
        (rel,),
    ).fetchall()
    assert len(class_rows) == 12, f"expected 12 starting classes, got {len(class_rows)}"
    recommended_leaks = 0
    for r in class_rows:
        extras = json.loads(str(r["extras"]))
        if extras.get("recommended_weapons"):
            recommended_leaks += len(extras["recommended_weapons"])
    assert recommended_leaks == 0

    samurai_items = [
        {"category": str(r["category"]), "slot": str(r["slot"] or ""), "item": str(r["item"] or ""), "quantity": r["quantity"]}
        for r in db.execute(
            "SELECT category, slot, item, quantity FROM starting_items WHERE release=? AND class='er:class:3007' ORDER BY category, position",
            (rel,),
        )
    ]
    samurai_arrows = [item for item in samurai_items if item["slot"] == "ammo"]
    assert samurai_arrows == [
        {"category": "starting_equipment", "slot": "ammo", "item": "er:weapon:50010000", "quantity": 15}
    ], f"unexpected samurai arrows: {samurai_arrows}"

    return {
        "passed": True,
        "route_method_counts": method_counts,
        "item_origin_kind_counts": origin_counts,
        "dual_route_isolation": dual_isolation,
        "crafts_count": crafts_count,
        "ingredients_count": ingredients_count,
        "drops_count": drops_count,
        "starting_classes_count": len(class_rows),
        "recommended_gear_leaks": recommended_leaks,
        "samurai_arrows": samurai_arrows,
    }


def _check_d_icons_permissions_and_fallback(
    db: sqlite3.Connection,
    rel: str,
    standard_param_dir: Path,
    vanilla_param_dir: Path,
    solo_dds_dir: Path,
) -> dict[str, Any]:
    audit = audit_tht_icons(
        db,
        rel,
        standard_param_dir,
        solo_dds_dir,
        vanilla_param_dir=vanilla_param_dir,
    )
    summary = audit["summary"]
    assert summary["mod_native_dds_files"] == 14
    assert summary["mod_native_unreferenced_dds"] == 0
    assert summary["missing_mod_overlay_icons"] == 0
    assert summary["mod_native_bound_entities"] > 0

    permission_blocked = False
    preview_bound: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        tmp_db_path = tmp_path / "icon-gate.sqlite3"
        owner = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)
        with create_store(tmp_db_path) as tdb:
            writer = Writer(
                tdb,
                ReleaseSpec(identity=owner, scope="excerpt", languages=("zh-CN", "zh-TW"), label_en="The Hollow Throne Mod"),
            )
            ref_ids = sorted({eid for item in audit["native_assets"] for eid in item["linked_entities"]})
            stub_proof = writer.evidence([{"source": "tht-icon-gate-check", "revision": THT_RELEASE_VERSION}])
            for eid in ref_ids:
                row = db.execute(
                    "SELECT kind, subtype, game_id, identity_id, form, primary_flag, dlc, description, verification "
                    "FROM entities WHERE release=? AND id=?",
                    (rel, eid),
                ).fetchone()
                assert row is not None
                tdb.execute(
                    "INSERT INTO entities VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (writer.key, eid, row[0], row[1], row[2], row[3], row[4], row[5], row[6], row[7], row[8], stub_proof),
                )
            try:
                bind_tht_icons(writer, audit, solo_dds_dir, allow_local_display=False)
            except ValueError as exc:
                permission_blocked = "unlicensed" in str(exc)
            assert permission_blocked, "default local-only policy failed to block display binding"

            preview_bound = bind_tht_icons(writer, audit, solo_dds_dir, allow_local_display=True)
            writer.bind("d" * 64, "d" * 64)

        bad_images = tmp_path / "broken-images"
        bad_images.mkdir()
        (bad_images / "manifest.json").write_text("{broken-json", encoding="utf-8")
        with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
            app = create_app(
                SearchService(repo),
                dataset_id="the-hollow-throne",
                entry_images_root=bad_images,
                mcp_enabled=False,
                ui_enabled=False,
            )
            with TestClient(app) as client:
                r_cat = client.post("/v1/catalog", json={})
                r_search = client.post("/v1/search", json={"query": "Moonveil"})
                r_img = client.get("/media/entry-images/ei-1234567890abcdef/detail/40011.webp")
                fallback_check = {
                    "catalog_status": r_cat.status_code,
                    "search_status": r_search.status_code,
                    "missing_image_status": r_img.status_code,
                    "catalog_all_images_none": all(item.get("image") is None for item in r_cat.json().get("items", [])),
                }
                assert fallback_check["catalog_status"] == 200
                assert fallback_check["search_status"] == 200
                assert fallback_check["missing_image_status"] == 404
                assert fallback_check["catalog_all_images_none"] is True

    return {
        "passed": True,
        "summary": summary,
        "license_policy": audit["license_policy"],
        "permission_gate_blocked_default_local": permission_blocked,
        "local_preview_bind_verified": preview_bound,
        "broken_manifest_text_fallback": fallback_check,
        "native_assets": [
            {
                "icon_id": a["icon_id"],
                "asset": a["asset"],
                "width": a["width"],
                "height": a["height"],
                "fourcc": a["fourcc"],
                "dxgi_format": a["dxgi_format"],
                "alpha": a["alpha"],
                "sha256": a["sha256"],
                "linked_count": a["linked_count"],
                "shared_across_entities": a["shared_across_entities"],
                "linked_entities_sample": a["linked_entities"][:4],
            }
            for a in audit["native_assets"]
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Stage-4 special checks on real THT standard store.")
    parser.add_argument(
        "--store",
        type=Path,
        default=Path("artifacts/rag/v031-tht/release-v1c/standard.sqlite3"),
    )
    parser.add_argument(
        "--standard-params",
        type=Path,
        default=Path("artifacts/rag/v031-tht/audit/decoded/standard/regulation-bin"),
    )
    parser.add_argument(
        "--vanilla-params",
        type=Path,
        default=Path("artifacts/rag/v031-tht/audit/decoded/vanilla-baseline/regulation-bin"),
    )
    parser.add_argument(
        "--solo-dds",
        type=Path,
        default=Path("artifacts/rag/v031-tht/audit/decoded/icons/solo"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/rag/v031-tht/stage4-checks/special-checks.json"),
    )
    args = parser.parse_args()

    owner = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)
    rel = release_id(owner)

    review_path = args.store.parent / "review-manifest.json"
    review_manifest = json.loads(review_path.read_text(encoding="utf-8")) if review_path.exists() else {}

    from elden_rag.storage.overlay import open_standard_store_ro

    with closing(open_standard_store_ro(args.store)) as db:
        db.row_factory = sqlite3.Row
        rel_version = THT_RELEASE_VERSION
        rel_row = db.execute("SELECT id, version FROM releases WHERE id=?", (rel,)).fetchone()
        if rel_row is None:
            rel_row = db.execute(
                "SELECT id, version FROM releases WHERE dataset='the-hollow-throne' ORDER BY version DESC LIMIT 1"
            ).fetchone()
        if rel_row is not None:
            rel = str(rel_row["id"])
            rel_version = str(rel_row["version"])
        report = {
            "schema_version": 1,
            "release": rel,
            "check_a_configurations_and_contexts": _check_a_configurations_and_contexts(
                db, rel, review_manifest, release_version=rel_version
            ),
            "check_b_skills_and_compatible_ashes": _check_b_skills_and_compatible_ashes(db, rel),
            "check_c_acquisitions_crafts_drops_classes": _check_c_acquisitions_crafts_drops_classes(db, rel),
            "check_d_icons_permissions_and_fallback": _check_d_icons_permissions_and_fallback(
                db,
                rel,
                args.standard_params,
                args.vanilla_params,
                args.solo_dds,
            ),
        }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "ok",
                "output": args.output.as_posix(),
                "check_a": report["check_a_configurations_and_contexts"]["passed"],
                "check_b": report["check_b_skills_and_compatible_ashes"]["passed"],
                "check_c": report["check_c_acquisitions_crafts_drops_classes"]["passed"],
                "check_d": report["check_d_icons_permissions_and_fallback"]["passed"],
                "icon_summary": report["check_d_icons_permissions_and_fallback"]["summary"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
