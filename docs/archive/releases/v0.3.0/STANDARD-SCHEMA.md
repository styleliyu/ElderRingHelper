# v0.3.0 标准库物理字段字典

从 [knowledge.sql](../../../../src/elden_rag/storage/knowledge.sql) 在内存中建库后读取。字段后的 ! 表示非空。按顺序列出复合键，外键的目标列省略时对应目标主键。表达式索引和触发器单列，业务含义见[接入说明](../../../plans/STANDARD-STORE.md)。

| 表 | 列 | 主键 | 外键 |
|---|---|---|---|
| ashes | release TEXT!, ash TEXT!, skill TEXT! | release, ash | (release, skill) → entities<br>(release, ash) → entities |
| asset_files | release TEXT!, asset TEXT!, rendition TEXT!, sha256 TEXT!, width INTEGER!, height INTEGER!, alpha INTEGER!, proof TEXT! | release, asset, rendition | (release, proof) → evidence |
| auxiliary_entities | release TEXT!, id TEXT!, kind TEXT!, authoritative_id TEXT!, name_en TEXT!, payload TEXT!, proof TEXT! | release, id | (release, proof) → evidence |
| auxiliary_facts | release TEXT!, id TEXT!, kind TEXT!, source_entity TEXT, source_auxiliary TEXT, target TEXT!, payload TEXT!, proof TEXT! | release, id | (release, proof) → evidence<br>(release, target) → auxiliary_entities<br>(release, source_auxiliary) → auxiliary_entities<br>(release, source_entity) → entities |
| classes | release TEXT!, entity TEXT!, level INTEGER, stats TEXT!, extras TEXT!, proof TEXT! | release, entity | (release, proof) → evidence<br>(release, entity) → entities |
| compatible_ashes | release TEXT!, weapon TEXT!, ash TEXT!, category TEXT!, proof TEXT! | release, weapon, ash | (release, proof) → evidence<br>(release, ash) → ashes<br>(release, weapon) → defaults |
| conditions | release TEXT!, route TEXT!, kind TEXT!, position INTEGER!, entity TEXT, quantity INTEGER, currency TEXT, output_quantity INTEGER, mapping_status TEXT, summary_zh TEXT, evidence_id TEXT, recipe_id TEXT, document_id TEXT | release, route, kind, position | (release, entity) → entities<br>(release, route) → routes |
| configurations | release TEXT!, entity TEXT!, version TEXT!, context TEXT!, form TEXT, affinity TEXT, level INTEGER, id TEXT!, weight REAL, fp_cost REAL, stamina_cost REAL, proof TEXT! | release, id | (release, proof) → evidence<br>(release, entity) → entities |
| correspondences | target_release TEXT!, target TEXT!, base_release TEXT!, original TEXT!, status TEXT!, proof TEXT! | target_release, target, base_release, original | (target_release, proof) → evidence<br>(base_release, original) → entities<br>(target_release, target) → entities |
| crafts | release TEXT!, id TEXT!, product TEXT!, amount INTEGER!, version TEXT!, unlock_flag INTEGER, unlock_status TEXT!, unlock_item TEXT, proof TEXT! | release, id | (release, proof) → evidence<br>(release, unlock_item) → entities<br>(release, product) → entities |
| defaults | release TEXT!, weapon TEXT!, skill TEXT!, replaceable INTEGER!, proof TEXT! | release, weapon | (release, proof) → evidence<br>(release, skill) → entities<br>(release, weapon) → entities |
| drops | release TEXT!, creature TEXT!, item TEXT!, npc_rows TEXT!, lots TEXT!, proof TEXT! | release, creature, item | (release, proof) → evidence<br>(release, item) → entities<br>(release, creature) → entities |
| entities | release TEXT!, id TEXT!, kind TEXT!, subtype TEXT!, game_id TEXT, identity_id TEXT, form TEXT, primary_flag INTEGER!, dlc INTEGER, description TEXT, verification TEXT!, proof TEXT! | release, id | (release, proof) → evidence<br>(release) → releases |
| evidence | release TEXT!, id TEXT! | release, id | (release) → releases |
| evidence_sources | release TEXT!, bundle TEXT!, source TEXT! | release, bundle, source | (release, source) → sources<br>(release, bundle) → evidence |
| icon_links | release TEXT!, entity TEXT!, asset TEXT!, rendition TEXT! | release, entity, asset, rendition | (release, entity) → entities<br>(release, asset, rendition) → asset_files |
| import_issues | release TEXT!, id TEXT!, kind TEXT!, source_table TEXT!, record TEXT!, field TEXT!, value TEXT, detail TEXT! | release, id | (release) → releases |
| ingredients | release TEXT!, recipe TEXT!, material TEXT!, quantity INTEGER!, proof TEXT! | release, recipe, material | (release, proof) → evidence<br>(release, material) → entities<br>(release, recipe) → crafts |
| legacy_comparisons | release TEXT!, entity TEXT!, peer_release TEXT!, peer TEXT, reported_status TEXT!, dimensions TEXT!, differences TEXT!, coverage TEXT!, proof TEXT! | release, entity, peer_release | (peer_release) → releases<br>(peer_release, peer) → entities<br>(release, proof) → evidence<br>(release, entity) → entities |
| measurements | release TEXT!, configuration TEXT!, category TEXT!, attribute TEXT!, magnitude REAL!, unit TEXT! | release, configuration, category, attribute | (release, configuration) → configurations |
| mechanics | release TEXT!, entity TEXT!, version TEXT!, context TEXT!, level INTEGER, affinity TEXT, kind TEXT!, id TEXT!, base TEXT!, multipliers TEXT!, scaling TEXT!, computed TEXT, effects TEXT!, proof TEXT! | release, id | (release, proof) → evidence<br>(release, entity) → entities |
| names | release TEXT!, entity TEXT!, role TEXT!, language TEXT!, value TEXT!, normalized TEXT! | release, entity, role, language, normalized | (release, entity) → entities |
| quest_members | release TEXT!, quest TEXT!, actor TEXT!, position INTEGER! | release, quest, actor | (release, actor) → entities<br>(release, quest) → quests |
| quests | release TEXT!, id TEXT!, name_zh TEXT, name_en TEXT, scope TEXT!, characters TEXT!, proof TEXT!, field_evidence TEXT! | release, id | (release, proof) → evidence |
| releases | id TEXT!, game TEXT!, dataset TEXT!, version TEXT!, scope TEXT!, baseline TEXT, rag_hash TEXT, detail_hash TEXT | id | (baseline) → releases |
| resolved_fields | release TEXT!, entity TEXT!, slot TEXT!, state TEXT!, value TEXT, source_release TEXT!, source_entity TEXT!, proof TEXT!, inheritance_proof TEXT | release, entity, slot | (release, inheritance_proof) → evidence<br>(source_release, proof) → evidence<br>(source_release, source_entity) → entities<br>(release, entity) → entities |
| rewards | release TEXT!, quest TEXT!, stage TEXT!, id TEXT!, entity TEXT, name_zh TEXT, name_en TEXT, amount INTEGER, status TEXT!, field_evidence TEXT! | release, quest, stage, id | (release, entity) → entities<br>(release, quest, stage) → stages |
| routes | release TEXT!, id TEXT!, entity TEXT!, method TEXT!, provider TEXT, region TEXT, location TEXT, earliest TEXT, repeatable INTEGER, param_row TEXT!, flag TEXT, record TEXT!, tags TEXT!, verification TEXT!, proof TEXT! | release, id | (release, proof) → evidence<br>(release, provider) → entities<br>(release, entity) → entities |
| sources | release TEXT!, digest TEXT!, metadata TEXT! | release, digest | (release) → releases |
| stage_locations | release TEXT!, quest TEXT!, stage TEXT!, entity TEXT! | release, quest, stage, entity | (release, entity) → entities<br>(release, quest, stage) → stages |
| stages | release TEXT!, quest TEXT!, id TEXT!, position INTEGER!, title_zh TEXT, title_en TEXT, recap_zh TEXT, recap_en TEXT, next_zh TEXT, next_en TEXT, hint_zh TEXT, hint_en TEXT, warning_zh TEXT, warning_en TEXT, verification TEXT!, locations TEXT!, conditions TEXT!, changes TEXT!, field_evidence TEXT!, proof TEXT! | release, quest, id | (release, proof) → evidence<br>(release, quest) → quests |
| standalone_decisions | release TEXT!, entity TEXT!, status TEXT!, proof TEXT | release, entity | (release, proof) → evidence<br>(release, entity) → entities |
| starting_items | release TEXT!, class TEXT!, category TEXT!, position INTEGER!, slot TEXT, slot_label TEXT, name TEXT!, item TEXT, quantity INTEGER | release, class, category, position | (release, item) → entities<br>(release, class) → classes |
| transitions | release TEXT!, quest TEXT!, id TEXT!, origin TEXT!, destination TEXT, kind TEXT!, branch TEXT, label_zh TEXT, label_en TEXT, conditions TEXT!, field_evidence TEXT!, proof TEXT! | release, quest, id | (release, proof) → evidence<br>(release, quest, destination) → stages<br>(release, quest, origin) → stages |

## 视图、显式索引和写入检查

### compare_attributes

```sql
CREATE INDEX compare_attributes ON measurements(release,category,attribute,magnitude,configuration)
```

### condition_target

```sql
CREATE INDEX condition_target ON conditions(release,entity,route)
```

### configuration_key

```sql
CREATE UNIQUE INDEX configuration_key ON configurations(
    release,entity,version,context,coalesce(form,''),coalesce(affinity,''),coalesce(level,-1)
)
```

### identity_members

```sql
CREATE INDEX identity_members ON entities(release,identity_id)
```

### mechanical_key

```sql
CREATE UNIQUE INDEX mechanical_key ON mechanics(
    release,entity,version,context,kind,coalesce(affinity,''),coalesce(level,-1)
)
```

### name_lookup

```sql
CREATE INDEX name_lookup ON names(release,normalized)
```

### reverse_map

```sql
CREATE INDEX reverse_map ON correspondences(base_release,original,target_release,target)
```

### rewards_by_item

```sql
CREATE INDEX rewards_by_item ON rewards(release,entity)
```

### routes_by_target

```sql
CREATE INDEX routes_by_target ON routes(release,entity,method)
```

### starting_items_by_target

```sql
CREATE INDEX starting_items_by_target ON starting_items(release,item)
```

### transitions_from

```sql
CREATE INDEX transitions_from ON transitions(release,quest,origin)
```

### transitions_to

```sql
CREATE INDEX transitions_to ON transitions(release,quest,destination)
```

### check_slot

```sql
CREATE TRIGGER check_slot BEFORE INSERT ON compatible_ashes
WHEN (SELECT replaceable FROM defaults WHERE release=NEW.release AND weapon=NEW.weapon) IS NOT 1
BEGIN SELECT RAISE(ABORT,'default skill is not replaceable'); END
```

### exact_baseline

```sql
CREATE TRIGGER exact_baseline BEFORE INSERT ON correspondences
WHEN NEW.status <> 'candidate' AND NEW.base_release IS NOT
    (SELECT baseline FROM releases WHERE id=NEW.target_release)
BEGIN SELECT RAISE(ABORT,'incorrect release baseline'); END
```

### linked_exclusion

```sql
CREATE TRIGGER linked_exclusion BEFORE INSERT ON correspondences
WHEN NEW.status<>'candidate' AND EXISTS(SELECT 1 FROM standalone_decisions WHERE release=NEW.target_release AND entity=NEW.target)
BEGIN SELECT RAISE(ABORT,'conflicting identity'); END
```

### standalone_exclusion

```sql
CREATE TRIGGER standalone_exclusion BEFORE INSERT ON standalone_decisions
WHEN EXISTS(SELECT 1 FROM correspondences WHERE target_release=NEW.release AND target=NEW.entity AND status<>'candidate')
BEGIN SELECT RAISE(ABORT,'conflicting identity'); END
```

### ambiguous_primaries

```sql
CREATE VIEW ambiguous_primaries AS
SELECT release,identity_id,count(*) members,sum(primary_flag) primaries FROM entities
WHERE identity_id IS NOT NULL GROUP BY release,identity_id HAVING sum(primary_flag)<>1
```

### available_skills

```sql
CREATE VIEW available_skills AS
SELECT c.release,c.weapon,c.ash,a.skill,c.category,c.proof FROM compatible_ashes c JOIN ashes a USING(release,ash)
```

### field_comparisons

```sql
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
LEFT JOIN resolved_fields m ON (m.release,m.entity,m.slot)=(s.target_release,s.target,s.slot)
```

### item_origins

```sql
CREATE VIEW item_origins AS
SELECT release,product AS item,'craft' AS kind,id AS origin,proof FROM crafts
UNION ALL SELECT release,item,'possible_drop',creature,proof FROM drops
UNION ALL SELECT i.release,i.item,i.category,i.class,c.proof FROM starting_items i
JOIN classes c ON c.release=i.release AND c.entity=i.class WHERE i.item IS NOT NULL
UNION ALL SELECT release,entity,'acquisition',id,proof FROM routes
UNION ALL SELECT r.release,r.entity,'quest_reward',r.stage,s.proof FROM rewards r JOIN stages s
ON (s.release,s.quest,s.id)=(r.release,r.quest,r.stage) WHERE r.entity IS NOT NULL
```
