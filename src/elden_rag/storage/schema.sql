-- P1-T6 SQLite schema.  This database is a rebuildable read-only projection;
-- JSONL and reviewed P0 records remain the fact sources.
PRAGMA foreign_keys = ON;

CREATE TABLE build_manifest (
    build_id TEXT PRIMARY KEY,
    schema_version INTEGER NOT NULL CHECK (schema_version = 1),
    manifest_sha256 TEXT NOT NULL UNIQUE,
    manifest_json TEXT NOT NULL
);

CREATE TABLE sources (
    source_key TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    source_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('fact', 'opinion')),
    path TEXT NOT NULL,
    dataset TEXT,
    file TEXT,
    license TEXT NOT NULL,
    repository_url TEXT,
    revision TEXT NOT NULL,
    captured_at TEXT,
    game_version TEXT,
    usage_restrictions TEXT NOT NULL,
    record_ids_json TEXT NOT NULL,
    table_name TEXT,
    url TEXT NOT NULL,
    UNIQUE (build_id, source_id, path, revision, table_name, url, record_ids_json)
);

CREATE TABLE entities (
    entity_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    game_id TEXT,
    entity_type TEXT NOT NULL,
    subcategory TEXT NOT NULL,
    name_zh TEXT,
    name_en TEXT,
    name_zh_normalized TEXT,
    name_en_normalized TEXT,
    identity_id TEXT,
    form_id TEXT,
    identity_primary INTEGER NOT NULL CHECK (identity_primary IN (0, 1)),
    is_dlc INTEGER NOT NULL CHECK (is_dlc IN (0, 1)),
    description TEXT,
    verification_status TEXT NOT NULL,
    source_refs_json TEXT NOT NULL,
    UNIQUE (build_id, entity_id)
);

CREATE TABLE aliases (
    alias_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    alias TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    alias_type TEXT NOT NULL CHECK (
        alias_type IN ('name_zh', 'name_en', 'alias', 'shared_alias', 'form_alias', 'evidence_alias')
    ),
    UNIQUE (build_id, entity_id, alias_type, normalized_alias)
);

CREATE TABLE facts (
    fact_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    fact_type TEXT NOT NULL CHECK (fact_type IN ('theme_tag', 'review')),
    theme TEXT,
    subtype TEXT,
    relation TEXT,
    basis TEXT,
    evidence TEXT,
    include_in_build INTEGER,
    payload_json TEXT NOT NULL,
    source_refs_json TEXT NOT NULL,
    UNIQUE (build_id, fact_id)
);

CREATE TABLE stats (
    stat_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    game_version TEXT NOT NULL,
    context TEXT NOT NULL CHECK (context IN ('shared', 'pve', 'pvp')),
    damage_types_json TEXT,
    requirements_json TEXT,
    scaling_json TEXT,
    weight REAL,
    fp_cost REAL,
    stamina_cost REAL,
    status_buildup_json TEXT,
    upgrade_level INTEGER,
    affinity TEXT,
    source_refs_json TEXT NOT NULL,
    UNIQUE (build_id, entity_id, game_version, context)
);

CREATE TABLE acquisitions (
    acquisition_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    region TEXT,
    location TEXT,
    acquisition_type TEXT NOT NULL,
    source_entity_id TEXT REFERENCES entities(entity_id),
    requirements_json TEXT,
    prerequisites_json TEXT,
    earliest_stage TEXT,
    is_repeatable INTEGER CHECK (is_repeatable IN (0, 1) OR is_repeatable IS NULL),
    local_param_row_id TEXT NOT NULL,
    source_flag_id TEXT,
    source_record_id TEXT NOT NULL,
    source_tags_json TEXT NOT NULL,
    verification_status TEXT NOT NULL,
    source_refs_json TEXT NOT NULL,
    UNIQUE (build_id, acquisition_id)
);

CREATE TABLE relations (
    relationship_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    source_entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    target_entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    relationship_type TEXT NOT NULL,
    relationship_category TEXT NOT NULL,
    directionality TEXT NOT NULL CHECK (directionality IN ('directed', 'symmetric')),
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    certainty TEXT NOT NULL,
    assertion_type TEXT NOT NULL CHECK (assertion_type IN ('direct_fact', 'plot_inference')),
    inference_note TEXT,
    event_name TEXT,
    evidence_json TEXT NOT NULL,
    source_refs_json TEXT NOT NULL,
    UNIQUE (build_id, relationship_id)
);

CREATE TABLE chunks (
    chunk_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    evidence_id TEXT NOT NULL UNIQUE,
    content_type TEXT NOT NULL,
    category TEXT NOT NULL,
    subcategory TEXT NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    language TEXT NOT NULL,
    document_ids_json TEXT NOT NULL,
    document_spans_json TEXT NOT NULL,
    overlap_document_ids_json TEXT NOT NULL,
    sequence_index INTEGER NOT NULL CHECK (sequence_index >= 0),
    sequence_count INTEGER NOT NULL CHECK (sequence_count >= 1),
    scene_id TEXT,
    speaker TEXT,
    entity_ids_json TEXT NOT NULL,
    evidence_kind TEXT NOT NULL,
    evidence_strength TEXT NOT NULL,
    sources_json TEXT NOT NULL,
    game_version TEXT,
    data_version TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    is_dlc INTEGER,
    publicly_releasable INTEGER NOT NULL CHECK (publicly_releasable IN (0, 1)),
    UNIQUE (build_id, chunk_id)
);

CREATE TABLE chunk_entities (
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id),
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    method TEXT NOT NULL,
    matched_value TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    PRIMARY KEY (build_id, chunk_id, entity_id)
);

CREATE TABLE weapon_skill_relations (
    relation_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    weapon_entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    skill_entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    binding_kind TEXT NOT NULL CHECK (binding_kind IN ('built_in', 'ash_compatible', 'variant', 'unresolved')),
    is_primary INTEGER NOT NULL CHECK (is_primary IN (0, 1)),
    slot_role TEXT NOT NULL CHECK (slot_role IN ('default_active', 'compatible_candidate')),
    is_default INTEGER NOT NULL CHECK (is_default IN (0, 1)),
    is_replaceable INTEGER NOT NULL CHECK (is_replaceable IN (0, 1)),
    compatibility_category TEXT,
    resolution_status TEXT NOT NULL CHECK (resolution_status IN ('resolved', 'unresolved')),
    gem_entity_ids_json TEXT NOT NULL,
    source_refs_json TEXT NOT NULL,
    UNIQUE (build_id, weapon_entity_id, skill_entity_id, binding_kind)
);

CREATE INDEX idx_weapon_skill_weapon
ON weapon_skill_relations(build_id, weapon_entity_id, slot_role, is_primary, skill_entity_id);

CREATE INDEX idx_weapon_skill_skill
ON weapon_skill_relations(build_id, skill_entity_id, weapon_entity_id);

CREATE TABLE skill_reference_values (
    reference_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    skill_entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    weapon_entity_id TEXT REFERENCES entities(entity_id),
    action_label TEXT NOT NULL,
    fp_cost_display TEXT,
    poise_display TEXT,
    attack_display TEXT,
    special_modifier_display TEXT,
    stance_damage_display TEXT,
    damage_type_display TEXT,
    notes TEXT,
    game_version TEXT NOT NULL,
    source_kind TEXT NOT NULL CHECK (source_kind = 'player_reference'),
    source_credit TEXT NOT NULL,
    verification_status TEXT NOT NULL CHECK (verification_status = 'manually_transcribed'),
    source_refs_json TEXT NOT NULL,
    UNIQUE (build_id, reference_id)
);

CREATE TABLE creature_drop_relations (
    relation_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    creature_entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    item_entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    relation TEXT NOT NULL CHECK (relation = 'may_drop'),
    npc_param_ids_json TEXT NOT NULL,
    item_lot_ids_json TEXT NOT NULL,
    source_refs_json TEXT NOT NULL,
    UNIQUE (build_id, creature_entity_id, item_entity_id)
);

CREATE INDEX idx_creature_drop_creature
ON creature_drop_relations(build_id, creature_entity_id, item_entity_id);

CREATE INDEX idx_creature_drop_item
ON creature_drop_relations(build_id, item_entity_id, creature_entity_id);

-- External-content FTS keeps chunk text ownership in `chunks`.  The offline
-- builder replaces this schema placeholder with the versioned P1-T7 candidate
-- from config/rag/lexical.toml before publishing a build.
CREATE VIRTUAL TABLE chunks_fts USING fts5(
    chunk_id UNINDEXED,
    text,
    content='chunks',
    content_rowid='rowid'
);

CREATE INDEX idx_sources_build ON sources(build_id);
CREATE INDEX idx_entities_build_type ON entities(build_id, entity_type);
CREATE INDEX idx_entities_game_id ON entities(build_id, game_id);
CREATE INDEX idx_entities_name_zh ON entities(build_id, name_zh_normalized);
CREATE INDEX idx_entities_name_en ON entities(build_id, name_en_normalized);
CREATE INDEX idx_aliases_normalized ON aliases(build_id, normalized_alias);
CREATE INDEX idx_aliases_entity ON aliases(build_id, entity_id);
CREATE INDEX idx_facts_entity_type ON facts(build_id, entity_id, fact_type);
CREATE INDEX idx_stats_entity_context ON stats(build_id, entity_id, context);
CREATE INDEX idx_acquisitions_entity ON acquisitions(build_id, entity_id);
CREATE INDEX idx_relations_source ON relations(build_id, source_entity_id);
CREATE INDEX idx_relations_target ON relations(build_id, target_entity_id);
CREATE INDEX idx_chunks_content_type ON chunks(build_id, content_type);
CREATE INDEX idx_chunks_language ON chunks(build_id, language);
CREATE INDEX idx_chunks_is_dlc ON chunks(build_id, is_dlc);
CREATE INDEX idx_chunk_entities_entity ON chunk_entities(build_id, entity_id);
