# v0.3.0 标准知识库实施说明

[逻辑契约](DATASET-CONTRACT.md)定义来源和适用边界。[knowledge.sql](../../src/elden_rag/storage/knowledge.sql)是实际离线 SQLite DDL，user_version 为 1。运行检索库 schema 1、详情库 schema 2、注册文件 v2 各自独立。旧库只读。迁移过程与[最新验证记录](../archive/releases/v0.3.0/STANDARD.md)分开查阅。

## 数据流

```mermaid
flowchart LR
    P[旧 P0 与专属导入器] --> D[既有双库详情快照]
    D -->|摘要核对 只读| W[标准库 Writer]
    S[新适配器合成输入] --> W
    W --> K[(离线标准知识库)]
    K --> V[核对来源与业务键]
    K --> Q[按任务生成本地支线指南]
    K -->|样例导出| R[检索与详情投影]
    R --> C[目录与检索预计算]
    R --> O[独立向量索引]
    C --> A[隔离注册与回退]
    O --> A
```

旧双库由已验证的投影反向迁移。旧原文分块、FTS、人物关系、反馈与向量不重复灌入标准库。保留旧构建器，未激活新数据。第三库从合成原始记录经标准库写入名称、来源和有单位的重量，再导出两个投影。仅实现该样例需要的导出字段。真实 Mod 仍须实现专属解析和有效配置投影。

## 发布、命名与身份

```mermaid
erDiagram
    releases ||--o{ entities : owns
    releases o|--o{ releases : baseline
    entities ||--o{ names : labels
    entities ||--o{ correspondences : target
    entities ||--o{ correspondences : original
    entities ||--o| standalone_decisions : unpaired
    entities ||--o{ legacy_comparisons : reports
    entities ||--o{ resolved_fields : effective
    evidence ||--|{ evidence_sources : cites
    sources ||--o{ evidence_sources : referenced
    evidence ||--o{ entities : supports
    evidence ||--o{ correspondences : reviews
    evidence ||--o{ resolved_fields : provenance
    entities ||--o{ icon_links : shows
    asset_files ||--o{ icon_links : binds
```

| 对象 | 主键、字段语义与校验 |
|---|---|
| releases | id 为游戏、数据集、发布号的规范 JSON 数组。三项联合唯一。scope、baseline、rag_hash、detail_hash 区分覆盖方式、原版基线与两份运行库。新构建用 ReleaseSpec，绑定摘要后得到 Publication。未完成绑定的事务不能提交 |
| entities / names | release + id 是发布内地址。game_id、identity_id、form、primary_flag 分开。display 按 zh/en 分语言存储，旧别名语言无法确认时记 und。ambiguous_primaries 暴露零个或多个主记录的组，不自动合并 |
| sources / evidence | 每份完整来源元数据按规范 JSON 摘要去重，保留修订、位置及许可差异。证据包按去重、排序后的引用集合编码。跨发布使用复合外键，NULL 不再参与来源去重。旧来源仅保留原声明，未重新授予许可 |
| correspondences | 双方发布和双方实体共同成键，正反向都可取多条。candidate 只记录线索。matched、removed 要求审核依据和精确原版基线。removed 预留墓碑地址。standalone_decisions 只存 new、unknown，禁止同一目标同时有确认配对和独立判定 |
| legacy_comparisons | 保存原始方向、范围、报告状态和差异列表。added 不转成已确认新增，unchanged 不转成整件沿用。以法魂正向记录重建候选，不依赖旧版反向单值 |
| resolved_fields / field_comparisons | 键为发布、实体、规范化 Slot，含字段、形态、质变、等级、上下文、单位和途径。保留原始来源与继承依据。继承需校验原库实际入库的值、状态和来源。比较视图仅输出 matched，区分 modified、equal、inherited 和 uncompared。缺资料时不计算差值，不把逐项相同扩大为整件沿用 |
| asset_files / icon_links | 发布、资产、版本类型绑定文件摘要、尺寸、透明度和授权。同图允许关联多个目标。Writer.icon 校验展示许可、实体存在与实际文件摘要。像素属性由图片构建器提供，绑定器不解码图像。旧双库没有在本轮导入图片包 |

## 装备、战灰及获取

```mermaid
erDiagram
    entities ||--o{ configurations : variants
    configurations ||--o{ measurements : values
    entities ||--o{ mechanics : details
    entities ||--o| defaults : weapon
    entities ||--o{ defaults : default_skill
    defaults ||--o{ compatible_ashes : replaceable
    ashes ||--o{ compatible_ashes : compatible
    entities ||--o| ashes : ash
    entities ||--o{ ashes : granted_skill
    entities ||--o{ routes : obtained
    routes ||--o{ conditions : requires
    entities ||--o{ crafts : product
    crafts ||--|{ ingredients : needs
    entities ||--o{ ingredients : material
    classes ||--o{ starting_items : loadout
    entities o|--o{ starting_items : linked
    entities ||--o{ drops : creature
    entities ||--o{ drops : item
```

| 对象 | 约束与用法 |
|---|---|
| configurations | 发布、实体、游戏版本、shared/pve/pvp、形态、质变、强化等级唯一。未知等级用 NULL，唯一索引以 -1 区隔真正的 0 级。保留 weight、fp_cost、stamina_cost 数值，不补齐缺失属性 |
| measurements | 绑定唯一配置。requirements 为非负整数点数，scaling 为系数，damage_types 为攻击点数，status_buildup 为累积点数。白名单与单位见 [standard_equipment.py](../../src/elden_rag/ingest/standard_equipment.py)。新机制必须先解释单位。mechanics 保留对应版本与环境下的基础参数、倍率、补正、计算值和效果扩展 |
| defaults | 每把武器一个默认战技。replaceable=0 表示固定。未收录默认绑定时不推断能否更换 |
| ashes / compatible_ashes | 每个已解析战灰在本发布赋予一个战技。只有允许替换的武器可以关联兼容战灰。available_skills 从两张表联查，无第二份可替换战技清单。未收录候选不能证明不存在战灰 |
| routes / conditions | 每条路径保留目标、提供者、方式、区域、地点、阶段、重复性、参数行、事件旗标、核验状态及证据。条件按途径、种类、序号分开。数量、币种、关联实体与说明独立。未列条件不代表无条件 |
| crafts / ingredients / drops | 配方产物、产量与解锁物由配方决定。材料边绑定配方与数量，导入时核对旧冗余字段。掉落保留 NPC 和掉落表行，仅表达可能获得 |
| classes / starting_items | 职业等级与属性独立。装备、法术、物品按槽位和原顺序记录。未映射条目保留名称。推荐武器和法术符文指引留在 extras，不能当作开局持有 |
| auxiliary_entities / auxiliary_facts / import_issues | 地区、地图点、赐福与召唤物保留权威行号。事实源端必须选中主实体或辅助实体之一，目标由辅助实体外键验证。特殊值、缺名、孤立引用均保留供复核 |
| item_origins | 汇合直接途径、配方、可能掉落、职业初装、已映射支线奖励。保留关系类型和原始证据，行数不等同独立可达路线数 |

[离线查询](../../src/elden_rag/storage/knowledge_queries.py)按 release、version、context 精确查配置，所有属性条件用同一配置 ID。获取价钱、币种与前提同样受路径 ID 限定。旧运行库的 stats 唯一键保持兼容，导出多配置时必须保留具体变体或另立运行 schema，禁止覆盖或随意选择首条。

## 支线

```mermaid
erDiagram
    quests ||--o{ quest_members : involved
    quests ||--|{ stages : contains
    stages ||--o{ transitions : origin
    stages o|--o{ transitions : destination
    stages ||--o{ stage_locations : places
    stages ||--o{ rewards : grants
    entities o|--o{ rewards : mapped
```

- quests 用发布与任务 ID 定位。quest_members 仅记录任务涉及人物，不扩建人物关系。stages 保留两种语言的标题、进展、下一步、提示、警告与条件、状态变化、字段依据。展示序号不表示必经顺序。
- transitions 两端必须属于同一发布和任务。normal、optional、exclusive、failure 均有目标，exclusive 必须有分支组，terminal 无目标。stage_locations 与 rewards 只使用明确映射，未映射的奖励保留原名。
- [支线适配器](../../src/elden_rag/ingest/standard_quests.py)检查阶段及嵌套字段证据，仅将已有字段引用补入阶段来源包，单列受影响的阶段。按任务输出本地索引、地点、推进、风险、条件、状态变化、奖励及分支锚点。无入边时提示资料未连接。不自动拼阶段，不推断触发规则，不提高核验等级。

## 多库对照读取（v0.5 准备）

[ComparisonReader](../../src/elden_rag/storage/dataset_comparison.py) 在离线标准库内按原版和各 Mod 的 Publication 绑定发布号、范围、原版基线、检索库与详情库摘要。每个数据集只选一个活动版本。给定任一侧的 Address，lookup 按目标数据集和实体返回所有已核验的对应关系，双向均保持原版到 Mod 的字段方向和证据。未命中不能推断为新增或删除。

- candidate 不产生跳转。removed 保留核验证据，展示时禁止链接到已删除的详情。
- 空字段集不代表全部沿用。缺失值保留 uncompared，明确缺失状态 absent 与数值 0 分开。
- [ComparisonService](../../src/elden_rag/application/dataset_comparison.py) 从已审核映射生成展示数据。映射证据须有当前目标版本的展示许可，双方详情必须可达。删除记录只保留原版链接。只允许明确选中的完整字段槽位，逐侧验证证据摘要、所属版本和展示用途。继承字段同时验证原版事实与目标版本的继承依据。返回值不含本地来源路径与审核记录。
- 现有旧版摘录只含候选对应关系，新版字段视图也不齐全。接入独立对照页前，需核准现役三库的发布号、可展示证据与字段清单，并生成匹配当前标准模式的版本。原版详情和 SSR 保持现有隔离。
