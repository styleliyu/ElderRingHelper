PRAGMA foreign_keys = ON;
PRAGMA user_version = 1;

CREATE TABLE releases (
    id TEXT PRIMARY KEY NOT NULL,
    game TEXT NOT NULL,
    dataset TEXT NOT NULL,
    version TEXT NOT NULL,
    scope TEXT NOT NULL CHECK(scope IN ('snapshot','overlay','excerpt')),
    baseline TEXT REFERENCES releases(id),
    rag_hash TEXT CHECK(length(rag_hash)=64),
    detail_hash TEXT CHECK(length(detail_hash)=64),
    CHECK((rag_hash IS NULL)=(detail_hash IS NULL)),
    CHECK(scope <> 'overlay' OR baseline IS NOT NULL),
    UNIQUE(game,dataset,version)
) STRICT;

CREATE TABLE sources (
    release TEXT NOT NULL REFERENCES releases(id),
    digest TEXT NOT NULL,
    metadata TEXT NOT NULL CHECK(json_valid(metadata)),
    PRIMARY KEY(release,digest)
) STRICT;

CREATE TABLE evidence (
    release TEXT NOT NULL REFERENCES releases(id),
    id TEXT NOT NULL,
    PRIMARY KEY(release,id)
) STRICT;

CREATE TABLE evidence_sources (
    release TEXT NOT NULL,
    bundle TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY(release,bundle,source),
    FOREIGN KEY(release,bundle) REFERENCES evidence,
    FOREIGN KEY(release,source) REFERENCES sources
) STRICT;

CREATE TABLE entities (
    release TEXT NOT NULL REFERENCES releases(id),
    id TEXT NOT NULL,
    kind TEXT NOT NULL,
    subtype TEXT NOT NULL,
    game_id TEXT,
    identity_id TEXT,
    form TEXT,
    primary_flag INTEGER NOT NULL CHECK(primary_flag IN (0,1)),
    dlc INTEGER CHECK(dlc IN (0,1)),
    description TEXT,
    verification TEXT NOT NULL,
    proof TEXT NOT NULL,
    FOREIGN KEY(release,proof) REFERENCES evidence,
    PRIMARY KEY(release,id)
) STRICT;
CREATE INDEX identity_members ON entities(release,identity_id);
CREATE VIEW ambiguous_primaries AS
SELECT release,identity_id,count(*) members,sum(primary_flag) primaries FROM entities
WHERE identity_id IS NOT NULL GROUP BY release,identity_id HAVING sum(primary_flag)<>1;

CREATE TABLE names (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    role TEXT NOT NULL,
    language TEXT NOT NULL,
    value TEXT NOT NULL,
    normalized TEXT NOT NULL,
    PRIMARY KEY(release,entity,role,language,normalized),
    FOREIGN KEY(release,entity) REFERENCES entities
) STRICT;
CREATE INDEX name_lookup ON names(release,normalized);

CREATE TABLE correspondences (
    target_release TEXT NOT NULL,
    target TEXT NOT NULL,
    base_release TEXT NOT NULL,
    original TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('candidate','matched','removed')),
    proof TEXT NOT NULL,
    PRIMARY KEY(target_release,target,base_release,original),
    FOREIGN KEY(target_release,target) REFERENCES entities,
    FOREIGN KEY(base_release,original) REFERENCES entities,
    FOREIGN KEY(target_release,proof) REFERENCES evidence,
    CHECK(target_release<>base_release)
) STRICT;
CREATE INDEX reverse_map ON correspondences(base_release,original,target_release,target);
CREATE TRIGGER exact_baseline BEFORE INSERT ON correspondences
WHEN NEW.status <> 'candidate' AND NEW.base_release IS NOT
    (SELECT baseline FROM releases WHERE id=NEW.target_release)
BEGIN SELECT RAISE(ABORT,'incorrect release baseline'); END;

CREATE TABLE legacy_comparisons (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    peer_release TEXT NOT NULL,
    peer TEXT,
    reported_status TEXT NOT NULL,
    dimensions TEXT NOT NULL CHECK(json_valid(dimensions)),
    differences TEXT NOT NULL CHECK(json_valid(differences)),
    coverage TEXT NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release,entity,peer_release),
    FOREIGN KEY(release,entity) REFERENCES entities,
    FOREIGN KEY(release,proof) REFERENCES evidence,
    FOREIGN KEY(peer_release,peer) REFERENCES entities,
    FOREIGN KEY(peer_release) REFERENCES releases(id)
) STRICT;

CREATE TABLE asset_files (
    release TEXT NOT NULL,
    asset TEXT NOT NULL,
    rendition TEXT NOT NULL,
    sha256 TEXT NOT NULL CHECK(length(sha256)=64),
    width INTEGER NOT NULL CHECK(width>0),
    height INTEGER NOT NULL CHECK(height>0),
    alpha INTEGER NOT NULL CHECK(alpha IN (0,1)),
    proof TEXT NOT NULL,
    PRIMARY KEY(release,asset,rendition),
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE TABLE icon_links (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    asset TEXT NOT NULL,
    rendition TEXT NOT NULL,
    PRIMARY KEY(release,entity,asset,rendition),
    FOREIGN KEY(release,asset,rendition) REFERENCES asset_files,
    FOREIGN KEY(release,entity) REFERENCES entities
) STRICT;

CREATE TABLE standalone_decisions (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('new','unknown')),
    proof TEXT,
    PRIMARY KEY(release,entity),
    FOREIGN KEY(release,entity) REFERENCES entities,
    FOREIGN KEY(release,proof) REFERENCES evidence,
    CHECK(status='unknown' OR proof IS NOT NULL)
) STRICT;
CREATE TRIGGER standalone_exclusion BEFORE INSERT ON standalone_decisions
WHEN EXISTS(SELECT 1 FROM correspondences WHERE target_release=NEW.release AND target=NEW.entity AND status<>'candidate')
BEGIN SELECT RAISE(ABORT,'conflicting identity'); END;
CREATE TRIGGER linked_exclusion BEFORE INSERT ON correspondences
WHEN NEW.status<>'candidate' AND EXISTS(SELECT 1 FROM standalone_decisions WHERE release=NEW.target_release AND entity=NEW.target)
BEGIN SELECT RAISE(ABORT,'conflicting identity'); END;

CREATE TABLE configurations (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    version TEXT NOT NULL,
    context TEXT NOT NULL CHECK(context IN ('shared','pve','pvp')),
    form TEXT,
    affinity TEXT,
    level INTEGER CHECK(level>=0),
    id TEXT NOT NULL,
    weight REAL CHECK(weight>=0),
    fp_cost REAL CHECK(fp_cost>=0),
    stamina_cost REAL CHECK(stamina_cost>=0),
    proof TEXT NOT NULL,
    PRIMARY KEY(release,id),
    FOREIGN KEY(release,entity) REFERENCES entities,
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE UNIQUE INDEX configuration_key ON configurations(
    release,entity,version,context,coalesce(form,''),coalesce(affinity,''),coalesce(level,-1)
);
CREATE TABLE measurements (
    release TEXT NOT NULL,
    configuration TEXT NOT NULL,
    category TEXT NOT NULL,
    attribute TEXT NOT NULL,
    magnitude REAL NOT NULL,
    unit TEXT NOT NULL,
    PRIMARY KEY(release,configuration,category,attribute),
    FOREIGN KEY(release,configuration) REFERENCES configurations
) STRICT;
CREATE INDEX compare_attributes ON measurements(release,category,attribute,magnitude,configuration);
CREATE TABLE mechanics (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    version TEXT NOT NULL,
    context TEXT NOT NULL CHECK(context IN ('shared','pve','pvp')),
    level INTEGER CHECK(level>=0),
    affinity TEXT,
    kind TEXT NOT NULL,
    id TEXT NOT NULL,
    base TEXT NOT NULL CHECK(json_valid(base)),
    multipliers TEXT NOT NULL CHECK(json_valid(multipliers)),
    scaling TEXT NOT NULL CHECK(json_valid(scaling)),
    computed TEXT CHECK(computed IS NULL OR json_valid(computed)),
    effects TEXT NOT NULL CHECK(json_valid(effects)),
    proof TEXT NOT NULL,
    PRIMARY KEY(release,id),
    FOREIGN KEY(release,entity) REFERENCES entities,
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE UNIQUE INDEX mechanical_key ON mechanics(
    release,entity,version,context,kind,coalesce(affinity,''),coalesce(level,-1)
);

CREATE TABLE defaults (
    release TEXT NOT NULL,
    weapon TEXT NOT NULL,
    skill TEXT NOT NULL,
    replaceable INTEGER NOT NULL CHECK(replaceable IN (0,1)),
    proof TEXT NOT NULL,
    PRIMARY KEY(release,weapon),
    FOREIGN KEY(release,weapon) REFERENCES entities,
    FOREIGN KEY(release,skill) REFERENCES entities,
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE TABLE ashes (
    release TEXT NOT NULL,
    ash TEXT NOT NULL,
    skill TEXT NOT NULL,
    PRIMARY KEY(release,ash),
    FOREIGN KEY(release,ash) REFERENCES entities,
    FOREIGN KEY(release,skill) REFERENCES entities
) STRICT;
CREATE TABLE compatible_ashes (
    release TEXT NOT NULL,
    weapon TEXT NOT NULL,
    ash TEXT NOT NULL,
    category TEXT NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release,weapon,ash),
    FOREIGN KEY(release,weapon) REFERENCES defaults,
    FOREIGN KEY(release,ash) REFERENCES ashes,
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE TRIGGER check_slot BEFORE INSERT ON compatible_ashes
WHEN (SELECT replaceable FROM defaults WHERE release=NEW.release AND weapon=NEW.weapon) IS NOT 1
BEGIN SELECT RAISE(ABORT,'default skill is not replaceable'); END;
CREATE VIEW available_skills AS
SELECT c.release,c.weapon,c.ash,a.skill,c.category,c.proof FROM compatible_ashes c JOIN ashes a USING(release,ash);

CREATE TABLE routes (
    release TEXT NOT NULL,
    id TEXT NOT NULL,
    entity TEXT NOT NULL,
    method TEXT NOT NULL,
    provider TEXT,
    region TEXT,
    location TEXT,
    earliest TEXT,
    repeatable INTEGER CHECK(repeatable IN (0,1)),
    param_row TEXT NOT NULL,
    flag TEXT,
    record TEXT NOT NULL,
    tags TEXT NOT NULL CHECK(json_valid(tags)),
    verification TEXT NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release,id),
    FOREIGN KEY(release,entity) REFERENCES entities,
    FOREIGN KEY(release,provider) REFERENCES entities,
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE INDEX routes_by_target ON routes(release,entity,method);
CREATE TABLE conditions (
    release TEXT NOT NULL,
    route TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('requirements','prerequisites')),
    position INTEGER NOT NULL CHECK(position>=0),
    entity TEXT,
    quantity INTEGER CHECK(quantity>=0),
    currency TEXT,
    output_quantity INTEGER CHECK(output_quantity>0),
    mapping_status TEXT,
    summary_zh TEXT,
    evidence_id TEXT,
    recipe_id TEXT,
    document_id TEXT,
    PRIMARY KEY(release,route,kind,position),
    FOREIGN KEY(release,route) REFERENCES routes,
    FOREIGN KEY(release,entity) REFERENCES entities
) STRICT;
CREATE INDEX condition_target ON conditions(release,entity,route);

CREATE TABLE resolved_fields (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    slot TEXT NOT NULL CHECK(json_valid(slot)),
    state TEXT NOT NULL CHECK(state IN ('known','unknown','uncollected','na','absent')),
    value TEXT CHECK(value IS NULL OR json_valid(value)),
    source_release TEXT NOT NULL,
    source_entity TEXT NOT NULL,
    proof TEXT NOT NULL,
    inheritance_proof TEXT,
    PRIMARY KEY(release,entity,slot),
    FOREIGN KEY(release,entity) REFERENCES entities,
    FOREIGN KEY(source_release,source_entity) REFERENCES entities,
    FOREIGN KEY(source_release,proof) REFERENCES evidence,
    FOREIGN KEY(release,inheritance_proof) REFERENCES evidence,
    CHECK((state='known')=(value IS NOT NULL)),
    CHECK((release=source_release AND entity=source_entity)=(inheritance_proof IS NULL))
) STRICT;

CREATE TABLE quests (
    release TEXT NOT NULL,
    id TEXT NOT NULL,
    name_zh TEXT,
    name_en TEXT,
    scope TEXT NOT NULL,
    characters TEXT NOT NULL CHECK(json_valid(characters)),
    proof TEXT NOT NULL,
    field_evidence TEXT NOT NULL CHECK(json_valid(field_evidence)),
    PRIMARY KEY(release,id),
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE TABLE quest_members (
    release TEXT NOT NULL,
    quest TEXT NOT NULL,
    actor TEXT NOT NULL,
    position INTEGER NOT NULL,
    PRIMARY KEY(release,quest,actor),
    FOREIGN KEY(release,quest) REFERENCES quests,
    FOREIGN KEY(release,actor) REFERENCES entities
) STRICT;
CREATE TABLE stages (
    release TEXT NOT NULL,
    quest TEXT NOT NULL,
    id TEXT NOT NULL,
    position INTEGER NOT NULL CHECK(position>=0),
    title_zh TEXT, title_en TEXT,
    recap_zh TEXT, recap_en TEXT,
    next_zh TEXT, next_en TEXT,
    hint_zh TEXT, hint_en TEXT,
    warning_zh TEXT, warning_en TEXT,
    verification TEXT NOT NULL CHECK(verification IN ('unverified','partial','verified','conflicted')),
    locations TEXT NOT NULL CHECK(json_valid(locations)),
    conditions TEXT NOT NULL CHECK(json_valid(conditions)),
    changes TEXT NOT NULL CHECK(json_valid(changes)),
    field_evidence TEXT NOT NULL CHECK(json_valid(field_evidence)),
    proof TEXT NOT NULL,
    PRIMARY KEY(release,quest,id),
    UNIQUE(release,quest,position),
    FOREIGN KEY(release,quest) REFERENCES quests,
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE TABLE stage_locations (
    release TEXT NOT NULL, quest TEXT NOT NULL, stage TEXT NOT NULL, entity TEXT NOT NULL,
    PRIMARY KEY(release,quest,stage,entity),
    FOREIGN KEY(release,quest,stage) REFERENCES stages,
    FOREIGN KEY(release,entity) REFERENCES entities
) STRICT;
CREATE TABLE rewards (
    release TEXT NOT NULL, quest TEXT NOT NULL, stage TEXT NOT NULL, id TEXT NOT NULL,
    entity TEXT, name_zh TEXT, name_en TEXT, amount INTEGER CHECK(amount>0),
    status TEXT NOT NULL CHECK(status IN ('mapped','ambiguous','unmapped')),
    field_evidence TEXT NOT NULL CHECK(json_valid(field_evidence)),
    PRIMARY KEY(release,quest,stage,id),
    CHECK((status='mapped')=(entity IS NOT NULL)),
    FOREIGN KEY(release,quest,stage) REFERENCES stages,
    FOREIGN KEY(release,entity) REFERENCES entities
) STRICT;
CREATE INDEX rewards_by_item ON rewards(release,entity);
CREATE TABLE transitions (
    release TEXT NOT NULL, quest TEXT NOT NULL, id TEXT NOT NULL,
    origin TEXT NOT NULL, destination TEXT,
    kind TEXT NOT NULL CHECK(kind IN ('normal','optional','exclusive','failure','terminal')),
    branch TEXT, label_zh TEXT, label_en TEXT,
    conditions TEXT NOT NULL CHECK(json_valid(conditions)),
    field_evidence TEXT NOT NULL CHECK(json_valid(field_evidence)),
    proof TEXT NOT NULL,
    PRIMARY KEY(release,quest,id),
    FOREIGN KEY(release,quest,origin) REFERENCES stages,
    FOREIGN KEY(release,quest,destination) REFERENCES stages,
    FOREIGN KEY(release,proof) REFERENCES evidence,
    CHECK((kind='terminal')=(destination IS NULL)),
    CHECK(kind<>'exclusive' OR length(coalesce(branch,''))>0)
) STRICT;
CREATE INDEX transitions_from ON transitions(release,quest,origin);
CREATE INDEX transitions_to ON transitions(release,quest,destination);

CREATE VIEW field_comparisons AS
WITH slots AS (
    SELECT c.target_release,c.target,c.base_release,c.original,f.slot
    FROM correspondences c JOIN resolved_fields f ON (f.release,f.entity)=(c.target_release,c.target)
    WHERE c.status='matched'
    UNION
    SELECT c.target_release,c.target,c.base_release,c.original,f.slot
    FROM correspondences c JOIN resolved_fields f ON (f.release,f.entity)=(c.base_release,c.original)
    WHERE c.status='matched'
)
SELECT s.*,b.state AS original_state,b.value AS original_value,b.proof AS original_proof,
       m.state AS target_state,m.value AS target_value,m.proof AS target_proof,m.inheritance_proof,
       CASE WHEN b.state IS NULL OR m.state IS NULL THEN 'uncompared'
            WHEN b.state NOT IN ('known','absent') OR m.state NOT IN ('known','absent') THEN 'uncompared'
            WHEN b.state<>m.state OR b.value IS NOT m.value THEN 'modified'
            WHEN m.inheritance_proof IS NOT NULL THEN 'inherited'
            ELSE 'equal' END AS comparison
FROM slots s
LEFT JOIN resolved_fields b ON (b.release,b.entity,b.slot)=(s.base_release,s.original,s.slot)
LEFT JOIN resolved_fields m ON (m.release,m.entity,m.slot)=(s.target_release,s.target,s.slot);

CREATE TABLE auxiliary_entities (
    release TEXT NOT NULL, id TEXT NOT NULL, kind TEXT NOT NULL, authoritative_id TEXT NOT NULL,
    name_en TEXT NOT NULL, payload TEXT NOT NULL CHECK(json_valid(payload)), proof TEXT NOT NULL,
    PRIMARY KEY(release,id), UNIQUE(release,kind,authoritative_id),
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE TABLE auxiliary_facts (
    release TEXT NOT NULL, id TEXT NOT NULL, kind TEXT NOT NULL,
    source_entity TEXT, source_auxiliary TEXT, target TEXT NOT NULL,
    payload TEXT NOT NULL CHECK(json_valid(payload)), proof TEXT NOT NULL,
    PRIMARY KEY(release,id),
    CHECK((source_entity IS NULL)<>(source_auxiliary IS NULL)),
    FOREIGN KEY(release,source_entity) REFERENCES entities,
    FOREIGN KEY(release,source_auxiliary) REFERENCES auxiliary_entities,
    FOREIGN KEY(release,target) REFERENCES auxiliary_entities,
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE TABLE import_issues (
    release TEXT NOT NULL REFERENCES releases(id), id TEXT NOT NULL, kind TEXT NOT NULL,
    source_table TEXT NOT NULL, record TEXT NOT NULL, field TEXT NOT NULL, value TEXT, detail TEXT NOT NULL,
    PRIMARY KEY(release,id)
) STRICT;
CREATE TABLE crafts (
    release TEXT NOT NULL, id TEXT NOT NULL, product TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>0),
    version TEXT NOT NULL, unlock_flag INTEGER, unlock_status TEXT NOT NULL, unlock_item TEXT, proof TEXT NOT NULL,
    PRIMARY KEY(release,id),
    FOREIGN KEY(release,product) REFERENCES entities,
    FOREIGN KEY(release,unlock_item) REFERENCES entities,
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE TABLE ingredients (
    release TEXT NOT NULL, recipe TEXT NOT NULL, material TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>0),
    proof TEXT NOT NULL, PRIMARY KEY(release,recipe,material),
    FOREIGN KEY(release,recipe) REFERENCES crafts,
    FOREIGN KEY(release,material) REFERENCES entities,
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE TABLE drops (
    release TEXT NOT NULL, creature TEXT NOT NULL, item TEXT NOT NULL,
    npc_rows TEXT NOT NULL CHECK(json_valid(npc_rows)), lots TEXT NOT NULL CHECK(json_valid(lots)),
    proof TEXT NOT NULL, PRIMARY KEY(release,creature,item),
    FOREIGN KEY(release,creature) REFERENCES entities,
    FOREIGN KEY(release,item) REFERENCES entities,
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE TABLE classes (
    release TEXT NOT NULL, entity TEXT NOT NULL, level INTEGER, stats TEXT NOT NULL CHECK(json_valid(stats)),
    extras TEXT NOT NULL CHECK(json_valid(extras)), proof TEXT NOT NULL,
    PRIMARY KEY(release,entity),
    FOREIGN KEY(release,entity) REFERENCES entities,
    FOREIGN KEY(release,proof) REFERENCES evidence
) STRICT;
CREATE TABLE starting_items (
    release TEXT NOT NULL, class TEXT NOT NULL, category TEXT NOT NULL, position INTEGER NOT NULL,
    slot TEXT, slot_label TEXT, name TEXT NOT NULL, item TEXT, quantity INTEGER CHECK(quantity>0),
    PRIMARY KEY(release,class,category,position),
    FOREIGN KEY(release,class) REFERENCES classes,
    FOREIGN KEY(release,item) REFERENCES entities
) STRICT;
CREATE INDEX starting_items_by_target ON starting_items(release,item);
CREATE VIEW item_origins AS
SELECT release,product AS item,'craft' AS kind,id AS origin,proof FROM crafts
UNION ALL SELECT release,item,'possible_drop',creature,proof FROM drops
UNION ALL SELECT i.release,i.item,i.category,i.class,c.proof FROM starting_items i
JOIN classes c ON c.release=i.release AND c.entity=i.class WHERE i.item IS NOT NULL
UNION ALL SELECT release,entity,'acquisition',id,proof FROM routes
UNION ALL SELECT r.release,r.entity,'quest_reward',r.stage,s.proof FROM rewards r JOIN stages s
ON (s.release,s.quest,s.id)=(r.release,r.quest,r.stage) WHERE r.entity IS NOT NULL;
