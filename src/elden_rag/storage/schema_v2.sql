-- P5 schema v2 SQLite projection.  This is a separately rebuilt database;
-- schema v1 builds remain valid inputs for the v1 repository.
PRAGMA foreign_keys = ON;

CREATE TABLE build_manifest (
    build_id TEXT PRIMARY KEY,
    schema_version INTEGER NOT NULL CHECK (schema_version = 2),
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
    is_dlc INTEGER CHECK (is_dlc IN (0, 1)),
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

CREATE TABLE entry_enrichments (
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    kind TEXT NOT NULL CHECK (kind IN ('geography', 'biography', 'reviewed_dialogue', 'dialogue_archive', 'dataset_diff', 'starting_class', 'mechanic')),
    section_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility = 'local_only'),
    PRIMARY KEY (build_id, entity_id, kind)
);

CREATE TABLE character_directory_reviews (
    entity_id TEXT PRIMARY KEY REFERENCES entities(entity_id),
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    classification TEXT NOT NULL CHECK (classification IN (
        'story_actor', 'anonymous_or_type_actor', 'world_object', 'unresolved_placeholder'
    )),
    reason TEXT NOT NULL,
    evidence_ids_json TEXT NOT NULL,
    relation_review TEXT NOT NULL CHECK (relation_review IN ('pending', 'reviewed')),
    relation_review_result TEXT CHECK (relation_review_result IN ('evidenced_subset', 'unknown', 'identity_variant', 'ambiguous_identity', 'not_individual', 'not_character', 'placeholder')),
    relation_review_note TEXT
);

CREATE TABLE character_relation_reviews (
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
    visibility TEXT NOT NULL CHECK (visibility = 'local_only')
);

CREATE INDEX idx_character_relation_source ON character_relation_reviews(build_id, source_entity_id);
CREATE INDEX idx_character_relation_target ON character_relation_reviews(build_id, target_entity_id);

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

-- Canonical P8 facts remain separate from raw Param rows and the RAG index.
CREATE TABLE structured_entities (
    entity_key TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    entity_kind TEXT NOT NULL CHECK (entity_kind IN ('grace', 'map_point', 'region', 'summon')),
    authoritative_id TEXT NOT NULL,
    name_en TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    source_refs_json TEXT NOT NULL,
    content_hash TEXT NOT NULL CHECK (length(content_hash) = 64),
    visibility TEXT NOT NULL CHECK (visibility = 'local_only'),
    UNIQUE (build_id, entity_kind, authoritative_id)
);

CREATE TABLE structured_facts (
    fact_key TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    fact_type TEXT NOT NULL CHECK (fact_type IN ('located_in_region', 'spirit_ash_summons')),
    source_entity_key TEXT NOT NULL,
    target_entity_key TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    source_refs_json TEXT NOT NULL,
    content_hash TEXT NOT NULL CHECK (length(content_hash) = 64),
    visibility TEXT NOT NULL CHECK (visibility = 'local_only'),
    UNIQUE (build_id, fact_type, source_entity_key, target_entity_key)
);

CREATE TABLE structured_issues (
    issue_key TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    issue_kind TEXT NOT NULL,
    table_name TEXT NOT NULL,
    record_id TEXT NOT NULL,
    field_name TEXT NOT NULL,
    referenced_value TEXT,
    detail TEXT NOT NULL,
    UNIQUE (build_id, issue_key)
);

CREATE INDEX idx_structured_entities_kind
ON structured_entities(build_id, entity_kind, authoritative_id);
CREATE INDEX idx_structured_facts_source
ON structured_facts(build_id, source_entity_key, fact_type, target_entity_key);
CREATE INDEX idx_structured_facts_target
ON structured_facts(build_id, target_entity_key, fact_type, source_entity_key);
CREATE INDEX idx_structured_issues_kind
ON structured_issues(build_id, issue_kind, table_name);

-- One row is a complete normalized mechanical projection for an entity and
-- context.  Upgrade rows and infusion mappings are nested in their dedicated
-- JSON layers; no raw Param row is stored.
CREATE TABLE detail_records (
    detail_record_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    detail_kind TEXT NOT NULL CHECK (
        detail_kind IN ('weapon', 'ammo', 'shield', 'armor', 'talisman', 'sorcery', 'incantation', 'boss', 'creature')
    ),
    game_version TEXT NOT NULL,
    context TEXT NOT NULL CHECK (context IN ('shared', 'pve', 'pvp')),
    upgrade_level INTEGER CHECK (upgrade_level IS NULL OR upgrade_level >= 0),
    affinity TEXT,
    base_json TEXT NOT NULL,
    multipliers_json TEXT NOT NULL,
    scaling_json TEXT NOT NULL,
    computed_json TEXT,
    effects_json TEXT NOT NULL,
    source_refs_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility IN ('local_only', 'public_only')),
    record_hash TEXT NOT NULL CHECK (length(record_hash) = 64),
    record_key TEXT NOT NULL UNIQUE,
    UNIQUE (build_id, detail_record_id)
);

-- Recipe aggregates keep product-to-material lookup separate from the edge
-- table.  ``unlock_hint_en`` is deliberately not stored: it is a Paramdex
-- validation hint, never a translated crafting-note fact.
CREATE TABLE recipes (
    recipe_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    output_entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    output_game_id TEXT NOT NULL,
    output_name_zh TEXT,
    output_name_en TEXT,
    output_quantity INTEGER NOT NULL CHECK (output_quantity > 0),
    game_version TEXT NOT NULL,
    unlock_event_flag INTEGER CHECK (unlock_event_flag IS NULL OR unlock_event_flag >= 0),
    unlock_status TEXT NOT NULL CHECK (unlock_status IN ('not_required', 'unmapped', 'mapped')),
    unlock_entity_id TEXT REFERENCES entities(entity_id),
    source_refs_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility IN ('local_only', 'public_only')),
    recipe_hash TEXT NOT NULL CHECK (length(recipe_hash) = 64),
    UNIQUE (build_id, recipe_id),
    CHECK (
        (unlock_event_flag IS NULL AND unlock_status = 'not_required' AND unlock_entity_id IS NULL)
        OR (unlock_event_flag IS NOT NULL AND unlock_status <> 'not_required')
    ),
    CHECK (
        (unlock_status = 'mapped' AND unlock_entity_id IS NOT NULL)
        OR (unlock_status <> 'mapped' AND unlock_entity_id IS NULL)
    )
);

-- One row is one reviewed material -> product edge.  The output quantity and
-- version are denormalized for a stable, self-contained reverse lookup while
-- the recipe FK keeps it mirrored with the aggregate row.
CREATE TABLE recipe_ingredients (
    relation_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    recipe_id TEXT NOT NULL REFERENCES recipes(recipe_id),
    source_entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    target_entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    relation_type TEXT NOT NULL CHECK (relation_type = 'crafts_into'),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    output_quantity INTEGER NOT NULL CHECK (output_quantity > 0),
    game_version TEXT NOT NULL,
    unlock_event_flag INTEGER CHECK (unlock_event_flag IS NULL OR unlock_event_flag >= 0),
    source_refs_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility IN ('local_only', 'public_only')),
    edge_hash TEXT NOT NULL CHECK (length(edge_hash) = 64),
    UNIQUE (build_id, relation_id),
    UNIQUE (build_id, recipe_id, source_entity_id)
);

-- Questline records are an additive, bounded detail projection.  Nested
-- typed fields stay JSON so the public response can preserve the P3 evidence
-- contract without copying source text; endpoint tables keep the navigable
-- graph foreign-keyed and indexed.
CREATE TABLE questlines (
    quest_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    name_zh TEXT,
    name_en TEXT,
    character_names_json TEXT NOT NULL,
    character_entity_ids_json TEXT NOT NULL,
    scope TEXT NOT NULL CHECK (scope IN ('base_game', 'dlc')),
    source_refs_json TEXT NOT NULL,
    field_evidence_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility IN ('local_only', 'public_only')),
    UNIQUE (build_id, quest_id)
);

CREATE TABLE questline_characters (
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    quest_id TEXT NOT NULL REFERENCES questlines(quest_id),
    character_entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    display_order INTEGER NOT NULL CHECK (display_order >= 0),
    visibility TEXT NOT NULL CHECK (visibility IN ('local_only', 'public_only')),
    PRIMARY KEY (build_id, quest_id, character_entity_id)
);

CREATE TABLE quest_stages (
    stage_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    quest_id TEXT NOT NULL REFERENCES questlines(quest_id),
    display_order INTEGER NOT NULL CHECK (display_order >= 0),
    title_zh TEXT,
    title_en TEXT,
    recap_zh TEXT,
    recap_en TEXT,
    next_zh TEXT,
    next_en TEXT,
    hint_zh TEXT,
    hint_en TEXT,
    warning_zh TEXT,
    warning_en TEXT,
    conditions_json TEXT NOT NULL,
    state_changes_json TEXT NOT NULL,
    location_names_json TEXT NOT NULL,
    location_entity_ids_json TEXT NOT NULL,
    rewards_json TEXT NOT NULL,
    script_verification_status TEXT NOT NULL CHECK (
        script_verification_status IN ('unverified', 'partial', 'verified', 'conflicted')
    ),
    source_refs_json TEXT NOT NULL,
    field_evidence_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility IN ('local_only', 'public_only')),
    UNIQUE (build_id, stage_id),
    UNIQUE (build_id, quest_id, display_order)
);

CREATE TABLE quest_transitions (
    transition_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    quest_id TEXT NOT NULL REFERENCES questlines(quest_id),
    from_stage_id TEXT NOT NULL REFERENCES quest_stages(stage_id),
    to_stage_id TEXT REFERENCES quest_stages(stage_id),
    transition_type TEXT NOT NULL CHECK (
        transition_type IN ('normal', 'optional', 'exclusive', 'failure', 'terminal')
    ),
    condition_ids_json TEXT NOT NULL,
    branch_group TEXT,
    label_zh TEXT,
    label_en TEXT,
    source_refs_json TEXT NOT NULL,
    field_evidence_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility IN ('local_only', 'public_only')),
    UNIQUE (build_id, transition_id)
);

-- Optional reviewed spans; original quest text and existing columns stay intact.
CREATE TABLE quest_mentions (
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    stage_id TEXT NOT NULL REFERENCES quest_stages(stage_id),
    field_path TEXT NOT NULL,
    start INTEGER NOT NULL CHECK (start >= 0),
    end INTEGER NOT NULL CHECK (end > start),
    payload_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility IN ('local_only', 'public_only')),
    PRIMARY KEY (build_id, stage_id, field_path, start)
);

CREATE TABLE quest_dialogue_links (
    dialogue_link_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    stage_id TEXT NOT NULL REFERENCES quest_stages(stage_id),
    document_id TEXT NOT NULL,
    speaker_entity_id TEXT REFERENCES entities(entity_id),
    speaker_attribution TEXT NOT NULL CHECK (
        speaker_attribution IN ('script', 'manual_review', 'unknown')
    ),
    source_refs_json TEXT NOT NULL,
    field_evidence_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility IN ('local_only', 'public_only')),
    UNIQUE (build_id, dialogue_link_id)
);

CREATE INDEX idx_questline_characters_entity
ON questline_characters(build_id, character_entity_id, quest_id);
CREATE INDEX idx_questlines_scope
ON questlines(build_id, scope, quest_id);
CREATE INDEX idx_quest_stages_quest_order
ON quest_stages(build_id, quest_id, display_order, stage_id);
CREATE INDEX idx_quest_transitions_from
ON quest_transitions(build_id, quest_id, from_stage_id, transition_type, transition_id);
CREATE INDEX idx_quest_transitions_to
ON quest_transitions(build_id, quest_id, to_stage_id, transition_id);
CREATE INDEX idx_quest_dialogue_stage
ON quest_dialogue_links(build_id, stage_id, dialogue_link_id);

-- Search-only quest projection.  This table intentionally contains only
-- readable, bounded text and release-safe source labels.  Internal flags,
-- script paths, evidence paths and full dialogue are never copied here.
CREATE TABLE quest_search_documents (
    search_doc_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    quest_id TEXT NOT NULL REFERENCES questlines(quest_id),
    stage_id TEXT REFERENCES quest_stages(stage_id),
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    scope TEXT NOT NULL CHECK (scope IN ('base_game', 'dlc')),
    text_zh TEXT NOT NULL,
    text_en TEXT NOT NULL,
    search_text TEXT NOT NULL,
    projection_fields_json TEXT NOT NULL,
    evidence_levels_json TEXT NOT NULL,
    source_labels_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility IN ('local_only', 'public_only')),
    UNIQUE (build_id, quest_id, stage_id, entity_id)
);

CREATE INDEX idx_quest_search_entity
ON quest_search_documents(build_id, entity_id, quest_id, stage_id);
CREATE INDEX idx_quest_search_scope
ON quest_search_documents(build_id, scope, visibility, quest_id, stage_id);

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
CREATE INDEX idx_detail_records_entity ON detail_records(build_id, entity_id);
CREATE INDEX idx_detail_records_context ON detail_records(build_id, entity_id, game_version, context);
CREATE INDEX idx_recipes_output ON recipes(build_id, output_entity_id, game_version, recipe_id);
CREATE INDEX idx_recipe_ingredients_source ON recipe_ingredients(build_id, source_entity_id, game_version, recipe_id);
CREATE INDEX idx_recipe_ingredients_target ON recipe_ingredients(build_id, target_entity_id, game_version, recipe_id);
CREATE INDEX idx_recipe_ingredients_recipe ON recipe_ingredients(build_id, recipe_id, relation_id);
