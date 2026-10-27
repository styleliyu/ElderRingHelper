# P3 当前进展与阻塞证据

最新（2026-09-30）：P3-T5已补完冻结484候选分类和逐项审阅结论，新增54条local-only关系与旧22条合计76条，涉及66候选；224条来源决定及未知、形态、同名歧义、非人物原因均可追溯。独立库p5-3ac01c0fff6a8f4d的目录/邻域、local/public REST、旧库与详情审计通过，Web128测试和Edge1440/360八项旅程通过，全量699 passed/1 skipped/1 warning通过。关系覆盖保持partial/incomplete，不称全部隐含剧情已审核；P3-T1/T3和阶段门禁不变。详见[P3-RELATIONS.md](P3-RELATIONS.md)。下文各日期记录为历史快照。

最新（2026-09-27）：“完成P3-T4”已落实Wiki支线与正文跳转，证据见[P3-WIKI.md](P3-WIKI.md)。新独立库p5-537db4bd7c10f002保留41流程/43角色/404稳定阶段/448显式转移；三流程393审核片段、43角色/29目标HTTP、6个1440/360键盘/返回旅程、Web124测试、旧reader/旧库/关闭/public隔离和详情审计通过。其余未审核正文仍纯文；下文获取/装备/敌人历史证据与缺口保留，P3-T1/T3及阶段仍未关闭；P3-T5未执行，未激活或部署。

2026-09-27装备交付时的历史快照：“完成P3-T2”；此前获取优先子集已收尾：243/243候选路径有明确获取资料，376/376已有掉落关联目标有地点资料；11331记录覆盖2526目标，另39项制作路径。原版只读快照、离线构建和工程验收通过，全范围仍有230项路径、687项地点及完整条件/语义缺口。P3-T1整单与P3阶段未标完成；本轮依“完成P3-T2”已完成装备数值全链和固定分母验收，1条原始无效强化预设已核验并隔离；详见[P3-EQUIPMENT.md](P3-EQUIPMENT.md)。T3–T5未实施，获取全范围和P3阶段仍未关闭。六阶段21任务和P1-T1原文保持。最新恢复点为priority-expansion-v1/package-v6、detail-v2（p5-502757383a9dc88d）、acceptance-v2；见[P3数据收集与验收](P3-DATA-ACCEPTANCE.md)，下文前轮证据保留为历史。

## 当前结果

获取区块此前忽略API已有的前置条件/需求，且获取记录的需求只接受字典，而P0模型实际允许列表。现在保留字典、列表和null的原义，显示多种获取方式各自的条件；空列表和未知均不解释成“没有前置条件”。结构化条件可展开查阅，纯文本DOM不会执行其中的HTML。

每条获取记录增加可选`game_version`与安全`source_refs`，不再只能从区块合并来源判断是哪条获取方式的依据。旧字段保留；版本未知继续null，不从第一条记录复制给其他记录。public-demo逐记录来源继续使用当前发布来源，移除私有路径和私有来源标识。

同名地点翻译此前任取第一个候选。现在只有完整候选范围内唯一的适用实体才显示译名；同名形态、翻译缺失或命中上限保留原位置文本，不猜链接。未知获取地点显示尚未核验；非重复标识不再扩写成未经来源证明的“每周目一次”。

修改文件：`src/elden_rag/domain/entry_detail.py`、`src/elden_rag/application/entry_detail_service.py`、`web/src/entry-detail/registry.ts`、`web/src/styles.css`及对应两个测试文件。条件文本和原始记录可折行；已有P1/P2和部署修改保留。

## 收集前的固定分母与根因（历史）

[逐项覆盖报告](../../../../artifacts/rag/p10/p3/acquisition-audit-v1/report.json)与[2795项目标清单](../../../../artifacts/rag/p10/p3/acquisition-audit-v1/targets.jsonl)由[只读调查脚本](../../../../artifacts/rag/p10/p3/audit_acquisition.py)生成。报告只能写到新目录，拒绝覆盖；冻结v3全部输出哈希、目录/来源输入、当前详情库及指针哈希均与P1一致。

| 项目 | 本次核验 |
|---|---|
| 获取目标 | 2795：本体2176、DLC619；未删减分母 |
| 有获取记录 | 1632个实体、4786条；源和当前SQLite的记录ID集合一致 |
| 没有获取记录 | 1163个实体 |
| 获取地点/方式 | 各1632项投影存在、1163项缺失；存在不等于语义已审阅 |
| 前置条件 | 2795项全部缺失，仍pending |
| 源记录附加信息 | 4786条的prerequisites、requirements、source_entity、earliest_stage、is_repeatable均未填写 |

`scripts/build_p0_knowledge.py::build_acquisitions`从已有位置表、ItemLot/ShopLineup参数绑定获取记录，但明确把五项附加信息设为null。4786条全部进入当前库，未发现整条记录在解析或构建阶段丢失；条件缺口涉及源解释/映射与语义审核，不能由前端修复、重新构建原样输入或填默认值解决。本次另修复了列表需求在详情类型中无法表达和UI未展示条件的问题。

现有Archipelago来源的本地LICENSE为MIT，PROVENANCE说明派生原版数据及另行许可的Wiki证据层。本地实际快照只有已引入的位置/商店/掉落表，未发现PROVENANCE提及的完整questline_conditions语料；不能把说明中提及的文件当成本地已具备的数据。许可文件和已有source manifest均绑定哈希。本次仅核验既有本地来源；没有下载、导入新来源，也不扩大public-demo或再分发授权。

## 阶段门禁和恢复条件

EXECUTION.md仍要求P3-T1“未达覆盖不标完成”。用户指定优先补齐243项候选路径与376项关联地点后进入P3-T2，两项存在性门禁本轮均passed；已同步DESIGN和台账依赖，允许接续独立装备数值工作，P3全范围退出门禁保持。获取优先收尾后，本轮按明确“完成P3-T2”已完成装备数值任务；整单剩余数据/审核缺口保留，小问题记录后续。

P3-T1全范围后续需要230项获取路径、687项地点和完整条件/语义证据；不适用、无前置条件也须依据，不能凭空列表认定。用户提供游戏目录已用于原版Data0–3/DLC只读结构化提取，mod数据未导入；不再把“缺本地MSB/EMEVD/ESD输入”作为当前阻塞理由。缺口/冲突继续保留在固定分母中，后续改动仍生成新不可变构建并验证API/覆盖与旧库读取。

P3-T2装备自身强化/质变数值和单位验证已完成（不包含玩家加成/最终伤害），33554字段和正常可用变体通过，1条原始强化源冲突隔离。P3-T3基础数值工程已实施，48项映射及全部实战条件仍待审核，恢复点见下文与P3-ENEMIES.md。P3-T4已在后续独立库接入Wiki与稳定阶段，见P3-WIKI.md；此前所述无quest表与master gate关闭只适用于当时的本地旧库。P3-T5全局目录/星图工程与484项逐ID核验已完成，但分类/关系语义审核仍为0/484；已有22条边不能代替完整人物审核，见P3-RELATIONS.md。

## 前轮工程验证与回滚（历史）

- `uv run pytest tests/rag/application/test_entry_detail.py tests/rag/interfaces/test_search_interfaces.py -q`：40 passed、1 warning。覆盖列表需求、逐记录来源、public隔离、同名地点负例和原详情/接口契约。
- `npm --prefix web run verify`：16文件、110测试；typecheck、build、audit:release通过，静态发布5文件0违规。新增DOM验证多方式/版本不串、partial记录、未知与零/false、HTML纯文本和条件原始记录默认折叠。
- `uv run pytest -q --junitxml=artifacts/rag/p10/p3/pytest.xml`：601 passed、1 failed、1 skipped、1 warning，306.13s。唯一失败为`tests/rag/interfaces/test_private_deployment.py:31`仍要求已被先前授权移除的Basic Auth；本轮未修改部署文件或该测试，P1/P2已有同一失败。跳过为本机符号链接权限限制。
- `uv run elden-rag audit-release --project-root .`：passed，9文件0违规；`compileall`与`git diff --check`通过。设计语义和绑定台账审计通过；P1-T1原文和21个任务保留。
- [Web验证日志](../../../../artifacts/rag/p10/p3/web-verify.log)保存最终条件折行样式加入后的验证结果；CSS调整后未重跑与其无关的Python全量。
- 原[开始快照](../../../../artifacts/rag/p10/p3/start.json)与本轮[Python日志](../../../../artifacts/rag/p10/p3/pytest.log)/[JUnit](../../../../artifacts/rag/p10/p3/pytest.xml)留在忽略目录。没有真实玩家试用、全阶段浏览器旅程或数据覆盖完成证据。

没有SQLite schema/data迁移、新build、指针激活、生产依赖、模型请求或部署。回滚本轮获取投影和renderer改动即可，已有数据库/指针无需恢复；应保留同文件里的P1/P2修改，不能直接重置整个工作区。新增响应字段可选，旧响应继续可显示。

## 历史：数据收集与验收续做（2026-09-27，已执行，覆盖失败）

授权：项目所有者“完成数据收集和验收”，继续P3-T1来源补全、离线构建和数据验收。现有冻结目录、旧构建和已有修改保留。

当前方案已执行：收集固定修订原版派生表，逐文件绑定许可/版本/哈希；与本地参数核验后，复用既有审阅配方和攻略级任务奖励生成独立P0包、详情库及逐项验收。第三方Python表只按AST字面量读取。商店地区继承、零价归还、零权重掉落、旗标冲突和条件根共现均不推断成有效路径/无门禁；未知保留。

已完成34文件、5890123 bytes的收集；两批清单位于data/sources/p10-acquisition/archipelago-b8173e6*/manifest.json。8996条任务条件根均不作为判定导入；4377 unreadable、3435 budget_capped、1184 complete的限制已记录。

首轮输出collection-v1/package-v7、detail-v3、acceptance-v4保留为历史。本轮在event-expansion-v1/package-v2续补446记录：46首领奖励、100对话奖励、75拾取、99NPC地图掉落关联、126宝箱；奖励组只沿明确根连续核验，不按共享旗标猜同组。90记录补直线地点参考，地点目标净增2。最终10788记录、独立detail-v1（p5-16b4b03981d40ffd）、acceptance-v1通过逐记录/旗标对照、22详情/187制作API、详情六类审计与旧库读取。冻结目录、原P0、当前两库指针及public资产哈希不变；覆盖脚本退出1，报告incomplete。修改文件、命令、哈希与验证见P3-DATA-ACCEPTANCE.md。

恢复点：[最终验收](../../../../artifacts/rag/p10/p3/event-expansion-v1/acceptance-v1/report.json)、[2795项目标缺口](../../../../artifacts/rag/p10/p3/event-expansion-v1/acceptance-v1/targets.jsonl)及[473项路径候选清单](../../../../artifacts/rag/p10/p3/event-expansion-v1/remaining-path-review.jsonl)。本体376、DLC97项无路径；243项有候选待核验，230项在本轮审阅表无候选。下一步补明确物理位置/发放调用及完整条件，再核验1161项地点；不适用也须依据，未激活待验收库，不跳过后续依赖。没有模型调用、发布或部署。

## 敌人任务本轮恢复点（2026-09-27）

P3-T3基础参数工程已实施，完整数据验收仍阻塞。固定357实体/6069字段、309基础映射/414变体/7038原字段和414绑定链核验通过；48项映射和区域/周目/联机/动态效果/免疫仍待审核。新库p5-8424fef250dfdc2d仅作本地验收，获取11331记录、装备83506数值行和当前指针保持。16 API、8浏览器组合、Web115测试、67聚焦与六类详情/旧reader/public审计通过；全量661 passed/1已有Basic Auth失败/1跳过。完整数据gate=incomplete，T4/T5未推进；精确文件、报告、命令和后续输入见[P3-ENEMIES.md](P3-ENEMIES.md)。
