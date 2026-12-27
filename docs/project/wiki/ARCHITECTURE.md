# Wiki 架构与模块边界

[返回 Wiki 设计总览](README.md)

**建议保留现有 Python 应用、分库只读 SQLite 和 TypeScript 网页。** 先让一个词条的正文、反向引用和搜索命中共用同一组已核验事实。已有索引能回答的查询直接复用，缺少反向索引或分页成本过高时，再为该库生成可单独撤下的投影。个人维护者只需维护原有构建与服务进程。

下文的「现状」来自本地 `8288d2e` 的源码、配置和测试定义。标为「建议」的模块、接口与阈值留待实施。架构专项只读代码与登记，另见[本地数据只读核对](DATA.md)与[来源许可](SOURCES.md)。未验证线上挂载或性能。

## 1. 现状及可复用边界

[项目状态](../CURRENT-STATE.md)记载十库共 17,608 个目录主条。原版、法魂、重回巅峰标准模式三个游戏库沿用 `player-v5`，七份独立图鉴按各自版次登记。独立原版基线供构建和校验使用，不计入用户可选库。主条、配置成员、双语文本和关系记录各有不同的计数单位。

| 环节 | 基线中的实际行为 | 对 Wiki 的约束 |
| --- | --- | --- |
| 标准库与发布 | [knowledge.sql](../../../src/elden_rag/storage/knowledge.sql) 按发布版约束实体、证据、配置、路线、支线、配方及映射。[包构建器](../../../src/elden_rag/evaluation/build/package.py) 调用 [Writer](../../../src/elden_rag/ingest/knowledge.py) 与快照写入器，将标准库绑定到检索库和详情库的摘要 | 这是一条已有的离线构建路径。不能假定十库均保留同构标准库，更不能让网页按请求查询构建目录 |
| 版本与叠加 | [dataset.py](../../../src/elden_rag/domain/dataset.py) 定义 `Release`、`Publication`、`Address`、`Slot` 和显式继承规则。[overlay.py](../../../src/elden_rag/storage/overlay.py) 分别处理标准库与运行库，检查基线身份、构建和文件绑定。[重回巅峰使用只读原版基线](../../architecture/OVERVIEW.md) | 读生效视图。覆盖、清空、未采集、明确缺失、移除分别处理。保留继承依据与原字段归属，禁止按当前原版补空 |
| 挂载与目录 | [datasets.py](../../../src/elden_rag/interfaces/datasets.py) 将原版放在根应用，子库挂在 `/datasets/{id}`，检查子库的双构建、来源和详情到检索的绑定。[api.py](../../../src/elden_rag/interfaces/api.py) 优先用详情仓储建立 [CatalogService](../../../src/elden_rag/application/catalog.py)，否则可用检索仓储 | 从 `GET /v1/datasets` 读取 `api_prefix` 和能力。默认只列挂载库，选择器可用 `include_unavailable=true` 查看不可用登记。目录可用不等于详情或某类关系可用 |
| 读取投影 | [serving_projection.py](../../../src/elden_rag/application/serving_projection.py) 分别准备目录、结构化检索和读取投影，产物有 `catalog.sqlite3`、`structured-search.json`、`serving-reads.sqlite3`。[serving_contract.py](../../../src/elden_rag/storage/serving_contract.py) 绑定生成规则、构建、数据库摘要与可见范围 | 目录投影失配时已有逻辑可从**被选中的真实仓储**重建内存目录。新 Wiki 投影不在请求内重建，不把这种兼容行为当成发布校验成功 |
| 详情与关系 | [schema_v2.sql](../../../src/elden_rag/storage/schema_v2.sql) 已有双端索引、战技绑定、掉落、配方和任务表。[KnowledgeFacade](../../../src/elden_rag/application/facade.py) 分别调用详情、人物关系图、制作服务 | 继续使用 `/v1/entries/{entity_id}/` 下的 `detail`、`relations` 和 `crafting`。通用反查单独演进，保留已有返回模型 |

**运行约束**沿用 [runtime.py](../../../src/elden_rag/config/runtime.py) 的 `local-full`，显式指定数据根及各索引位置。公开正文是同一服务的受限输出。测试夹具和合成样例只用于离线验证，运行时不得借用演示数据、旁库或历史版补齐任何响应。

## 2. 建议的依赖与读写路径

遵循[依赖清单](../../../config/rag/architecture-boundaries.json)和[边界测试](../../../tests/rag/test_architecture_boundaries.py)。下面以 `src/elden_rag/` 为起点，新增文件名仅供实施时定位。每个模块有直接调用方，无需先搭通用插件框架。

| 模块 | 负责什么 | 可依赖什么 |
| --- | --- | --- |
| 新增 `domain/wiki.py` | 定义词条引用、关系类型与两端角色、章节、覆盖状态及校验。复用 `Address`、`DetailContext` 和安全来源字段 | 仅领域内类型，零 I/O |
| 复用 `ingest/standard_links.py`、`standard_quests.py`、`standard_equipment.py` | 将来源中确有依据的关系规范化。新来源先在这里解决标识与证据，保留无法解析的原因 | 领域层。无需重新导入已有有效记录 |
| 复用 `storage/relation_reads.py`、`skill_owners.py`、`guide_links.py`，按需新增 `storage/wiki_index.py` | 按端点和上下文查键，批量取回实体。可选索引只负责持久化、绑定检查、分页和关闭连接 | 领域与配置。构建输入由上层传入，禁止反向导入采集器 |
| 新增 `application/wiki.py` | 单库内组装章节和关系页，按用途筛选字段，统一锚点、缺失原因和来源。跨库时只接收已校验的对照与替换查询能力 | 领域、存储、现有应用服务及分页工具。禁止接收 HTTP 请求或遍历子应用 |
| 按需新增 `evaluation/build/wiki.py` | 离线协调有效视图、投影生成、对账和候选包核验 | 可组合采集、存储及应用层。请求链路不调用它 |
| 新增 `interfaces/wiki_routes.py`，复用 `interfaces/seo_pages.py` 与 `web/src/entry-detail/` | 挂载时注入本库服务、能力和只读解析器。接口层处理参数、状态码和输出，网页只处理导航、选择和展示 | 接口调用应用层。网页通过类型化客户端读接口，无数据库和事实判定逻辑 |

**写入路径（离线）**。先按现有流程核验一组不可变输入。新来源随标准化和快照构建进入同版检索与详情库。旧库从已经核验的仓储读取生效记录。仅在需要额外索引时，把这些记录转成带证据的关系键或地图点，写入全新候选目录，验完再登记。用户反馈保留在独立收件处，不能直接改变事实。

**读取路径（在线）**。由挂载前缀确定唯一库，锁定该进程已打开的版本，验证主条和成员，再按需读详情或关系。解析目标时批量取名称与链接，最后按读者可见范围投影。普通详情请求无需启动跨库搜索，也不逐条调用其他详情接口。接口与公开 HTML 直接调用同一个应用函数，避免服务内部再发 HTTP 请求。

为避免循环调用，把查询拆成互相独立的 `read_links`、`read_matrix` 和 `read_markers`。它们只读已绑定的仓储，供章节和检索共用，不反向请求完整详情。跨库解析由挂载器注入 `ComparisonService`、已绑定的替换结果和受限的目录查询函数，不把含 FastAPI 状态的 `_ComparisonView` 导入应用层。

### 版本和单库隔离

- **身份**沿用 `Address(owner=Release(game, dataset, release), entity)`。页面主条和事实所在的成员分别记录。主条用于链接，具体成员、配置、路线、阶段用于断言。切换语言只改显示。游戏版本、图鉴版次、来源修订与站点目录版本分别传递，参考[图鉴来源版本处理](../../../src/elden_rag/application/mod_source_version.py)。
- **绑定**建议以一个不透明的 `revision` 指向精确发布身份、检索与详情的两组构建 ID 和摘要、叠加基线、实际消费的图鉴或地图清单摘要、投影格式与生成规则。跨库结果另绑定相关双方及对照包或替换规则版本。任何一项变化都使相关缓存和游标失效。不要把内部路径、审核记录或原始摘要拼进网页链接。
- **单库**没有注册表时，保留原版已有的目录、详情与搜索。无可信发布身份时，不推测版次，不启用需要版本绑定的新投影或跨库解析。登记了子库但只选一库时，普通查询不外扩。用户显式要求对照才读允许的目标库。缺少某份可选图鉴只影响该库及其相关链接，必需库校验失败仍执行原挂载错误策略。

## 3. 一条断言支持两端查询

**现状**。[人物图契约](../../../src/elden_rag/domain/relation_graph.py)和[图服务](../../../src/elden_rag/application/relation_graph_service.py)保留有向或对称关系，区分直接事实和剧情推断。现有请求深度 1 至 2，默认每页 50 条，上限 200 条。[关系读取器](../../../src/elden_rag/storage/relation_reads.py)已能双向查掉落和战技，但新版表的 `weapons_for_skill_fast` 只反查默认槽。掉落方法也有返回条数限制。不能将已截断的详情当作反向索引的全集。

**建议**。每个关系类型登记合法端点、方向、正反标签、必要上下文、证据要求和可参与的查询。保留一条有向断言，查入边时只改变阅读视角，不复制一条反向事实。对称边按稳定端点顺序去重。按发布版、来源类型、稳定断言键、两端成员及上下文识别同一断言。相同断言可合并证据，两个不同配方或阶段即使端点相同也要分开。

| 事实来源 | 正查 → 反查 | 必须保留的限制 |
| --- | --- | --- |
| `creature_drop_relations` | 生物可能掉落物品 → 物品可能由哪些生物掉落 | 保留 `may_drop`，不推断必掉或概率 |
| `recipes`、`recipe_ingredients` | 成品需要材料 → 材料用于哪些成品 | 规范到成品指向材料。游戏表原行从材料指向成品，转换时保留配方、用量、产量与解锁条件 |
| `weapon_skill_relations`、[技能归属索引](../../../src/elden_rag/storage/skill_owners.py) | 武器自带战技 → 哪些武器自带。武器可装战灰 → 哪些武器可装 | 分清战技与战灰 ID。兼容关系要有已解析的绑定、可替换默认槽、明确类别及战灰到战技的唯一归属 |
| 支线阶段、路线 | 某阶段给予物品 → 物品在哪一阶段获得。阶段关联地点 → 该地点对应哪些步骤 | `quest_id + stage_id` 定位支线内锚点，路线另带 `route_id`。文字提及、未消歧名称不能升级为奖励或前置 |
| [GuideLinkIndex](../../../src/elden_rag/storage/guide_links.py) | 取已核验的 `source_id` 与 `target_id`，从两端读取同一条图鉴关联 | 只用本图鉴主数据库核验通过的边，保留证据所属条目和限定语。[related](../../../src/elden_rag/domain/guide.py) 仅供延伸阅读 |
| 已审核人物关系 | 原方向和反向角色共用同一 `relationship_id` | 事实和推断分列，保留推断说明。只有人物使用[星图组件](../../../web/src/entry-detail/relation-graph.ts)，普通反查只读一跳列表 |

### 建议接口与失败语义

在所选库的 `api_prefix` 下新增 `GET /v1/entries/{entity_id}/links`。首版限定单种 `kind`、单一 `direction=out|in`、一跳，按需要传上下文和游标。以下是物品反查的**简化契约示意**，占位符不对应游戏记录。

```http
GET /v1/entries/{item}/links?kind=may_drop&direction=in&limit=20
```

```json
{
  "schema_version": "wiki-links-v1",
  "owner": {"game": "eldenring", "dataset": "eldenring", "release": "<edition>"},
  "revision": "<revision>",
  "center": "<item>",
  "direction": "in",
  "availability": "partial",
  "items": [{
    "edge_id": "<edge>",
    "kind": "may_drop",
    "source": "<creature>",
    "target": "<item>",
    "context": {},
    "source_refs": [{"source_id": "<displayable-reference>"}]
  }],
  "next_cursor": null
}
```

同库端点共享 `owner`。从生物正查时应得到相同的 `edge_id`、方向、上下文和证据。示例已到最后一页，覆盖仍然可能不全。只对可见边分页与计数。正文显示的关联数量按对端主条去重，另保留可展开的配置或路线。完整列表按主条分页时先取一页去重主条键，再批量读该页的断言，不按某一页边的数量推算主条总数。

| 条件 | 建议结果 |
| --- | --- |
| 主条存在、该查询受支持且无可见命中 | `200 empty`，仅指本次范围。未采集用 `no_data`，类型不适用用 `not_applicable`，两者都不能断言不存在 |
| 部分来源可见或覆盖有限 | `200 partial`，仅附可展示的行、来源和限制。无权显示的独立章节按既有可用性约定移除内容 |
| 库或中心词条不存在 | `404`，不改投默认库。对已撤回目标取消链接 |
| 旧游标、版本或过滤条件变更 | `409`，丢弃旧页并从当前版本首页重读。非法类型、方向、上下文组合、损坏游标或超限请求用 `422` |
| 必需读取资源损坏或可选索引失配 | 该专用接口 `503`，从能力清单移除相关入口。基础详情仍可读时只停对应章节，不能伪造空结果 |

## 4. 跨库解析先问关系类型

**现状**。有三种操作可把两库的词条放在一起，证据要求不同。

1. **已审核对应**。[ComparisonStore](../../../src/elden_rag/storage/comparison_store.py) 校验清单固定摘要、数据库及当前原版和匹配的 Mod 发布身份。[ComparisonService](../../../src/elden_rag/application/dataset_comparison.py) 按证据展示权和端点存在性过滤。[对照接口](../../../src/elden_rag/interfaces/comparison_routes.py) `GET /v1/dataset-comparisons?entity_id=…` 可双向查询，返回 `matched` 或 `removed`。移除项无目标 ID 和链接。[可比较字段](../../../src/elden_rag/domain/comparison.py)受单位和档位白名单限制。
2. **图鉴替换**。[verified_replacements](../../../src/elden_rag/application/mod_replacements.py) 仅对显式允许的重铸、Graceborne、Clever、鬼武者四份图鉴解析。要求明确替换声明、双语各自唯一且指向同一主条，并核对类型及声明涉及的本体或 DLC。[挂载器](../../../src/elden_rag/interfaces/datasets.py) 生成 `replaces` 和 `replaced_by`，同一原版条目可有多条反向记录。替换不授权继承图标、数值或取得路线。
3. **读者手选对比**。[网页对比入口](../../../web/src/compare-registry.ts)和[对比口径](../../../web/src/compare-basis.ts)允许挑选两条记录，版本或适用条件不同会限制差值展示。手选并排、详情中的 `dataset_diff`、同名或图标相似都不能写回审核映射。

**建议解析顺序**。从源库主条及完整发布身份出发，按用户指定的目标库和用途选择对应或替换读取器。先逐项验证挂载、版次与用途，再检查结果和目标主条。返回独立的对应列表、替换列表及每个目标库的可用性。只有唯一已核验对应且目标详情加载成功后才切库。未知或候选只保留本库入口，多解保留可展示的各项供选择，禁止自动跳首项。目标已移除只展示结论。未启用对照包时保留本库详情和可独立核验的图鉴替换。不通过原版中转推导两个 Mod 互相对应。

例如从原版物品反查两份图鉴的替换记录，若其中一份撤回，另一条记录可继续显示。切换至该图鉴后，详情、图标、出处与下一跳均在目标版次重新读取。旧的原版配置不能随导航进入图鉴。

## 5. 公开正文与交互页共用章节

**现状**。[EntryDetail](../../../src/elden_rag/domain/entry_detail.py) 已有类型化章节、可用性、上下文与来源。[详情服务](../../../src/elden_rag/application/entry_detail_service.py)组装基础内容。交互接口还按构建补充 `mod_item`、替换等数据，再交给[网页章节注册表](../../../web/src/entry-detail/registry.ts)渲染。[公开页](../../../src/elden_rag/interfaces/seo_pages.py)直接读取门面并补图，单独选择章节，图鉴限定概览与证据，再生成合规链接和引文。两端目前没有统一的章节选择和补充流程。

**建议**。在应用层增加一个按词条调用的 `compose_entry`。以同次详情和通过绑定检查的补充数据为输入，先按用途、语言和来源许可过滤，再生成顺序固定的章节。每章有稳定的 `section_id`、类型、可用性、上下文、内容、可见来源与目标引用。锚点用稳定类型及必要的阶段键生成，不依赖标题或数组序号。旧 `entry-detail-v1` 保留原字段和判别类型，新章节先用单独的可选响应模型承载，避免旧客户端解析未知类型。

- **正文**沿用[公开 URL 生成器](../../../src/elden_rag/interfaces/seo_urls.py)和 `/entries/{id}`、`?lang=en`。服务端直接输出可读文字、表格、阶段链接和限制说明。只有通过展示审核的字段可进入 HTML、元数据、结构化数据和预览。图鉴保留[引文筛选](../../../src/elden_rag/interfaces/seo_publication.py)，缺少许可或本语言引文就省略对应内容。所有链接按真实挂载生成并转义。
- **交互页**消费同一组可见事实，另读展开状态、配置选择和分页结果。预览按库合并请求，复用 `POST /v1/entries/summary` 的批量读取能力（现限 1 至 100 个 ID），新增公开预览须走同一字段白名单。并排两栏各自保留库、版本、主条、具体配置与章节锚点，切库取消旧请求。网络迟到的旧版响应直接丢弃。
- **一致性**按相同库、语言和配置比较两端共有的事实键、值、来源、限制与链接。公开页可少列行，不能改变断言或将受限内容藏到脚本数据中。站点地图仍按已挂载目录主条生成，不为每个筛选、地图视野或强化档位创建一份网页。

## 6. 专项查询怎样接入

### 地图与阶段位置

已有 `GeographyData`、`MapPosition`、`QuestStageData` 和获取章节。[原版地标投影](../../../src/elden_rag/ingest/map_projection.py)只接受直接、一致、界内的转换，[原版标记核对](../../../src/elden_rag/ingest/vanilla_markers.py)要求独立依据。这些能力不能证明所有图层和 Mod 都能精确定位。

建议地图以**路线或阶段**为关联单位，用同一份位置索引支持两个方向。

1. 从词条查地点时先枚举获取路线，再按 `route_id` 左连接标记。该键在[标准化导入](../../../src/elden_rag/ingest/standard_equipment.py)中取本版 `acquisition_id`，缺少可靠键时只保留文字。区分物品点、入口、参考点和范围，保留无坐标的制作、初始持有等方式。商人或前置材料的位置可作关联目标，不能变成成品的拾取点。
2. 从视野查词条时，建议新增库内 `GET /v1/map/markers`，要求图层、坐标系版次和界框，先按分格索引取候选，再按精确边界过滤。返回轻量标记、归属条目、路线或阶段锚点及覆盖说明。大范围按格聚合，放大后分页取点。底图独立校验授权和版本，缺图、坐标冲突或图层未知时保留文字与路线，不猜中心点。
3. 人物位置随支线 `quest_id + stage_id` 查询。按 `exclusive`、`failure`、分支组、条件和字段证据解释互斥与错过，位置变更也在该阶段展示。跨任务冲突需双方阶段和独立依据。脚本证据相互矛盾的 `conflicted` 只说明待核验，不能当作玩法互斥。

### 全强化表、质变矩阵与补正曲线

基线的 `weapon_affinities` 可列部分 Mod 武器成员，保留的质变配置可能无法实装。`reinforcement` 在现有详情服务中针对特定 Mod 骨灰，不能直接充当武器全强化表。[补正规则](../../../src/elden_rag/domain/weapon_scaling.py)按资料版本解析不同档位表，[UpgradeSeries](../../../src/elden_rag/storage/scaling_rows.py)检查强化序列连续性和来源一致性。

建议新增库内 `GET /v1/entries/{id}/matrix`，按主条、游戏版本、适用上下文、形态以及所需字段读取一次批量配置。数据按质变和强化等级两个维度组织。响应包含有效坐标轴、稀疏单元格和各单元格的成员、单位、来源、可用状态。固定等级时以质变为行、指标为列，选中质变后展开该行的强化表。选中单元格回到相同配置详情。底层复用详情配置及[补正取证](../../../src/elden_rag/storage/weapon_scaling.py)，避免为每格请求一次详情。

- 同一单元格若有多个无法消歧的成员，保留候选并停止计算差值。不可装备、未采集、未知和已知零值分别表达。缺级不插值、不猜满级。只有适用档位集合经过核验且逐格齐备时，才称为完整矩阵。
- 曲线只绘制同一配置系列中有出处的逐级系数，缺失处断开。字母等级依各库阈值计算，不能把字母当成线性数值。图鉴只有基础数值时保留其原始适用范围。战灰兼容性另从第 3 节的绑定读取，不从质变名称推导。
- Boss 详情复用 `EnemyStat`，按变体、阶段、周目和多人条件分组。异常阈值沿用 `known / immune / unknown`，只有已知值可参与数值比较。机制章节沿用[规则展示投影](../../../src/elden_rag/application/mechanic_presentation.py)，只为明示的影响、适用对象和例外建立带条件的反查，相关链接不自动解释为因果。

### 检索与反查

现有 [目录路由](../../../src/elden_rag/interfaces/catalog_routes.py) 的 `POST /v1/catalog` 负责浏览和名称模式。[检索路由](../../../src/elden_rag/interfaces/search_routes.py) 的 `POST /v1/search` 解析范围、筛选与展示视图。[SearchService](../../../src/elden_rag/application/search_service.py) 已接入[支线与关系候选](../../../src/elden_rag/application/related_candidates.py)和[战技筛选](../../../src/elden_rag/application/skill_search.py)。网页通过[多库队列](../../../web/src/search/multi-queue.ts)分库请求，普通并发上限 4，另留 1 个交互名额。

建议保持名称、结构化事实和描述检索各自的准入规则。名称、别名或图标可以找到候选，只有选定唯一的库内实体后才能作为关系起点。明确的反查条件先取符合关系的成员键，再与 `CatalogService.eligible_entity_ids` 给出的完整允许集合相交。数值条件在同一配置成立，多个获取条件须在同一路线成立。随后才折叠主条、排序和分页，避免在已截断的搜索结果中筛选。

描述检索可将命中的章节、阶段和证据键送入现有候选流程，保留精确名称优先和拒识规则。图鉴阅读关联不参与硬性兼容筛选。可选增强检索损坏时停用该通道，显式请求的硬条件无法核验时返回不支持，不能悄悄去掉条件。跨库结果各自保留页码、失效状态和来源，避免混排不同库的原始分数。

## 7. 索引、成本与失效

**建议先测直读成本**。选择高关联度物品、配置最多的装备、密集视野和没有关联的词条，分别测单库与十库挂载下的冷启动、首屏和翻页。记录 SQL 次数、查询计划、响应字节、P50/P95、峰值内存及新增磁盘体积。若已有索引能稳定分页，就不再复制关系表。出现全表扫描、逐行详情请求或叠加视图被重复展开时，先改成按键批量读取，仍不满足预算才物化。

| 可选投影 | 建议索引与读取方式 |
| --- | --- |
| 单库关系 | 每个文件绑定一个版本。对同一张边表建 `(source, kind, target, edge_id)` 和 `(target, kind, source, edge_id)`，按对端和边键续页，先取可见键再批量补名称。证据通过键关联，避免在双向索引中复制正文 |
| 地图 | `(layer, grid, marker_id)` 限定视野，`(entity, route_id)` 和 `(quest_id, stage_id)` 定位归属。图像与标记分开加载 |
| 矩阵 | 先批量读本库主条成员的有效配置。确需索引时按主条、游戏版本、上下文、形态、质变、等级、成员建键。按请求字段投影，限制单次行列和响应体积，超限按行分片 |

分页参考[现有游标工具](../../../src/elden_rag/retrieval/pagination.py)，绑定版本、中心、关系类型、方向、上下文、可见范围和排序规则。缓存另区分语言与筛选。只缓存有界的结果页，按库释放资源。关系、地图和矩阵的索引可分开校验、单独关闭，不能让一个地图文件失效拖垮整个目录。

## 8. 迁移、门禁与独立回退

**建议迁移顺序**。用战技与武器的自带、兼容两类关系验证章节与接口，先离线比较两端的断言集合，再接入需要额外索引的阶段奖励。只验当前版入口、收藏和对比地址，历史格式无需新增适配。新读取器只在候选库启用，在相同输入下对照旧详情、原始有效行和新响应，分别核对端点、方向、限定条件、证据和缺失原因。差异需解释到具体记录。原表与旧版应用继续可读，避免双写事实。

**十库审批与本机 HTTP 深检要分开记录。** 以下为 2026-12-27 工作树的实际入口。旧版基线只用于定位迁移前的行为。

- [读取树检查](../../../scripts/check_serving_tree.py)和[公开页检查](../../../scripts/check_public_pages.py)各有旧版默认值。检查当前组合时明确选择 `--catalog-version player-v5`，按[三库与基线清单](../../../config/rag/catalog-release.json)和七份独立的[图鉴固定版本](../../../src/elden_rag/evaluation/guide_release.py)逐一核对。逐份传入 `--guide-pin` 前先确认与实际待检包匹配。公开页默认抽样，逐篇核验图鉴另需 `--all-guides`。缺少任何必需输入就标记未验。
- [图鉴整包检查](../../../src/elden_rag/evaluation/atlas_release.py)接收独立审核记录。在 `check_serving_tree.py` 使用 `--catalog-version player-v5 --registry REGISTRY --atlas-review REVIEW --report NEW_JSON`，对照实际挂载的库、两套索引、图文来源和授权摘要。请单独运行这条命令，不能与文本固定清单、重建或迁移操作合并。缺少真实独立审核时，保留未验状态。删除图片登记或改用文本清单会丢失需要审核的对象。
- [目录深检](../../../scripts/verify_catalog_release.py)用 `--port 8937 --current-atlas --deep` 检查当前十库。`--player-v5` 保留旧七库的口径。此处 `--current-atlas` 与读取树检查的 `--catalog-version player-v5` 属于两个不同脚本，不能按同名参数推断检查范围。HTTP 通过只证明当前装配可读取，图文权利与撤回仍由独立门禁核对。

| 已有测试锚点 | 新增验收断言（建议） |
| --- | --- |
| [关系索引](../../../tests/rag/storage/test_relation_graph.py)、[技能归属](../../../tests/rag/storage/test_skill_owners.py) | 去重后正反断言一致，多个配方不会合并。跨页不重不漏，查询计划命中双端索引，默认槽未冒充兼容槽 |
| [叠加证据](../../../tests/rag/storage/test_overlay_evidence_reads.py)、[读取绑定](../../../tests/rag/storage/test_serving_binding.py) | 人为错配基线、生成规则或同 ID 异库数据，确保不会露出旧值。写入中断后仍能读上个完整包 |
| [对照接口](../../../tests/rag/interfaces/test_dataset_comparisons.py)、[替换](../../../tests/rag/application/test_mod_replacements.py) | 撤下单库后无悬空链接，其他已核验关系仍可查。拒绝歧义、过期版次与无权显示的字段 |
| [地图投影](../../../tests/rag/ingest/test_map_projection.py)、[补正](../../../tests/rag/storage/test_weapon_scaling.py)、[支线](../../../web/src/entry-detail/quest-wiki.test.ts) | 跨层同坐标、分支位置变化、缺级和保留但不可用的质变逐项验证。反查返回原阶段和配置 |
| [公开页面](../../../tests/rag/evaluation/test_public_pages.py)、[检索范围](../../../tests/rag/interfaces/test_search_scope.py)、[多库队列](../../../web/src/search/multi.test.ts) | 双语正文、交互页及搜索共用事实一致。撤回后目录、引文、站点地图和缓存均无失效目标。拒绝跨库迟到响应 |

**独立回退建议**。以库和能力为单位登记启用状态，默认关闭新增项。沿用[候选注册与撤回](../../../src/elden_rag/evaluation/build/registration.py)写新文件的思路，保留上套清单和不可变产物。切换通过重新打开已验证组合完成，禁止在线覆写已打开文件。

**来源撤回优先于回退**。恢复旧包前重新应用[资料清单](DATA.md)中的最新禁用决定，按证据键找到受影响章节、正反向链接、计数、搜索摘要和媒体。重新筛选后证据不充分的内容继续关闭。现有词条 HTML 的响应头允许缓存 3,600 秒。切换时应清除可控缓存并复查公开 URL，需随时撤回的新增内容采用重新验证策略。已经分发到客户端的旧副本不能保证立即失效。

| 故障 | 最小撤回动作 | 回退后核验 |
| --- | --- | --- |
| 章节或网页渲染错误 | 只关新章节，复用旧详情与正文渲染器 | 当前入口、收藏和详情主干仍可读 |
| 关系、地图、矩阵或检索增强失配 | 删去对应能力登记并关闭相关读取器。依赖它的硬筛选同时停用 | 基础目录、原检索及其他独立章节不变，旧游标不可串用 |
| 对照包、图鉴替换有误 | 分别停用有问题的解析器或目标版次，刷新双方缓存和公开链接 | 禁止残留反向入口，其他库仍可从本库详情进入 |
| 单库更新失败 | 恢复该库上一套双构建及全部绑定资源，重新核对跨库依赖。若原版基线变更，回退或隔离受影响的叠加库 | 比对挂载能力、已发布身份、目录、代表查询与公开页。无合格旧包时将该库标为不可用 |

**仍待核实**。七份图鉴是否都有与当前包对应的固定版本文件，哪些支线阶段有可展示的定位和冲突证据，各库矩阵的合法档位分母及保留配置边界，以及高关联度反查和密集地图的真实成本。需要逐库对账和隔离实测后才能决定可启用的能力及上限。本页列出的是核验方法，未宣称这些检查已经通过。
