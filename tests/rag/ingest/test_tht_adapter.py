"""Tests for The Hollow Throne (重回巅峰) standalone standard-store adapter."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.ingest.knowledge import Writer, create_store, release_id
from elden_rag.ingest.tht_adapter import (
    THT_RELEASE_VERSION,
    ThtAdapterError,
    import_tht_standard,
)


def _write_xml(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.strip() + "\n", encoding="utf-8")


def _build_fmg(entries: list[tuple[int, str]]) -> str:
    body = "\n".join(f'    <text id="{rid}">{text}</text>' for rid, text in entries)
    return f'<?xml version="1.0" encoding="utf-8"?>\n<fmg>\n  <entries>\n{body}\n  </entries>\n</fmg>'


def _build_param(fields: list[tuple[str, str, str]], rows: list[dict[str, object]]) -> str:
    f_xml = "\n".join(
        f'    <field name="{name}" type="{ftype}" defaultValue="{default}" />'
        for name, ftype, default in fields
    )
    r_lines = []
    for row in rows:
        attrs = " ".join(f'{k}="{v}"' for k, v in row.items())
        r_lines.append(f"    <row {attrs} />")
    r_xml = "\n".join(r_lines)
    return f'<?xml version="1.0" encoding="utf-8"?>\n<param>\n  <fields>\n{f_xml}\n  </fields>\n  <rows>\n{r_xml}\n  </rows>\n</param>'


def _create_mini_decoded_tht(tmp_path: Path) -> Path:
    root = tmp_path / "decoded_standard"
    reg = root / "regulation-bin"
    (root / "regulation.bin").parent.mkdir(parents=True, exist_ok=True)
    (root / "regulation.bin").write_bytes(b"FAKE_STANDARD_THT_REG")
    _write_xml(reg / "_witchy-bnd4.xml", "<bnd4><version>11711000</version></bnd4>")

    # EquipParamWeapon:
    # 2000000 = replaceable straight sword (+ heavy variant 2000100)
    # 3120000 = fixed unique greatsword (Storm King Sword)
    # 50010000 = fire arrow (ammo)
    _write_xml(
        reg / "EquipParamWeapon.param.xml",
        _build_param(
            [
                ("weight", "f32", "3.5"),
                ("attackBasePhysics", "u16", "100"),
                ("attackBaseMagic", "u16", "0"),
                ("attackBaseFire", "u16", "0"),
                ("attackBaseThunder", "u16", "0"),
                ("attackBaseDark", "u16", "0"),
                ("attackBaseStamina", "u16", "40"),
                ("properStrength", "u8", "10"),
                ("properAgility", "u8", "10"),
                ("properMagic", "u8", "0"),
                ("properFaith", "u8", "0"),
                ("properLuck", "u8", "0"),
                ("correctStrength", "f32", "30"),
                ("correctAgility", "f32", "30"),
                ("correctMagic", "f32", "0"),
                ("correctFaith", "f32", "0"),
                ("correctLuck", "f32", "0"),
                ("physGuardCutRate", "f32", "45"),
                ("magGuardCutRate", "f32", "30"),
                ("fireGuardCutRate", "f32", "30"),
                ("thunGuardCutRate", "f32", "30"),
                ("darkGuardCutRate", "f32", "30"),
                ("staminaGuardDef", "u8", "30"),
                ("reinforceTypeId", "s16", "0"),
                ("attackElementCorrectId", "s32", "10000"),
                ("swordArtsParamId", "s32", "115"),
                ("spEffectBehaviorId0", "s32", "-1"),
                ("spEffectBehaviorId1", "s32", "-1"),
                ("spEffectBehaviorId2", "s32", "-1"),
                ("residentSpEffectId", "s32", "-1"),
                ("residentSpEffectId1", "s32", "-1"),
                ("residentSpEffectId2", "s32", "-1"),
                ("wepType", "u8", "3"),
                ("gemMountType", "u8", "2"),
                ("disableGemAttr", "u8", "0"),
                ("originEquipWep", "s32", "-1"),
                ("iconId", "u16", "10040"),
                ("isEnhance", "u8", "1"),
            ],
            [
                {"id": 2000000, "originEquipWep": 2000000, "swordArtsParamId": 115, "wepType": 3, "gemMountType": 2, "disableGemAttr": 0, "weight": 3.5},
                {"id": 2000100, "originEquipWep": 2000000, "swordArtsParamId": 115, "wepType": 3, "gemMountType": 2, "disableGemAttr": 0, "weight": 3.5, "attackBasePhysics": 92, "correctStrength": 65, "correctAgility": 0},
                {"id": 3120000, "originEquipWep": 3120000, "swordArtsParamId": 1214, "wepType": 5, "gemMountType": 0, "disableGemAttr": 1, "weight": 15.0, "reinforceTypeId": 2200, "iconId": 40011},
                {"id": 50010000, "originEquipWep": 50010000, "swordArtsParamId": -1, "wepType": 81, "gemMountType": 0, "disableGemAttr": 1, "weight": 0.0, "attackBasePhysics": 40, "attackBaseFire": 90},
            ],
        ),
    )

    _write_xml(
        reg / "ReinforceParamWeapon.param.xml",
        _build_param(
            [
                ("physicsAtkRate", "f32", "1.0"),
                ("magicAtkRate", "f32", "1.0"),
                ("fireAtkRate", "f32", "1.0"),
                ("thunderAtkRate", "f32", "1.0"),
                ("darkAtkRate", "f32", "1.0"),
                ("correctStrengthRate", "f32", "1.0"),
                ("correctAgilityRate", "f32", "1.0"),
                ("correctMagicRate", "f32", "1.0"),
                ("correctFaithRate", "f32", "1.0"),
                ("correctLuckRate", "f32", "1.0"),
                ("physicsGuardCutRate", "f32", "1.0"),
                ("magicGuardCutRate", "f32", "1.0"),
                ("fireGuardCutRate", "f32", "1.0"),
                ("thunderGuardCutRate", "f32", "1.0"),
                ("darkGuardCutRate", "f32", "1.0"),
                ("staminaGuardDefRate", "f32", "1.0"),
                ("spEffectId1", "u8", "0"),
                ("spEffectId2", "u8", "0"),
                ("spEffectId3", "u8", "0"),
            ],
            [
                {"id": 0},
                {"id": 1, "physicsAtkRate": 1.1, "correctStrengthRate": 1.05},
                {"id": 2200},
                {"id": 2201, "physicsAtkRate": 1.15},
            ],
        ),
    )

    _write_xml(
        reg / "EquipParamCustomWeapon.param.xml",
        _build_param([("baseWepId", "s32", "-1"), ("gemId", "s32", "-1"), ("reinforceLv", "u8", "0")], []),
    )

    # EquipParamProtector: 1 named armor + 1 unnamed armor row (must be rejected with locator)
    _write_xml(
        reg / "EquipParamProtector.param.xml",
        _build_param(
            [
                ("weight", "f32", "4.5"),
                ("neutralDamageCutRate", "f32", "0.9"),
                ("slashDamageCutRate", "f32", "0.9"),
                ("blowDamageCutRate", "f32", "0.9"),
                ("thrustDamageCutRate", "f32", "0.9"),
                ("magicDamageCutRate", "f32", "0.95"),
                ("fireDamageCutRate", "f32", "0.95"),
                ("thunderDamageCutRate", "f32", "0.95"),
                ("darkDamageCutRate", "f32", "0.95"),
                ("toughnessCorrectRate", "f32", "0.01"),
                ("headEquip", "u8", "1"),
                ("bodyEquip", "u8", "0"),
                ("armEquip", "u8", "0"),
                ("legEquip", "u8", "0"),
                ("iconIdM", "u16", "15000"),
                ("iconIdF", "u16", "15000"),
            ],
            [
                {"id": 10000, "weight": 4.2},
                {"id": 20000, "weight": 0.0},
            ],
        ),
    )

    # EquipParamAccessory: 1500 Avatar Talisman
    _write_xml(
        reg / "EquipParamAccessory.param.xml",
        _build_param(
            [("weight", "f32", "0.8"), ("refId", "s32", "9001"), ("iconId", "u16", "40001")],
            [{"id": 1500, "weight": 0.9, "refId": 9001, "iconId": 40001}],
        ),
    )

    # EquipParamGoods: spell 2007015, material 20680, crafted item 150, spirit ash chain 232000/232001, unmapped drop item
    _write_xml(
        reg / "EquipParamGoods.param.xml",
        _build_param(
            [
                ("goodsType", "u8", "0"),
                ("isConsume", "u8", "0"),
                ("consumeMP", "s16", "-1"),
                ("consumeHP", "s16", "-1"),
                ("reinforceGoodsId", "s32", "-1"),
                ("refId_default", "s32", "-1"),
                ("iconId", "u16", "2000"),
            ],
            [
                {"id": 2007015, "goodsType": 5, "iconId": 40012},
                {"id": 20680, "goodsType": 2, "iconId": 2100},
                {"id": 150, "goodsType": 0, "isConsume": 1, "iconId": 2101},
                {"id": 232000, "goodsType": 7, "consumeMP": 100, "reinforceGoodsId": 232001, "iconId": 40005},
                {"id": 232001, "goodsType": 7, "consumeMP": 105, "reinforceGoodsId": -1, "iconId": 40005},
            ],
        ),
    )

    _write_xml(
        reg / "Magic.param.xml",
        _build_param(
            [
                ("ezStateBehaviorType", "u8", "1"),
                ("mp", "s16", "90"),
                ("stamina", "s16", "100"),
                ("slotLength", "u8", "2"),
                ("requirementIntellect", "u8", "0"),
                ("requirementFaith", "u8", "0"),
                ("requirementLuck", "u8", "53"),
            ],
            [{"id": 2007015, "ezStateBehaviorType": 1, "mp": 90, "stamina": 100, "slotLength": 2, "requirementLuck": 53}],
        ),
    )

    _write_xml(
        reg / "SwordArtsParam.param.xml",
        _build_param(
            [("textId", "s32", "-1"), ("useMagicPoint_L1", "s8", "0"), ("useMagicPoint_L2", "s8", "12"), ("useMagicPoint_R1", "s8", "0"), ("useMagicPoint_R2", "s8", "18")],
            [
                {"id": 10, "textId": 10, "useMagicPoint_L2": 0},
                {"id": 115, "textId": 115, "useMagicPoint_L2": 6},
                {"id": 127, "textId": 127, "useMagicPoint_L2": 14},
                {"id": 1214, "textId": 1214, "useMagicPoint_L2": 20},
                {"id": 4990, "textId": 503, "useMagicPoint_L2": 0},
            ],
        ),
    )

    _write_xml(
        reg / "EquipParamGem.param.xml",
        _build_param(
            [
                ("swordArtsParamId", "s32", "127"),
                ("iconId", "u16", "8314"),
                ("canMountWep_SwordNormal", "u8", "0"),
                ("canMountWep_SwordLarge", "u8", "0"),
            ],
            [
                {"id": 12700, "swordArtsParamId": 127, "iconId": 8314, "canMountWep_SwordNormal": 1, "canMountWep_SwordLarge": 0},
            ],
        ),
    )

    _write_xml(
        reg / "SpEffectParam.param.xml",
        _build_param(
            [
                ("poizonAttackPower", "s32", "0"),
                ("diseaseAttackPower", "s32", "0"),
                ("bloodAttackPower", "s32", "0"),
                ("freezeAttackPower", "s32", "0"),
                ("sleepAttackPower", "s32", "0"),
                ("madnessAttackPower", "s32", "0"),
                ("curseAttackPower", "s32", "0"),
                ("physicsAttackPowerRate", "f32", "1.0"),
                ("spCategory", "u16", "0"),
            ],
            [{"id": 9001, "physicsAttackPowerRate": 1.1}],
        ),
    )

    _write_xml(
        reg / "CharaInitParam.param.xml",
        _build_param(
            [
                ("soulLv", "s16", "9"),
                ("baseVit", "u8", "12"),
                ("baseWil", "u8", "11"),
                ("baseEnd", "u8", "13"),
                ("baseStr", "u8", "12"),
                ("baseDex", "u8", "15"),
                ("baseMag", "u8", "9"),
                ("baseFai", "u8", "8"),
                ("baseLuc", "u8", "8"),
                ("equip_Wep_Right", "s32", "-1"),
                ("equip_Subwep_Right", "s32", "-1"),
                ("equip_Wep_Left", "s32", "-1"),
                ("equip_Subwep_Left", "s32", "-1"),
                ("equip_Helm", "s32", "-1"),
                ("equip_Armer", "s32", "-1"),
                ("equip_Gaunt", "s32", "-1"),
                ("equip_Leg", "s32", "-1"),
                ("equip_Arrow", "s32", "-1"),
                ("arrowNum", "s16", "0"),
                ("equip_Bolt", "s32", "-1"),
                ("boltNum", "s16", "0"),
                ("equip_Spell_01", "s32", "-1"),
                ("item_01", "s32", "-1"),
                ("itemNum_01", "u8", "0"),
            ],
            [
                {"id": 3007, "equip_Wep_Right": 2000000, "equip_Helm": 10000, "equip_Arrow": 50010000, "arrowNum": 15},
            ],
        ),
    )

    # ShopLineupParam: normal dragon exchange (102352), omnipotent merchant (9100001), plus unmapped item (100999)
    _write_xml(
        reg / "ShopLineupParam.param.xml",
        _build_param(
            [
                ("equipId", "s32", "0"),
                ("equipType", "u8", "0"),
                ("value", "s32", "0"),
                ("costType", "u8", "0"),
                ("sellQuantity", "s16", "-1"),
                ("eventFlag_forRelease", "u32", "0"),
            ],
            [
                {"id": 102352, "equipId": 2007015, "equipType": 3, "value": 1, "costType": 5, "sellQuantity": 1, "eventFlag_forRelease": 0},
                {"id": 9100001, "equipId": 2000000, "equipType": 0, "value": 1000, "costType": 0, "sellQuantity": -1, "eventFlag_forRelease": 0},
                {"id": 100999, "equipId": 9999999, "equipType": 0, "value": 500, "costType": 0, "sellQuantity": 1, "eventFlag_forRelease": 0},
            ],
        ),
    )

    # ShopLineupParam_Recipe + EquipMtrlSetParam
    _write_xml(
        reg / "ShopLineupParam_Recipe.param.xml",
        _build_param(
            [("equipId", "s32", "0"), ("equipType", "u8", "3"), ("setNum", "u16", "1"), ("mtrlId", "s32", "-1"), ("eventFlag_forRelease", "u32", "0")],
            [{"id": 30000, "equipId": 150, "equipType": 3, "setNum": 1, "mtrlId": 5000, "eventFlag_forRelease": 0}],
        ),
    )
    _write_xml(
        reg / "EquipMtrlSetParam.param.xml",
        _build_param(
            [("materialId01", "s32", "-1"), ("materialCate01", "u8", "15"), ("itemNum01", "s8", "-1")],
            [{"id": 5000, "materialId01": 20680, "materialCate01": 4, "itemNum01": 2}],
        ),
    )

    # ItemLotParam_map + ItemLotParam_enemy + NpcParam
    _write_xml(
        reg / "ItemLotParam_map.param.xml",
        _build_param(
            [("lotItemId01", "s32", "0"), ("lotItemCategory01", "s32", "0"), ("lotItemNum01", "u16", "0"), ("getItemFlagId", "u32", "0")],
            [{"id": 100001, "lotItemId01": 1500, "lotItemCategory01": 4, "lotItemNum01": 1, "getItemFlagId": 7777}],
        ),
    )
    _write_xml(
        reg / "ItemLotParam_enemy.param.xml",
        _build_param(
            [("lotItemId01", "s32", "0"), ("lotItemCategory01", "s32", "0"), ("lotItemNum01", "u16", "0")],
            [{"id": 332000000, "lotItemId01": 20680, "lotItemCategory01": 1, "lotItemNum01": 1}],
        ),
    )
    _write_xml(
        reg / "NpcParam.param.xml",
        _build_param(
            [("nameId", "s32", "-1"), ("itemLotId_enemy", "s32", "-1")],
            [{"id": 33200000, "nameId": 136800, "itemLotId_enemy": 332000000}],
        ),
    )
    _write_xml(
        reg / "BonfireWarpParam.param.xml",
        _build_param([("textId1", "s32", "-1"), ("bonfireSubCategoryId", "s32", "-1")], [{"id": 1001, "textId1": 140004}]),
    )
    _write_xml(
        reg / "WorldMapPointParam.param.xml",
        _build_param([("textId1", "s32", "-1"), ("textId3", "s32", "-1")], []),
    )
    _write_xml(
        reg / "BuddyParam.param.xml",
        _build_param([("npcParamId", "s32", "-1")], []),
    )
    _write_xml(
        reg / "GestureParam.param.xml",
        _build_param([("itemId", "s32", "-1")], []),
    )

    # Messages: zhocn + zhotw
    zh_item = root / "msg/zhocn/item_dlc02-msgbnd-dcx"
    zh_menu = root / "msg/zhocn/menu_dlc02-msgbnd-dcx"
    tw_item = root / "msg/zhotw/item_dlc02-msgbnd-dcx"

    _write_xml(zh_item / "WeaponName.fmg.xml", _build_fmg([(2000000, "长剑"), (2000100, "厚重长剑"), (3120000, "风暴王剑"), (50010000, "火箭"), (9999999, "[ERROR]")]))
    _write_xml(zh_item / "WeaponCaption.fmg.xml", _build_fmg([(2000000, "常见直剑。"), (3120000, "失乡骑士风暴之剑。")]))
    _write_xml(tw_item / "WeaponName.fmg.xml", _build_fmg([(3120000, "風暴王劍")]))
    _write_xml(zh_item / "ProtectorName.fmg.xml", _build_fmg([(10000, "武士兜")]))
    _write_xml(zh_item / "AccessoryName.fmg.xml", _build_fmg([(1500, "化身护符")]))
    _write_xml(zh_item / "AccessoryCaption.fmg.xml", _build_fmg([(1500, "强化百相化身。")]))
    _write_xml(zh_item / "GoodsName.fmg.xml", _build_fmg([(2007015, "贝勒的灾暴"), (20680, "罗亚果实"), (150, "火焰壶"), (232000, "梅琳娜"), (232001, "梅琳娜＋１")]))
    _write_xml(zh_item / "GemName.fmg.xml", _build_fmg([(12700, "战灰：癫火侵袭")]))
    _write_xml(zh_item / "ArtsName.fmg.xml", _build_fmg([(10, "无战技"), (115, "准备架式"), (127, "癫火侵袭"), (503, "踢击"), (1214, "迅雷疾风")]))
    _write_xml(zh_item / "ArtsName_dlc02.fmg.xml", _build_fmg([(10, "DLC dummy")]))
    _write_xml(zh_item / "NpcName.fmg.xml", _build_fmg([(136800, "罗亚守卫")]))
    # PlaceName includes 1 real new grace (140004), 1 legend label (90001), 1 map marker note (9000000)
    _write_xml(zh_item / "PlaceName.fmg.xml", _build_fmg([(140004, "满月幻境"), (90001, "BOSS"), (9000000, "绘画《英雄之歌》")]))
    _write_xml(zh_menu / "GR_MenuText.fmg.xml", _build_fmg([(288107, "武士"), (297136, "武士")]))
    _write_xml(zh_menu / "GR_LineHelp.fmg.xml", _build_fmg([(297136, "来自芦苇之地的战士。")]))
    return root


def test_tht_adapter_imports_all_domains_and_reports_rejections(tmp_path: Path) -> None:
    decoded = _create_mini_decoded_tht(tmp_path)
    store_path = tmp_path / "standard.sqlite3"
    owner = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)
    baseline = Release(game="eldenring", dataset="eldenring", release="1.17.1")

    with create_store(store_path) as db:
        # Register baseline release first so FK holds
        Writer(
            db,
            ReleaseSpec(identity=baseline, scope="excerpt", languages=("zh-CN", "en"), label_en="Base Game"),
        ).bind("0" * 64, "1" * 64)
        writer = Writer(
            db,
            ReleaseSpec(
                identity=owner,
                baseline=baseline,
                scope="overlay",
                languages=("zh-CN", "zh-Hant"),
                label_en="The Hollow Throne Mod",
            ),
        )
        report = import_tht_standard(writer, decoded)
        writer.bind("2" * 64, "3" * 64)

        rel = release_id(owner)
        # 1. Entities & bilingual/Traditional aliases (no fabricated English!)
        entities = {r["id"]: dict(r) for r in db.execute("SELECT * FROM entities WHERE release=?", (rel,))}
        assert "er:weapon:2000000" in entities
        assert "er:weapon:2000100" in entities
        assert entities["er:weapon:2000000"]["primary_flag"] == 1
        assert entities["er:weapon:2000100"]["primary_flag"] == 0
        assert entities["er:weapon:3120000"]["kind"] == "weapon"
        assert entities["er:accessory:1500"]["kind"] == "talisman"
        assert entities["er:goods:2007015"]["kind"] == "incantation"
        assert entities["er:goods:232000"]["kind"] == "spirit_ash"
        assert entities["er:goods:232001"]["form"] == "reinforcement:1"
        assert entities["er:class:3007"]["kind"] == "class"
        # DLC dummy in layer 2 must not erase layer-0 '无战技', and SwordArtsParam.textId resolves 4990->503
        assert "er:skill:10" in entities
        assert "er:skill:4990" in entities
        skill10_name = db.execute(
            "SELECT value FROM names WHERE release=? AND entity='er:skill:10' AND language='zh'",
            (rel,),
        ).fetchone()[0]
        skill4990_name = db.execute(
            "SELECT value FROM names WHERE release=? AND entity='er:skill:4990' AND language='zh'",
            (rel,),
        ).fetchone()[0]
        assert skill10_name == "无战技"
        assert skill4990_name == "踢击"
        # Map marker / legend PlaceNames rejected; real grace kept
        assert "er:place:140004" in entities
        assert "er:place:90001" not in entities
        assert "er:place:9000000" not in entities
        # Unnamed protector row 20000 rejected with locator
        assert "er:protector:20000" not in entities

        # Traditional Chinese alias preserved, no invented English name
        tw_names = db.execute(
            "SELECT value FROM names WHERE release=? AND entity='er:weapon:3120000' AND language='zh-Hant'",
            (rel,),
        ).fetchall()
        assert [r[0] for r in tw_names] == ["風暴王劍"]
        en_names = db.execute(
            "SELECT value FROM names WHERE release=? AND language='en'",
            (rel,),
        ).fetchall()
        assert en_names == []

        # 2. Skills: fixed weapon has replaceable=0 and NO compatible ashes; replaceable weapon has compatible ash 12700
        defaults = {r["weapon"]: dict(r) for r in db.execute("SELECT * FROM defaults WHERE release=?", (rel,))}
        assert defaults["er:weapon:3120000"]["skill"] == "er:skill:1214"
        assert defaults["er:weapon:3120000"]["replaceable"] == 0
        assert defaults["er:weapon:2000000"]["replaceable"] == 1
        avail = db.execute("SELECT weapon, ash, skill FROM available_skills WHERE release=?", (rel,)).fetchall()
        assert [(r["weapon"], r["ash"], r["skill"]) for r in avail] == [
            ("er:weapon:2000000", "er:gem:12700", "er:skill:127")
        ]

        # 3. Routes keep dragon_communion_exchange & map_lot while dropping omnipotent_merchant at ingest; crafting, drops & class starting items
        routes = {r["id"]: dict(r) for r in db.execute("SELECT * FROM routes WHERE release=?", (rel,))}
        methods = {r["method"] for r in routes.values()}
        assert {"dragon_communion_exchange", "map_lot"} <= methods
        assert "omnipotent_merchant" not in methods
        assert "tht:shop:9100001" not in routes
        crafts = db.execute("SELECT id, product FROM crafts WHERE release=?", (rel,)).fetchall()
        assert [(r["id"], r["product"]) for r in crafts] == [("er:recipe:30000", "er:goods:150")]
        drops = db.execute("SELECT creature, item FROM drops WHERE release=?", (rel,)).fetchall()
        assert [(r["creature"], r["item"]) for r in drops] == [("er:npc:136800", "er:goods:20680")]
        starting = db.execute(
            "SELECT slot, item, quantity FROM starting_items WHERE release=? AND class='er:class:3007'",
            (rel,),
        ).fetchall()
        assert ("ammo", "er:weapon:50010000", 15) in [(r["slot"], r["item"], r["quantity"]) for r in starting]

        # 4. Configurations & measurements cover affinity + upgrade level combinations
        cfgs = db.execute(
            "SELECT entity, affinity, level FROM configurations WHERE release=? AND entity='er:weapon:2000000' ORDER BY affinity, level",
            (rel,),
        ).fetchall()
        assert ("er:weapon:2000000", "standard", 0) in [(r[0], r[1], r[2]) for r in cfgs]
        assert ("er:weapon:2000000", "standard", 1) in [(r[0], r[1], r[2]) for r in cfgs]
        assert ("er:weapon:2000000", "heavy", 0) in [(r[0], r[1], r[2]) for r in cfgs]

        # 5. Per-source report tracks raw, dedup, imported, rejected (with locators), unmapped
        sources = report["sources"]
        assert sources["WeaponName"]["rejected_count"] == 1  # [ERROR]
        assert sources["PlaceName"]["rejected_count"] == 2  # 90001 + 9000000
        assert sources["EquipParamProtector"]["rejected_count"] == 1  # unnamed 20000
        assert sources["ShopLineupParam"]["unmapped_count"] == 1  # 100999 -> 9999999
        assert sources["ShopLineupParam"]["rejection_reasons"]["omnipotent_merchant_mod_mechanic"] == 1  # 9100001 dropped at source
        assert any(item["locator"] == "EquipParamProtector#20000" for item in report["anomaly_samples"])


def test_tht_adapter_rejects_mismatched_expected_regulation_digest(tmp_path: Path) -> None:
    decoded = _create_mini_decoded_tht(tmp_path)
    store_path = tmp_path / "bad.sqlite3"
    owner = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)
    with pytest.raises(ThtAdapterError, match="regulation.bin digest mismatch"):
        with create_store(store_path) as db:
            writer = Writer(
                db,
                ReleaseSpec(
                    identity=owner,
                    scope="excerpt",
                    languages=("zh-CN",),
                    label_en="The Hollow Throne Mod",
                ),
            )
            import_tht_standard(writer, decoded, expected_regulation_sha256="f" * 64)


def test_tht_adapter_groups_goods_appearance_replacements_and_rejects_counterexamples(tmp_path: Path) -> None:
    decoded = _create_mini_decoded_tht(tmp_path)
    reg = decoded / "regulation-bin"
    zh_item = decoded / "msg/zhocn/item_dlc02-msgbnd-dcx"

    # Extend EquipParamGoods with appearanceReplaceItemId valid pair + all counterexamples
    _write_xml(
        reg / "EquipParamGoods.param.xml",
        _build_param(
            [
                ("goodsType", "u8", "0"),
                ("isConsume", "u8", "0"),
                ("consumeMP", "s16", "-1"),
                ("consumeHP", "s16", "-1"),
                ("reinforceGoodsId", "s32", "-1"),
                ("appearanceReplaceItemId", "s32", "-1"),
                ("refId_default", "s32", "-1"),
                ("iconId", "u16", "2000"),
            ],
            [
                # Existing baseline goods
                {"id": 2007015, "goodsType": 5, "iconId": 40012},
                {"id": 20680, "goodsType": 2, "iconId": 2100},
                {"id": 150, "goodsType": 0, "isConsume": 1, "iconId": 2101},
                {"id": 232000, "goodsType": 7, "consumeMP": 100, "reinforceGoodsId": 232001, "iconId": 40005},
                {"id": 232001, "goodsType": 7, "consumeMP": 105, "reinforceGoodsId": -1, "iconId": 40005},
                # 1. Valid 1-to-1 appearance replacement (Tarnished's Furled Finger 100 -> 170)
                {"id": 100, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": 170, "iconId": 1},
                {"id": 170, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": -1, "iconId": 575},
                # 2. Type conflict (Festering Bloody Finger 111 consumable -> 183 item)
                {"id": 111, "goodsType": 0, "isConsume": 1, "appearanceReplaceItemId": 183, "iconId": 8},
                {"id": 183, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": -1, "iconId": 675},
                # 3. Chain: 301 -> 302 -> 303
                {"id": 301, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": 302},
                {"id": 302, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": 303},
                {"id": 303, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": -1},
                # 4. Cycle: 401 -> 402 -> 401
                {"id": 401, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": 402},
                {"id": 402, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": 401},
                # 5. Multi-inbound: 501 -> 503, 502 -> 503
                {"id": 501, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": 503},
                {"id": 502, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": 503},
                {"id": 503, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": -1},
                # 6. Different descriptions: 601 -> 602
                {"id": 601, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": 602},
                {"id": 602, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": -1},
                # 7. Empty description: 701 -> 702
                {"id": 701, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": 702},
                {"id": 702, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": -1},
                # 8. Same name without appearanceReplaceItemId (e.g. twin crystal tears)
                {"id": 11002, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": -1},
                {"id": 11003, "goodsType": 0, "isConsume": 0, "appearanceReplaceItemId": -1},
            ],
        ),
    )

    # Add acquisition routes on both 100 and 170 so we confirm neither route is dropped
    _write_xml(
        reg / "ItemLotParam_map.param.xml",
        _build_param(
            [("lotItemId01", "s32", "0"), ("lotItemCategory01", "s32", "0"), ("lotItemNum01", "u16", "0"), ("getItemFlagId", "u32", "0")],
            [
                {"id": 100001, "lotItemId01": 1500, "lotItemCategory01": 4, "lotItemNum01": 1, "getItemFlagId": 7777},
                {"id": 100100, "lotItemId01": 100, "lotItemCategory01": 1, "lotItemNum01": 1, "getItemFlagId": 8100},
                {"id": 100170, "lotItemId01": 170, "lotItemCategory01": 1, "lotItemNum01": 1, "getItemFlagId": 8170},
            ],
        ),
    )

    _write_xml(
        zh_item / "GoodsName.fmg.xml",
        _build_fmg([
            (2007015, "贝勒的灾暴"), (20680, "罗亚果实"), (150, "火焰壶"),
            (232000, "梅琳娜"), (232001, "梅琳娜＋１"),
            (100, "褪色者勾指"), (170, "褪色者勾指"),
            (111, "溃烂血指"), (183, "溃烂血指"),
            (301, "链式道具"), (302, "链式道具"), (303, "链式道具"),
            (401, "循环道具"), (402, "循环道具"),
            (501, "多入边道具"), (502, "多入边道具"), (503, "多入边道具"),
            (601, "异述道具"), (602, "异述道具"),
            (701, "无述道具"), (702, "无述道具"),
            (11002, "红结晶露滴"), (11003, "红结晶露滴"),
        ]),
    )
    _write_xml(
        zh_item / "GoodsCaption.fmg.xml",
        _build_fmg([
            (100, "多人联机游玩专用道具。写下协助召唤记号。"),
            (170, "多人联机游玩专用道具。写下协助召唤记号。"),
            (111, "多人联机游玩专用道具。能尝试入侵其他世界。"),
            (183, "多人联机游玩专用道具。能尝试入侵其他世界。"),
            (301, "相同链式说明。"), (302, "相同链式说明。"), (303, "相同链式说明。"),
            (401, "相同循环说明。"), (402, "相同循环说明。"),
            (501, "相同多入边说明。"), (502, "相同多入边说明。"), (503, "相同多入边说明。"),
            (601, "说明版本一。"), (602, "说明版本二。"),
            (11002, "混入灵药圣杯瓶的结晶露滴。"), (11003, "混入灵药圣杯瓶的结晶露滴。"),
        ]),
    )
    # Same-name distinct locations must stay independent
    _write_xml(
        zh_item / "PlaceName.fmg.xml",
        _build_fmg([(140004, "满月幻境"), (140010, "小黄金树"), (140011, "小黄金树")]),
    )

    store_path = tmp_path / "dedup.sqlite3"
    owner = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)
    baseline = Release(game="eldenring", dataset="eldenring", release="1.17.1")
    with create_store(store_path) as db:
        Writer(
            db,
            ReleaseSpec(identity=baseline, scope="excerpt", languages=("zh-CN", "en"), label_en="Base Game"),
        ).bind("0" * 64, "1" * 64)
        writer = Writer(
            db,
            ReleaseSpec(
                identity=owner,
                baseline=baseline,
                scope="overlay",
                languages=("zh-CN", "zh-Hant"),
                label_en="The Hollow Throne Mod",
            ),
        )
        report = import_tht_standard(writer, decoded)
        writer.bind("2" * 64, "3" * 64)

        rel = release_id(owner)
        entities = {r["id"]: dict(r) for r in db.execute("SELECT * FROM entities WHERE release=?", (rel,))}

        # Valid pair 100 -> 170 grouped under THT's own goods-appearance identity
        expected_identity = "er:identity:entry:the-hollow-throne:goods-appearance:100"
        assert entities["er:goods:100"]["identity_id"] == expected_identity
        assert entities["er:goods:170"]["identity_id"] == expected_identity
        assert entities["er:goods:100"]["primary_flag"] == 1
        assert entities["er:goods:170"]["primary_flag"] == 0
        assert report["totals"]["goods_appearance_groups"] == 1

        # Both entities retain source proofs for both EquipParamGoods#100 and EquipParamGoods#170
        for eid in ("er:goods:100", "er:goods:170"):
            proof = entities[eid]["proof"]
            src_ids = {
                json.loads(r[0])["source_id"]
                for r in db.execute(
                    "SELECT s.metadata FROM evidence_sources es "
                    "JOIN sources s ON s.release=es.release AND s.digest=es.source "
                    "WHERE es.release=? AND es.bundle=?",
                    (rel, proof),
                )
            }
            assert {"the-hollow-throne:EquipParamGoods:100", "the-hollow-throne:EquipParamGoods:170"} <= src_ids

        # Routes on both 100 and 170 are preserved intact
        route_entities = {r[0] for r in db.execute("SELECT entity FROM routes WHERE release=?", (rel,))}
        assert {"er:goods:100", "er:goods:170"} <= route_entities

        # All counterexamples stay independent (identity_id=None, primary_flag=1)
        for ungrouped_id in (
            "er:goods:111", "er:goods:183",  # type conflict consumable vs item
            "er:goods:301", "er:goods:302", "er:goods:303",  # chain
            "er:goods:401", "er:goods:402",  # cycle
            "er:goods:501", "er:goods:502", "er:goods:503",  # multi-inbound
            "er:goods:601", "er:goods:602",  # different description
            "er:goods:701", "er:goods:702",  # empty description
            "er:goods:11002", "er:goods:11003",  # same name without link
            "er:place:140010", "er:place:140011",  # same-name distinct locations
        ):
            assert entities[ungrouped_id]["identity_id"] is None, f"{ungrouped_id} must not be grouped"
            assert entities[ungrouped_id]["primary_flag"] == 1

        # Existing weapon affinity & spirit ash reinforcement groups remain untouched
        assert entities["er:weapon:2000000"]["identity_id"] == "er:identity:entry:the-hollow-throne:weapon:2000000"
        assert entities["er:weapon:2000100"]["identity_id"] == "er:identity:entry:the-hollow-throne:weapon:2000000"
        assert entities["er:weapon:2000000"]["primary_flag"] == 1
        assert entities["er:weapon:2000100"]["primary_flag"] == 0
        assert entities["er:goods:232000"]["identity_id"] == "er:identity:entry:the-hollow-throne:goods:232000"
        assert entities["er:goods:232001"]["identity_id"] == "er:identity:entry:the-hollow-throne:goods:232000"
        assert entities["er:goods:232000"]["primary_flag"] == 1
        assert entities["er:goods:232001"]["primary_flag"] == 0
