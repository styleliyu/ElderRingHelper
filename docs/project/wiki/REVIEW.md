# 图鉴引文与跨库身份复核

[返回总纲](README.md) · [任务和验收](DELIVERY.md) · [来源限制](SOURCES.md) · [跨库解析](ARCHITECTURE.md#4-跨库解析先问关系类型)

2026-12-27 在本机十库工作树复核，三套游戏库使用 `player-v5`，七份独立图鉴共 3,574 个主条。**736 个图鉴主条需复核，另有 2,213 对身份候选，其中 1 对有冲突。** 来源用途受限 628 条，引文修订有问题 198 条，两者重合 90 条。七份图鉴的来源清单均为 `purpose=evaluation`。本轮没有批准、签发、激活或撤回任何真实资料。

## 离线重算

在仓库根目录使用已装好依赖的 Python 3.11 环境。选择既有十库运行清单和同版只读快照，保留图鉴的来源包、原有图包和映射。使用同一份清单完成两项检查。每次使用新目录，所有报告和队列均留在 Git 忽略的 `artifacts/rag/`。命令完成表示盘点已执行，仍需查报告中的拒绝项和授权状态。

**已有身份队列时，只运行前两项盘点。** 然后使用下文的续审命令传入上期文件和独立留存的摘要，避免丢失撤回记录。

```powershell
$Registry = (Resolve-Path -LiteralPath (Read-Host '本次十库 registry.json')).Path
$Run = 'review-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff')
$Batch = "artifacts/rag/wiki-review/$Run"
$Guide = "artifacts/rag/wiki-guide-gaps/$Run"

uv run --offline --no-sync python scripts/audit_wiki_guide_gaps.py --registry $Registry --run $Run
if ($LASTEXITCODE) { throw '图鉴盘点未完成' }

uv run --offline --no-sync python scripts/audit_wiki_identity.py --registry $Registry --output "$Batch/audit.json"
if ($LASTEXITCODE) { throw '身份盘点未完成' }

# 仅首批建队
uv run --offline --no-sync python scripts/prepare_wiki_identity_review.py --registry $Registry --audit "$Batch/audit.json" --output "$Batch/queue.json"
if ($LASTEXITCODE) { throw '身份队列未生成' }
```

校对图鉴 `summary.json` 的 `registry_sha256`、身份盘点的同名字段与身份队列 `sources.registry_sha256`。版次、数据库、审核依据或展示许可改变后重新核对，不能按条数相同沿用旧结论。

## 打开本机复核工作台

用[生成脚本](../../../scripts/build_wiki_review_desk.py)将同版图鉴拒绝项和跨库身份队列生成一份可离线打开的 HTML。沿用上述变量，首批使用下列命令。若为续审，还要在命令末尾加上 `--previous $Previous`，指向生成本批队列时使用的上一批文件。已有队列也可直接指定其路径。每次输出到 `artifacts/rag/` 下一个未占用的文件。

```powershell
uv run --offline --no-sync python -B scripts/build_wiki_review_desk.py --registry $Registry --identity "$Batch/queue.json" --output "$Batch/desk.html"
if ($LASTEXITCODE) { throw '工作台生成失败，先核对登记、证据和续审链' }
```

直接用浏览器打开生成文件。它包含私有证据摘要和影响范围，不放进站点、发布包或 Git。换批次须重新生成。页尾可核对登记与队列摘要、已失效证据和撤回项。核实结果仍交给下方的独立审核流程，页面不能批准、签发、改库或写回队列。

- 在「图鉴引文」按图鉴、问题或主条 ID 过滤。可分别查看来源受限、修订问题和两者重叠的条目。选择 ERTE 的「修订标识不可展示」可复核 7 条。清空条件后选择「两类修订问题并存」可复核 5 条。受限主条列出的本机关联仅供核对，不能据此推断公开关系。
- 输入完整编号时，先列主条或候选本身，再列受影响的记录或成员线索。若同一主条在不同修订里既被直接引用又需关联复查，两类名单都会标记「命中」，展开后可在首行核对。没有精确命中时按记录内容检索片段，字段名不参与匹配。
- 在「跨库身份」按类别、状态、变更或编号过滤。本批 2,212 对待核、1 对阻断，其中 11 对还要查成员。点记录查看两端及证据摘要。窄屏可从明细返回选中记录。
- 2026-12-28 用现有增量队列和上期文件重新计算，私有产物为 `artifacts/rag/wiki-review/local-08/desk.html`。离线 Chromium 在 320、390、960、1440 像素宽度通过筛选、翻页、空结果、键盘选取及明细核对，未发出网络请求。[回归测试](../../../tests/rag/evaluation/test_wiki_review_desk.py)另覆盖证据漂移、续审链、输出路径和页面数据转义。
- 身份队列的「证据未变」表示本批证据与上期一致。旧线索另有自己的状态，本批 2,213 对中有 640 对旧线索为「有改动」，12 对为「部分」。这些状态都不能代替审核。
- 原版一处地名提示修正改变了目录规则。七份固定图鉴有 125 个本库地点，编号均属于各自的 `er:location:` 目录，无原版 `er:place:` 编号。对照七库内存重建和旧投影，五表共 17,870 行、12 类元数据逐项一致。仅在[限定版本、来源和地点归属](../../../src/elden_rag/application/catalog_binding.py)均一致时复用既有图鉴投影。游戏库按新规则在内存重建，未覆盖真实目录。

## V01 · 先查拒绝原因，再看撤回范围

2026-12-28 本机复跑时，[盘点程序](../../../scripts/audit_wiki_guide_gaps.py)与网页使用同版图鉴卡片。分别核对来源包、图鉴卡片、详情库和目录绑定，读后再查输入摘要。只在能还原已获准显示文字的页面拆分简介、引文和字段，不能从本机卡片补入缺失事实。字段布局使用 UTF-16 的起始、标签末尾、值末尾三个偏移。逐页检查沿用原有正文和引文标准。

[图鉴盘点脚本](../../../scripts/audit_wiki_guide_gaps.py)逐条核对同版来源、检索库、详情库和目录。中英文分别使用[公开详情](../../../src/elden_rag/interfaces/public_detail.py)和[网页渲染](../../../src/elden_rag/interfaces/seo_pages.py)，交给既有 [check_article](../../../src/elden_rag/evaluation/public_html.py) 检查。只读本机数据，不发网页请求。**7,148 个语言页中 5,676 个通过，1,472 个未通过**。1,256 页因来源限制收起正文，完整图鉴验收仍拒绝这些页面。其余 216 页首错为 `guide_reference`，对应 GRACEBORNE 的 34 条和 Clever 的 74 条。修正后还需重跑，首个错误会遮住后续检查结果。

| 图鉴 | 主条 | 拒绝页 | 受限主条 | 仅多修订 | 仅单修订展示 | 两类修订均有 | 假设撤回直接影响 | 公开关联另查 | 本机关联另查 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 重铸 | 2,233 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| GRACEBORNE | 253 | 68 | 0 | 33 | 1 | 0 | 44 | 13 | 0 |
| Clever | 115 | 148 | 0 | 68 | 1 | 5 | 115 | 0 | 0 |
| 鬼武者 | 345 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 黄金时代 | 324 | 648 | 324 | 14 | 0 | 0 | 104 | 0 | 167 |
| ERTE | 126 | 252 | 126 | 20 | 7 | 0 | 77 | 0 | 41 |
| 黑夜时代 | 178 | 356 | 178 | 49 | 0 | 0 | 177 | 0 | 79 |
| **合计** | **3,574** | **1,472** | **628** | **184** | **9** | **5** | **517** | **13** | **287** |

本机词条页按网址保留每个可展示的定位和修订组合，同一链接超过 3 条明细可展开查看。按 3,574 张卡片的来源组件回放，8,924 个链接的地址和顺序不变。当前材料缺少逐句与修订的绑定，仍无法据此判断每个事实应使用哪一版。上表的修订问题与来源限制独立计数，修好引文也不会改变许可范围。

### 处理一条引文

1. 从 `$Guide/queue.jsonl` 取一行，按库、版次和主条 ID 查获准的本机资料。每行只收一个被拒主条，`failures` 分语言，`source_groups` 只列有问题的来源组。比对 `evidence_sha256` 和该库的构建摘要。先核对 ERTE 的 7 个单修订问题，再处理 Clever 的 5 个混合问题，后者需要检查同一篇的多个不同网址。
2. [章节投影](../../../src/elden_rag/application/entry_chapters.py)按单篇内完整网址汇总。若同一网址有多份修订，`multiple_revisions` 要求逐句核对中英文与原始定位。仅当某一已获准修订能支撑全部保留内容时，才可在新稿统一引用。否则拆分有各自证据的内容或撤下无法归属的事实，不挑首版或最新版代替核实。
3. `revision_not_displayable` 表示网址下只有一个修订，但标识未通过展示规则。保留私有原值，核实能否取得同一修订的安全公开标识和使用许可。不能删除标点、截断或拿图鉴版次顶替。上述两类按主条分开统计可得 189 和 14，重叠 5 个，去重后才是 198。遇到 `check_projection` 再查正文、英文证据归属、可见性及结构化引文。
4. 从 `$Guide/withdrawal.jsonl` 查同库、同版次、同 `source_key` 的 `article_ids`。整页来源停用时按 `origin_key` 汇总各修订。当前共 1,938 个库内来源修订键，假设同时停用问题组涉及的 218 个键，按库和主条去重会触及 517 条，其中 51 条在本次双语检查中通过。公开投影下另查 13 条 `link_review_article_ids`。受限主条按本机证据另有 287 条 `local_link_review_article_ids`，不能据此断言某条引用句依赖指定修订。
5. 用 [B01 账本](../../../scripts/audit_wiki_inventory.py) 的 `withdrawal_impact` 按库、版次及来源键核对各产品。去重后的「库、修订键、主条」在 `entities` 和 `rag_chunk` 均为 8,431 组，和全部正文来源一致。`guide_card` 只有 8,343 组，GRACEBORNE 卡片少覆盖 88 组。只查卡片会漏掉正文依赖，图片和其他资产还需按各自授权另查。

保留原包，在独立新包里重审有改动的双语正文、关联原句和署名。重跑两语详情、HTML 和结构化数据校验。实际发布另需[图鉴导入与核验](../../guides/MOD-GUIDES.md)、[十库独立审批与资产绑定](../../../src/elden_rag/evaluation/atlas_release.py)及[完整公开页检查](../../guides/PUBLIC-PAGES.md)。本次未检查在线服务、搜索残留、缓存、设备交互、再分发权或整包发布条件。

## D01 · 先看两端证据，再写独立决定

[身份盘点](../../../scripts/audit_wiki_identity.py)覆盖十库。[待审队列](../../../scripts/prepare_wiki_identity_review.py)重读同一运行清单和快照，只选原版 `1.17.1` 与重回巅峰标准模式 `tht-1.17.1-2026.09.28/regulation-11711000` 两端。当前输入未提供已审对照包，`not_supplied` 不能解释为已确认没有对应。若有已批准的包，单独用身份盘点的 `--comparison-root` 与 `--comparison-sha256` 成对核对。当前建队脚本拒绝含已审包声明的盘点，不能用无包盘点覆盖已有决定。

| 筛选步骤 | 本批数量 | 后续处理 |
|---|---:|---|
| 两库有直接信号的主条对 | 7,945 | 不经原版推断其他 Mod 之间的关系 |
| 缺少必要信号 | 4,974 | 须同时有双语标题相同、详情图字节摘要相同、Mod 主条直指原版主条的旧线索且未核实 |
| 信号满足但歧义或不兼容 | 758 | 核对重名、共享图、类别冲突和一对多，禁止自动择一 |
| 进入复核 | 2,213 | 两端各 2,213 个不同主条。2,202 对仅有主条线索，另 11 对需同时查成员 |
| 其中待审与阻断 | 2,212 待审，1 阻断 | 成员与主条旧状态冲突的 1 对保留 `blocked`。其余 `pending` 均未获批 |

### 处理一对候选

- 在本地 `queue.json` 的 `rows` 定位 `pair_id`。按 `original`、`target` 的库、版次和实体到两端目录核对主条，检查 `member_hints` 和 `flags`。本批 2,213 条主条旧线索均为 `local_only`。同名、同图、同编号、同一旧状态只用于排查。对照同版的独立证据核实两端对象与范围，区分对应、明确替换、已移除和未知。冲突未解时不制作映射。
- 私有复核记录保留 `pair_id`、两端 `original_sha256` / `target_sha256`、整对 `evidence_sha256`、双方依据和审核人。两端指纹分别包含发布身份、媒体绑定、主条与成员、类别、标题、图片摘要和指向对端的旧线索。`pair_id` 只按两库和实体 ID 区分，用于跨版跟踪撤回。任何指纹都不能充当授权。
- 续审时先在新批次重做身份盘点。接着用下列命令替换首批建队命令，`$Previous` 是上一批私有队列，`$PreviousPin` 是上次命令输出并独立留存的 **文件** `queue_sha256`，不能拿文件内 `content_sha256` 代替。按需追加一个或多个 `--withdraw <pair_id>`，只接受上一队列中存在或此前已撤回的索引。

```powershell
uv run --offline --no-sync python scripts/prepare_wiki_identity_review.py --registry $Registry --audit "$Batch/audit.json" --output "$Batch/queue.json" --previous $Previous --previous-sha256 $PreviousPin
if ($LASTEXITCODE) { throw '续审失败，保留前一批并核对输入' }
```

`change` 分为新增、证据变化和未变。当前同版连跑两次，第二批 2,213 对均为 `unchanged`，无失效项。`invalidated` 列出旧证据因变化、退出候选或主动撤回而失效的原因。`withdrawn` 沿续审链保留，主条暂时消失又出现也不会自动恢复。**队列撤回不会修改已建对照包，也不能用来声明游戏内移除。** 已用到旧结论时，先停用所依赖的入口或对照包，再由审核者以剩余有效决定单独制包，核对双向查询及无关入口。

### 交给既有审核流程

1. 运行 `uv run --offline --no-sync python scripts/prepare_comparisons.py schema` 查看 [ComparisonReview](../../../src/elden_rag/ingest/comparison_review.py)。人工新建独立审核文件，逐对比对当前快照与私有复核记录。仅复用核对过的 `base`、`mods` 发布身份和 `original`、`target` 地址。队列中没有可导入的身份决定。既有导入器不读取队列、阻断状态或撤回链，批准前必须另核对最新版队列。
2. 对照审核文件只接受 `matched` 和 `removed` 两种映射决定。前者两端必须是可达主条。后者需要独立移除证据且目标在该版全部实体中不存在，本批在册候选不能直接改为移除。替换沿用[独立入口](ARCHITECTURE.md#4-跨库解析先问关系类型)，未知继续留待核对。每条映射的 [proof](../../../src/elden_rag/domain/dataset.py) 由审核人独立提供目标库归属、来源、修订、定位、许可、用途和已审结论。字段事实另核归属、单位和条件。只有 `local` 权限的证据无法产生可展示映射。
3. [既有制包脚本](../../../scripts/prepare_comparisons.py)的 `build` 另需 `--registry`、`--base-detail`、`--review`、`--approval` 与新 `--output`。批准值绑定**独立审核文件原始字节**，另有包清单摘要绑定生成的数据库。[构建校验](../../../src/elden_rag/evaluation/build/comparisons.py)核验字节、版次及端点，不能核实许可真伪。未获独立批准时止于待审队列。[读取器](../../../src/elden_rag/storage/comparison_store.py)和[展示层](../../../src/elden_rag/application/dataset_comparison.py)还会核对包、当前发布身份、可达性和展示证据。制包不会激活服务。

## 可重复的合成回归

```powershell
uv run --offline --no-sync python -m pytest -q tests/rag/evaluation/test_wiki_guide_gaps.py tests/rag/evaluation/test_wiki_identity_review.py tests/rag/evaluation/test_wiki_identity.py tests/rag/interfaces/test_dataset_comparisons.py
```

[身份交接测试](../../../tests/rag/evaluation/test_wiki_identity_review.py)使用合成快照，验证把队列当作审核文件、错用队列摘要、缺少已审结论都会被拒绝。合成的独立审核包仅使有展示依据的一对可双向读到。撤回队列行后，旧包仍独立存在，换用仅剩本地依据的合成包才不再显示该对应。[图鉴测试](../../../tests/rag/evaluation/test_wiki_guide_gaps.py)检查拒绝归因、来源范围和输出边界。合成结果不计入上表。
