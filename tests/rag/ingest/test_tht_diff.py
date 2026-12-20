"""Tests for The Hollow Throne (重回巅峰) release-scoped identity mapping & cross-dataset diff."""
from __future__ import annotations

from pathlib import Path

import pytest

from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.ingest.knowledge import Writer, create_store, release_id
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, import_tht_standard
from elden_rag.ingest.tht_diff import compare_tht_against_vanilla


def _write_xml(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.strip() + "\n", encoding="utf-8")


def _fmg(entries: list[tuple[int, str]]) -> str:
    body = "\n".join(f'    <text id="{rid}">{text}</text>' for rid, text in entries)
    return f'<?xml version="1.0" encoding="utf-8"?>\n<fmg>\n  <entries>\n{body}\n  </entries>\n</fmg>'


def _param(fields: list[tuple[str, str, str]], rows: list[dict[str, object]]) -> str:
    f_xml = "\n".join(
        f'    <field name="{name}" type="{ftype}" defaultValue="{default}" />'
        for name, ftype, default in fields
    )
    r_xml = "\n".join(
        "    <row " + " ".join(f'{k}="{v}"' for k, v in row.items()) + " />"
        for row in rows
    )
    return f'<?xml version="1.0" encoding="utf-8"?>\n<param>\n  <fields>\n{f_xml}\n  </fields>\n  <rows>\n{r_xml}\n  </rows>\n</param>'


def _make_pair_fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    """Create paired vanilla 1.17.1 and THT decoded trees covering all stage-3 edge cases."""
    van_reg = tmp_path / "van_reg"
    van_zh = tmp_path / "van_zh"
    van_en = tmp_path / "van_en"
    mod_root = tmp_path / "mod_std"
    mod_reg = mod_root / "regulation-bin"
    (mod_root / "regulation.bin").parent.mkdir(parents=True, exist_ok=True)
    (mod_root / "regulation.bin").write_bytes(b"FAKE_THT_REG")
    _write_xml(mod_reg / "_witchy-bnd4.xml", "<bnd4><version>11711000</version></bnd4>")
    _write_xml(van_reg / "_witchy-bnd4.xml", "<bnd4><version>11711000</version></bnd4>")

    # Common empty auxiliary tables
    empty_defs = {
        "EquipParamCustomWeapon": [("baseWepId", "s32", "-1"), ("gemId", "s32", "-1"), ("reinforceLv", "u8", "0")],
        "ShopLineupParam": [("equipId", "s32", "0"), ("equipType", "u8", "0"), ("value", "s32", "0"), ("costType", "u8", "0"), ("sellQuantity", "s16", "-1"), ("eventFlag_forRelease", "u32", "0")],
        "ShopLineupParam_Recipe": [("equipId", "s32", "0"), ("equipType", "u8", "3"), ("setNum", "u16", "1"), ("mtrlId", "s32", "-1"), ("eventFlag_forRelease", "u32", "0")],
        "EquipMtrlSetParam": [("materialId01", "s32", "-1"), ("materialCate01", "u8", "15"), ("itemNum01", "s8", "-1")],
        "ItemLotParam_map": [("lotItemId01", "s32", "0"), ("lotItemCategory01", "s32", "0"), ("lotItemNum01", "u16", "0"), ("getItemFlagId", "u32", "0")],
        "ItemLotParam_enemy": [("lotItemId01", "s32", "0"), ("lotItemCategory01", "s32", "0"), ("lotItemNum01", "u16", "0")],
        "NpcParam": [("nameId", "s32", "-1"), ("itemLotId_enemy", "s32", "-1")],
        "BonfireWarpParam": [("textId1", "s32", "-1"), ("bonfireSubCategoryId", "s32", "-1")],
        "WorldMapPointParam": [("textId1", "s32", "-1"), ("textId3", "s32", "-1")],
        "BuddyParam": [("npcParamId", "s32", "-1")],
        "GestureParam": [("itemId", "s32", "-1")],
        "AttackElementCorrectParam": [("isStrengthCorrect_byPhysics", "u8", "1")],
        "CalcCorrectGraph": [("stageMaxVal0", "f32", "1.0")],
        "Bullet": [("atkId_Bullet", "s32", "-1")],
        "BehaviorParam_PC": [("refId", "s32", "-1")],
        "Magic": [("ezStateBehaviorType", "u8", "0"), ("mp", "s16", "10"), ("stamina", "s16", "10"), ("slotLength", "u8", "1"), ("requirementIntellect", "u8", "10"), ("requirementFaith", "u8", "0"), ("requirementLuck", "u8", "0"), ("refCategory1", "u8", "0"), ("refId1", "s32", "-1"), ("behaviorId", "s32", "-1")],
        "CharaInitParam": [("soulLv", "s16", "9"), ("baseVit", "u8", "10"), ("baseWil", "u8", "10"), ("baseEnd", "u8", "10"), ("baseStr", "u8", "10"), ("baseDex", "u8", "10"), ("baseMag", "u8", "10"), ("baseFai", "u8", "10"), ("baseLuc", "u8", "10"), ("equip_Wep_Right", "s32", "-1"), ("equip_Arrow", "s32", "-1"), ("arrowNum", "s16", "0")],
    }
    for root_dir in (van_reg, mod_reg):
        for name, defs in empty_defs.items():
            _write_xml(root_dir / f"{name}.param.xml", _param(defs, []))

    # 1. Weapon: 2000000 unchanged, 3120000 truly new
    wep_defs = [
        ("weight", "f32", "3.5"), ("attackBasePhysics", "u16", "100"), ("attackBaseMagic", "u16", "0"),
        ("attackBaseFire", "u16", "0"), ("attackBaseThunder", "u16", "0"), ("attackBaseDark", "u16", "0"),
        ("attackBaseStamina", "u16", "40"), ("properStrength", "u8", "10"), ("properAgility", "u8", "10"),
        ("properMagic", "u8", "0"), ("properFaith", "u8", "0"), ("properLuck", "u8", "0"),
        ("correctStrength", "f32", "30"), ("correctAgility", "f32", "30"), ("correctMagic", "f32", "0"),
        ("correctFaith", "f32", "0"), ("correctLuck", "f32", "0"), ("physGuardCutRate", "f32", "45"),
        ("magGuardCutRate", "f32", "30"), ("fireGuardCutRate", "f32", "30"), ("thunGuardCutRate", "f32", "30"),
        ("darkGuardCutRate", "f32", "30"), ("staminaGuardDef", "u8", "30"), ("reinforceTypeId", "s16", "0"),
        ("attackElementCorrectId", "s32", "10000"), ("swordArtsParamId", "s32", "115"),
        ("spEffectBehaviorId0", "s32", "-1"), ("spEffectBehaviorId1", "s32", "-1"), ("spEffectBehaviorId2", "s32", "-1"),
        ("residentSpEffectId", "s32", "-1"), ("residentSpEffectId1", "s32", "-1"), ("residentSpEffectId2", "s32", "-1"),
        ("wepType", "u8", "3"), ("gemMountType", "u8", "2"), ("disableGemAttr", "u8", "0"),
        ("originEquipWep", "s32", "-1"), ("iconId", "u16", "10040"), ("isEnhance", "u8", "1"),
    ]
    _write_xml(van_reg / "EquipParamWeapon.param.xml", _param(wep_defs, [
        {"id": 2000000, "originEquipWep": 2000000, "swordArtsParamId": 115},
    ]))
    _write_xml(mod_reg / "EquipParamWeapon.param.xml", _param(wep_defs, [
        {"id": 2000000, "originEquipWep": 2000000, "swordArtsParamId": 115},
        {"id": 3120000, "originEquipWep": 3120000, "swordArtsParamId": 115, "gemMountType": 0, "disableGemAttr": 1, "weight": 15.0},
    ]))
    reinf_defs = [
        ("physicsAtkRate", "f32", "1.0"), ("magicAtkRate", "f32", "1.0"), ("fireAtkRate", "f32", "1.0"),
        ("thunderAtkRate", "f32", "1.0"), ("darkAtkRate", "f32", "1.0"), ("correctStrengthRate", "f32", "1.0"),
        ("correctAgilityRate", "f32", "1.0"), ("correctMagicRate", "f32", "1.0"), ("correctFaithRate", "f32", "1.0"),
        ("correctLuckRate", "f32", "1.0"), ("physicsGuardCutRate", "f32", "1.0"), ("magicGuardCutRate", "f32", "1.0"),
        ("fireGuardCutRate", "f32", "1.0"), ("thunderGuardCutRate", "f32", "1.0"), ("darkGuardCutRate", "f32", "1.0"),
        ("staminaGuardDefRate", "f32", "1.0"), ("spEffectId1", "u8", "0"), ("spEffectId2", "u8", "0"), ("spEffectId3", "u8", "0"),
    ]
    _write_xml(van_reg / "ReinforceParamWeapon.param.xml", _param(reinf_defs, [{"id": 0}]))
    _write_xml(mod_reg / "ReinforceParamWeapon.param.xml", _param(reinf_defs, [{"id": 0}]))
    _write_xml(van_reg / "AttackElementCorrectParam.param.xml", _param([("isStrengthCorrect_byPhysics", "u8", "1")], [{"id": 10000}]))
    _write_xml(mod_reg / "AttackElementCorrectParam.param.xml", _param([("isStrengthCorrect_byPhysics", "u8", "1")], [{"id": 10000}]))

    # 2. Protector: 10000 completely unchanged
    prot_defs = [
        ("weight", "f32", "4.5"), ("neutralDamageCutRate", "f32", "0.9"), ("slashDamageCutRate", "f32", "0.9"),
        ("blowDamageCutRate", "f32", "0.9"), ("thrustDamageCutRate", "f32", "0.9"), ("magicDamageCutRate", "f32", "0.95"),
        ("fireDamageCutRate", "f32", "0.95"), ("thunderDamageCutRate", "f32", "0.95"), ("darkDamageCutRate", "f32", "0.95"),
        ("toughnessCorrectRate", "f32", "0.01"), ("residentSpEffectId", "s32", "-1"), ("residentSpEffectId2", "s32", "-1"),
        ("residentSpEffectId3", "s32", "-1"), ("headEquip", "u8", "1"), ("bodyEquip", "u8", "0"), ("armEquip", "u8", "0"), ("legEquip", "u8", "0"),
        ("iconIdM", "u16", "15000"), ("iconIdF", "u16", "15000"),
    ]
    _write_xml(van_reg / "EquipParamProtector.param.xml", _param(prot_defs, [{"id": 10000, "weight": 4.2}]))
    _write_xml(mod_reg / "EquipParamProtector.param.xml", _param(prot_defs, [{"id": 10000, "weight": 4.2}]))

    # 3. Accessory:
    # 1010: SAME main row & SAME text, BUT indirect SpEffectParam#5010 changed -> MUST be modified!
    # 1500: NEW talisman
    # 6100: Exists in vanilla raw param, NOT in vanilla standard entities -> MUST be unknown (NOT added!)
    acc_defs = [
        ("weight", "f32", "0.8"), ("refId", "s32", "-1"), ("residentSpEffectId1", "s32", "-1"),
        ("residentSpEffectId2", "s32", "-1"), ("residentSpEffectId3", "s32", "-1"), ("residentSpEffectId4", "s32", "-1"),
        ("iconId", "u16", "1000"),
    ]
    _write_xml(van_reg / "EquipParamAccessory.param.xml", _param(acc_defs, [
        {"id": 1010, "weight": 0.8, "refId": 5010},
        {"id": 6100, "weight": 0.5, "refId": 5020},
    ]))
    _write_xml(mod_reg / "EquipParamAccessory.param.xml", _param(acc_defs, [
        {"id": 1010, "weight": 0.8, "refId": 5010},
        {"id": 1500, "weight": 0.9, "refId": 5030},
        {"id": 6100, "weight": 0.5, "refId": 5020},
    ]))
    sp_defs = [("physicsAttackPowerRate", "f32", "1.0"), ("poizonAttackPower", "s32", "0"), ("diseaseAttackPower", "s32", "0"), ("bloodAttackPower", "s32", "0"), ("freezeAttackPower", "s32", "0"), ("sleepAttackPower", "s32", "0"), ("madnessAttackPower", "s32", "0"), ("curseAttackPower", "s32", "0")]
    _write_xml(van_reg / "SpEffectParam.param.xml", _param(sp_defs, [
        {"id": 5010, "physicsAttackPowerRate": 1.10},
        {"id": 5020, "physicsAttackPowerRate": 1.0},
    ]))
    _write_xml(mod_reg / "SpEffectParam.param.xml", _param(sp_defs, [
        {"id": 5010, "physicsAttackPowerRate": 1.15},  # Indirect effect modified!
        {"id": 5020, "physicsAttackPowerRate": 1.0},
        {"id": 5030, "physicsAttackPowerRate": 1.10},
    ]))

    # 4. Goods: 232000 reused ID replacement (Lone Wolf Ashes -> Melina), 2990 (Numen's Rune -> Primal Rune)
    goods_defs = [("goodsType", "u8", "0"), ("isConsume", "u8", "0"), ("consumeMP", "s16", "-1"), ("consumeHP", "s16", "-1"), ("reinforceGoodsId", "s32", "-1"), ("refId_default", "s32", "-1"), ("iconId", "u16", "2000")]
    _write_xml(van_reg / "EquipParamGoods.param.xml", _param(goods_defs, [
        {"id": 2990, "goodsType": 0, "isConsume": 1},
        {"id": 232000, "goodsType": 7, "consumeMP": 55},
    ]))
    _write_xml(mod_reg / "EquipParamGoods.param.xml", _param(goods_defs, [
        {"id": 2990, "goodsType": 0, "isConsume": 1},
        {"id": 232000, "goodsType": 7, "consumeMP": 100},
    ]))

    # 5. Skills & Gems: 118 split into 118 (盛兮卡利亚) and 1165 (罗蕾塔的斩击 - homonym with vanilla 118!)
    sa_defs = [("textId", "s32", "-1"), ("useMagicPoint_L2", "s8", "10")]
    _write_xml(van_reg / "SwordArtsParam.param.xml", _param(sa_defs, [
        {"id": 115, "textId": 115, "useMagicPoint_L2": 6},
        {"id": 118, "textId": 118, "useMagicPoint_L2": 14},
    ]))
    _write_xml(mod_reg / "SwordArtsParam.param.xml", _param(sa_defs, [
        {"id": 115, "textId": 115, "useMagicPoint_L2": 6},
        {"id": 118, "textId": 118, "useMagicPoint_L2": 17},
        {"id": 1165, "textId": 1165, "useMagicPoint_L2": 14},
    ]))
    gem_defs = [("swordArtsParamId", "s32", "118"), ("iconId", "u16", "8000"), ("canMountWep_SwordNormal", "u8", "1")]
    _write_xml(van_reg / "EquipParamGem.param.xml", _param(gem_defs, [{"id": 11800, "swordArtsParamId": 118}]))
    _write_xml(mod_reg / "EquipParamGem.param.xml", _param(gem_defs, [{"id": 11800, "swordArtsParamId": 118}]))

    # Messages
    _write_xml(van_zh / "WeaponName.fmg.xml", _fmg([(2000000, "长剑")]))
    _write_xml(van_en / "WeaponName.fmg.xml", _fmg([(2000000, "Longsword")]))
    _write_xml(van_zh / "ProtectorName.fmg.xml", _fmg([(10000, "武士兜")]))
    _write_xml(van_en / "ProtectorName.fmg.xml", _fmg([(10000, "Land of Reeds Helm")]))
    _write_xml(van_zh / "AccessoryName.fmg.xml", _fmg([(1010, "硬箭护符"), (6100, "原版漏收护符")]))
    _write_xml(van_en / "AccessoryName.fmg.xml", _fmg([(1010, "Arrow's Sting Talisman"), (6100, "Vanilla Unindexed Talisman")]))
    _write_xml(van_zh / "GoodsName.fmg.xml", _fmg([(2990, "交界地卢恩"), (232000, "离群野狼的骨灰")]))
    _write_xml(van_en / "GoodsName.fmg.xml", _fmg([(2990, "Numen's Rune"), (232000, "Lone Wolf Ashes")]))
    _write_xml(van_zh / "ArtsName.fmg.xml", _fmg([(115, "准备架式"), (118, "罗蕾塔的斩击")]))
    _write_xml(van_en / "ArtsName.fmg.xml", _fmg([(115, "Square Off"), (118, "Loretta's Slash")]))
    _write_xml(van_zh / "GemName.fmg.xml", _fmg([(11800, "战灰：罗蕾塔的斩击")]))
    _write_xml(van_en / "GemName.fmg.xml", _fmg([(11800, "Ash of War: Loretta's Slash")]))
    _write_xml(van_zh / "NpcName.fmg.xml", _fmg([(1000, "梅琳娜")]))
    _write_xml(van_en / "NpcName.fmg.xml", _fmg([(1000, "Melina")]))

    mod_zh = mod_root / "msg/zhocn/item_dlc02-msgbnd-dcx"
    _write_xml(mod_zh / "WeaponName.fmg.xml", _fmg([(2000000, "长剑"), (3120000, "风暴王剑")]))
    _write_xml(mod_zh / "ProtectorName.fmg.xml", _fmg([(10000, "武士兜")]))
    _write_xml(mod_zh / "AccessoryName.fmg.xml", _fmg([(1010, "硬箭护符"), (1500, "化身护符"), (6100, "原版漏收护符")]))
    _write_xml(mod_zh / "GoodsName.fmg.xml", _fmg([(2990, "原初卢恩"), (232000, "梅琳娜")]))
    _write_xml(mod_zh / "ArtsName.fmg.xml", _fmg([(115, "准备架式"), (118, "盛兮卡利亚"), (1165, "罗蕾塔的斩击")]))
    _write_xml(mod_zh / "GemName.fmg.xml", _fmg([(11800, "战灰：盛兮卡利亚")]))
    _write_xml(mod_zh / "NpcName.fmg.xml", _fmg([(1000, "梅琳娜")]))
    return van_reg, van_zh, van_en, mod_root


def test_tht_diff_distinguishes_new_modified_unchanged_partial_unknown_removed_and_inheritance(tmp_path: Path) -> None:
    van_reg, van_zh, van_en, mod_root = _make_pair_fixture(tmp_path)
    store_path = tmp_path / "diff-store.sqlite3"
    base_rel = Release(game="eldenring", dataset="eldenring", release="1.17.1")
    mod_rel = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)

    with create_store(store_path) as db:
        base_writer = Writer(
            db,
            ReleaseSpec(identity=base_rel, scope="excerpt", languages=("zh-CN", "en"), label_en="Base Game"),
        )
        # Seed vanilla entities (deliberately OMIT er:accessory:6100 to test unknown != added,
        # and add an extra er:location:custom-vanilla to test missing != removed)
        seed = [
            ("er:weapon:2000000", "weapon", "长剑", "Longsword"),
            ("er:protector:10000", "armor", "武士兜", "Land of Reeds Helm"),
            ("er:accessory:1010", "talisman", "硬箭护符", "Arrow's Sting Talisman"),
            ("er:goods:2990", "consumable", "交界地卢恩", "Numen's Rune"),
            ("er:goods:232000", "spirit_ash", "离群野狼的骨灰", "Lone Wolf Ashes"),
            ("er:skill:115", "skill", "准备架式", "Square Off"),
            ("er:skill:118", "skill", "罗蕾塔的斩击", "Loretta's Slash"),
            ("er:gem:11800", "ash_of_war", "战灰：罗蕾塔的斩击", "Ash of War: Loretta's Slash"),
            ("er:npc:1000", "npc", "梅琳娜", "Melina"),
            ("er:location:custom-vanilla", "location", "原版手工地点", "Vanilla Custom Place"),
        ]
        for eid, kind, zh, en in seed:
            base_writer.entity({
                "entity_id": eid, "entity_type": kind, "subcategory": kind, "game_id": eid,
                "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": 0,
                "description": None, "verification_status": "verified",
                "name_zh": zh, "name_en": en, "name_zh_normalized": zh, "name_en_normalized": en.lower(),
                "source_refs_json": '[{"source_id":"vanilla:test","revision":"1"}]',
            })

        mod_writer = Writer(
            db,
            ReleaseSpec(
                identity=mod_rel,
                baseline=base_rel,
                scope="overlay",
                languages=("zh-CN", "zh-Hant"),
                label_en="The Hollow Throne Mod",
            ),
        )
        import_tht_standard(mod_writer, mod_root)
        review = compare_tht_against_vanilla(
            base_writer=base_writer,
            mod_writer=mod_writer,
            vanilla_param_dir=van_reg,
            vanilla_zh_dir=van_zh,
            vanilla_en_dir=van_en,
            mod_decoded_root=mod_root,
        )
        base_writer.bind("0" * 64, "1" * 64)
        mod_writer.bind("2" * 64, "3" * 64)

        items = review["entities"]
        # 1. Truly new weapon
        assert items["er:weapon:3120000"]["mapping_status"] == "new"
        assert items["er:weapon:3120000"]["diff_status"] == "added"
        assert items["er:accessory:1500"]["diff_status"] == "added"

        # 2. Reused ID replacements: Mod item is new, vanilla item gets removed tombstone, NO English inherited!
        assert items["er:goods:232000"]["mapping_status"] == "new"
        assert items["er:goods:232000"]["diff_status"] == "added"
        assert items["er:goods:232000"]["inherited_name_en"] is None
        assert items["er:goods:2990"]["mapping_status"] == "new"
        assert items["er:goods:2990"]["inherited_name_en"] is None
        removed_originals = {
            r[0] for r in db.execute(
                "SELECT original FROM correspondences WHERE target_release=? AND status='removed'",
                (release_id(mod_rel),),
            )
        }
        assert {"er:goods:232000", "er:goods:2990"} <= removed_originals
        # Unmatched vanilla-only custom place must NOT be marked removed!
        assert "er:location:custom-vanilla" not in removed_originals

        # 3. Indirect SpEffectParam change on identical EquipParamAccessory row -> MUST be modified!
        assert items["er:accessory:1010"]["mapping_status"] == "matched"
        assert items["er:accessory:1010"]["diff_status"] == "modified"
        assert any("SpEffectParam" in d["field"] for d in items["er:accessory:1010"]["diff_items"])
        # Because zh name is unchanged and matched, name_en is explicitly inherited
        assert items["er:accessory:1010"]["inherited_name_en"] == "Arrow's Sting Talisman"

        # 4. Completely unchanged protector -> confirmed unchanged + inherited English
        assert items["er:protector:10000"]["mapping_status"] == "matched"
        assert items["er:protector:10000"]["diff_status"] == "unchanged"
        assert items["er:protector:10000"]["inherited_name_en"] == "Land of Reeds Helm"

        # 5. NPC without full combat mechanics comparison -> partial (never promoted to unchanged)
        assert items["er:npc:1000"]["mapping_status"] == "matched"
        assert items["er:npc:1000"]["diff_status"] == "partial"

        # 6. Vanilla raw param exists but absent from vanilla entity store -> unknown (NEVER added!)
        assert items["er:accessory:6100"]["mapping_status"] == "unknown"
        assert items["er:accessory:6100"]["diff_status"] == "unknown"

        # 7. Split & homonym: vanilla er:skill:118 maps to BOTH er:skill:118 and er:skill:1165
        targets_of_118 = {
            r[0] for r in db.execute(
                "SELECT target FROM correspondences WHERE target_release=? AND original='er:skill:118' AND status='matched'",
                (release_id(mod_rel),),
            )
        }
        assert targets_of_118 == {"er:skill:118", "er:skill:1165"}
        # Renamed 118 (盛兮卡利亚) must NOT inherit vanilla 'Loretta's Slash'
        assert items["er:skill:118"]["inherited_name_en"] is None
        assert any(h["name_zh"] == "梅琳娜" for h in review["homonyms"])

        # 8. field_comparisons view exercises inherited, equal, modified
        fc_statuses = {
            r[0] for r in db.execute(
                "SELECT comparison FROM field_comparisons WHERE target_release=?",
                (release_id(mod_rel),),
            )
        }
        assert {"inherited", "equal", "modified"} <= fc_statuses
