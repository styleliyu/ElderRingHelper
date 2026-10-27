# P3 获取数据收集与验收

2026-09-27；本轮授权：“243项已有候选，再补已有掉落关联的地点；先把这两部分补齐了，然后再进入P3-T2”；用户提供本地游戏目录，并要求“小问题做记录，不要花太多时间”。最新指令“先把P3-T1收尾吧”：本轮243/243候选路径和376/376关联目标地点资料存在性验收通过，完成本轮收尾；P3-T2未启动。P3-T1全范围覆盖仍incomplete；未切当前详情/RAG指针或部署。下文前轮收集记录保留为历史。

## 最新：243候选路径与376关联地点

| 项目 | 上轮 | 本轮 |
|---|---:|---:|
| 冻结获取目标 | 2795 | 2795：本体2176、DLC619 |
| 优先路径候选有资料 | 0/243 | 243/243，均仍待完整条件/语义审核 |
| 优先掉落关联目标有地点资料 | 0/376 | 376/376，包含有明确原版拾取位置的替代途径 |
| 获取记录 | 10788 | 11331，增加543 |
| 有获取/制作路径资料 | 2322 | 2565；本体1984、DLC581 |
| 无获取/制作路径资料 | 473 | 230：本体192、DLC38 |
| 有地点文本 / 缺地点 | 1634 / 1161 | 2108 / 687 |
| 有前置条件文本 / 完整前置条件 | 736 / 0 | 982 / 0；未知提示不算完整 |

来源：既有34文件快照保留；同一MIT修订新增7文件、374176 bytes的`archipelago-b8173e6-placements`，逐文件Git blob/SHA256验证。原版只读快照`data/sources/p10-acquisition/local-game-v13`：1972个归档资产、25399个NPC实例、3901个宝物、1610个事件发放证据、538个直接物品/动作/教程指令、439个赐福实例、57个动作参数行；ESD记录105个奖励命令、28528个函数调用，仅保留审阅。13个输出文件绑定manifest，解析错误0。两个NPC参数ID不在本地表中，未强绑。游戏根regulation.bin与既有来源SHA256 `766521f9508de3a3532df61c45a1c2d93340f1ff7ed8306ab20df761712ca2ab`一致。

采集程序`scripts/collect_p10_local_sources.py`与`scripts/p10_local_source_extractor/`只读Data0–3/DLC，输出指定结构化资料，前后检查归档头哈希、BDT尺寸/mtime及工具/生成器哈希。使用已有.NET和本地SoulsFormats库，不运行mod/游戏/事件脚本，不新增生产依赖；库SHA256 `8c5fb1b520b9ff3bb6f1cb3cd5637942854d980217a1c2f88a2d156dd2ba78f7`。归档公开密钥/路径字典来源[BinderKeys固定修订](https://github.com/JKAnderson/BinderKeys/tree/b95a32c509e35e5b18306c1d37a7778ea4034f38/EldenRing_PC)，Apache-2.0许可随工具快照保留。专有资料仅本地使用，不作为提交/再分发目标。`sd/sd_dlc02`清单核验为音频，未作为地图/事件输入。

本轮修复了三个有明确证据的解析缺口：不同旗标的连续奖励批次；InitializeCommonEvent对地图本地事件的调用（黑夜骑兵1048550710根）；直接物品/动作指令（金色小雕像、29项说明、“母亲啊”）。数量计数旗标不挪作获取旗标，条件不执行；指令语义对照[DarkScript EMEVD定义](https://github.com/AinTunez/DarkScript3/blob/master/DarkScript3/Resources/er-common.emedf.json)。灵药圣杯瓶251按EquipParamGoods 250/251对称替换和消耗标识记录为空瓶状态，不从未锚定的2700奖励候选猜拾取点。

地点采用原版NPC/宝物实例，赐福通过MSB实体ID→BonfireWarp实体ID、Place本地文本和坐标校验。m60/m61 LOD00瓦片位置转换只用于同一世界，规则参考[固定修订的位置采集工具](https://github.com/4laric/er-archipelago/blob/b8173e6a6e3e58137ee11ffd8d6b3a91148917cb/greenfield/tools/datamine_game_areas.py)。376项是“原已有掉落关联目标获得地点资料”，不表示全部原掉落记录都有实例；游牧商人帽子/服装采用明确地图拾取途径，未伪造NPC掉落实例。直线距离和未经核验的通行条件分开。

最终恢复点：`artifacts/rag/p10/p3/priority-expansion-v1/`。

- [package-v6报告](../../../../artifacts/rag/p10/p3/priority-expansion-v1/package-v6/collection-report.json)：11331记录，获取JSONL SHA256 `38ab546b4b00eebb5c5769d65c89c06095192404c5859e8a8884e45394c44db6`。参数、映射器、原清单和4个来源manifest绑定哈希；原P0不变。
- 独立`detail-v2`：build `p5-502757383a9dc88d`；数据库SHA256 `854cf33a6359cfc20bcba4118055f8e21356acec5466a9de8f1bfb5ca63d40ad`。
- [最终验收](../../../../artifacts/rag/p10/p3/priority-expansion-v1/acceptance-v2/report.json)、[619项优先逐项证据](../../../../artifacts/rag/p10/p3/priority-expansion-v1/acceptance-v2/priority-review.jsonl)、[2795项目标缺口](../../../../artifacts/rag/p10/p3/priority-expansion-v1/acceptance-v2/targets.jsonl)：`priority_presence_gate=passed`，工程passed；全范围覆盖failed/退出1。保留`priority_scope_complete=false`，避免把存在性当成语义完成。
- 11331条源→SQLite逐条投影、旗标和source_tags对照；34详情/187制作API、[详情六类审计](../../../../artifacts/rag/p10/p3/priority-expansion-v1/detail-release-audit.json)、旧构建读取均通过。冻结分母、原P0、当前两库指针、public资产哈希不变。
- 聚焦80 passed、1 warning；最终全量`uv run pytest -q --junitxml=artifacts/rag/p10/p3/priority-expansion-v1/pytest-final.xml`：641 passed、1 failed、1 skipped、1 warning，344.57s。[日志](../../../../artifacts/rag/p10/p3/priority-expansion-v1/pytest-final.log)与[JUnit](../../../../artifacts/rag/p10/p3/priority-expansion-v1/pytest-final.xml)保留。唯一失败仍为`tests/rag/interfaces/test_private_deployment.py:31`要求此前授权移除的Basic Auth；未修改部署/该测试，跳过为Windows符号链接权限。发布审计9文件0违规；未改Web，沿用前轮verify。设计/台账/原P1-T1和21任务、语法编译与diff检查均通过。

轻微问题留待后续：多个实例的地点文本较长；部分位置参考文案仍沿用“掉落实例”通用称呼；2个NPC参数无法匹配；786个既有来源行问题保留。未据此推断不可获得或删除目标。230项路径、687项地点及完整条件/语义缺口仍作为P3-T1全范围工作，不阻塞用户指定的P3-T2接续。当前库未切换；回滚仍读取原详情`p5-0b1bb3000392914b`和RAG`p1-4529453fc01e697b`，不删除快照/旧构建或覆盖用户修改。

复现使用新忽略目录：包命令沿下节示例，追加`--placement-snapshot data/sources/p10-acquisition/archipelago-b8173e6-placements --local-snapshot data/sources/p10-acquisition/local-game-v13 --candidate-review artifacts/rag/p10/p3/event-expansion-v1/remaining-path-review.jsonl --prior-targets artifacts/rag/p10/p3/event-expansion-v1/acceptance-v1/targets.jsonl`。详情Builder使用新包/p0并启用已有制作；验收追加上述原版快照、三份MIT快照、`--prior-acceptance`和`--candidate-review`，逐项门禁不可从旧统计猜测。

## 历史：奖励组、对话赠送与地点核验

| 项目 | 首轮收集最终结果 | 本轮续补结果 |
|---|---:|---:|
| 冻结获取目标 | 2795 | 2795：本体2176、DLC619 |
| 获取记录 | 10342 | 10788，增加446 |
| 有获取记录的目标 | 2162 | 2283，增加121 |
| 有获取或制作资料的目标 | 2201 | 2322；本体1800、DLC522 |
| 无获取/制作路径资料 | 594 | 473：本体376、DLC97 |
| 有地点文本的目标 | 1632 | 1634；1161项仍缺地点 |
| 有需求文本 / 前置条件文本 | 591 / 412 | 591 / 736，条件文本含未知提示 |
| 完整前置条件 / 逐目标语义审核 | 0 / pending | 0 / pending，覆盖门禁未通过 |

复用原34文件快照，没有新增采集来源或许可范围。新增记录为46首领奖励、100对话奖励、75拾取、99NPC地图掉落参数关联、126宝箱。明确的奖励根只能延伸到连续且同一正旗标的行；遇缺行、另一明确根或变旗标即停止。共享旗标的非连续行不归并；零旗标只读取明确调用的首行。原记录ID保留，不挪用原地点描述中的其他物品名称。

对话分支按来源逐条保留，不把不同路径的旗标拼成合取条件，不补人物身份、可重复性或“无门禁”。宝箱来自明确MSB记录，`in_chest=2`不是宝箱；NpcParam地图掉落也不证明具体实例、人物身份或实际可达。本轮新增来源行问题49项（10对话根缺本地行、5宝物旗标冲突、34实体未映射），连同首轮737项共786项保留。

地点候选核验2457个旗标；只有单一实测位置、同一地图、唯一赐福旗标及本地名称/坐标一致才保留。24个派生位置、670个歧义/缺位、610个跨地图候选排除；3个共享奖励根位置不下放。90条记录增加中文赐福直线距离参考，净增加2个地点目标；参考距离不保证可通行路线。`disableParam_NT`针对NT版打包，未作为正式版地点停用判据，参见[Paramdex字段定义](https://github.com/soulsmods/Paramdex/blob/master/ER/Defs/BonfireWarpParam.xml)。没有把所有空间候选或现有地点文本标成已通过语义审核。

最终文件位于`artifacts/rag/p10/p3/event-expansion-v1/`：

- [package-v2报告](../../../../artifacts/rag/p10/p3/event-expansion-v1/package-v2/collection-report.json)：10788记录；获取JSONL SHA256 `27c38a355ad036ae276aff8e12fac4f66cdb3f356b0a0dac8124348fba5e1eab`。实际消费的六个参数文件、映射脚本、两份来源manifest均绑定新包哈希；验收拒绝输入变化。
- 独立`detail-v1`：build `p5-16b4b03981d40ffd`，数据库SHA256 `656063ed924678039b5f37fb09590f7ff0a2f7bcb643b52e3f6530929ea97719`。
- [acceptance-v1/report.json](../../../../artifacts/rag/p10/p3/event-expansion-v1/acceptance-v1/report.json)、[2795项目标](../../../../artifacts/rag/p10/p3/event-expansion-v1/acceptance-v1/targets.jsonl)、[逐来源处理](../../../../artifacts/rag/p10/p3/event-expansion-v1/acceptance-v1/source-triage.jsonl)：工程passed，覆盖failed，退出1/incomplete。
- [473项剩余路径清单](../../../../artifacts/rag/p10/p3/event-expansion-v1/remaining-path-review.jsonl)及[绑定报告](../../../../artifacts/rag/p10/p3/event-expansion-v1/remaining-path-review-report.json)：243项有参数/商店候选待核验，230项在本轮审阅表无候选；候选存在不等于获得路径，不适用均未下结论。清单SHA256 `7238ef48d7a99b91babd4272a8b49d03708b3478c373e6100c2862784cd4a342`。

验证：映射回归22项、详情/接口聚焦合计62 passed、1 warning。10788条记录逐项比较源→SQLite及获取旗标，22个本体/DLC详情案例和187个制作产物API通过；[详情审计](../../../../artifacts/rag/p10/p3/event-expansion-v1/detail-release-audit.json)六类检查passed、0违规。[两项输入拒绝探针](../../../../artifacts/rag/p10/p3/event-expansion-v1/input-rejection-probes.json)确认参数/映射代码哈希被改后，在写报告前拒绝，未改真实输入。发布审计9文件0违规；语法编译、设计/绑定台账、文档链接及diff检查通过。未修改Web，前轮110测试与verify证据保留。

本轮全量`uv run pytest -q --junitxml=artifacts/rag/p10/p3/event-expansion-v1/pytest-delivery.xml`：623 passed、1 failed、1 skipped、1 warning，1105.90s，退出1；[日志](../../../../artifacts/rag/p10/p3/event-expansion-v1/pytest-delivery.log)和[JUnit](../../../../artifacts/rag/p10/p3/event-expansion-v1/pytest-delivery.xml)保留。唯一失败仍是`tests/rag/interfaces/test_private_deployment.py:31`要求此前独立授权移除的Basic Auth，未修改部署或该测试；跳过为Windows符号链接权限限制，警告为Starlette现有弃用提示。没有本轮新增失败，覆盖验收失败另行记录。

复现使用首轮相同的收集快照与quest-source-v1，包命令的`--destination`改为新的忽略目录；详情同样生成独立目录，验收命令指定新包/新详情/两批快照和新的报告目录，不覆盖上述版本。首轮最终包/报告及本轮探索package-v1均保留，本轮验收只引用package-v2。

恢复从473项目标的候选清单开始，先为243项候选补明确物理位置/发放调用及完整条件，再为230项寻找可核验来源；1161项地点和2795项语义审核仍需完成。冻结分母SHA256仍为`c0b20f40b003aebd33b43923dc6b5290018220a3527c4bda3c1243bf39f5e37f`；冻结输出、原P0、当前详情/RAG指针及public资产未变。旧库只读可用验证通过，未真实切换指针。P3-T2至T5仍等待本单门禁。

## 历史：首轮收集与验收结果

下列记录对应`collection-v1`首轮交付，仅作历史证据；当前状态、最终输出和下一步以上节为准。

| 项目 | 收集前 | 本轮最终结果 |
|---|---:|---:|
| 冻结获取目标 | 2795 | 2795：本体2176、DLC619 |
| 获取记录 | 4786 | 10342，增加5556条 |
| 有获取记录的目标 | 1632 | 2162，增加530项 |
| 有获取或制作资料的目标 | 1632 | 2201，包含39项弹药制作路径 |
| 无获取/制作路径资料 | 1163 | 594：本体467、DLC127 |
| 有地点文本 | 1632 | 1632；1163项仍缺失，文本存在不等于地点已审核 |
| 有需求文本 | 0 | 591；包括标价、交换材料和制作材料 |
| 有前置条件文本 | 0 | 412；包含未知提示，不代表条件已完整核验 |
| 完整前置条件与逐目标语义审核 | 0 | 0；2795项仍待完成 |

最终数据包：[package-v7报告](../../../../artifacts/rag/p10/p3/collection-v1/package-v7/collection-report.json)。独立详情构建：`p5-04cd69e4e20cf6e0`，位于`artifacts/rag/p10/p3/collection-v1/detail-v3/`。最终验收：[report.json](../../../../artifacts/rag/p10/p3/collection-v1/acceptance-v4/report.json)、[2795项目标与缺口](../../../../artifacts/rag/p10/p3/collection-v1/acceptance-v4/targets.jsonl)、[逐来源处理清单](../../../../artifacts/rag/p10/p3/collection-v1/acceptance-v4/source-triage.jsonl)。所有数据、私有路径和原文均留在Git忽略目录。

获取JSONL SHA256：`15574895ebf3f96aaffc2a2d977298e6fc177fd0f314b02b0a3434d1eb4d1579`。分母仍为冻结v3的`c0b20f40b003aebd33b43923dc6b5290018220a3527c4bda3c1243bf39f5e37f`；全部冻结输出、原P0文件、当前两库指针和public-demo资产哈希未变。构建数据库/manifest/脚本哈希见最终验收和构建审计，不使用探索期包或旧报告代替最终证据。

## 来源与导入边界

收集同一既有来源`4laric/er-archipelago`的固定修订`b8173e6a6e3e58137ee11ffd8d6b3a91148917cb`：两批共34文件、5890123 bytes，包含两份LICENSE/PROVENANCE。第二批21文件逐个匹配该修订的Git blob及SHA256，LICENSE与已有许可快照字节一致；第一批13文件绑定固定修订URL和SHA256。许可按[固定修订PROVENANCE](https://github.com/4laric/er-archipelago/blob/b8173e6a6e3e58137ee11ffd8d6b3a91148917cb/PROVENANCE.md)区分原版派生表、随机化逻辑与另行许可的Wiki层；本轮不导入随机化规则、CC BY-SA Wiki层或第三方代码执行。游戏资产和完整参数不再分发。

- 商店：690源行与本地参数比对；602条新记录，包括45条确认材料成本的零价兑换。55条记录有交换材料，445条原记录补充需求/来源。缺材料依据的69条零价归还/兑换暂不新增，19条实体未映射。价格0保留为数值，不能解释成免费领取。
- 敌人掉落：按来源明确的连续掉落组边界重新核验，遇缺行或另一NPC直接引用的根即停止。导入4691条去重后参数关联；640源行实体未映射、8个零权重槽位排除。概率、放置、复活和同名人物身份未由参数猜测；只有原审阅掉落关系可绑定来源实体。
- 首领奖励：109组固定奖励映射对照本地地图ItemLot和获取旗标，107条记录通过槽位核验。一处旗标不一致排除并记录冲突；地图代码不强译成地点，不从旗标或相似名字猜首领实体。
- 制作：复用现有RecipeImporter，187配方、458材料边、39补充弹药均通过既有哈希和跨文件核验。148个P0已有产物增加获取记录；39弹药继续由原详情构建器补充，不改P0实体目录。数量、每次产出、解锁状态保留；英文解锁提示不翻译成事实，未记录额外配方旗标不能证明所有制作条件均不存在。
- 任务奖励：按当前审阅映射重新构建现有许可的41条任务、404阶段、448转换，验证后复用8条奖励。证据保持攻略级，完整条件仍未知；未接入运行期quest表或打开master gate，不提前交付后续Wiki任务。
- 地点/条件候选：商店旧地区继承被merchant_shops表明确纠正，本轮602条新商店记录不采用该地区。8996个条件根中4377 unreadable、3435 budget_capped、1184 complete；complete仍不是合取结论，缺行也不代表无门禁。未导入任何条件根作为条件判定，空间表、事件共现、未审阅任务奖励均留在逐来源清单中。

最终[映射拒绝清单](../../../../artifacts/rag/p10/p3/collection-v1/package-v7/mapping-issues.jsonl)按来源行计737项，包含未映射、零权重、未确认归还和旗标冲突；不等同于737个不同目标缺口，10812次参数关联去重另计。594个无路径目标逐项保留，不因可能是占位、异体或未使用参数而删减。

## 实现与验证

新增`scripts/collect_p10_acquisition_sources.py`执行固定修订下载、限量/重试、Git blob与SHA256核验；`src/elden_rag/ingest/player_acquisition.py`负责离线映射；`scripts/build_p10_acquisition_package.py`生成独立P0包；`scripts/accept_p10_acquisition_package.py`执行固定分母验收。新目录拒绝覆盖；路径须在Git忽略范围，源快照验证所消费文件的manifest绑定。未新增生产依赖、SQLite schema或持久化格式；对应回归在`tests/rag/ingest/test_player_acquisition.py`。

- 最终聚焦：`uv run pytest tests/rag/ingest/test_player_acquisition.py tests/rag/application/test_entry_detail.py tests/rag/interfaces/test_search_interfaces.py -q`：49 passed、1 warning。覆盖零价、材料缺口、连续组边界、同名不绑定、条件未知、哈希/绑定拒绝、配方数量与旗标、首领奖励冲突和不执行第三方源码。
- 最终验收脚本返回1，报告`engineering_validation=passed / coverage_gate=failed / status=incomplete`。10342条源记录与SQLite的ID、地点、条件、来源、可重复性逐项一致；13个本体/DLC详情代表案例及187个制作产物接口通过，数量、材料边、版本和未映射解锁未丢失。空获取仍为no_data，不显示不可获得。
- `uv run elden-rag audit-detail-v2 --output-root artifacts/rag/p10/p3/collection-v1/detail-v3 --project-root . --report artifacts/rag/p10/p3/collection-v1/detail-release-audit.json`：passed，6类检查、0违规，包含manifest/schema、质量报告、SQLite完整性/外键、表计数/哈希、RAG投影不变和public边界。
- RAG沿原`p1-4529453fc01e697b`：19618文档、13988块及内容哈希不变；原当前详情`p5-0b1bb3000392914b`可由只读reader打开，4786条记录仍可用。这是旧库可读取验证，没有真实切换/恢复当前指针。
- `uv run elden-rag audit-release --project-root .`：passed，9文件0违规。`compileall`、`git diff --check`、设计语义/绑定台账和本地文档链接检查通过；6阶段21任务及P1-T1原文保留。前轮Web110测试及verify证据保留；本轮未改Web，未重复运行其验证。
- 最终`uv run pytest -q --junitxml=artifacts/rag/p10/p3/collection-v1/pytest-delivery.xml`：610 passed、1 failed、1 skipped、1 warning，301.97s。[日志](../../../../artifacts/rag/p10/p3/collection-v1/pytest-delivery.log)与[JUnit](../../../../artifacts/rag/p10/p3/collection-v1/pytest-delivery.xml)保留。唯一失败为既有`tests/rag/interfaces/test_private_deployment.py:31`要求此前独立授权移除的Basic Auth，本轮没有修改部署文件/该测试；跳过为本机符号链接权限限制。数据覆盖失败与这个既有部署测试失败分别记录。

## 重现与恢复

复跑必须使用新的Git忽略输出目录，不覆盖上列最终包、构建或验收报告。来源下载使用收集脚本；已验证快照可直接复用。数据包命令：

```powershell
uv run python scripts/build_p10_acquisition_package.py --snapshot data/sources/p10-acquisition/archipelago-b8173e6-tables --boss-snapshot data/sources/p10-acquisition/archipelago-b8173e6 --quest-root artifacts/rag/p10/p3/collection-v1/quest-source-v1 --destination artifacts/rag/p10/p3/collection-next/package
```

详情使用现有`DetailSQLiteBuilder(p0_root=新包/p0, output_root=独立新目录, include_crafting=True).build()`。验收使用`accept_p10_acquisition_package.py --package 新包 --detail-root 独立详情目录 --snapshot 第一批目录 --snapshot 第二批目录 --destination 独立新验收目录`。源码和输入哈希应与报告对照，变化则需要新验证。

首轮方案没有激活待验收库，回退读取仍使用原当前详情指针；资料保留供后续补全，不删除任何旧库/用户修改。首轮验收曾剩594项路径、1163项地点及全目标完整前置条件/语义缺口；本轮续补后的恢复点见上节。每项不适用结论也须依据，通过门禁后才可按原依赖实施P3-T2至T5，不能用自动检查代替人工语义审核。
