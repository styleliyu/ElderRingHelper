# P1 交付与开发基线

2026-09-26；授权依据：项目所有者指令“完成P1”。本文件是 P1 的证据索引，不是 P2–P6 功能验收。P1-T1保留；T2/T3/T4已完成。用户已明确回复“确认此版信息结构与风格”，P1阶段关闭；未实施P2。

## 反馈归档

- [session-v2.json](../../../../artifacts/rag/p10/raw/session-v2.json)：14 条 FeedbackObservation、11 个附件库存槽位。1 张原图已读且核验 SHA256；10 张 attachment_only，没有伪造路径或哈希。除首张外，附件与具体 FB 的对应、原顺序无法核实，引用集合留空。
- 首项原话来自既有 `feedback-001.json`，其余 13 项是 FEEDBACK.md 的文档摘要，明确标记 `document_summary`，不冒充逐字原话。原件及空 trials.jsonl 没有改写。
- 历史 query、entry_id、运行版本、请求日期、人工任务结果仍为 null。当前任务没有收到其余历史图片，不能直接复原其内容。接收日期来自既有清单。
- 全部归 dev；预期审核 pending；本地调查获授权，远程使用及发布未授权。草稿校验不等于进入正式人工评测集。

## 覆盖目录与来源

最终目录：[frozen-v3/manifest.json](../../../../artifacts/rag/p10/coverage/frozen-v3/manifest.json)。v1/v2 是调查中间快照，保留不覆盖：v2 增补源内明确存在的强化/变体，v3 增补人物关系候选审核队列。P3 必须使用 v3；任何补充只能扩充分母，不能删除未知项。

| 冻结项目 | 数量 / 边界 |
|---|---|
| 实体 | 3,279：本体 2,557；DLC 722 |
| 装备目录 | weapon 445（含已有弹药实体）、shield 81、armor 732 |
| 其他物品 | talisman 154、ash_of_war 116、item 589、consumable 264、material 149、sorcery 85、incantation 129、spirit_ash 51 |
| 角色与敌人 | character 127、boss 31、creature 326 |
| 字段/上下文目标 | 343,056；其中基础 50,156，10,100 个明确强化/变体上下文对应 292,900 个待验证最终字段 |
| 状态 | 投影已存在 known 33,136；missing 307,772；not_applicable 2,148 |
| 关系目录 | 484 个候选，保留所有 character/boss/creature，P3 审核人物身份；非人物需记录不适用理由，不能静默删除 |
| 已有关系 | 22 条，P10 新审阅为 0；127 个 character 中 118 个当前无边，仍保留 |

分母指纹：`c0b20f40b003aebd33b43923dc6b5290018220a3527c4bda3c1243bf39f5e37f`。manifest 另绑定目录、关系候选、字段、变体、来源文件哈希。`known` 仅表示选定数据库里存在这个投影值，不代表语义正确、单位已核验、UI 已展示或完整游戏覆盖。0 不当作缺失；空前置条件列表不当作“没有前置条件”。强化倍率不等于最终面板值，质变/周目/阶段/区域/联机未知保留 null，不猜测组合。

来源调查仅使用既有 P0 目录、选定详情 SQLite、来源 manifest 和代码；未扫描全部游戏正文、导入或下载新源。

| 来源 / 层 | 当前调查结论 | 后续边界 |
|---|---|---|
| `data/p0/entities.jsonl` 与详情实体表 | 合并稳定 ID，保留本体/DLC及形态；地点/技能不是本次数值/获取目标 | 后续发现可识别实体追加目录；历史截图其余词条未知，仍列缺口 |
| `data/sources/detail-structured/source_manifest.json` | 已声明本地 Param 真源、游戏/提取器版本及哈希；参考仓库的许可/版本按本地 manifest 原样保留 | 本地声明不是再分发授权；新源许可和新导入另行审核 |
| 装备 `detail_records` | 有 406 武器、39 弹药、81 盾、732 防具的机械记录；攻击/防御减伤/需求/补正/重量等可追踪到源行 | P3 核验单位、异常效果及强化/质变；不能把韧性系数直接当显示数值 |
| Boss / creature | 当前机械模型无此类型；本地 `NpcParam.param.xml` 文件存在，仅核验文件存在，未导入/解释原始表 | P3-T3 必须审核实体/形态/周目映射与许可，不能把“缺投影”当“源里没有” |
| 获取 | 现有 acquisitions 的地点、方式、前置字段逐实体统计 | 有记录不等于足够指导玩家；冲突和未知条件需 P3 语义审阅 |
| 人物关系 | 现有人工关系记录与全候选目录分开 | 22 条旧记录不计为 P10 全目录已审核；不从名字或共现造边 |

## 实际本地基线

- 检索：`p1-db6ca646892d43cc`；详情：`p5-0b1bb3000392914b`；profile：local-full。报告绑定 HEAD、实际源码/前端/config 文件哈希及两库哈希，不只用提交号代表未提交工作树。
- 本地 P9 master gate 关闭，选定详情库无 quest 表。P9 执行台账记录的线上详情版本不同；本轮没有换库、打开开关、访问生产或部署。
- [工程案例](../../../../artifacts/rag/p10/reviewed/engineering-dev-v2.json) 是本轮新提出的 5 条开发查询，不是用户历史原问。人工预期未核验，命中率与任务解决率均为 null；`independent_evaluation=incomplete`。
- [最终重放报告](../../../../artifacts/rag/p10/baselines/baseline-v2/report.json) 保留完整页结果、证据、版本、请求数、耗时及案例/依据哈希。模型请求、token、费用都是 0；没有调用真实模型。
- [浏览器旅程](../../../../artifacts/rag/p10/ui/current-journey.json) 是工程自动复现，不冒充人工试用。已构建当前 Web 后，用真实本地 HTTP 服务进行搜索→详情→浏览器返回、详情→页面返回操作。
- [详情链路样本](../../../../artifacts/rag/p10/baselines/detail-chain-v1/1.json) 等 4 份响应覆盖武器、防具、Boss、人物；只保存本地忽略目录，不公开游戏正文。

| 反馈 | 本轮基线 / 归因 | 后续任务 |
|---|---|---|
| FB-001 | 首图可见重复字段；renderer 的 `questTextBlock` 为纯文本。当前本地库不具备历史支线页面的运行条件 | P3-T4；历史复现限制保留 |
| FB-002 | 5 条查询已访问页中同 entity_id 重复为 0；有同名不同 ID，不能直接合并；盖利德样本 3 页后仍有下一页，未声称全量分页无重复 | P2-T1 继续核验身份与全分页 |
| FB-003 | 127 character / 484 关系候选与 22 条旧边分开；无全局人物浏览入口 | P3-T5 |
| FB-004 | 真实浏览器卡片仍显示 name_zh、alias、entity_anchor、original_text 等技术字段 | P2-T3 |
| FB-005 | 页面稿覆盖 4 页 × 3 状态 × 2 视口；保留现有暖色调，用户已确认 | P2-T3 |
| FB-006 | 新功能愿望，不计历史失败或任务成功率 | P4-T1 |
| FB-007 | 武器样本获取 available、防具样本 no_data；战技两行冗余文案在 registry.ts 中确认 | P3-T1、P2-T4 |
| FB-008 | 浏览器后退多 1 次搜索请求，scrollY=0、焦点 BODY；页面“返回检索”跳到空查询，结果清空 | P2-T2 |
| FB-009 | 保存名称查询的原始分组、顺序与证据；名称跨类排序的逐案例人工预期仍 pending | P2-T1 |
| FB-010 | 机械库有字段，但 `EntryDetailService._mechanical_section` 仍投影 P0 stats，API 的 Stats 类型缺少攻击/减伤/韧性等完整字段 | P3-T2，优先投影链路，不能一律补采 |
| FB-011 | 新写入功能愿望；当前未创建反馈数据库或新增线上接口 | P4-T2 |
| FB-012 | 现有 renderer 直接输出阶段列表；本地 gate 关闭，无法把本地截图当作历史默认展开复现 | P2-T4、P3-T4 |
| FB-013 | 基线保存详情 evidence 响应和现有渲染；按来源/系列排序属于待实施改进 | P2-T4 |
| FB-014 | Boss 样本只有 overview/evidence；机械 schema 和导入白名单无敌人数值投影 | P3-T3 |

## 接口与 UI 评审目标

已复核 IF-008–IF-014：搜索有序 ID/摘要为可选加法；缓存版本包含检索与详情构建；正文链接用 Unicode code point 偏移；覆盖保留版本/语境；人物图 100/200 节点分页；随机从可访问全集取样；反馈 16 KiB/4000字符、5次/10分钟、500次/日、100 MiB、90天显式清理、默认关闭。P1 仅确认设计边界，没有创建这些生产接口或存储。

[可交互布局稿](../../../../artifacts/rag/p10/ui/prototype.html) 可切换搜索、词条、支线、关系页及默认/空/失败状态。

- 搜索：名称和可靠摘要优先；筛选在桌面左侧、窄屏上方；结果顺序遵从服务端相关性。
- 详情：人物/装备信息为主，支线和证据默认折叠；战技仅保留名称、效果与必要差异。
- 支线：展开后阶段目录、连续步骤、必要条件/风险、按需证据；确认实体才产生正文链接。
- 关系：完整候选目录、审核边与覆盖状态分开；无边人物依然可查。
- 风格：延续暖色纸面、深棕文字、赭色强调与蓝色焦点，不新增 UI 依赖。

[桌面搜索稿](../../../../artifacts/rag/p10/ui/search-default-1440.png) · [360px 支线稿](../../../../artifacts/rag/p10/ui/quest-default-360.png)。浏览器实际视口分别设为 1440/360，24 个组合 `scrollWidth <= innerWidth`；代表图已视觉检查。普通折叠不声称防剧透。初次仅使用 `--window-size` 的 mobile.png 被浏览器最小窗口宽度影响，不作为 360px 验收；最终以 CDP 设备视口截图为准。

## 重放与验证

```powershell
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path data).Path
uv run elden-rag benchmark-player --cases artifacts/rag/p10/reviewed/engineering-dev-v2.json --run-id comparison-001
uv run pytest tests/rag/evaluation/test_player_records.py tests/rag/evaluation/test_player_benchmark.py tests/rag/evaluation/test_player_coverage.py -q
```

每次必须用新 run_id，已有报告拒绝覆盖。版本/profile/config 不符逐案标记 version_mismatch，不运行该查询。人判任务率按会话+问题族去重，冲突/未知判断单列；功能愿望与手工旅程未运行不记失败。

验证结果及残余阻塞以 EXECUTION.md 第 4 节为准。页面稿已获用户明确确认；原型默认折叠、键盘Enter展开、错误态与重试恢复通过真实浏览器检查。不进入P2，不改变已有部署配置。

最终验证：新增聚焦24 passed；全量589 passed、1 skipped、1 failed（313.93s），唯一失败是既有Basic Auth要求与先前已授权移除入口认证的工作区修改冲突，本次未改其配置或测试。Web 14文件/92测试、typecheck/build/audit:release通过；发布审计9文件、0违规；语法、设计/执行台账、本地链接、冻结哈希、报告禁止覆盖检查通过。全量收集后的覆盖上下文/关系候选增补已另跑24项聚焦测试覆盖。
