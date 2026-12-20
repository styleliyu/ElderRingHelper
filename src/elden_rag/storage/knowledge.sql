PRAGMA foreign_keys = ON;
PRAGMA user_version = 1;

CREATE TABLE releases (
    id TEXT PRIMARY KEY NOT NULL,
    game TEXT NOT NULL,
    dataset TEXT NOT NULL,
    version TEXT NOT NULL,
    scope TEXT NOT NULL CHECK(scope IN ('snapshot','overlay','excerpt')),
    baseline TEXT REFERENCES releases(id),
    rag_hash TEXT NOT NULL,
    detail_hash TEXT NOT NULL,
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
