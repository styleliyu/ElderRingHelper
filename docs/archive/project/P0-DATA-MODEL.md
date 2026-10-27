# P0 数据增强模型

> 历史模型说明：2026-10-28 从运行手册归档，正文保留早期 P0 的字段、来源、数量和验证方法。文中的“当前”“本轮”属于该阶段，不代表今天的检索、详情或资料覆盖率。当前数据层与构建入口见[数据手册](../../guides/DATA-MODEL.md)。

P0 在原有 `data/normalized/documents.jsonl` 之外生成独立事实层。旧文件继续作为全文语料，不承担实体类型和数值的最终解释；P0 记录通过稳定游戏 ID 关联，不使用中英文名称模糊匹配。

## 输出

- `data/p0/entities.jsonl`：实体名称、类型、别名、DLC 标记和游戏原文描述。
- `data/p0/pve_stats.jsonl`：带游戏版本与 `shared/pve/pvp` 上下文的数值事实。
- `data/p0/acquisitions.jsonl`：获取位置。使用 `er-archipelago` 的 MIT 派生表，通过 ER 完整物品 ID 的类别位和 Param 行 ID 对齐本地实体。
- `data/p0/reviews.jsonl`：攻略评价。本轮不导入观点来源，保持为空。
- `data/p0/theme_tags.jsonl`：可追溯的火焰主题标签。
- `data/p0/character_relationships.jsonl`：带稳定实体端点、原文证据和事实/推断标记的人物关系。
- `data/p0/character_relationships.mmd`：由同一份关系数据稳定生成的 Mermaid 小型关系图。
- `data/p0/manifest.json` 与 `quality_report.json`：来源、哈希、数量、关联率、验收样例和缺口。
- `schemas/p0.schema.json`：实体、数值、获取信息、攻略评价和人物关系的字段契约。

## 人物关系层

关系是独立记录，不写回实体描述。`source_entity_id` 与 `target_entity_id` 都必须关联到 `character` 或 `boss` 实体；名称只用于展示，身份连接始终使用稳定 `entity_id`。首版覆盖同一身份/化名、亲属、配偶、效忠/所属、师徒、敌对、任务关联和关键事件参与者。

每条记录包含：

- `relationship_type` 与上层 `relationship_category`；
- `directionality=directed|symmetric`，避免把“效忠”和“师徒”等有向关系误当成双向；
- `confidence`（0～1）及展示用 `certainty`；
- `assertion_type=direct_fact|plot_inference`；剧情推断必须同时给出 `inference_note`；
- 一个或多个 `evidence`，每项保留第一阶段文档 ID、逐字原文、原表/记录 ID、可核查 URL 和标准来源引用。

构建时逐项验证引文必须是对应 `documents.jsonl` 原文的精确子串，端点必须存在，关系类别和方向必须符合配置契约。Mermaid 图中的推断边显式标注“（推断）”，不能伪装成游戏直接陈述。

GitHub 调查中，`y-sam/elden-ring-lore-graph`（CC0-1.0）适合作为“关系是一等断言、显式区分正史与推测”的设计参考；其现有来源粒度不足以直接导入本项目。`seihmd/eldengraph` 有现成图形展示，但仓库未声明许可证，且关系由 GPT 从日文物品文本生成并以名称作为节点标识，因此仅参考展示方式，不导入数据。当前人物关系全部由本地已有游戏原文人工校对生成，`external_data_imported=false`。

## 关键词检索

`scripts/search_p0_knowledge.py` 直接读取 P0 JSONL，不建立新的生成数据或向量索引。当前生成结果为 4,244 个有效实体；构建阶段统一排除了 400 个以 `[ERROR]` 开头的内部占位名称。数据可在本地内存中完成检索，避免增加生产依赖和索引同步问题。

检索字段包括中英文名称、别名、实体类型、原文描述、主题标签、PvE 可见数值及获取位置，并接入第一阶段的 NPC 对话、世界交互、地图交互和过场字幕。文本证据必须同时命中查询词以及实体的完整名称或已审核别名，关系固定为 `text_mention`；它只能证明文本提到了实体，不能证明该实体是说话者。

结果按人物、职业、物品、生物和地点分组，并返回稳定 `entity_id`、命中字段、`original_excerpts`、`source_refs`、PvE 数值、主题标签和获取位置。同一类型且显示名称相同的记录只在展示层折叠，`variant_count`、`variant_entity_ids` 和 `variants` 保留底层稳定 ID；`raw_matches` 表示折叠前数量，`total_matches` 表示折叠后的可展示数量。相同实体的多个掉落或拾取点只贡献一次“获取位置”相关度，防止常见掉落物因位置数量过多而获得不合理排名。

第一阶段 `documents.jsonl` 中经过集合验证的10个初始职业会作为只读补充检索记录；它们使用来源文档 ID，不伪装为本地游戏稳定实体 ID，也不改变 P0 实体模型。

查询层可以扩展常见中英文概念，并移除“流”“流派”“构筑”等表达后缀；这只是检索同义词扩展，不参与实体身份合并。区域简称也只在查询时扩展，再通过本地 `PlaceName` 的英文名称带出中文名称，原获取记录及来源不会被改写。默认数值上下文仅接受 `shared` 与 `pve`。

```powershell
python .\scripts\search_p0_knowledge.py 火焰流 --limit 10
python .\scripts\search_p0_knowledge.py 出血构筑 --type 武器
python .\scripts\search_p0_knowledge.py 宁姆格福 --json
```

## 标识与来源

`entity_id` 使用 `er:<FMG/Param 类型>:<数值 ID>`。`game_id` 保留原始表类型和数值 ID。中英文名称来自同一版本的本地 FMG，并且只按同一 ID 合并。

每条记录的 `source_refs` 都包含来源类型、相对路径、内容哈希或版本、采集日期、游戏版本、许可证或使用限制。游戏参数和游戏原文均属于事实层；攻略评价是独立的观点层，不能覆盖事实字段。

## 分类依据

- 魔法与祷告：`Magic.param` 的 `ezStateBehaviorType`，不通过描述中的“祷告”字样猜测。
- 武器与盾牌：`EquipParamWeapon` 的 `wepType`；盾牌类型为 65、67、69、90。
- 战灰、护符、防具：FMG 表与对应 EquipParam 表共同确定。
- 骨灰、材料、消耗品：`EquipParamGoods` 的 `goodsType` 与 `isConsume`。
- `NpcName` 默认仍为 `creature/unresolved_actor_name`；`config/p0_entity_overrides.json` 仅按列出的稳定游戏 ID 覆盖核心人物与 Boss。当前共 158 条人工映射（127 人物、31 Boss）；米凯拉与葛德文没有独立 `NpcName` 行，因此使用 `game_id=null`、带明确验证状态和原文文档锚点的游戏原文身份记录，不伪造游戏 ID。
- 同一人物的阶段或形态仍是不同实体，并以 `identity_id`、`form_id` 关联。`shared_aliases` 用于普通检索，只有 `identity_primary=true` 的主记录可用它挂接原文；其他形态仅使用自身名称与 `form_aliases`，避免本体台词串到 DLC 形态。
- 展示折叠提供 `content_scope=base_game|dlc|mixed`、`has_dlc_variants`、`display_excerpt` 与 `relation_reasons`。只有所有同名变体都属于 DLC 时，合并结果的 `is_dlc` 才为真。
- 任何中英文名称以 `[ERROR]` 开头，或等于 `%null%`、`dummy`、`DLC dummy` 的记录均视为内部占位项，在生成层过滤；检索层再做一次防御性过滤。

## 数值语义

当前生成武器/盾牌的基础攻击、属性需求和重量，法术的属性需求、FP 与精力消耗，以及防具/护符重量。所有记录带游戏版本。没有解析到的 scaling、状态积累、质变等字段为 `null`，不以 0 代替未知。

P0 当前没有 PvP 专用数值。默认 PvE 读取只能接受 `shared` 和 `pve`，验证程序会拒绝混入 `pvp`。

## 获取位置来源

位置源固定到 `4laric/er-archipelago` 的具体提交。构建程序只用 AST 读取其中自动生成的常量，不导入或执行第三方 Python。位置、物品目录、物品完整 ID、事件标记和结构化标签通过来源内部的数字 ID 连接，再把完整物品 ID 解码为本项目的 Param 实体 ID。

`Shop`、`Boss`、敌人 ItemLot 和地图 ItemLot 分别映射为 `merchant`、`boss_reward`、`enemy_drop` 和 `pickup`。实体身份必须由本地 `ShopLineupParam` 或 `ItemLotParam` 的类别和数值 ID 再次确认；无法建立这条数字连接的候选不导入，也不根据英文描述或同名条目猜测。位置文本会移除随机化专用的 sweep 提示。Archipelago 的随机化区域门槛不进入本数据模型，`prerequisites` 与 `earliest_stage` 暂为空。

## 火焰主题标签

标签用 `basis` 区分判定依据：`structured_mechanism`、`game_text` 或 `manual_annotation`。当前没有人工注释。

- `actual_fire_damage`：Param 中存在基础火攻，或游戏原文明示造成火属性伤害。
- `fire_buff`：游戏原文明示火焰附魔或火伤增益。
- `flame_skill`：战灰游戏原文具有火焰机制。
- `fire_spell`：经 Param 分类为祷告/魔法，且游戏原文具有火焰、黑焰、癫火或熔岩主题。
- `fire_throwable`：可投掷消耗品且原文明示火属性伤害。
- `fire_ability`：游戏原文明示可释放、喷出或形成火焰，但尚未解析出精确伤害值。
- `fire_boosting_equipment`：装备原文明示强化火焰能力。
- `fire_defense`：明确的火属性防御机制；保留供检索，但 `include_in_build=false`。
- `lore_or_appearance_only`：只发现背景或外观关联；`include_in_build=false`，不进入默认火焰流候选。

子类 `fire`、`black_flame`、`frenzied_flame`、`magma` 分开保存。

## 构建与验证

```powershell
python .\scripts\build_phase1_dataset.py
python .\scripts\build_p0_knowledge.py
python .\scripts\validate_p0_knowledge.py
python -m unittest discover -s tests -v
```

P0 构建只读取仓库内已经保存的本地提取结果，不访问网络，也不写入游戏安装目录。输出排序、日期和来源版本固定，可重复构建。

验证脚本固定验收“火焰”“菈妮”“黑刀”：检查火焰物品结果与来源、菈妮的人物分类及 NPC 对话证据、黑刀刺客的同名折叠和黑刀相关世界文本证据。
