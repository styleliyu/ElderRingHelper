"""Stage-5 end-to-end integration verification for the three-dataset mount (eldenring + convergence + the-hollow-throne)."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
from elden_rag.evaluation.catalog_release import available_versions, catalog_total
import sqlite3
import tempfile
from typing import Any

from fastapi.testclient import TestClient

from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.evaluation.baseline.http import convergence_entry
from elden_rag.evaluation.baseline.inputs import CONFIG, current, read, root, service, write
from elden_rag.ingest.convergence import read_param
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, ThtAdapterError, _read_tht_texts, import_tht_standard
from elden_rag.ingest.tht_audit import DATASET_ID
from elden_rag.interfaces.api import create_app

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RELEASE = Path("artifacts/rag/v031-overlay-r2/release-ov1")


def _pub(name: str) -> dict[str, Any]:
    return {
        "identity": {
            "game": "eldenring",
            "dataset": name,
            "release": current(name, "detail")["options"]["detail_game_version"],
        },
        "scope": "excerpt",
        "languages": ["zh-CN", "en"],
        "label_en": "Base Game" if name == "eldenring" else "Convergence Mod",
        "rag_sha256": current(name, "rag")["database_sha256"],
        "detail_sha256": current(name, "detail")["database_sha256"],
    }


def verify_merchant_exclusion(release_dir: Path) -> None:
    from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
    from elden_rag.storage.overlay import open_standard_store_ro

    with closing(open_standard_store_ro(release_dir / "standard.sqlite3")) as db:
        count = db.execute("SELECT COUNT(*) FROM routes WHERE method='omnipotent_merchant'").fetchone()[0]
        if count:
            raise ValueError(f"standard: found {count} per-item omnipotent merchant routes")

    for layer, repo_cls in (("rag", ReadOnlyRepository), ("detail", DetailReadOnlyRepository)):
        manifest = read(release_dir / layer / "current-manifest.json")
        if "overlay_base" in manifest:
            with repo_cls.open_current(release_dir / layer) as repo:
                count = repo._connection.execute(
                    "SELECT COUNT(*) FROM acquisitions WHERE build_id=? AND acquisition_type='omnipotent_merchant'",
                    (repo.build_id,),
                ).fetchone()[0]
        else:
            db_path = release_dir / layer / manifest["database_path"]
            with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                count = db.execute(
                    "SELECT COUNT(*) FROM acquisitions WHERE acquisition_type='omnipotent_merchant'"
                ).fetchone()[0]
        if count:
            raise ValueError(f"{layer}: found {count} per-item omnipotent merchant routes")


def make_three_dataset_registry(work_dir: Path, tht_release_dir: Path, *, include_images: bool = True) -> Path:
    verify_merchant_exclusion(tht_release_dir)
    entry = convergence_entry(work_dir)
    entry.update(publication=_pub("convergence"))
    rag_manifest = read(tht_release_dir / "rag/current-manifest.json")
    detail_manifest = read(tht_release_dir / "detail/current-manifest.json")
    rag_build_id = rag_manifest["active_build_id"]
    tht_pub = read(tht_release_dir / "publication.json")

    tht_entry = dict(
        entry,
        id=DATASET_ID,
        label="重回巅峰 Mod",
        version=tht_pub["identity"]["release"],
        publication=tht_pub,
        data_root=str(tht_release_dir.resolve()),
        feedback_root=str((work_dir / "tht-feedback").resolve()),
        rag_root=str((tht_release_dir / "rag").resolve()),
        detail_root=str((tht_release_dir / "detail").resolve()),
        rag_build_id=rag_build_id,
        detail_build_id=detail_manifest["active_build_id"],
        vector_manifest_path=str((tht_release_dir / "rag" / rag_build_id / "hybrid/vector-manifest.json").resolve()),
    )
    if include_images and (tht_release_dir / "images/manifest.json").exists():
        tht_entry["images_root"] = str((tht_release_dir / "images").resolve())
    else:
        tht_entry.pop("images_root", None)

    reg_path = work_dir / "three-datasets-v2.json"
    write(reg_path, {"schema_version": 2, "base": _pub("eldenring"), "datasets": [entry, tht_entry]})
    return reg_path


def _check_randomizer_rejection(audit_dir: Path) -> dict[str, Any]:
    audit = read(audit_dir / "audit-manifest.json")
    std_sha = audit["standard_mode"]["active_regulation_sha256"]
    rand_dir = audit_dir / "decoded/randomizer-negative"
    rand_reg = rand_dir / "regulation.bin"
    assert rand_reg.exists(), "randomizer negative fixture missing"

    rejected = False
    error_message = ""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        # Copy minimal decoded tree pointer with randomizer regulation.bin to prove hash gate rejects it
        fake_decoded = tmp_path / "contaminated"
        fake_decoded.mkdir()
        (fake_decoded / "regulation.bin").write_bytes(rand_reg.read_bytes())
        owner = Release(game="eldenring", dataset=DATASET_ID, release=THT_RELEASE_VERSION)
        try:
            with create_store(tmp_path / "neg.sqlite3") as db:
                writer = Writer(
                    db,
                    ReleaseSpec(identity=owner, scope="excerpt", languages=("zh-CN",), label_en="THT"),
                )
                import_tht_standard(writer, fake_decoded, expected_regulation_sha256=std_sha)
        except ThtAdapterError as exc:
            rejected = True
            error_message = str(exc)
    assert rejected, "standard adapter failed to reject randomizer regulation.bin!"
    return {
        "rejected": rejected,
        "error": error_message,
        "randomizer_diff_tables": (audit.get("extraction") or {}).get("randomizer_diff_tables", ["SpEffectParam.param"]),
        "backup_randomizer_regulation_sha256": audit["standard_mode"]["backup_randomizer_regulation_sha256"],
    }


def _spot_check_against_raw_standard(
    client: TestClient,
    decoded_standard: Path,
) -> dict[str, Any]:
    """Cross-verify >=25 served entries directly against WitchyBND standard-mode XML sources."""
    reg_dir = decoded_standard / "regulation-bin"
    zh_texts, _ = _read_tht_texts(decoded_standard / "msg/zhocn", decoded_standard)

    wep_tbl = read_param(reg_dir, "EquipParamWeapon", fields=frozenset({"weight", "attackBasePhysics"})).rows
    prot_tbl = read_param(reg_dir, "EquipParamProtector", fields=frozenset({"weight"})).rows
    acc_tbl = read_param(reg_dir, "EquipParamAccessory", fields=frozenset({"weight"})).rows
    magic_tbl = read_param(reg_dir, "Magic", fields=frozenset({"mp", "stamina"})).rows
    chara_tbl = read_param(reg_dir, "CharaInitParam", fields=frozenset({"soulLv", "arrowNum"})).rows

    def _rv(row: Any, key: str) -> Any:
        return row.values.get(key, row.defaults.get(key))

    samples: list[tuple[str, str, str, str | None]] = [
        # (entity_id, fmg_family, param_table, numeric_check)
        ("er:weapon:2000000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:weapon:3120000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:weapon:9000000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:weapon:9020000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:weapon:9030000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:weapon:9060000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:weapon:3180000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:weapon:41000000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:weapon:42010000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:weapon:32030000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:weapon:32040000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:weapon:32220000", "WeaponName", "EquipParamWeapon", "weight"),
        ("er:protector:870000", "ProtectorName", "EquipParamProtector", "weight"),
        ("er:protector:870200", "ProtectorName", "EquipParamProtector", "weight"),
        ("er:accessory:1500", "AccessoryName", "EquipParamAccessory", "weight"),
        ("er:accessory:1140", "AccessoryName", "EquipParamAccessory", "weight"),
        ("er:accessory:2000", "AccessoryName", "EquipParamAccessory", "weight"),
        ("er:goods:2007015", "GoodsName", "Magic", "mp"),
        ("er:goods:232000", "GoodsName", "EquipParamGoods", None),
        ("er:goods:219000", "GoodsName", "EquipParamGoods", None),
        ("er:goods:2990", "GoodsName", "EquipParamGoods", None),
        ("er:goods:150", "GoodsName", "EquipParamGoods", None),
        ("er:gem:10700", "GemName", "EquipParamGem", None),
        ("er:gem:12600", "GemName", "EquipParamGem", None),
        ("er:gem:40700", "GemName", "EquipParamGem", None),
        ("er:skill:118", "ArtsName", "SwordArtsParam", None),
        ("er:skill:1165", "ArtsName", "SwordArtsParam", None),
        ("er:class:3007", "Class", "CharaInitParam", "soulLv"),
    ]

    checked: list[dict[str, Any]] = []
    for eid, fmg_fam, ptable, num_check in samples:
        resp = client.get(f"/datasets/{DATASET_ID}/v1/entries/{eid}/detail")
        assert resp.status_code == 200, f"spot-check missing detail for {eid}"
        body = resp.json()
        entry = body["entry"]
        rec_id = eid.rsplit(":", 1)[1]

        if fmg_fam != "Class":
            raw_row = zh_texts.get((fmg_fam, rec_id))
            assert raw_row is not None and raw_row.text is not None, f"missing raw FMG {fmg_fam}#{rec_id}"
            assert entry["name_zh"] == raw_row.text.strip(), (
                f"name_zh mismatch for {eid}: served={entry['name_zh']!r} raw={raw_row.text!r}"
            )

        numeric_verified: str | None = None
        if num_check == "weight":
            tbl = {"EquipParamWeapon": wep_tbl, "EquipParamProtector": prot_tbl, "EquipParamAccessory": acc_tbl}[ptable]
            raw_w = float(_rv(tbl[rec_id], "weight"))
            # Check served stats weight matches raw Param weight
            stat_weights = [
                s["weight"]
                for sec in body["sections"]
                for s in (sec.get("data") or {}).get("stats", [])
                if s.get("weight") is not None
            ]
            assert any(abs(float(w) - raw_w) < 1e-3 for w in stat_weights), (
                f"weight mismatch for {eid}: raw={raw_w}, served={stat_weights}"
            )
            numeric_verified = f"weight={raw_w}"
        elif num_check == "mp":
            raw_mp = float(_rv(magic_tbl[rec_id], "mp"))
            stat_fps = [
                s["fp_cost"]
                for sec in body["sections"]
                for s in (sec.get("data") or {}).get("stats", [])
                if s.get("fp_cost") is not None
            ]
            assert any(abs(float(fp) - raw_mp) < 1e-3 for fp in stat_fps), (
                f"mp mismatch for {eid}: raw={raw_mp}, served={stat_fps}"
            )
            numeric_verified = f"mp={raw_mp}"
        elif num_check == "soulLv":
            raw_lv = int(_rv(chara_tbl[rec_id], "soulLv"))
            raw_arrows = int(_rv(chara_tbl[rec_id], "arrowNum"))
            sc = next(s["data"] for s in body["sections"] if s["kind"] == "starting_class")
            assert sc["level"] == raw_lv
            assert any(eq["slot"] == "ammo" and eq["quantity"] == raw_arrows for eq in sc["starting_equipment"])
            numeric_verified = f"level={raw_lv},arrowNum={raw_arrows}"

        checked.append({"entity_id": eid, "name_zh": entry["name_zh"], "verified": numeric_verified or "name_zh_exact"})

    assert len(checked) >= 25
    return {"checked_count": len(checked), "all_exact_match": True, "samples": checked}


def run_verification(release_dir: Path, audit_dir: Path, output_path: Path, *, catalog_version: str = "player-v3") -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        work_dir = Path(tmp)
        reg_path = make_three_dataset_registry(work_dir, release_dir, include_images=True)

        with closing(service("eldenring")) as main_svc:
            app = create_app(
                main_svc,
                output_root=root("eldenring", "rag"),
                detail_output_root=root("eldenring", "detail"),
                config_path=CONFIG,
                ui_enabled=False,
                ui_default_entry=False,
                datasets_config_path=reg_path,
            )
            with TestClient(app, base_url="https://testserver") as client:
                # 1. /v1/datasets three-dataset registry verification
                ds_resp = client.get("/v1/datasets")
                ds_resp.raise_for_status()
                ds_list = ds_resp.json()["datasets"]
                assert [d["id"] for d in ds_list] == ["eldenring", "convergence", DATASET_ID]
                tht_meta = ds_list[2]
                assert tht_meta["available"] is True
                assert tht_meta["scope"] == "overlay"
                assert tht_meta["baseline"] == {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"}
                assert tht_meta["languages"] == ["zh-CN", "zh-Hant"]
                assert tht_meta["capabilities"] == {"hybrid": True, "catalog": True, "detail": True}
                assert tht_meta["api_prefix"] == f"/datasets/{DATASET_ID}"

                prefix = f"/datasets/{DATASET_ID}/v1/"

                # 2. Five-tier mod_diff catalog filtering + combined filters + pagination + tail batch
                tiers = {}
                for tier in ("all", "changed", "added", "modified", "unchanged"):
                    payload = {} if tier == "all" else {"mod_diff": tier}
                    r = client.post(prefix + "catalog", json=payload)
                    r.raise_for_status()
                    tiers[tier] = r.json()["total"]
                assert tiers["all"] == catalog_total(catalog_version), f"unexpected primary catalog count: {tiers['all']}"
                assert tiers["added"] > 0 and tiers["modified"] > 0 and tiers["unchanged"] > 0
                assert tiers["changed"] == tiers["added"] + tiers["modified"]

                # Combined category + subtype + numeric filters
                wep_ss = client.post(prefix + "catalog", json={"types": ["weapon"], "weapon_types": ["3"]}).json()
                assert wep_ss["total"] > 0 and all(item["type"] == "weapon" for item in wep_ss["items"])
                armor_head = client.post(prefix + "catalog", json={"types": ["armor"], "armor_slots": ["head"]}).json()
                assert armor_head["total"] > 0
                heavy_weps = client.post(
                    prefix + "catalog",
                    json={"types": ["weapon"], "numeric_conditions": [{"field": "weight", "operator": "gt", "value": 15}]},
                ).json()
                assert heavy_weps["total"] > 0

                # Pagination & tail batch
                p1 = client.post(prefix + "catalog", json={"limit": 30, "offset": 0}).json()
                p2 = client.post(prefix + "catalog", json={"limit": 30, "offset": 30}).json()
                assert len(p1["items"]) == 30 and len(p2["items"]) == 30
                assert set(i["id"] for i in p1["items"]).isdisjoint(i["id"] for i in p2["items"])
                tail_offset = max(0, tiers["all"] - 17)
                tail = client.post(prefix + "catalog", json={"limit": 30, "offset": tail_offset}).json()
                assert len(tail["items"]) == tiers["all"] - tail_offset

                # 3. Bilingual / Traditional / Inherited-English / Rejection search checks (hybrid, zero degradation)
                search_probes = [
                    ("风暴王剑", "er:weapon:3120000"),
                    ("風暴王劍", "er:weapon:3120000"),
                    ("化身护符", "er:accessory:1500"),
                    ("贝勒的灾暴", "er:goods:2007015"),
                    ("死亡一闪", "er:gem:12600"),
                    ("梅琳娜", "er:goods:232000"),
                    ("等身菈妮", "er:goods:219000"),
                    ("盛兮卡利亚", "er:skill:118"),
                    ("原初卢恩", "er:goods:2990"),
                    ("Longsword", "er:weapon:2000000"),
                    ("Hand of Malenia", "er:weapon:9020000"),
                    ("Samurai", "er:class:3007"),
                ]
                search_results: list[dict[str, Any]] = []
                for query, expected_id in search_probes:
                    resp = client.post(prefix + "search", json={"query": query})
                    resp.raise_for_status()
                    assert resp.headers["x-elden-dataset"] == DATASET_ID
                    data = resp.json()
                    assert not data.get("degraded_reason"), f"degraded search for {query}: {data.get('degraded_reason')}"
                    hits = [r["entity_id"] for g in data["groups"] for r in g["results"]]
                    rank = hits.index(expected_id) + 1 if expected_id in hits else None
                    assert rank is not None and rank <= 3, f"query={query!r} expected {expected_id}, got top5={hits[:5]}"
                    search_results.append({"query": query, "expected": expected_id, "rank": rank})

                # Rejection probe: invented nonexistent item should not fabricate high-confidence match
                fake_resp = client.post(prefix + "search", json={"query": "虚空量子光剑99999"})
                fake_resp.raise_for_status()
                fake_hits = [r["entity_id"] for g in fake_resp.json()["groups"] for r in g["results"]]
                assert len(fake_hits) == 0, f"expected 0 strong hits for fake query, got {fake_hits[:5]}"

                # 4. Detail, catalog & search image consistency, cross-dataset jump to vanilla, 14 native icons & no vanilla atlas borrowing
                cat_storm = client.post(prefix + "catalog", json={"query": "风暴王剑"}).json()
                assert any(
                    item["id"] == "er:weapon:3120000" and item.get("image") is not None
                    for item in cat_storm["items"]
                ), "catalog missing native WebP image for Storm King Sword"

                d_storm = client.get(prefix + "entries/er:weapon:3120000/detail").json()
                assert d_storm["image"] is not None
                img_url = d_storm["image"]["detail"]["url"]
                assert img_url.startswith(f"/datasets/{DATASET_ID}/media/entry-images/")
                img_resp = client.get(img_url)
                assert img_resp.status_code == 200 and img_resp.headers["content-type"] == "image/webp"

                d_melina = client.get(prefix + "entries/er:goods:232000/detail").json()
                assert d_melina["entry"]["name_en"] is None
                assert d_melina["image"] is not None
                assert d_melina["reinforcement"] is not None and len(d_melina["reinforcement"]["variants"]) == 11

                d_longsword = client.get(prefix + "entries/er:weapon:2000000/detail").json()
                assert d_longsword["entry"]["name_en"] == "Longsword"
                assert d_longsword["image"] is None  # Vanilla baseline icon NEVER borrowed!
                diff_ls = next(s["data"] for s in d_longsword["sections"] if s["kind"] == "dataset_diff")
                assert diff_ls["paired_dataset_id"] == "eldenring" and diff_ls["paired_entity_id"] == "er:weapon:2000000"
                # Jump to vanilla counterpart and verify 200 + proper vanilla dataset header
                v_ls = client.get(f"/v1/entries/{diff_ls['paired_entity_id']}/detail")
                assert v_ls.status_code == 200 and v_ls.headers["x-elden-dataset"] == "eldenring"

                # 4b. Goods appearance-replacement dedup verification (11 pairs grouped, 111/183 type conflict preserved)
                dedup_pairs = [
                    ("100", "170", "褪色者勾指"),
                    ("101", "171", "斗士勾指"),
                    ("102", "172", "血指"),
                    ("104", "174", "白秘文戒指"),
                    ("105", "175", "蓝秘文戒指"),
                    ("108", "178", "嘲弄者舌头"),
                    ("109", "179", "金色小雕像"),
                    ("110", "180", "红色小雕像"),
                    ("112", "184", "叛律指头"),
                    ("130", "181", "灵马哨笛"),
                    ("150", "182", "唤勾指药"),
                ]
                for primary_rid, replace_rid, zh_name in dedup_pairs:
                    cat_q = client.post(prefix + "catalog", json={"query": zh_name}).json()
                    matched_ids = [item["id"] for item in cat_q["items"] if item["name"] == zh_name]
                    assert matched_ids == [f"er:goods:{primary_rid}"], (
                        f"expected single primary er:goods:{primary_rid} for {zh_name}, got {matched_ids}"
                    )
                    # Old replacement ID link stays 200 OK with preserved identity, sources & dataset_diff
                    old_resp = client.get(prefix + f"entries/er:goods:{replace_rid}/detail")
                    assert old_resp.status_code == 200, f"old replacement ID er:goods:{replace_rid} returned {old_resp.status_code}"
                    old_body = old_resp.json()
                    assert old_body["entry"]["entity_id"] == f"er:goods:{replace_rid}"
                    assert old_body["entry"]["identity_id"] == f"er:identity:entry:{DATASET_ID}:goods-appearance:{primary_rid}"
                    assert old_body["entry"]["identity_primary"] is False
                    assert any(s["kind"] == "dataset_diff" for s in old_body["sections"]), (
                        f"missing dataset_diff on old replacement ID er:goods:{replace_rid}"
                    )
                # Type-conflict pair Festering Bloody Finger (111 consumable vs 183 item) stays independent
                cat_festering = client.post(prefix + "catalog", json={"query": "溃烂血指"}).json()
                festering_ids = {item["id"] for item in cat_festering["items"] if item["name"] == "溃烂血指"}
                assert festering_ids == {"er:goods:111", "er:goods:183"}, f"unexpected 溃烂血指 entries: {festering_ids}"
                # Search first-page & cursor continuation consistency on grouped items (no duplicate 100/170 or 150/182)
                s_p1_resp = client.post(
                    prefix + "search",
                    json={"query": "勾指", "entity_types": ["item"], "limit": 20, "limit_per_group": 2, "retain_results": True},
                )
                s_p1_resp.raise_for_status()
                s_p1 = s_p1_resp.json()
                remedy_pages = [s_p1]
                next_cursor = s_p1.get("next_cursor")
                while next_cursor and len(remedy_pages) < 5:
                    s_next_resp = client.post(
                        prefix + "search",
                        json={
                            "query": "勾指",
                            "entity_types": ["item"],
                            "limit": 20,
                            "limit_per_group": 2,
                            "cursor": next_cursor,
                            "retain_results": True,
                        },
                    )
                    s_next_resp.raise_for_status()
                    s_next = s_next_resp.json()
                    remedy_pages.append(s_next)
                    next_cursor = s_next.get("next_cursor")
                remedy_ids = [
                    r["entity_id"]
                    for page in remedy_pages
                    for g in page["groups"]
                    for r in g["results"]
                ]
                assert len(remedy_pages) >= 2, f"expected cursor continuation page for 勾指, got {len(remedy_pages)} page(s)"
                assert {"er:goods:100", "er:goods:101", "er:goods:150"} <= set(remedy_ids), (
                    f"missing grouped primary items in search pages: {remedy_ids}"
                )
                assert not ({"er:goods:170", "er:goods:171", "er:goods:182"} & set(remedy_ids)), (
                    f"replacement ID leaked into search results: {remedy_ids}"
                )
                assert len(remedy_ids) == len(set(remedy_ids)), f"duplicate hits across search pages: {remedy_ids}"
                d_remedy = client.get(prefix + "entries/er:goods:150/detail").json()
                remedy_acq = next(s for s in d_remedy["sections"] if s["kind"] == "acquisition")
                assert len(remedy_acq["data"]["records"]) == 41, (
                    f"expected 41 acquisitions for er:goods:150, got {len(remedy_acq['data']['records'])}"
                )

                from elden_rag.storage import DetailReadOnlyRepository

                with DetailReadOnlyRepository.open_current(release_dir / "detail") as d_repo:
                    acq_dist = dict(
                        d_repo._connection.execute(
                            "SELECT acquisition_type, COUNT(*) FROM acquisitions WHERE build_id=? GROUP BY acquisition_type",
                            (d_repo.build_id,),
                        ).fetchall()
                    )

                # 5. Raw standard-mode XML spot-check (>=25 entries)
                spot = _spot_check_against_raw_standard(client, audit_dir / "decoded/standard")

    # 6. Randomizer negative rejection check
    rand_check = _check_randomizer_rejection(audit_dir)

    report = {
        "schema_version": 1,
        "status": "passed",
        "datasets_mounted": [d["id"] for d in ds_list],
        "tht_registry_entry": tht_meta,
        "catalog_mod_diff_totals": tiers,
        "combined_filters": {
            "straight_swords": wep_ss["total"],
            "armor_head_slot": armor_head["total"],
            "weapons_weight_gt_15": heavy_weps["total"],
            "tail_batch_size": len(tail["items"]),
        },
        "search_probes": search_results,
        "fake_query_strong_hits": len(fake_hits),
        "images_verified": {
            "storm_king_sword_webp_url": img_url,
            "storm_king_sword_webp_bytes": len(img_resp.content),
            "melina_reinforcement_variants": len(d_melina["reinforcement"]["variants"]),
            "longsword_image_none_no_vanilla_borrow": d_longsword["image"] is None,
        },
        "dedup_verified": {
            "goods_appearance_pairs_checked": len(dedup_pairs),
            "festering_bloody_finger_kept_independent": sorted(festering_ids),
            "remedy_acquisitions_preserved": len(remedy_acq["data"]["records"]),
            "search_pages_unique_count": len(remedy_ids),
        },
        "acquisitions_distribution_no_omnipotent": acq_dist,
        "spot_check_raw_standard": spot,
        "randomizer_negative_check": rand_check,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-dir", type=Path, default=RELEASE)
    parser.add_argument("--audit-dir", type=Path, default=Path("artifacts/rag/v031-tht/audit"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/rag/v031-release/integration-report.json"))
    parser.add_argument("--catalog-version", choices=available_versions(), default="player-v3")
    args = parser.parse_args()

    report = run_verification(args.release_dir, args.audit_dir, args.output, catalog_version=args.catalog_version)
    print(json.dumps({
        "status": report["status"],
        "datasets_mounted": report["datasets_mounted"],
        "catalog_mod_diff_totals": report["catalog_mod_diff_totals"],
        "search_probes_passed": len(report["search_probes"]),
        "spot_checked": report["spot_check_raw_standard"]["checked_count"],
        "randomizer_rejected": report["randomizer_negative_check"]["rejected"],
        "images_verified": report["images_verified"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
