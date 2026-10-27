import importlib
from pathlib import Path
from types import SimpleNamespace
import hashlib

import pytest


@pytest.fixture
def builder(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / 'scripts'))
    return importlib.import_module('build_ui_original_candidate')


def test_missing_chinese_prose_uses_native_ids_despite_duplicate_names_and_english_chunks(tmp_path, builder):
    archive = tmp_path / 'item_dlc02.msgbnd.dcx'
    archive.write_bytes(b'source archive')
    root = tmp_path / 'item_dlc02-msgbnd-dcx'
    root.mkdir()
    for table, values in {'GoodsName': [('1', '同名物'), ('2', '同名物'), ('3', '别的物品')],
                          'GoodsInfo': [('1', '甲效果'), ('2', '乙效果'), ('3', '其他效果')]}.items():
        (root / (table + '.fmg.xml')).write_text('<fmg><entries>' + ''.join(
            f'<text id="{key}">{text}</text>' for key, text in values) + '</entries></fmg>', encoding='utf-8')
    entities = [{'entity_id': f'er:goods:{key}', 'entity_type': 'item', 'name_zh': name, 'is_dlc': False,
                 'source_refs': [{'source_id': 'local_game_zh_text', 'revision': 'sha256:' + hashlib.sha256(archive.read_bytes()).hexdigest()}]}
                for key, name in [('1', '同名物'), ('2', '同名物'), ('3', '名称不符')]]
    english = {'language': 'en', 'content_type': 'item_description', 'title': '同名物', 'entity_ids': ['er:goods:1']}
    repo = SimpleNamespace(iter_entities=lambda: iter(entities), iter_chunks=lambda: iter([english]))
    chunks, _ = builder.supplement_chinese(repo, root)
    assert {c.entity_ids: c.text for c in chunks} == {('er:goods:1',): '同名物\n\n甲效果', ('er:goods:2',): '同名物\n\n乙效果'}
    assert all(not c.publicly_releasable and c.language == 'zh-CN' for c in chunks)
    assert {c.sources[-1].record_ids for c in chunks} == {('1',), ('2',)}
    repo.iter_chunks = lambda: iter([english, *[c.model_dump() for c in chunks]])
    assert builder.supplement_chinese(repo, root)[0] == []


def test_chinese_projection_refuses_different_source_archive(tmp_path, builder):
    root = tmp_path / 'item_dlc02-msgbnd-dcx'
    root.mkdir()
    (tmp_path / 'item_dlc02.msgbnd.dcx').write_bytes(b'changed source')
    repo = SimpleNamespace(iter_entities=lambda: iter([{'entity_id': 'er:goods:1', 'source_refs': [
        {'source_id': 'local_game_zh_text', 'revision': 'sha256:' + '0' * 64}]}]))
    with pytest.raises(ValueError, match='Chinese source archive differs'):
        builder.supplement_chinese(repo, root)
