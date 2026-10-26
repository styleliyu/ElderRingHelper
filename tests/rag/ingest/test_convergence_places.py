from pathlib import Path
import runpy

from elden_rag.domain.p0 import SourceRef
from elden_rag.ingest.convergence import read_param, read_texts, display_text
from elden_rag.ingest.convergence_places import collect_place_bindings
_helpers = runpy.run_path(str(Path(__file__).with_name("test_convergence.py")))
param_file, text_file = _helpers["param_file"], _helpers["text_file"]


def collect(root: Path):
    tables = {name: read_param(root / "decoded/regulation-bin", name) for name in
              ("BonfireWarpParam", "WorldMapPointParam", "BonfireWarpSubCategoryParam")}
    texts, _ = read_texts(root, "zhocn")
    ref = lambda *_: SourceRef(source_id="convergence:fixture", kind="fact", path="local://fixture", captured_at="2026-10-26", revision="v1",
                              game_version="convergence-3.0.2.0", license="synthetic fixture", usage_restrictions="local-full")
    return collect_place_bindings(tables, texts, display_text, ref, ref)


def test_text_namespaces_zero_coordinates_and_conditional_status_labels_are_distinct(tmp_path):
    defaults = {"areaNo": 30, "gridXNo": 0, "gridZNo": 0, "posX": 0.0, "posY": 0.0, "posZ": 0.0,
                "textType1": 0, "textId1": -1, "textType2": 0, "textId2": -1, "textType3": 1, "textId3": -1, "bonfireSubCategoryId": -1}
    param_file(tmp_path, "BonfireWarpParam", defaults, [{"id": 1, "textId1": 10, "textId2": 20, "textId3": 30, "disableParam_NT": 1, "bonfireSubCategoryId": 7}])
    param_file(tmp_path, "WorldMapPointParam", defaults, [{"id": 2, "textId1": 40, "textType1": 1}])
    param_file(tmp_path, "BonfireWarpSubCategoryParam", {"textId": 99}, [{"id":7}])
    text_file(tmp_path, "GR_MenuText", [(99, "史东薇尔城")])
    text_file(tmp_path, "PlaceName", [(10, "地点甲"), (20, "已死亡"), (30, "同编号地点"), (40, "另一个地点")])
    text_file(tmp_path, "NpcName", [(20, "同编号人物"), (30, "存活"), (40, "旅人")])
    bindings, states, _ = collect(tmp_path)
    assert set(bindings) == {"10"}
    assert bindings["10"][0]["position"].x == 0
    assert bindings["10"][0]["position"].role == "reference"
    assert bindings["10"][0]["group_name"] == "史东薇尔城"
    assert states == {("PlaceName", "20"), ("NpcName", "30")}
    assert ("NpcName", "20") not in states


def test_primary_state_word_and_other_secondary_place_names_are_not_removed_by_name(tmp_path):
    param_file(tmp_path, "BonfireWarpParam", {"textType1": 0, "textType2": 0}, [
        {"id": 1, "textId1": 10, "textId2": 20}, {"id": 2, "textId1": 30}])
    param_file(tmp_path, "WorldMapPointParam", {}, [])
    param_file(tmp_path, "BonfireWarpSubCategoryParam", {}, [])
    text_file(tmp_path, "PlaceName", [(10, "已死亡"), (20, "灰城罗德尔"), (30, "未绑定坐标的标题")])
    bindings, states, issues = collect(tmp_path)
    assert not states and not bindings
    assert all(row["kind"] == "map_position_unresolved" for row in issues)
