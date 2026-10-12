"""Project verified entry content into existing, source-bound retrieval chunks."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from typing import Iterable

from elden_rag.domain.evidence import DocumentSpan, EvidenceChunk
from elden_rag.domain.p0 import DocumentSource


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode()).hexdigest()


def project_entry_chunks(entities: dict[str, dict], enrichments: Iterable[dict],
                         *, documents: dict[str, str] | None = None) -> list[EvidenceChunk]:
    """Index every biography and attributed scene, keeping unknown stages unknown.

    Authored introductions are separate documents with an explicitly authored
    source, never represented as game dialogue. Original excerpts retain their
    document IDs. No menu effect is invented from a label alone.
    """
    projected = {}

    def add(eid: str, kind: str, title: str, parts: list[tuple[str, str]],
            source_kind: str, *, scene: str | None = None, speaker: str | None = None):
        parts = [(document_id, text) for document_id, text in parts if text.strip()]
        if not parts:
            return
        entity = entities[eid]
        text = '\n'.join(part for _, part in parts)
        seed = {'entity': eid, 'kind': kind, 'title': title, 'parts': parts, 'scene': scene}
        key = digest(seed)
        spans = []
        for index, (document_id, part) in enumerate(parts):
            original = (documents or {}).get(document_id, part)
            start = original.find(part)
            if start < 0:
                raise ValueError('indexed text differs from its bound original document')
            spans.append(DocumentSpan(document_id=document_id, document_sequence=index,
                                      start=start, end=start + len(part)))
        source = DocumentSource(
            dataset=source_kind, file='entry_enrichments', license='local-only',
            record_ids=tuple(doc for doc, _ in parts), repository_url=None,
            revision='sha256:' + digest(parts), table=kind, url='',
        )
        projected[key] = EvidenceChunk(
            evidence_id='evidence:' + key[:32], chunk_id='chunk:' + key[:32],
            content_type='character_profile' if kind == 'biography' else 'dialogue',
            category='人物简介' if kind == 'biography' else '人物对白', subcategory=kind,
            title=title, text=text, language='zhocn', document_ids=tuple(doc for doc, _ in parts),
            document_spans=tuple(spans), sequence_index=0, sequence_count=1,
            scene_id=scene, speaker=speaker, entity_ids=(eid,), sources=(source,),
            game_version=None, data_version='sha256:' + digest(seed),
            rule_version='entry-content-projection-v1', content_hash='sha256:' + hashlib.sha256(text.encode()).hexdigest(),
            is_dlc=bool(entity.get('is_dlc')), publicly_releasable=False,
        )

    for row in enrichments:
        eid = row['entity_id']
        if eid not in entities:
            raise ValueError('content references an unknown entity')
        section = json.loads(row['section_json']) if 'section_json' in row else row['section']
        name = entities[eid].get('name_zh') or entities[eid].get('name_en') or eid
        kind, data = section['kind'], section.get('data') or {}
        if kind == 'biography':
            for index, paragraph in enumerate(data.get('paragraphs', [])):
                add(eid, kind, name + ' 人物简介', [(f'project:biography:{eid}:{index}', paragraph)],
                    'project_reviewed_biography')
            for excerpt in data.get('excerpts', []):
                add(eid, kind, name + ' 原文记述 ' + excerpt['title'],
                    [(excerpt['document_id'], excerpt['text'])], 'original_game_lore')
        elif kind in {'dialogue_archive', 'reviewed_dialogue'}:
            conversations = data.get('conversations', []) if kind == 'dialogue_archive' else [
                {**stage['dialogue'], 'guide_stage_id': stage['stage_id']} for stage in section['stages']
            ]
            for conversation in conversations:
                stage = conversation.get('guide_stage_id')
                context = conversation.get('scene_title') or ''
                title = name + ' 人物对白' + (' ' + context if context else '')
                # Keep source document boundaries; long scenes split at lines.
                batches, batch, size = [], [], 0
                for line in conversation.get('lines', []):
                    if batch and size + len(line['text']) > 900:
                        batches.append(batch); batch, size = [], 0
                    batch.append((line['document_id'], line['text'])); size += len(line['text'])
                if batch:
                    batches.append(batch)
                for batch in batches:
                    add(eid, 'dialogue', title, batch, 'original_game_dialogue',
                        scene=stage or conversation['dialogue_link_id'], speaker=name)
                for index, choice in enumerate(conversation.get('choices', [])):
                    if choice.get('response'):
                        add(eid, 'dialogue', title + ' 选择后回应 ' + choice['label'],
                            [(line['document_id'], line['text']) for line in choice['response']],
                            'original_game_dialogue', scene=stage, speaker=name)
                    if choice.get('effect') and choice.get('evidence_status') == 'guide':
                        add(eid, 'reviewed_choice', title + ' 选择影响',
                            [(f'project:choice:{eid}:{stage}:{index}', choice['label'] + '\n' + choice['effect'])],
                            'project_reviewed_dialogue_choices', scene=stage, speaker=None)
            if kind == 'dialogue_archive':
                for choice in data.get('menu_options', []):
                    if choice.get('effect') and choice.get('evidence_status') == 'guide':
                        stage = choice.get('guide_stage_id')
                        add(eid, 'reviewed_choice', name + ' 支线选择影响',
                            [(f"project:menu-effect:{eid}:{choice['label_document_id']}", choice['label'] + '\n' + choice['effect'])],
                            'project_reviewed_dialogue_choices', scene=stage)
    return sorted(projected.values(), key=lambda chunk: chunk.chunk_id)


def reviewed_identity_updates(entities: dict[str, dict], enrichments: Iterable[dict],
                              profiles: dict) -> tuple[dict[str, dict], dict]:
    """Fold verified aliases; distinguish actual same-name locations by region.

    Geography equality is an explicit check of original coordinates and links.
    It does not infer identity from distance or from name alone.
    """
    geography = {}
    for row in enrichments:
        section = json.loads(row['section_json']) if 'section_json' in row else row['section']
        if section['kind'] == 'geography':
            geography[row['entity_id']] = section['data']
    updates, groups = {}, []

    def bind(ids: list[str], basis: str):
        if len(ids) < 2:
            return
        # An identity may span character/boss types but each category stays separate.
        existing = {entities[eid].get('identity_id') for eid in ids} - {None, ''}
        if len(existing) > 1:
            return
        identity = next(iter(existing), 'er:identity:entry:' + digest(sorted(ids))[:16])
        primary = min(ids, key=lambda eid: (not entities[eid].get('identity_primary'), len(eid), eid))
        for eid in ids:
            updates.setdefault(eid, {}).update(identity_id=identity, identity_primary=int(eid == primary))
        groups.append({'canonical_id': primary, 'entity_ids': sorted(ids), 'basis': basis})

    for profile in profiles.get('profiles', []):
        ids = [eid for eid in profile['ids'] if eid in entities]
        bind(ids, 'reviewed_character_biography_identity')
    named = defaultdict(list)
    for eid, entity in entities.items():
        if entity.get('name_zh') and entity.get('name_en'):
            named[(entity['entity_type'], entity['name_zh'], entity['name_en'])].append(eid)
    distinct = []
    for (kind, _, english), ids in named.items():
        if len(ids) < 2:
            continue
        if kind == 'location':
            signatures = defaultdict(list)
            for eid in ids:
                data = geography.get(eid)
                if data:
                    signature = digest({'links': data['links'], 'positions': data['positions']})
                    signatures[signature].append(eid)
            for members in signatures.values():
                bind(members, 'identical_original_geography')
                # Map-label duplicates of original places inherit the verified
                # original scope; do not trust the numeric FMG text-ID prefix.
                if len(members) > 1 and any(not entities[eid]['is_dlc'] for eid in members):
                    for eid in members:
                        updates.setdefault(eid, {})['is_dlc'] = 0
            distinct.append({'name_en': english, 'entity_ids': ids})
        elif kind in {'item', 'consumable', 'armor', 'skill', 'character', 'creature', 'boss'}:
            # A glossary article can have multiple functional/state variants.
            # Retain every original ID and every mechanical record; this groups
            # their named article rather than declaring the parameters equal.
            bind(ids, 'same_bilingual_named_article_with_preserved_variants')
    return updates, {'groups': groups, 'location_groups_for_disambiguation': distinct}
