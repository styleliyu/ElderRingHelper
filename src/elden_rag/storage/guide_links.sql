CREATE TABLE guide_links (
    {owner} TEXT NOT NULL,
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN {kinds}),
    evidence_id TEXT NOT NULL,
    evidence_zh TEXT NOT NULL CHECK (length(trim(evidence_zh)) > 0),
    evidence_en TEXT NOT NULL CHECK (length(trim(evidence_en)) > 0),
    qualifier_zh TEXT,
    qualifier_en TEXT,
    PRIMARY KEY ({owner}, source_id, kind, target_id),
    FOREIGN KEY ({owner}, source_id) REFERENCES entities({owner}, {entity}) DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY ({owner}, target_id) REFERENCES entities({owner}, {entity}) DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY ({owner}, evidence_id) REFERENCES entities({owner}, {entity}) DEFERRABLE INITIALLY DEFERRED,
    CHECK (source_id <> target_id AND evidence_id IN (source_id, target_id)),
    CHECK ((qualifier_zh IS NULL) = (qualifier_en IS NULL)),
    CHECK (length(trim(qualifier_zh)) > 0 AND length(trim(qualifier_en)) > 0)
) STRICT;
