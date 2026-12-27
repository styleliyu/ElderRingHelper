# 原版专题的统计与复核

[返回 Wiki 总纲](README.md) · [来源边界](SOURCES.md) · [数据口径](DATA.md)

2026-12-27 在本机核对了游戏资料版 `1.17.1`。[当前清单](../../../config/rag/catalog-release.json) 的 `player-v5.eldenring` 固定检索库 `p1-d2fe4baf7e0b5b1e` 和详情库 `p5-41657e2e69d7897f`。下表只统计当前可见、能回到正文的索引。遗漏的组合、未收录的路径和游戏里是否已经满足兑换条件仍须分别核实。

## 怎样选题

[首页](http://127.0.0.1:5198/ui/?dataset=eldenring#/home)精选全追忆、传说武器和两篇主题阅读。[专题目录](http://127.0.0.1:5198/ui/?dataset=eldenring#/topic/collections)按阅读目的陈列，条目来自当前资料库，不在 Mod 首页展示原版名单。可质变、强化等级或武器类别等宽泛条件留在筛选页。支线分歧独立列为查阅工具。

- [主题阅读](../../../src/elden_rag/application/topic_motifs.py)按一个具体题材组织原创双语导读。现有古龙雷电、卡利亚辉剑、神皮黑焰、重力与群星、癫火、熔炉百相、托莉娜和战士壶。8 篇共 30 组、115 个主条，其中本篇 94 个、DLC 21 个。`target=0` 表示选读，不声称穷尽所有涉及该题材的词条。
- [收集一览](../../../src/elden_rag/application/topic_legendaries.py)以明确名单为准。传说武器 9 件、护符 8 件、魔法与祷告 7 件、骨灰 6 件，共 13 组。只认本篇正文的类别与指定档位，额外提及“传说”的文字不计。此处的“全”表示同版名单完整，不读取玩家存档。
- 两种读法合计 12 篇、43 组、145 次引用、144 个不同主条。古兰桑克斯的雷电同时链接传说武器与古龙雷电。点进正文可切到另一篇专题并定位到该条，返回时保留原专题的阅读位置。
- 全追忆列出有材料依据的 25 份追忆。能直达正文的奖励、仍缺独立记录的定制组合分开计数。与支线查阅共用下列两张摘要卡。

| 数据索引 | `total` 分组数 | `article_total` 去重主条 | `relation_total` 关系数 |
| --- | ---: | ---: | ---: |
| 追忆兑换 | 25 份追忆 | 50 个奖励主条 | 50 个追忆与奖励主条组合 |
| 支线分歧与错过 | 17 个任务起点 | 14 位角色主条 | 35 条互斥或失败转移 |

## 首页与专题页怎样取数

公开版仅在原版选择器声明 `capabilities.reading_collections` 时读取 `GET /v1/reading/collections`。检索与详情须同时符合已核对版次及文件身份。只返回项目撰写的双语导读、分组和仍可访问的主条编号。任一成员撤回时整篇隐藏。首页、目录和详情反向链接均走此入口。追忆兑换、支线分支与获取记录仅供符合本机读取条件的会话使用。

在所选资料库的 `capabilities.wiki_topics` 可用时调用 `client.wikiTopics(signal)`。用它返回的 `build_id` 读取 `client.readTopic(id, build_id, signal)`。切换库或返回不同详情版次时丢弃旧结果，重新读目录。模型及校验见 [wiki-topics.ts](../../../web/src/api/wiki-topics.ts)。

| GET 路径 | 返回内容 |
| --- | --- |
| `/v1/topics` | `dataset_id`、详情 `build_id`、按下列顺序排列的两张摘要卡。每张只含 `id`、`availability` 和表中的三个计数，不携带正文或证据原件。 |
| `/v1/topics/remembrances` | 版次、`id=remembrances`、状态、三个计数和完整的 `items[].rewards[].acquisitions[]`。 |
| `/v1/topics/quest-choices` | 版次、`id=quest-choices`、状态、三个计数和完整的 `items[]`，每组含角色、任务、`source` 和 `choices[].target`。 |
| `/v1/topics/collections` | 同版可见的双语导读、`slug`、`target` 和有序章节。每章只列有效主条编号，封面与行内图标复用同版批量摘要。 |
| `/v1/topics/collections/{slug}/acquisitions` | 已核名单按原顺序批量读取获取方式、地区和获取编号。开放主题与未知标识返回 404。不把位置提及推算为获取奖励。 |

五类端点均不接受查询参数。[专题阅读页](../../../web/src/topics/collections.ts)在浏览器里保留主题标识和选中主条。四个传说系列的 30 件物品有 35 条可见记录，逐件与同版正文对照。每行先列一个地区与方式，有多条线索时一并显示数量。点“获取”定位到该条原记录，返回后能继续点同一行。获取批读失败时仍能读导言和词条，清单缺项则不声称完整。

复核可运行 `tests/rag/interfaces/test_topic_collections_current.py`。它用 `ELDEN_RAG_MAP_TEST_ROOT` 指定同版原版双库，检查每张卡、每条获取记录、转发请求隔离以及阅读返回后的同版读取。

- `available` 表示至少有一个可读组。只有经过筛查的记录才进入计数。
- `empty` 表示已执行读取，结果中没有合格组。无法据此断定游戏里没有相应内容。
- `no_data` 表示该专题缺少可用能力，或目录计算时该专题的读取失败。后两种状态三个计数均为零，详情的 `items` 为空。单个专题读取失败不影响另一张卡。直接读取遇到存储异常或快照变化时返回 503。
- [接口](../../../src/elden_rag/interfaces/wiki_topics.py) 复用 [本机词条访问检查](../../../src/elden_rag/interfaces/entry_access.py)。每次请求检查回环客户端、主机和来源，拒绝代理转发、公网配置、其他库及未批准组合。检索与详情均须符合固定版次和摘要，详情还须引用同一检索基线。无访问资格返回 404，多余参数返回 422，详情服务未就绪返回 503。成功与上述错误均为 `private, no-store`。
- [读取器](../../../src/elden_rag/application/wiki_topics.py) 在单个应用内按同一目录对象、详情仓库、版次、摘要和已验证文件身份复用结果。追忆依赖 `map_routes`，支线依赖 `quest_rewards` 和支线展示开关。每次命中前再次检查能力和专题用途。缓存仅适用于只读快照，不能原地改库或用换文件替代重新挂载。

## 追忆兑换如何从 55 行得到 50 项

| 核对层 | 已验证的范围与差异 |
| --- | --- |
| 两份原版数据库 | 按当前构建读取 `acquisitions.acquisition_type = remembrance_exchange`，各有 55 条原始行。两端记录描述同一批获取关系，不相加。 |
| 材料与商店 | 从 25 个追忆实体反查 51 个材料组，再查到 56 条使用这些组的商品。以登记的本机参数和 `b8173e6` 表快照交叉核对。独立的 `OpenTranspositionShop` 区间为 101898 至 101949，实际库存为 101898 至 101948 共 51 行，末号 101949 无商品。51 条均有同一开店者的商户记录。 |
| 排除 5 行 | 9000000 至 9000004 复用了追忆材料组，已落入 55 行，却没有对应的开店区间或商户记录。全部排除，不据此宣称这五把武器可用追忆兑换。 |
| 单列 1 项 | 商店 101932 有售卖依据，装备类型为 5，指向一项定制组合。当前普通获取映射仅覆盖类型 0 至 4，55 行中没有这一条，不能构造获取编号。 |
| 可回跳的成品 | 原始 55 行扣除 5 行，和独立核对的 51 个库存扣除 1 个未映射组合，均得到同一组 50 个获取锚点。 |

[商店证据筛查](../../../src/elden_rag/storage/topic_remembrances.py) 绑定原版参数修订、表修订、用途声明、源记录序号、实际库存范围、材料与费用证据。复用 `is_remembrance_exchange(row)` 时须传入保留来源和要求的原始行，并由调用方检查原版、同版和访问权限。专题另查同版来源登记和两端实体。[分组投影](../../../src/elden_rag/application/topic_remembrances.py) 要求材料本身是可见追忆主条，奖励按主条折叠，保留每个实际成员、获取编号和整组要求。材料、价格或其他条件不能完整解释时整行排除。

- 15 份本篇追忆对应 30 个奖励，10 份 DLC 追忆对应 20 个奖励。按主条类型分为武器 27、祷告 12、魔法 5、战灰 3、护符 2、其他物品 1。范围读取各自主条的 `base`、`dlc` 或 `unknown`，不靠编号猜测。
- 23 组各 2 个成品，`er:goods:2002907` 有 3 个。`er:goods:2002900` 有 1 个成品，另有 `pending_custom_rewards=1`。其余组该字段为 0。待补数只来自有独立核对依据的未映射组合，不通过“每份都应有两件”推算。
- 101932 的材料组 900054 与同店 101933 的材料组 900055 均要求 `er:goods:2002900`。本版另核对定制参数、组件实体、商户来源登记、同材料的 101933 获取锚点及详情构建摘要。只有证据仍匹配且 101932 未映射时才列待补。基础武器和战灰均不作为该组合的独立兑换选项。待补项不进入三个计数，也没有假造的链接。
- 50 个锚点都需对应追忆 1 份，其中 10 项另付卢恩。`requirements[]` 的 `entity_id` 或 `currency=runes` 二选一，`quantity` 保留原数。用 `acquisitions[].member_id` 进入获取章节并按 `acquisition_id` 定位。同组若有多个成员锚点，费用逐个跟随所属锚点，不累加。

## 支线分歧与错过如何回到正文

[批量查询](../../../src/elden_rag/storage/topic_quest_choices.py) 只读同一详情版次的可见 `exclusive` 和 `failure`。任务、角色关联、起止步骤及转移均须可见，条件须属于起点，字段证据须能回到本版登记的获准来源。跨任务、缺失端点、重复转移编号、无证据或无可见角色的关系不进入索引。不会从相邻步骤、同名角色或普通转移补一条推测路线。

| 任务范围 | 按任务与起点分组 | 互斥 | 可能错过 |
| --- | ---: | ---: | ---: |
| 本篇 `base_game` | 8 | 10 | 4 |
| DLC `dlc` | 9 | 20 | 1 |

[分组投影](../../../src/elden_rag/application/topic_quest_choices.py) 按 `(quest_id, from_stage_id)` 分组。13 条任务共 17 个起点，其中 1 组关联两位角色，转移只计一次。角色用 `characters[].entity_id` 识别主条并去重，用 `characters[].member_id` 进入支线正文，再按 `quest_id` 和 `source.stage_id` 或 `choices[].target.stage_id` 定位。当前 14 位角色的成员均能回到确切正文，其中 1 位的主条没有该支线，若跳主条会遗漏一条失败路径。成员正文无法定位时须排除相关入口并记录缺口，不能在页面临时拼出步骤。

当前 35 条转移均有双语标签。44 个不同步骤均有双语标题、回顾和下一步，其中 24 个有双语预警。双语字段缺失时为 `null`，不据此推断安全或无风险。步骤文字的 `evidence_level` 为 `guide`，转移为 `reviewed_derivation`，所有步骤的 `script_verification_status` 均为 `unverified`。依据仅覆盖 [已登记的 QuestPath 英中来源、Tracker](../../../config/quest_sources.json) 和本地人工映射。不能据此宣称脚本已证实、判断玩家存档状态或承诺所有失败条件都已收录。

## 更新与撤回

1. 先复核[使用边界](SOURCES.md)，按拟使用版次比对两份数据库的构建号、摘要、基线、来源登记、修订和用途。新增输入或改变用途须重新人工核准。任何测试结果均不授予使用权。
2. 追忆更新时从材料组和开店区间两侧独立重算差集，再核对商户、参数、费用和获取编号。若新增定制映射，先取得真实完整成品与获取锚点，更新已绑定的判定和用例，确认同一组合不会同时计入待补与成品。
3. 支线更新时比对原始可见转移与索引，逐个检查成员正文中的任务、起点、目标和转移编号。复核被排除项的来源、可见性及脚本依据。旧的来源名单和版本不得自动沿用到新资料。
4. 权限撤回或证据失效时先停用受影响能力或卸下该版。经授权的维护流程重建并重新挂载后，核对摘要和详情同步移除失效项、旧版响应被拒绝、其他专题仍可独立读取。清理对应私有缓存，不将报告、原始正文或本机路径加入仓库。

## 离线回归

在仓库根目录运行。实库用例复用地图审计的 `ELDEN_RAG_MAP_TEST_ROOT`，指向获准原版 `rag` 与 `detail` 的共同父目录，另需本机已核准的开店表及参数。未设置时跳过实库用例，不能将合成回归记为实库验证。

```powershell
uv run --offline --no-sync python -B -m pytest -q `
  tests/rag/storage/test_topic_remembrances.py tests/rag/storage/test_topic_quest_choices.py `
  tests/rag/application/test_topic_remembrances.py tests/rag/application/test_topic_quest_choices.py `
  tests/rag/interfaces/test_wiki_topics.py tests/rag/interfaces/test_wiki_topics_current.py `
  tests/rag/interfaces/test_quest_rewards.py tests/rag/storage/test_remembrance_visibility.py `
  tests/rag/test_architecture_boundaries.py --tb=short
npm --prefix web run typecheck
npm --prefix web test -- --run src/api/wiki-topics.test.ts src/api/quest-rewards.test.ts src/api/client.test.ts --maxWorkers=2
```

[商店交叉核验](../../../tests/rag/storage/test_topic_remembrances.py) 从本地表核对范围和差集。[支线复核](../../../tests/rag/application/test_topic_quest_choices.py) 比对同版转移与确切成员。[接口实库回归](../../../tests/rag/interfaces/test_wiki_topics_current.py) 使用内存测试客户端逐一检查 50 个获取锚点和 14 位角色的全部相关步骤。逐项详情检查只发生在核验中。接口运行时批量读取两组索引，不打开原始输入文件。
