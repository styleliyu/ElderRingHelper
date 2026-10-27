# P6 职责整理与总验收

2026-10-03，依据“直接完成整P5与P6吧”推进。最新授权允许P6工程与文档审计独立接续；不会据此把尚无凭据/真实运行/人工审阅的P5或P3遗留数据覆盖改写为通过。

## 方案与执行顺序

1. 冻结本轮修改前SearchService源码、配置、当前只读build和开发输入；保留已有全部工作区修改，不以Git HEAD替代当前行为基线。
2. 分别提取独立的计时记录、投影证据批量读取/补水复用、公开来源与结构化事实投影帮助函数；服务保留编排、响应模型、排序/分页及原调用入口，不引入新依赖或通用插件框架。
3. 对local/public、现行/旧分组开关、开发查询、全分页、实体详情及错误进行前后完整JSON对照；时间仅排除明确字段，其他任何差异先定位。复跑旧代码检查整项回滚。
4. 同步README、架构、评测和文档导航；逐FB/REQ列工程/数据/模型与人工门禁结果，完成Python全量、Web verify及release audit。
5. 实际供应商与人工输入具备时接续P5-T2；否则保存具体恢复点和非通过结论，不声称P5/P6或整个P10全部关闭。

## 当前状态

- P6-T1：已完成职责提取、436项固定行为对照及旧代码回滚；聚焦28项通过。
- P6-T2：文档同步和逐项审计已执行；完整门禁因P3数据及P5真实运行/人工缺口未通过，保持阻塞。全量803 passed/2平台skip/1已有警告通过。
- P5-T2：已检查进程中相关供应商凭据环境变量，未发现可用值；运行配置默认disabled。Web BYOK为服务进程内存会话，未保存到磁盘/浏览器，不能从此CLI读取。未扫描无关账号/凭据，不读取其他应用秘密。已请求可用API配置位置/环境变量名称；没有实际模型请求或人工语义通过结论。
- 数据：P3-T1路径/地点及完整条件审核、P3-T3敌人映射/实战语义缺口保持，不扩大为本轮数据补全。

## 恢复与回滚

本轮资产保存于忽略目录`artifacts/rag/p10/p6/`。已存在的P5草稿和所有旧run不改写；P1-T1全文、六阶段21任务、旧评测/冻结数据、正式配置和当前库指针保持。不发布或部署。

源码快照仅用于离线比较/恢复本轮提取，不通过git reset覆盖用户修改。精确文件、命令、差异排除项、测试结果和逐项门禁见下文。

## 提取与固定行为证据

`application/search_projection.py`接管证据归属/结构事实、quest来源去重、公开来源/关系/详情白名单及补水复用。`application/search_timing.py`接管可选计时。`search_service.py`减少265行，保留原响应模型及导入路径、`_projection_evidence_map`等原方法入口；公开投影委托保留原class method回调语义。排序、权重、候选召回、分页、Hybrid准入及配置均不变。

CodeGraph核对了投影到证据/来源的调用链与批量读取动态分派；随后按实际源码逐职责提取。原服务快照SHA256为`fed487ea23139578d778ede51a39498076cd843d7ed766bb973a1210ff0d478d`，在忽略目录`search_service.before.py`。比较脚本使用96条P1 dev查询、5条P10工程查询全分页，以及本地/公开profile、现行/旧分组开关、未知实体/空输入/坏游标/无结果和计时开关。没有读取acceptance或调用模型。

`before.json`、`after.json`、`rollback.json`三份完整快照（含证据和游标）均436项，规范JSON哈希一致：`e29e224c064fef41eefe1acaaae44cf6b96d7cbdf7f1ce12ab1c2c3f088a1806`。`after-comparison.json`与`rollback-comparison.json`均equal=true、changed_keys=[]。回滚通过加载修改前整份服务实现验证，不切正式代码/配置/指针。

唯一排除项：`query_plan.diagnostics.stage_timings_ms`、`substage_timings_ms`、`timing_integrity`中的计时数值和由计时计算的完整性判定；键和类型仍逐项相等，其他字段全部比较。原计时非负/完整性测试另行通过。固定输入检查同时绑定dev、P10案例、全部config/rag TOML和local/public SQLite哈希；不按排名相同便忽略证据或状态。

初次准备脚本发现dev的可选entity_type_filters缺省、空SearchRequest在构造时即拒绝，已分别按原契约修正快照驱动；没有为这些行为修改产品代码或错误消息。

## 22项需求审计

此表区分工程验收和真实质量/完整覆盖；passed是该项明确范围通过，partial/incomplete不能计作完整产品通过。旧阶段“P1–P6”与本P10内部六阶段不是同一轮验收。

| 需求 | 关联任务 | 审计结论 | 证据与边界 |
|---|---|---|---|
| REQ-001 | P1-T1、P1-T2 | passed | [P1基线](P1-BASELINE.md)；14项来源和缺字段明确，未补造10张附件或旧原问 |
| REQ-002 | P1-T4、P2-T1至T4、P5-T2 | partial | [P2交付](P2-DELIVERY.md)、[P5](P5-MODEL.md)；工程对照通过，人工预期/任务率和独立质量不足 |
| REQ-003 | P5-T1、P5-T2 | incomplete | [P5](P5-MODEL.md)；入口完成，实际请求0，完整答案人工审阅0 |
| REQ-004 | P4-T3 | passed | [玩家辅助](P4-PLAYER.md)；三条真实资料流程、刷新/撤销/条件及版本隔离，不是游戏存档旗标验证 |
| REQ-005 | P4-T4 | passed | [玩家辅助](P4-PLAYER.md)；low/stage/full与主动揭示保护本页支线DOM，不宣称全站防剧透 |
| REQ-006 | P6-T1 | passed | 本文436项前后/回滚全响应相等，排序、游标、证据、状态和错误保留 |
| REQ-007 | P6-T2 | passed | README、CURRENT-STATE、架构、文档和evals导航已同步；报告保留不通过项，文档完成不等于阶段通过 |
| REQ-008 | P1至P6 | passed | [反馈](P4-FEEDBACK.md)、本文public/local对照与release audit；事实只读、独立反馈库、无部署/指针改变 |
| REQ-009 | P3-T4 | passed | [Wiki](P3-WIKI.md)；3代表流程393片段审核，242确定链接/151歧义纯文，其余未审正文不强链 |
| REQ-010 | P2-T1 | passed | [P2](P2-DELIVERY.md)；稳定实体去重与全分页，不把同名形态合并 |
| REQ-011 | P3-T5 | passed | [人物关系](P3-RELATIONS.md)；484目录与逐项分类/审阅结论、76有据边；不声称穷尽隐含剧情，coverage仍incomplete |
| REQ-012 | P2-T3 | superseded | [反馈FB-015后续决定](FEEDBACK.md#后续目标词条图片fb-015)；提交866d8a8按用户要求移除搜索简介，不恢复无意义预览；历史交付保留 |
| REQ-013 | P1-T4、P2-T3、P2-T4 | passed | [P2](P2-DELIVERY.md)及[设置后续](FEEDBACK.md)；确认稿、桌面/360px、键盘与指定文案 |
| REQ-014 | P4-T1 | passed | [随机](P4-RANDOM.md)；当前build完整可访问集合、排除/空集与只读边界 |
| REQ-015 | P3-T1 | incomplete | [获取验收](P3-DATA-ACCEPTANCE.md)；优先243路径/376地点通过，全范围仍缺230路径/687地点及条件语义审核 |
| REQ-016 | P2-T2 | passed | [P2](P2-DELIVERY.md)；有效缓存返回0新增搜索，过期/版本/profile/失败负例 |
| REQ-017 | P2-T1 | passed | [P2](P2-DELIVERY.md)及本文前后对照；精确/包含/正文统一排序，保留跨类分页 |
| REQ-018 | P3-T2 | passed | [装备](P3-EQUIPMENT.md)；1258装备、33554基础字段，333/334预设通过，1源冲突隔离 |
| REQ-019 | P4-T2 | passed | [反馈](P4-FEEDBACK.md)；事务/幂等/限额/匿名边界/离线审核与备份恢复，默认关闭 |
| REQ-020 | P2-T4、P3-T4 | passed | [Wiki](P3-WIKI.md)；初始折叠和键盘展开，普通折叠不等于防剧透 |
| REQ-021 | P2-T4 | passed | [P2](P2-DELIVERY.md)；出处分组、归属/版本排序与精确去重 |
| REQ-022 | P3-T3 | incomplete | [敌人](P3-ENEMIES.md)；309/357基础引用、48映射缺口，周目/区域/联机/动态效果/异常阈值及免疫实战语义仍待核验 |

## 14项反馈总追踪

| 反馈 | 对应需求/任务 | 结果与证据 |
|---|---|---|
| FB-001 | REQ-009 / P3-T4 | 已交付Wiki与审核正文跳转，见P3-WIKI |
| FB-002 | REQ-010 / P2-T1 | 已交付稳定身份去重，见P2-DELIVERY |
| FB-003 | REQ-011 / P3-T5 | 全目录与已审关系可浏览，未知保留，见P3-RELATIONS |
| FB-004 | REQ-012 / P2-T3 | 历史预览已按后续明确要求移除，未来图片FB-015未实施 |
| FB-005 | REQ-013 / P1-T4、P2-T3 | 确认稿与整体UI交付，后续设置整理独立记录 |
| FB-006 | REQ-014 / P4-T1 | 随机探索交付，见P4-RANDOM |
| FB-007 | REQ-015、REQ-013 / P3-T1、P2-T4 | 文案完成；全范围获取仍incomplete，不合并算整项通过 |
| FB-008 | REQ-016 / P2-T2 | 返回结果缓存/滚动/焦点交付，见P2-DELIVERY |
| FB-009 | REQ-017 / P2-T1 | 名称优先已交付，本文行为保持对照通过 |
| FB-010 | REQ-018 / P3-T2 | 装备数值交付，保留1源冲突，见P3-EQUIPMENT |
| FB-011 | REQ-019 / P4-T2 | 独立持久化修正与离线审核交付，见P4-FEEDBACK |
| FB-012 | REQ-020 / P2-T4、P3-T4 | 默认折叠完成，分级保护另见P4-PLAYER |
| FB-013 | REQ-021 / P2-T4 | 来源分类排序交付，见P2-DELIVERY |
| FB-014 | REQ-022 / P3-T3 | 基础投影工程通过，完整实战数据未通过 |

原手动进度、提示分级、真实模型评测、检索整理均在上述REQ-003至007中单独审计；没有因14项反馈忽略旧目标。FB-015图片与FB-016设置不改六阶段21任务，分别保留未来目标与独立交付记录。

## 验证清单

| 验证 | 结果 |
|---|---|
| 固定响应与回滚 | 436项×前/后/旧代码相等，源及输入哈希齐备 |
| 检索/计时/旧接口/支线聚焦 | 28 passed、1已有Starlette弃用警告，57.22s，`focused.xml` |
| Python全量 | 803 passed、2 skipped、1已有Starlette弃用警告，769.81s，`full-suite.xml`；两skip为符号链接创建权限和Windows不适用POSIX mode检查 |
| Web verify | 24文件/167测试、typecheck、build、audit:release全部通过；5发布文件、0违规、0source map |
| public release audit | passed，9文件、0违规；未修改public数据 |
| 结构/链接/diff/需求追踪 | 结构/相对文档链接/diff通过；`delivery-audit.json`保存22需求/14反馈/21任务、输入及证据哈希；强制覆盖与人工审核不通过，报告incomplete、退出1 |

此处复用已完成且未被本轮修改影响的P4实际浏览器/备份恢复证据，不重新伪造一次用户试用，也不把自动测试写成人工审阅。Python全量覆盖既有REST/MCP/CLI、public隔离及反馈相关回归。

## 总结论与下一步

工程整理和审计工作可以交付，但严格产品总门禁不能通过：REQ-015、REQ-022的真实数据/语义覆盖及REQ-003的真实调用/人工审核未齐，REQ-002独立质量仍不足。P6-T2保持阻塞，而不是把“生成审计报告”记为“全部通过”。下一步以P5具体凭据/许可与人工输入、P3逐项数据缺口为准，不重跑旧acceptance、不调参或部署。

最终恢复点：P6-T1工程完成，P6-T2总审计结果incomplete（REQ-002/003/015/022未全部满足）；P5-T2仍缺真实运行/人工输入。无需重跑已通过的803项全量、167项Web或436项前后/回滚对照，除非代码/数据/配置发生变化。正式指针与旧数据未改，未部署。
