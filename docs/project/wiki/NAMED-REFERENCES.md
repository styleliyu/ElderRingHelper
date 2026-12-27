# 按物品查文字提及的地点和赐福

[返回 Wiki 总纲](README.md) · [地图和距离口径](POINTS.md)

原版 1.17.1 本机查询。地图上的位置属于已有地点或传送参照。获取文字提及该地，只能用来指路，不能据此判断物品落点、人物所在、路程或直线距离。

## 接入与复查

| 玩家操作 | 请求 | 当前结果 |
| --- | --- | --- |
| 搜索玛雷家行刑剑 | `GET /v1/map/grace-pins?item_q=玛雷家行刑剑` | 返回日荫城（城墙）`er:place:630051`。仅地名命中，原赐福组仍有 44 条测距线索。普通地标中的日荫城是另一主条 |
| 选中名刀月隐 | `GET /v1/map/landmarks?entity_id=er:weapon:9060000` | 盖尔坑道 `er:place:32070` 有一条直接地点边，同时有获取文字指向它 |
| 只看名刀月隐的奖励记录 | `GET /v1/map/landmarks?acquisition_id=p10-event:boss_reward:20660:20661:1:er:weapon:9060000` | 仅地名命中，`route_total=0`。获取行的地区待核状态保留 |
| 按物品到普通地点 | `GET /v1/map/landmarks?entity_id=er:weapon:2180000` | 文字指向四钟楼 `er:place:620042`。地点仍标为 `kind=place` |
| 按地点边找传送参照 | `GET /v1/map/grace-pins?route_id=4fd424b4564d67bf6dc456bc8cb1df16584ce2ba504212fa481869d8abb9627e` | 西边城墙 `er:place:210201`。来源是主条地点边，原组仍有 16 条测距线索 |

地标用 `q` 查物品，赐福用 `item_q` 查物品并保留 `q` 筛赐福名。新增导航只认完整物品名、目录已收录的完整拼写，或显式的 `entity_id`、`route_id`、`acquisition_id`。筛选条件取交集，物品类型、内容范围和获取方式约束来源行。物品与参照地各自保留所属范围，本篇物品也可能在 DLC 地区出现。带 `within_m` 时只保留测距结果。

### 展示字段

未命中地名导航时维持原响应。命中时，外层 `entity_id`、`kind`、`layer`、`x`、`y` 始终属于地图原有地点或赐福。读者可沿 `named_references` 逐条查看出处。

- `named_only=true` 表示当前条件下只有文字或地点边指引。普通地点匹配的正式地点边计数为 0。赐福保留原组总数，不能显示为该物品的附近获取条数。
- `named_only=false` 表示同一参照还命中直接地点边或原有测距记录。此时 `route_total` 只计算筛选后的原有记录。不要将文字参照数加进去。
- `named_references[]` 含物品主条 `entity_id`、回跳成员 `member_id`、`name`、`name_en`、`region`、`method`、`route_id`、`acquisition_id` 和 `evidence_scope`。用 `GET /v1/map/routes?route_id=…` 可核对原行。
- `evidence_scope=member` 时按当前构建、原成员和真实获取编号回跳。若是 `article`，来源为单成员主条的地点章节，`acquisition_id=null`，只能回该主条。地点边本身没有获取行。

## 成立条件

[投影](../../../src/elden_rag/application/world_landmarks.py)沿用两库版本、可见性、本机直连和当前校正绑定核验。[地名核对](../../../src/elden_rag/application/named_references.py)只处理原版已挂载的记录，不读取物品待核坐标，不增加传送点，不改原始地点外键。

1. 只在已有可见参照中选目标。地点须有唯一参照和自身的独立地区边。地名用来源原语言与同版正式全名比对，检查地图外的同名条目。普通地点的同名成员须全都归到同一主条且双语名一致。仅凭文字找赐福时还须唯一到传送成员。人物与地名重名、近似命名和同号记录均无效。
2. 无测距的 `er-ap` 获取行须有已登记的物品和地点来源、核实的成员及地区。核对原始地区和产品标题后，只接受完整的 `near`、`around`、`in`、`at` 地名，拾取也接受完整地名或 `treasure ·` 后的完整地名。已校正的奖励行单独核对当前双库校正方案。无绑定时不能借旧行恢复校正结果。
3. `p10-event` 的奖励或宝箱记录即使写有中文地点，也要核对原记录、槽位、来源及本机补录依据。还须在物品唯一成员自己的地点章节找到相同类型、相同原地点编号和同一中文全名的边，且该地点独立地区与记录一致。只允许文字导航，原 `pending_region` 不变。
4. 主条 `place_link` 可直达已有普通地点。若要作为赐福参照，还须逐条核实单成员主条、原始地点边、地区编号、双语全名和已有传送成员。仅仅归到同一主条的别处入口不能代替传送成员。

剑骸大剑（玩家也称接肢大剑）的记录提及摩恩城，但没有独立地区边支持该地点匹配。猎犬长牙只提到人物。两者保留原有文字，均不推断地点或赐福。

## 本机核验

2026-12-27 的已授权双库快照有 8,120 条地图线索。无筛选时保持 729 个世界参照（727 个主条）和 349 个赐福标点，原 `/graces`、`/routes` 的测距归组不变。

| 指向 | 无距离获取行 | 单成员主条地点边 | 目标数 | 涉及物品主条 |
| --- | ---: | ---: | ---: | ---: |
| 已有普通地点 | 186 | 0 | 73 | 158 |
| 已有赐福 | 222 | 14 | 72 | 192 |

表中只统计新增的 `named_references`，普通地点原有的直接地点边另计。合计 422 条，物品主条去重后 318 个。以拥有物品参考、可见直接地点边或已有标点的实测赐福三者的并集作对照，额外覆盖 144 个物品主条，其中武器 29 个。不同导航方式可能指向同一物品。

[专属回归](../../../tests/rag/application/test_named_references.py)分别用合成数据和已批准的本机原版快照。实库测试需设置 `ELDEN_RAG_MAP_TEST_ROOT` 指向同一版 `rag` 与 `detail` 的父目录，并沿用本机 `ELDEN_RAG_DATA_ROOT`。缺少输入会跳过相应测试。

```powershell
uv run --offline --no-sync python -B -m pytest -q -p no:cacheprovider tests/rag/application/test_named_references.py -m synthetic_contract
uv run --offline --no-sync python -B -m pytest -q -p no:cacheprovider tests/rag/application/test_named_references.py tests/rag/interfaces/test_world_landmarks_current.py -m private_current
```

更新快照后重新核对来源、同名冲突、实际地点边与成员。来源撤回、版本不符、成员不可见、地区缺失或文字不一致时，取消对应导航，不迁移到相似地名。
