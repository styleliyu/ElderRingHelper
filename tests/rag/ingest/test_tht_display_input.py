"""THT normalization and comparison must resolve the same release-local display strings."""
import builtins
from collections import Counter
import io
from pathlib import Path

import pytest
from test_tht_adapter import _create_mini_decoded_tht

from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.tht_adapter import (
    THT_RELEASE_VERSION, import_tht_standard, read_tht_scaling_thresholds, read_tht_weapon_effects,
)
from elden_rag.ingest.tht_diff import compare_tht_against_vanilla


def _display_inputs(root: Path) -> list[Path]:
    xml = root / "regulation-bin/MenuValueTableParam.param.xml"
    xml.parent.mkdir(parents=True, exist_ok=True)
    xml.write_text('<param><fields/><rows><row id="100" value="216" textId="7" compareType="0"/></rows></param>',
                   encoding="utf-8")
    paths = [xml]
    # The base file sorts after the DLC, so relative layer precedence matters.
    for folder, grade, effect in (("a_dlc02", "Ｓ", "new"), ("z_base", "Ｂ", "old")):
        directory = root / "msg/zhocn" / folder
        directory.mkdir(parents=True)
        for name, value in (("GR_MenuText", grade), ("WeaponEffect", f"with <b>{effect}</b> text")):
            path = directory / f"{name}.fmg.xml"
            path.write_text(f'<fmg><entries><text id="7">{value}</text></entries></fmg>', encoding="utf-8")
            paths.append(path)
    return paths


@pytest.mark.parametrize("folder", ["independent", "archived-dlc02"])
def test_fmg_layer_does_not_depend_on_an_ancestor_folder(tmp_path: Path, folder: str) -> None:
    root = tmp_path / folder
    _display_inputs(root)
    zh = root / "msg/zhocn"
    assert read_tht_weapon_effects(zh)["7"] == "with new text"
    assert read_tht_scaling_thresholds(root / "regulation-bin", zh)[0]["grade_ascii"] == "S"


def test_import_and_diff_parse_display_files_once_per_side_and_phase(tmp_path: Path, monkeypatch) -> None:
    mod = _create_mini_decoded_tht(tmp_path)
    vanilla = tmp_path / "base"
    mod_files, vanilla_files = _display_inputs(mod), _display_inputs(vanilla)
    watched = set(mod_files + vanilla_files)
    reads = Counter()

    def watch(original):
        def opened(path, *args, **kwargs):
            if isinstance(path, (str, Path)) and Path(path) in watched:
                reads[Path(path)] += 1
            return original(path, *args, **kwargs)
        return opened

    vanilla_release = Release(game="eldenring", dataset="eldenring", release="1.17.1")
    mod_release = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)
    with create_store(tmp_path / "test.sqlite3") as db:
        base = Writer(db, ReleaseSpec(identity=vanilla_release, scope="excerpt", languages=("en",), label_en="base"))
        target = Writer(db, ReleaseSpec(identity=mod_release, scope="overlay", baseline=vanilla_release,
                                        languages=("zh-CN",), label_en="target"))
        with monkeypatch.context() as patch:
            patch.setattr(io, "open", watch(io.open))
            patch.setattr(builtins, "open", watch(builtins.open))
            import_tht_standard(target, mod)
            imported = reads.copy()
            reads.clear()
            compare_tht_against_vanilla(
                base_writer=base, mod_writer=target, vanilla_param_dir=vanilla / "regulation-bin",
                vanilla_zh_dir=vanilla / "msg/zhocn", vanilla_en_dir=vanilla / "msg/engus", mod_decoded_root=mod,
            )
        base.bind("a" * 64, "b" * 64)
        target.bind("c" * 64, "d" * 64)
    assert imported == Counter(mod_files)
    assert reads == Counter(watched)
