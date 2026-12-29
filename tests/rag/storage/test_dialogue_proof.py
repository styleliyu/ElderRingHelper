"""The reviewed method is scoped to a single, unambiguous map grant."""
from __future__ import annotations

import base64
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import struct

import pytest

from elden_rag.storage import dialogue_proof as proof
from elden_rag.storage import npc_drop_proof as drops


def _hash(raw: bytes) -> str:
    return sha256(raw).hexdigest()


def _json(data: object) -> bytes:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


@pytest.fixture
def written_inputs():
    return []


@pytest.fixture
def snapshot(tmp_path, monkeypatch, written_inputs):
    monkeypatch.setattr(proof, "_ROOT", tmp_path)
    member = "er:accessory:456"
    expected = {"120": (member, "70", "1", "12", "esd_gifts.tsv:2", "dialogue_path:30:80:0")}
    monkeypatch.setattr(proof, "_REVIEWED", {_hash(_json(["120", *expected["120"]]))})

    def write(name, raw):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        written_inputs.append(path)
        return _hash(raw)

    def manifest(folder, attr, files, **metadata):
        pins = [{"path": name, "sha256": write(folder / name, data)} for name, data in files.items()]
        raw = _json(dict(files=pins, status="collected", scope="local-full", **metadata))
        monkeypatch.setattr(proof, attr, write(folder / "manifest.json", raw))

    def prepare(case=""):
        regulation = write(proof._PARAMS / "regulation.bin", b"example regulation")
        sources = dict(game_version="local", sources={"local_regulation": {"revision": "sha256:" + regulation}})
        monkeypatch.setattr(proof, "_SOURCES_SHA", write("config/p0_sources.json", _json(sources)))
        manifest(proof._NATIVE, "_NATIVE_SHA", {
            "asset-manifest.jsonl": _json({"path": "scene"}),
            "treasures.jsonl": _json({"lot": 120 if case == "treasure" else 30}),
            "event-awards.jsonl": _json({"lot": 120 if case == "event" else 31}),
            "parse-errors.jsonl": b"",
        }, game_version="local", source_kind="local_original_game", archive_headers={"regulation.bin": regulation})
        path = b"30\t80\t0\t120\n" if case != "changed_path" else b"31\t80\t0\t120\n"
        manifest(proof._TABLES, "_TABLES_SHA", {
            "LICENSE": b"local",
            "greenfield/esd_gifts.tsv": (
                b"# header\ntalk_id\tgate_flag\tgate_sense\titem_lot\n1\t2\t1\t15\n"
                + path + (b"32\t80\t1\t120\n" if case == "ambiguous_dialogue" else b"")
            ),
            "greenfield/flag_lots.tsv": (
                b"table\tlot\tflag\tslot\tcategory\titem_id\tnum\nmap\t120\t70\t1\t4\t456\t1\n"
                + (b"enemy\t129\t70\t1\t4\t457\t1\n" if case == "shared_flag" else b"")
                + (b"map\t129\t71\t1\t4\t456\t1\n" if case == "second_lot" else b"")
            ),
        })
        fields = "".join(f'<field name="lotItemBasePoint{i:02}" defaultValue="0"/>' for i in range(1, 9))
        weight = 0 if case == "zero_weight" else 1000
        second = 'lotItemBasePoint02="10"' if case == "extra_slot" else ""
        sibling = '<row id="121" getItemFlagId="71"/>' if case == "batch" else ""
        table = (
            f'<param><game>ER</game><filename>ItemLotParam_map.param</filename><fields>{fields}</fields>'
            f'<rows><row id="120" getItemFlagId="70" lotItemId01="456" lotItemNum01="1" '
            f'lotItemCategory01="4" lotItemBasePoint01="{weight}" {second}/>{sibling}</rows></param>'
        )
        name = proof._PARAMS / "regulation-bin/ItemLotParam_map.param.xml"
        monkeypatch.setattr(proof, "_LOTS_SHA", write(name, table.encode()))
        item = "er:goods:456" if case == "ap_product" else member
        record = "13" if case == "ap_record" else "12"
        row = dict(acquisition_id=f"er-ap:{record}:120:{item}", entity_id=item, source_record_id=record,
                   local_param_row_id="120", acquisition_type="pickup",
                   source_flag_id="71" if case == "ap_flag" else "70")
        raw = _json(row)
        if case == "other_method":
            raw += b"\n" + _json(dict(row, acquisition_type="merchant", local_param_row_id="540"))
        if case in ("sibling", "reused_record"):
            other = "13" if case == "sibling" else record
            raw += b"\n" + _json(dict(row, entity_id="er:goods:70", source_record_id=other,
                                       local_param_row_id="630", acquisition_id=f"er-ap:{other}:630:er:goods:70",
                                       source_flag_id="70" if case == "sibling" else "90"))
        monkeypatch.setattr(proof, "_AP_SHA", write("data/p0/acquisitions.jsonl", raw))
        return expected

    return prepare


@pytest.mark.synthetic_contract
def test_single_root_uses_the_original_non_comment_row_and_independent_gate(snapshot):
    expected = snapshot()
    result = proof.verified_dialogue_slots()
    assert result == expected
    result.clear()
    assert proof.verified_dialogue_slots() == expected


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("case", [
    "ap_product", "ap_flag", "ap_record", "ambiguous_dialogue", "changed_path", "shared_flag",
    "zero_weight", "extra_slot", "batch", "event", "treasure", "other_method", "second_lot", "sibling", "reused_record",
])
def test_even_rehashed_inputs_cannot_supply_another_or_ambiguous_grant(snapshot, case):
    snapshot(case)
    assert proof.verified_dialogue_slots() == {}


@pytest.mark.synthetic_contract
def test_missing_or_changed_files_invalidate_a_previous_result(snapshot, written_inputs):
    expected = snapshot()
    assert proof.verified_dialogue_slots() == expected
    for file in written_inputs:
        raw = file.read_bytes()
        file.write_bytes(raw + b" ")
        assert proof.verified_dialogue_slots() == {}
        file.unlink()
        assert proof.verified_dialogue_slots() == {}
        file.write_bytes(raw)
    assert proof.verified_dialogue_slots() == expected


@pytest.mark.synthetic_contract
def test_incomplete_review_never_returns_a_partial_set(snapshot, monkeypatch):
    snapshot()
    monkeypatch.setattr(proof, "_REVIEWED", {*proof._REVIEWED, "0" * 64})
    assert proof.verified_dialogue_slots() == {}


@pytest.mark.private_current
def test_local_snapshot_replays_the_review_without_a_database():
    if not (proof._ROOT / "data/p0/acquisitions.jsonl").exists():
        pytest.skip("requires the local vanilla source projections")
    slots = proof.verified_dialogue_slots()
    assert _hash(_json(slots)) == "52a8b3895a1583d8eaeddfa816f142f8e5b1347ffc325931e49602e279245279"
    assert all(len(values) == 6 and all(type(value) is str for value in values) for values in slots.values())
    assert slots["104700"][:5] == ("er:accessory:1032", "400470", "1", "7770624", "esd_gifts.tsv:32")
    assert not slots.keys() & {
        "100310", "107220",  # Same label, different AP product.
        "102820", "106610",  # Co-check sibling on another lot.
        "100760", "102200",  # Event award or independent world pickup.
        "103100", "103910",  # Merged article or direct event item.
        "100010", "107211",  # Unbound talk or consecutive award.
    }


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("case", [
    "valid", "other_method", "changed_owner", "unplaced", "foreign_scene", "changed_asset", "treasure",
    "event", "dialogue", "gated", "ap_product", "ap_record", "sibling", "batch", "other_param",
])
def test_drop_requires_one_reviewed_product_and_a_bound_scene(snapshot, monkeypatch, case):
    snapshot(case)
    expected = {"120": ("er:accessory:456", "70", "1", "12", "NpcParam:123", ("npc_param:123",))}
    monkeypatch.setattr(drops, "_REVIEWED", _hash(_json(expected)))

    def update(directory, field, changes):
        folder = proof._ROOT / directory
        path = folder / "manifest.json"
        manifest = json.loads(path.read_bytes())
        files = {row["path"]: row["sha256"] for row in manifest["files"]}
        for name, raw in changes.items():
            (folder / name).write_bytes(raw)
            files[name] = _hash(raw)
        manifest["files"] = [dict(path=name, sha256=digest) for name, digest in files.items()]
        path.write_bytes(_json(manifest))
        monkeypatch.setattr(proof, field, _hash(path.read_bytes()))

    scene = "/map/mapstudio/m60_40_40_00.msb.dcx"
    update(proof._NATIVE, "_NATIVE_SHA", {
        "asset-manifest.jsonl": _json({"path": scene, "sha256": "1" * 64}),
        "npc-instances.jsonl": _json({
            "map_id": "other" if case == "foreign_scene" else "m60_40_40_00",
            "asset_path": scene, "asset_sha256": ("2" if case == "changed_asset" else "1") * 64,
            "npc_param_id": 124 if case == "unplaced" else 123,
        }),
    })
    update(proof._TABLES, "_TABLES_SHA", {
        "greenfield/esd_gifts.tsv": b"item_lot\n" + (b"120\n" if case == "dialogue" else b""),
        drops._GATED: b"item_lot_id\n" + (b"120\n" if case == "gated" else b""),
    })
    owner = "234" if case == "changed_owner" else "123"
    extra = '<row id="543" itemLotId_map="120" nameId="222"/>' if case == "other_param" else ""
    xml = ('<param><game>ER</game><filename>NpcParam.param</filename><fields/><rows>'
           f'<row id="{owner}" itemLotId_map="120" nameId="111"/>{extra}</rows></param>').encode()
    path = proof._ROOT / drops._PARAM
    path.write_bytes(xml)
    monkeypatch.setattr(drops, "_NPC_SHA", _hash(xml))
    assert drops.verified_npc_drops() == (expected if case == "valid" else {})
    if case == "valid":
        for source in drops.drop_inputs():
            original = source.read_bytes()
            source.write_bytes(original + b"\n")
            assert drops.verified_npc_drops() == {}
            source.write_bytes(original)
            assert drops.verified_npc_drops() == expected


def _awards(calls, commands):
    """Follow the argument of command 104 through bank 6 in the same native script."""
    from elden_rag.ingest.esd_dialogue import expression

    def script(row):
        return row["asset_sha256"], row["map_id"], row["talk_name"]

    callers = defaultdict(list)
    for row in calls:
        assert row["bank"] == 6
        callers[script(row), row["command_id"]].append(row)

    def resolve(row, value, visited):
        if type(value) is int:
            yield str(value)
        elif isinstance(value, tuple) and value[0] == "arg":
            key = script(row), row["group_id"]
            if key not in visited:
                for call in callers[key]:
                    yield from resolve(call, expression(call["arguments"][value[1]]), visited | {key})

    results = defaultdict(list)
    for command in commands:
        assert (command["bank"], command["command_id"]) == (1, 104)
        argument, = command["arguments"]
        for lot in resolve(command, expression(argument), set()):
            results[lot].append(command["talk_name"])
    return results


@pytest.mark.private_current
def test_original_ap_products_and_native_dialogue_calls_agree():
    sources = os.environ.get("ELDEN_RAG_DIALOGUE_TEST_SOURCES")
    if not sources:
        pytest.skip("requires the original registered input archive")
    from scripts import build_p0_knowledge as p0
    from scripts.audit_wiki_acquisition_repairs import _ARCHIVE

    source = Path(sources)
    assert source.is_absolute() and not source.drive.startswith("\\\\") and source.resolve(strict=True) == source
    native = source / "p10-acquisition/local-game-v13"
    files = proof._files(json.loads(proof._file(native / "manifest.json", proof._NATIVE_SHA)))

    def rows(name):
        return (json.loads(line) for line in proof._file(native / name, files[name]).splitlines())

    commands = _awards(rows("dialogue-calls.jsonl"), rows("dialogue-commands.jsonl"))
    talks = {row["talk_id"] for row in rows("npc-instances.jsonl")}
    raw = source / "github-p0"
    registry = json.loads((raw / "manifest.json").read_bytes())
    archive, = [r for r in registry["sources"] if r["source_id"] == "er_archipelago"]
    assert _hash(_json(archive)) == _ARCHIVE
    for item in archive["files"]:
        proof._file(raw / "er_archipelago" / item["path"], item["sha256"])
    directory = raw / "er_archipelago/greenfield/eldenring/tables"
    products = p0.load_python_literal(directory / "item_ids.py", "LOCATION_ITEM")
    full_ids = p0.load_python_literal(directory / "item_ids.py", "ITEM_CATALOG")
    checks = json.loads((directory.parent / "check_lots_table.json").read_bytes())
    locations = p0.load_python_literal(directory / "data.py", "LOCATIONS")
    flags = defaultdict(list)
    for region in locations.values():
        for _, record, flag in region:
            flags[record].append(str(flag))
    reviewed = proof.verified_dialogue_slots()
    dropped = drops.verified_npc_drops()
    assert len(reviewed) == 6 and len(dropped) == 19 and not reviewed.keys() & dropped.keys()
    direct = {str(row["value"]) for row in rows("direct-items.jsonl")}
    arguments = {
        value for row in rows("event-initializers.jsonl")
        for value, in struct.iter_unpack("<i", base64.b64decode(row["arguments"], validate=True))
    }
    for lot, (member, flag, slot, ap, _, path) in (reviewed | dropped).items():
        full_id = full_ids[products[int(ap)]]
        assert p0.decode_full_item_id(full_id) == member
        assert flags[int(ap)] == [flag]
        if flag in checks["map"]:
            assert checks["map"][flag] == {"lot": int(lot), "slots": [int(slot)]}
        else:
            assert checks["items"][flag] == [full_id]
        if lot in dropped:
            assert lot not in commands and member.rsplit(":", 1)[1] not in direct
            assert int(lot) not in arguments and int(flag) not in arguments
            continue
        talk = int(path.split(":")[1])
        assert talk in talks
        assert commands[lot] == [f"t{talk:09}.esd"]
