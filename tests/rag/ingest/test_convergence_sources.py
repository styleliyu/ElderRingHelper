import base64
import json
from pathlib import Path
import runpy
import struct

from elden_rag.ingest.convergence import read_param
from elden_rag.ingest.convergence_sources import collect_assets, npc_bindings, acquisition_records, local_boss_healthbars
from elden_rag.ingest.convergence_affinities import affinity_groups
from elden_rag.domain.p0 import SourceRef, Entity

HELPERS = runpy.run_path(str(Path(__file__).with_name("test_convergence.py")))
param_file, text_file, source_tree = (HELPERS[name] for name in ("param_file", "text_file", "source_tree"))


def test_parameterized_healthbar_requires_a_literal_call_and_a_local_enemy():
    def command(bank, opcode, *args):
        binary = struct.pack('<' + 'i' * len(args), *args)
        return {'Bank': bank, 'ID': opcode, 'ArgData': {'data': base64.b64encode(binary).decode()}}

    entry = {'ID': 0, 'Instructions': [command(2000, 0, 0, 100, 500, 600)]}
    child = {'ID': 100, 'Instructions': [command(2003, 11, 1, 0, 0, 0)], 'Parameters': [
        {'InstructionIndex': 0, 'TargetStartByte': 4, 'SourceStartByte': 0, 'ByteCount': 4},
        {'InstructionIndex': 0, 'TargetStartByte': 12, 'SourceStartByte': 4, 'ByteCount': 4},
    ]}
    assert list(local_boss_healthbars([entry, child], {500})) == [('600', 0, 100, 0, 500)]
    assert not list(local_boss_healthbars([entry, child], {501}))
    entry['Parameters'] = [{'InstructionIndex': 0, 'ByteCount': 4}]
    assert not list(local_boss_healthbars([entry, child], {500}))


def ref(table, key):
    return SourceRef(source_id=f"convergence:{table}:{key}",kind="fact",path=f"local://{table}/{key}",
        revision="fixture",captured_at="2026-10-26",game_version="convergence-3.0.2.0",license="fixture",usage_restrictions="local-full")


def entity(key, kind="item"):
    return Entity(schema_version=1,entity_id=key,game_id=None,entity_type=kind,subcategory=kind,
        name_zh=key,name_en=None,aliases=(),is_dlc=None,description=None,
        verification_status="verified_source_record_identity",evidence_document_ids=(),source_refs=(ref("fixture",key),))


def test_class_guides_bind_only_unambiguous_items_and_keep_actual_trigger_unknown():
    from elden_rag.domain.p0 import TextDocument
    from elden_rag.ingest.convergence_sources import guide_acquisitions
    def named(key, kind, name):
        return entity(key, kind).model_copy(update={"name_zh": name})
    rows = [named("er:weapon:1", "weapon", "短剑"), named("er:weapon:2", "weapon", "重名刀"),
            named("er:weapon:3", "weapon", "重名刀"), named("er:location:1", "location", "旧城")]
    doc = TextDocument(schema_version=1, id="convergence:entry:goods:1:GoodsCaption", category="法魂词条",
        subcategory="item", language="zh-CN", title="说明：旅者的武器",
        text='<font size="18"><font color="#fff">短剑</font> - 于旧城击败守卫后可购买\n<font color="#fff">重名刀</font> - 旧城</font>',
        metadata={}, source={"dataset":"convergence", "file":"guide.xml", "license":"fixture", "record_ids":["1"],
            "repository_url":None,"revision":"fixture","table":"GoodsCaption","url":"local://guide"})
    result, issues = guide_acquisitions(rows, [doc])
    assert len(result) == 1 and result[0].entity_id == "er:weapon:1"
    assert result[0].location == "旧城" and result[0].acquisition_type == "merchant"
    assert result[0].source_entity is None and result[0].is_repeatable is None
    assert "击败守卫后可购买" in result[0].prerequisites[0]["summary_zh"]
    assert result[0].prerequisites[0]["mapping_status"] == "in_game_guide"
    assert issues[0]["name"] == "重名刀" and issues[0]["candidate_count"] == 2
    assert guide_acquisitions(rows, [doc.model_copy(update={"title": "普通说明"})]) == ([], [])

    bilingual = [
        rows[0].model_copy(update={"name_en": "Short Sword"}),
        rows[1].model_copy(update={"name_en": "Iron Blade", "game_id": "Weapon:2"}),
        rows[2].model_copy(update={"name_en": "Steel Blade", "game_id": "Weapon:3"}),
        named("er:weapon:4", "weapon", "刺剑").model_copy(update={"name_en": "Rapier"}),
    ]
    zh = doc.model_copy(update={"text": doc.text + "\n<font>刺剑</font> - 旧城"})
    en = doc.model_copy(update={
        "id": doc.id + ":en", "language": "en",
        "text": "<font>Short Sword</font> - Old Town\n<font>Steel Blade</font> - Old Town\n<font>Rapier</font> - Old Town",
    })
    paired, unresolved = guide_acquisitions(bilingual, [zh, en])
    assert not unresolved
    assert paired[1].entity_id == "er:weapon:3" and len(paired[1].source_refs) == 2
    reordered = en.model_copy(update={"text": en.text.replace("Rapier", "MOVED").replace("Short Sword", "Rapier").replace("MOVED", "Short Sword")})
    assert guide_acquisitions(bilingual, [zh, reordered])[1][0]["name"] == "重名刀"


def test_quarantines_every_occurrence_of_conflicting_lot_without_losing_other_rows(tmp_path):
    param_file(tmp_path,"ItemLotParam_enemy",{"x":0},[{"id":1,"x":2},{"id":2},{"id":1,"x":3},{"id":1,"x":4}])
    issues=[]
    table=read_param(tmp_path/"decoded/regulation-bin","ItemLotParam_enemy",duplicate_issues=issues)
    assert set(table.rows)=={"2"}
    assert issues==[{"kind":"conflicting_parameter_row","table":"ItemLotParam_enemy","id":"1"}]


def test_literal_healthbars_classify_names_but_parameterized_bytes_do_not(tmp_path):
    path=tmp_path/"decoded-assets/event/a.json";path.parent.mkdir(parents=True)
    raw=bytearray(16);raw[0]=1;struct.pack_into("<i",raw,12,100)
    command={"Bank":2003,"ID":11,"ArgData":{"data":base64.b64encode(raw).decode()}}
    path.write_text(json.dumps({"data":{"Events":[{"ID":1,"Instructions":[command],"Parameters":[]},
        {"ID":2,"Instructions":[command],"Parameters":[{"InstructionIndex":0,"TargetStartByte":12,"ByteCount":4}]}]}}),encoding="utf8")
    _,placements,bosses=collect_assets(tmp_path,lambda path,key:ref("event",key))
    assert len(bosses["100"])==1
    param_file(tmp_path,"NpcParam",{"nameId":-1,"npcType":0,"teamType":6},[
        {"id":1,"nameId":100},{"id":2,"nameId":200},{"id":3,"nameId":300},
        {"id":4,"nameId":300,"teamType":2},{"id":5,"nameId":400,"npcType":1},
        {"id":6,"nameId":500,"teamType":0},{"id":7,"nameId":600,"teamType":0}])
    placements.update({"6":[{"talk_id":10,"humanoid":False,"ref":ref("map","altar")}],
        "7":[{"talk_id":11,"humanoid":True,"ref":ref("map","human")}]})
    result=npc_bindings(read_param(tmp_path/"decoded/regulation-bin","NpcParam"),placements,bosses)
    assert result["100"]["kind"]=="boss"
    assert result["200"]["kind"]=="creature"
    assert result["300"]["kind"] is None
    assert result["400"]["kind"]=="boss"
    assert result["500"]["kind"] is None
    assert result["600"]["kind"]=="character"


def test_acquisitions_require_active_slots_and_preserve_unknown_locations_prices_and_probability(tmp_path):
    source_tree(tmp_path)
    fields={"lotItemCategory01":1,"lotItemId01":1,"lotItemNum01":2,"lotItemBasePoint01":10}
    param_file(tmp_path,"ItemLotParam_map",fields,[{"id":10},{"id":11,"lotItemBasePoint01":0}])
    param_file(tmp_path,"NpcParam",{"nameId":100,"itemLotId_map":10,"itemLotId_enemy":-1},[{"id":20}])
    param_file(tmp_path,"ShopLineupParam",{"equipType":3,"equipId":1,"setNum":1,"sellQuantity":-1,"costType":0,"value":0},[
        {"id":30},{"id":31,"costType":1},{"id":32,"sellQuantity":0}])
    tables={name:read_param(tmp_path/"decoded/regulation-bin",name) for name in ("ItemLotParam_map","ItemLotParam_enemy","NpcParam","ShopLineupParam")}
    records,issues=acquisition_records([entity("er:goods:1"),entity("er:npc:100","npc")],tables,
        [{"lot":"10","ref":ref("map","1")},{"lot":"11","ref":ref("map","2")}],ref)
    assert len(records)==4 and not issues
    assert {r.acquisition_type for r in records}=={"merchant","unknown","enemy_drop"}
    assert all(r.location is None and r.region is None and r.is_repeatable is None for r in records)
    assert all(r.prerequisites for r in records)
    shops=[r for r in records if r.acquisition_type=="merchant"]
    assert "0 卢恩" in shops[0].requirements[0]["summary_zh"]
    assert shops[1].requirements is None


def test_mod_affinities_need_consistent_origins_matching_type_and_actual_modifier_names(tmp_path):
    defaults={"originEquipWep":1000000,"originEquipWep1":1000000,"wepType":1,"gemMountType":2,"disableGemAttr":0}
    param_file(tmp_path,"EquipParamWeapon",defaults,[{"id":1000000},{"id":1000100},
        {"id":1000200,"wepType":5},{"id":1000300,"originEquipWep1":2000000},{"id":1000400}])
    names={"1000000":"匕首","1000100":"龙人匕首","1000200":"火焰匕首","1000300":"锋利匕首","1000400":"另一种武器"}
    assert affinity_groups(read_param(tmp_path/"decoded/regulation-bin","EquipParamWeapon"),names,[])=={
        "1000000":("1000000","standard"),"1000100":("1000000","龙人")}
    param_file(tmp_path,"EquipParamWeapon",{**defaults,"disableGemAttr":1},[{"id":1000000},{"id":1000100}])
    # Display identity is retained even for unusable legacy configurations;
    # enablement is independently surfaced in the detail response.
    assert affinity_groups(read_param(tmp_path/"decoded/regulation-bin","EquipParamWeapon"),names,[])["1000100"]==( "1000000","龙人")


def test_mod_affinities_fold_parenthetical_and_english_renamed_base_variants_only(tmp_path):
    defaults = {"originEquipWep": -1, "originEquipWep1": -1, "wepType": 5, "gemMountType": 2, "disableGemAttr": 0}
    param_file(tmp_path, "EquipParamWeapon", defaults, [
        {"id": 3180000, "originEquipWep": 3180000},
        {"id": 3181500, "originEquipWep": 3180000, "originEquipWep1": 3180000},
        {"id": 66530000, "originEquipWep": 66530000, "wepType": 55},
        {"id": 66530100, "originEquipWep": 66530000, "originEquipWep1": 66530000, "wepType": 55},
        {"id": 66530200, "originEquipWep": 66530000, "originEquipWep1": 66530000, "wepType": 55},
        {"id": 66570000, "originEquipWep": 66530000, "originEquipWep1": 66530000, "wepType": 55},
        {"id": 1200000, "originEquipWep": 1200000, "wepType": 1},
        {"id": 1205000, "originEquipWep": 1205000, "wepType": 1},
    ])
    names_zh = {
        "3180000": "大剑",
        "3181500": "大剑（狩猎神祇）",
        "66530000": "鹰之刃",
        "66530100": "厚重芦苇大刀",
        "66530200": "锋利芦苇大刀",
        "66570000": "鹰之刃",
        "1200000": "王子之刃",
        "1205000": "王子之刃",
    }
    names_en = {
        "3180000": "Claymore",
        "3181500": "Godslayer Claymore",
        "66530000": "Reed Great Katana",
        "66530100": "Heavy Reed Great Katana",
        "66530200": "Keen Reed Great Katana",
        "66570000": "Eagle's Edge",
        "1200000": "Blades of the Prince",
        "1205000": "Blades of the Prince",
    }
    issues: list[dict] = []
    grouped = affinity_groups(
        read_param(tmp_path / "decoded/regulation-bin", "EquipParamWeapon"),
        names_zh,
        issues,
        names_en=names_en,
    )
    assert not issues
    assert grouped["3180000"] == ("3180000", "standard")
    assert grouped["3181500"] == ("3180000", "狩猎神祇")
    assert grouped["66530000"] == ("66530000", "standard")
    assert grouped["66530100"] == ("66530000", "厚重")
    assert grouped["66530200"] == ("66530000", "锋利")
    assert "66570000" not in grouped
    assert "1205000" not in grouped


def test_orphan_weapon_affinity_text_without_param_row_is_filtered_and_recorded(tmp_path):
    from elden_rag.ingest.convergence import normalize
    root = source_tree(tmp_path / "source")
    text_file(root, "WeaponName", [
        (1000000, "晨星剑"),
        (1000300, "优质晨星剑"),
        (2000000, "无参数底武器"),
        (2000300, "优质无参数底武器"),
    ])
    output = tmp_path / "candidate"
    normalize(root, output)
    rows = {
        row["entity_id"]: row
        for row in map(json.loads, (output / "data/p0/entities.jsonl").read_text(encoding="utf-8").splitlines())
    }
    assert "er:weapon:1000000" in rows
    assert "er:weapon:2000000" in rows
    assert "er:weapon:1000300" not in rows
    assert "er:weapon:2000300" not in rows
    report = json.loads((output / "normalization-report.json").read_text(encoding="utf-8"))
    assert report["issues_by_kind"]["orphan_weapon_affinity_text"] == 2


def test_exchange_requires_complete_material_references_and_own_remembrance_text(tmp_path):
    source_tree(tmp_path)
    param_file(tmp_path, 'ShopLineupParam', {'equipType': 0, 'equipId': 1, 'setNum': 1, 'sellQuantity': -1, 'costType': 1, 'mtrlId': 50}, [{'id': 10}, {'id': 11, 'mtrlId': 51}])
    param_file(tmp_path, 'EquipMtrlSetParam', {'materialId01': 2, 'materialCate01': 4, 'itemNum01': 1, 'materialId02': -1}, [{'id': 50}, {'id': 51, 'materialId02': 999}])
    tables = {name: read_param(tmp_path/'decoded/regulation-bin', name) for name in ('ShopLineupParam', 'EquipMtrlSetParam', 'NpcParam', 'ItemLotParam_map', 'ItemLotParam_enemy')}
    source = entity('er:goods:2').model_copy(update={'name_zh': '君王的追忆', 'description': '能从解指的恩雅处获得力量。'})
    rows, issues = acquisition_records([entity('er:weapon:1', 'weapon'), source], tables, [], ref)
    exchange = next(row for row in rows if row.acquisition_type == 'remembrance_exchange')
    assert exchange.requirements[0]['entity_id'] == source.entity_id
    assert '尚未核验' in exchange.prerequisites[0]['summary_zh']
    assert len([row for row in rows if row.acquisition_type == 'remembrance_exchange']) == 1
    assert any(row['kind'] == 'shop_material_unresolved' for row in issues)


def test_normalization_binds_npc_sources_and_affinity_identity_without_inventing_game_id(tmp_path):
    from elden_rag.storage import DetailReadOnlyRepository
    from elden_rag.application import SearchService
    from elden_rag.application.catalog import CatalogService, CatalogQuery
    from elden_rag.application.entry_detail_service import EntryDetailService
    root=source_tree(tmp_path/"source")
    param_file(root,"NpcParam",{"nameId":100,"npcType":0,"teamType":6},[{"id":1}])
    text_file(root,"NpcName",[(100,"实体敌人"),(200,"缺少绑定")])
    param_file(root,"EquipParamWeapon",{"originEquipWep":1000000,"wepType":1,"gemMountType":2,"disableGemAttr":0,
        "weight":0.0,"attackBasePhysics":10,"reinforceTypeId":0},[
        {"id":1000000,"disableGemAttr":1},{"id":1000100,"attackBasePhysics":20}])
    text_file(root,"WeaponName",[(1000000,"匕首"),(1000100,"龙人匕首")])
    param_file(root,"ShopLineupParam",{"equipId":-1,"equipType":0,"setNum":1,"sellQuantity":-1,"costType":0,"value":10},[
        {"id":1,"equipId":1000000},{"id":2,"equipId":1000100,"value":20}])
    project=Path(__file__).resolve().parents[3]
    runpy.run_path(str(project/"scripts/build_convergence_dataset.py"))["build"](root,tmp_path/"candidate",project)
    rows={r["entity_id"]:r for r in map(json.loads,(tmp_path/"candidate/data/p0/entities.jsonl").read_text(encoding="utf8").splitlines())}
    assert rows["er:npc:100"]["entity_type"]=="creature" and rows["er:npc:100"]["game_id"] is None
    assert rows["er:npc:200"]["entity_type"]=="npc"
    assert rows["er:weapon:1000000"]["identity_primary"]
    assert rows["er:weapon:1000100"]["form_id"]=="affinity:龙人"
    assert rows["er:weapon:1000100"]["identity_id"]==rows["er:weapon:1000000"]["identity_id"]
    assert rows["er:weapon:1000100"]["evidence_document_ids"] == []
    docs = [json.loads(line) for line in (tmp_path/"candidate/data/normalized/documents.jsonl").read_text(encoding="utf8").splitlines()]
    assert not any(doc["id"].startswith("convergence:entry:weapon:1000100:") for doc in docs)
    assert any(doc["id"].startswith("convergence:entry:weapon:1000000:") for doc in docs)
    with DetailReadOnlyRepository.open_current(tmp_path/"candidate/detail") as repository:
        catalog=CatalogService(repository)
        try:
            listing=catalog.browse(CatalogQuery(query="匕首"))
            assert listing["total"]==1 and listing["items"][0]["id"]=="er:weapon:1000000"
            alias_listing=catalog.browse(CatalogQuery(query="龙人匕首"))
            assert alias_listing["total"]==1 and alias_listing["items"][0]["id"]=="er:weapon:1000000"
            from elden_rag.retrieval.base import SearchRequest
            search_result = SearchService(repository).search(SearchRequest(query="龙人匕首"))
            assert any(
                item.entity_id in {"er:weapon:1000000", "er:weapon:1000100"}
                for group in search_result.groups
                for item in group.results
            )
            detail=EntryDetailService(SearchService(repository)).get_detail("er:weapon:1000100")
            assert detail.entry.entity_id=="er:weapon:1000000"
            assert detail.weapon_affinities.canonical_entity_id=="er:weapon:1000000"
            assert [v.label for v in detail.weapon_affinities.variants]==["普通","龙人"]
            assert "不允许质变" in detail.weapon_affinities.note
            primary=EntryDetailService(SearchService(repository)).get_detail("er:weapon:1000000")
            root_paths=next(s.data.records for s in primary.sections if s.kind=="acquisition")
            variant_paths=next(s.data.records for s in detail.sections if s.kind=="acquisition")
            assert len(root_paths)==len(variant_paths)==1
            assert "10 卢恩" in root_paths[0].requirements[0]["summary_zh"]
            assert "10 卢恩" in variant_paths[0].requirements[0]["summary_zh"]
            base_stats=next(s.data.stats for s in primary.sections if s.kind=="weapon")
            selected_stats=next(s.data.stats for s in detail.sections if s.kind=="weapon")
            assert len(base_stats)==len(selected_stats)==1
            assert base_stats[0].attack_power['physical']==15
            assert selected_stats[0].affinity=="龙人"
            assert selected_stats[0].attack_power['physical']==30
            assert repository.article_member_ids('er:weapon:1000000')==('er:weapon:1000000',)
        finally:
            catalog.close()
