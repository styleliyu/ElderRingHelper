from elden_rag.ingest.content_projection import project_entry_chunks, reviewed_identity_updates


def test_attributed_dialogue_preserves_original_text_and_unknown_stage():
    entities = {'n': {'name_zh': '人物', 'is_dlc': False}}
    section = {'entity_id': 'n', 'section': {'kind': 'dialogue_archive', 'data': {'conversations': [
        {'dialogue_link_id': 'original-scene', 'lines': [{'document_id': 'd', 'text': ' 原文\n保留空白。 '}]},
        {'dialogue_link_id': 'blank', 'lines': [{'document_id': 'blank', 'text': ' \n\t'}]},
    ]}}}
    chunks = project_entry_chunks(entities, [section])
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.text == ' 原文\n保留空白。 '
    assert chunk.document_ids == ('d',)
    assert chunk.scene_id == 'original-scene'
    assert chunk.speaker == '人物' and chunk.entity_ids == ('n',)
    assert not chunk.publicly_releasable


def test_biography_and_game_excerpt_have_distinct_provenance():
    chunks = project_entry_chunks({'n': {'name_zh': '人物'}}, [{'entity_id': 'n', 'section': {
        'kind': 'biography', 'data': {'paragraphs': ['项目整理简介。'], 'excerpts': [
            {'document_id': 'game:d', 'title': '原物品', 'text': '游戏原文。'}]}}}])
    assert {c.sources[0].dataset for c in chunks} == {'project_reviewed_biography', 'original_game_lore'}
    assert {'project:biography:n:0', 'game:d'} == {doc for c in chunks for doc in c.document_ids}


def test_spans_address_bound_source_documents_not_combined_chunk_offsets():
    chunks = project_entry_chunks({'n': {'name_zh': '人物'}}, [{'entity_id': 'n', 'section': {
        'kind': 'dialogue_archive', 'data': {'conversations': [{'dialogue_link_id': 'scene',
            'lines': [{'document_id': 'a', 'text': '第一句'}, {'document_id': 'b', 'text': '第二句'}]}]}}}],
        documents={'a': '第一句', 'b': '前缀第二句后缀'})
    assert [(span.start, span.end) for span in chunks[0].document_spans] == [(0, 3), (2, 5)]


def test_reviewed_choices_are_not_relabelled_as_original_npc_speech():
    chunks = project_entry_chunks({'n': {'name_zh': '人物'}}, [{'entity_id': 'n', 'section': {
        'kind': 'dialogue_archive', 'data': {'conversations': [], 'menu_options': [
            {'label': '选择', 'label_document_id': 'menu:1', 'effect': '已核对后果',
             'evidence_status': 'guide', 'guide_stage_id': 'stage'},
            {'label': '其他选择', 'effect': '不应进入索引', 'evidence_status': 'unknown'},
        ]}}}])
    assert len(chunks) == 1
    assert chunks[0].sources[0].dataset == 'project_reviewed_dialogue_choices'
    assert chunks[0].speaker is None and chunks[0].scene_id == 'stage'


def test_same_name_locations_require_equal_original_geography_for_identity():
    entities = {eid: {'entity_id': eid, 'entity_type': 'location', 'name_zh': '破屋', 'name_en': 'Shack', 'is_dlc': False}
                for eid in ('a', 'b', 'c')}
    sections = [{'entity_id': eid, 'section': {'kind': 'geography', 'data': {
        'links': [], 'positions': [{'x': x, 'y': 0, 'z': 0}]}}} for eid, x in [('a', 1), ('b', 1), ('c', 100)]]
    updates, report = reviewed_identity_updates(entities, sections, {})
    assert updates['a']['identity_id'] == updates['b']['identity_id']
    assert 'c' not in updates
    assert entities['a'].get('identity_id') is None
    assert len(report['groups']) == 1
