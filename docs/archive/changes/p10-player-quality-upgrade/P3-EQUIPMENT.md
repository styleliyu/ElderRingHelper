# P3-T2 装备数值实施与验收

2026-09-27；授权为“完成P3-T2”。仅处理冻结装备数值，保留P3-T1全范围缺口，不启动T3–T5或部署。

## 实施计划与恢复点

- 最终目标：固定本体/DLC装备及强化、质变上下文具备可核验数值，API/页面区分攻击、防御减伤、需求、补正、异常累积、抗性、强韧度和重量。
- 当前方案：沿已绑定1.17.1原版Param白名单读取；在schema-v2既有computed JSON内增加带版本的equipment投影，保留原base/multipliers/scaling/computed字段；详情API只加可选字段。旧库保留旧投影，新库离线生成到独立忽略目录，当前指针不变。
- 已完成：读取设计、台账、反馈及当前diff；核验优先存在性报告priority_presence_gate=passed，243路径/376地点前置满足。确认详情未消费detail_records，防具保留的是原始受伤倍率/强韧度系数，武器旧computed仅含攻击/补正各等级数组。
- 修改文件：最终源码、测试和文档清单见下文；同文件既有P1/P2/P3-T1修改保留。
- 关键证据：冻结v3含3279实体、10100变体上下文（9766强化、334预设武器组合）；原库schema-v2/当前指针和固定分母保留。
- 重要决策：数值不包含玩家属性加成或最终伤害；共用装备基础值不伪造PVP专属效果。防具减伤=(1−原始倍率)×100，强韧度=系数×1000；对照本地固定MIT参考实现及原参数。武器异常只沿行为槽对应强化偏移，驻留效果不作为命中累积。
- 当前阻塞：P3-T2已完成；1条原始预设强化冲突已核验并隔离，不阻塞正常可用装备数值。历史截图身份未知，不声称已恢复原截图或玩家盲验。P3-T1剩余获取缺口继续保留。
- 下一步：依用户下一任务推进P3-T3；本轮不启动后继任务、不激活数据。

## 验收与回滚边界

新增投影标识`p10-equipment-v1`；旧reader可忽略computed内新增键，旧详情仍可显示原字段，新服务只消费认识的投影版本。SQLite结构/schema版本不变，不覆盖旧build。缺字段保持null，明确不适用保持独立状态，0保持0；不把工程测试当玩家盲验。

回滚只撤下本任务投影/详情/页面改动并读取旧指针；不能重置整个工作树，同文件已有P1/P2/P3-T1修改保留。不新增生产依赖、不发布受限参数、不激活或部署。

## 最终实现与字段边界

新增`ingest/equipment.py`，在既有白名单中加入质变许可旗标与死亡咒死累积字段。基础武器行、允许的质变行、强化行、行为效果槽及其对应强化偏移分别绑定来源；驻留效果不混作命中异常。补正系数=原始补正/100×强化倍率；攻击和防御强度按各自强化倍率计算。没有对应行或效果时不填零，不把稀疏等级数组的索引当等级。

在既有schema-v2的`computed.equipment`保存`p10-equipment-v1`，不改SQL结构或旧计算字段原义。`DetailStat`增加可选attack_power、guard_absorption、guard_boost、defense、damage_negation、resistances、poise、scaling_coefficients、not_applicable_fields、source_refs和projection_version；武器区增加available_upgrade_levels。旧damage_types仍仅表示武器攻击，不将防具防御力塞入旧字段；旧库无新增投影时沿旧显示，未知新增投影版本拒绝读取。

默认选择普通+0；明确强化/质变按精确行匹配。保留数据提供的强化/质变选项，固定特殊武器不显示质变选择；防具和弹药隐藏不适用的强化控件。版本、共用/PVE/PVP上下文和逐行安全来源保留；public-demo不读取本地数值。不含玩家属性加成、战技增益、联机或PVP专用效果，不宣称最终面板AR/实际伤害已计算。

页面将攻击、防御减伤、能力需求、补正系数、异常累积和防具防御/减伤/抗性/强韧度分组。防具减伤显示一位小数百分比；补正系数最多三位小数；攻击和防御强度展示向下取整值，API保留计算精度。抗性/异常用点数、重量保留参数值。0显示0，未知显示尚未核验，明确不适用不进入相应数值组。

修改文件：`src/elden_rag/domain/detail_mechanics.py`、`domain/entry_detail.py`、`ingest/detail_mechanics.py`、新增`ingest/equipment.py`、`application/entry_detail_service.py`；`web/src/api/types.ts`、`entry-detail/registry.ts`、`entry-detail/page.ts`；对应Python/Web测试及新增`scripts/accept_p10_equipment.py`。源码缩写相对`src/elden_rag/`或`web/src/`；三份主追踪文档及P3-STATUS同步。

## 固定分母、来源审核与验收

恢复根目录为`artifacts/rag/p10/p3/equipment-v1/`。最终独立库`detail/p5-30497ff09727a2d6/knowledge.sqlite3`，构建27.51秒；实体4553、详情记录1626、获取11331、配方187及RAG原投影保留。数据库由116.2 MiB增至234.2 MiB，主要为83506个带来源的独立装备数值行；这是离线存储成本，没有新增服务或运行时参数扫描。

| 验收对象 | 结果与边界 |
|---|---|
| 冻结装备 | 1258实体：本体1011、DLC247，含487武器/盾、39弹药、732防具；不改3279全目录或冻结v3 |
| 基础字段 | 33554/33554已知；实际2418746次原始XML逐字段/逐强化行数值对照通过，不用生产投影函数生成预期 |
| 强化上下文 | 9766/9766通过 |
| 原始预设组合 | 334条全部保留：333通过、1源冲突已核验且隔离；不是334通过或修改分母 |
| API/投影 | 全1258详情逐字段对照通过；最终15条HTTP代表/版本/强化/质变/PVE/PVP及拒绝错误预设案例通过 |
| 浏览器 | 本体武器、寒冷+25、DLC武器、本体/DLC防具×1440/360，共10组合，无横向溢出，单一选定数值行、分组和不适用控件正确；截图已检查 |
| 兼容/隔离 | 旧库可读；原P0、冻结输出、RAG/current、详情/current、获取独立库指针及public资产哈希不变；发布审计9文件0违规 |

源版本沿已绑定的本地原版regulation 1.17.1和source_manifest；新参数仅用于local-full，不重新采集获取来源。公式审核对照本地固定MIT参考`erdb@e2028a6e044b920a471388fb4e1c468b31b64350`的`table/armor.py`、`table/armaments.py`以及`elden-ring-weapon-calculator@b8a1cf8847fe67aacc7f8fcb038a9cfd6725f19a`的`buildData.ts/regulationData.ts`；不导入这些项目旧数值或mod规则，不作为生产依赖。

源冲突：冻结预设`er:weapon:68510000 / EquipParamCustomWeapon:1408062`引用+25，但对应原版强化表仅有0–10，缺少该+25行。报告保留原gem/等级/行证据及冲突，未生成数值、未夹紧至+10；HTTP请求+25返回no_data。该项记为已审核源冲突，后续如有新来源证据再单独处理。所有适用字段和正常可用变体通过，不能称全部原始预设可用。

## 命令与可复核证据

- 新构建：`DetailSQLiteBuilder(p0_root=.../priority-expansion-v1/package-v6/p0, output_root=.../equipment-v1/detail, include_crafting=True).build()`；[构建manifest](../../../../artifacts/rag/p10/p3/equipment-v1/build.json)。仅生成独立目录内指针，不切当前运行库。
- `uv run python scripts/accept_p10_equipment.py --detail-root artifacts/rag/p10/p3/equipment-v1/detail --destination artifacts/rag/p10/p3/equipment-v1/acceptance-v3 --start artifacts/rag/p10/p3/equipment-v1/start-v2.json`：退出0；[逐项验收](../../../../artifacts/rag/p10/p3/equipment-v1/acceptance-v3/report.json)、[基础字段](../../../../artifacts/rag/p10/p3/equipment-v1/acceptance-v3/fields.jsonl)、[变体与冲突](../../../../artifacts/rag/p10/p3/equipment-v1/acceptance-v3/variants.jsonl)。初版验收v2因上述冲突退出1，原报告保留；v3增加对源冲突的独立核验与隔离状态，未改源、冻结分母或生成缺失数值。
- `uv run elden-rag audit-detail-v2 --output-root artifacts/rag/p10/p3/equipment-v1/detail --project-root . --report artifacts/rag/p10/p3/equipment-v1/detail-audit.json`：六类门禁通过，SQLite完整性/外键、记录哈希、RAG/public边界均通过。
- `uv run pytest tests/rag/ingest/test_equipment.py tests/rag/ingest/test_detail_mechanics.py tests/rag/application/test_entry_detail.py tests/rag/interfaces/test_search_interfaces.py -q`：最终49 passed、1 warning，17.29s；[聚焦日志](../../../../artifacts/rag/p10/p3/equipment-v1/focused-v2.log)。覆盖稀疏字段、0、槽位偏移、无效预设不夹紧、旧字段、上下文与public隔离。
- `uv run pytest -q --junitxml=artifacts/rag/p10/p3/equipment-v1/pytest.xml`：647 passed、1 failed、1 skipped、1 warning，618.80s；[全量日志](../../../../artifacts/rag/p10/p3/equipment-v1/pytest.log)。唯一失败为已有`tests/rag/interfaces/test_private_deployment.py:31`的Basic Auth断言，与P1/P2/P3-T1相同；跳过为本机符号链接权限。全量后收尾旧字段/质变控件兼容、空投影不回退和错误条件分类，最终49项聚焦与[15项HTTP及最终源码哈希](../../../../artifacts/rag/p10/p3/equipment-v1/api-final-v2.json)再次通过；没有重复无关全量。
- `npm --prefix web run verify`：16文件112测试、typecheck/build/audit:release通过；[日志](../../../../artifacts/rag/p10/p3/equipment-v1/web-verify.log)。[浏览器10组合](../../../../artifacts/rag/p10/p3/equipment-v1/browser-v2.json)与各组合截图留在同目录。
- `uv run elden-rag audit-release --project-root .`、compileall及实际diff空白检查通过；P1-T1原文哈希、六阶段21任务、链接、设计语义和绑定台账最终核验见主台账。

最终HTTP单次本机代表测量39.05–208.53ms，仅说明本次样本成本，不作为P95或泛化性能结论。历史截图身份未知；本轮使用当前构建复现，未声称独立盲验、真实玩家任务解决率或模型语义提升。P3-T1剩余230路径/687地点和完整条件审核、敌人数值/Wiki/关系仍在对应任务，P3阶段未关闭。未切线上指针、调用模型、提交代码、发布或部署。
