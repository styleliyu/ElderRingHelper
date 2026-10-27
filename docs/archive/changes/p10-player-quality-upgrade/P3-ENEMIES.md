# P3-T3 Boss 与敌人数值实施及验收

## 2026-10-05 后续补全

本轮按“尽量补全一下后续内容”继续已有缺口，**基础映射由309/357提升为314/357，剩余43项**。下方2026-09-27数字保留为历史；完整实战门禁仍为incomplete。

修复合并地图实例漏匹配：原版MSB的部分NPC实例存于m60/m61的LOD容器，part中明确保留原始`mXX_XX_XX_00-c...`标记。导入器同时核对同一世界、父子瓦片坐标、完整标记、精确实体ID和唯一实例。原文件路径/hash、MSB实例、血条指令及调用链均保留。不同世界/父瓦片、缺标记、重复实例和共用血条（含两种地图名间的阶段冲突）拒绝绑定；未引入仅按全局数字ID或名称猜测的回退。

| 新增基础映射 | 实体ID | 原版NpcParam |
|---|---|---|
| 黑夜骑兵（剑刃戟） | er:npc:903150608 | 31500052 |
| 黑夜骑兵（连枷） | er:npc:903150609 | 31501052 |
| “冻结冰雾”玻列琉斯 | er:npc:904503600 | 45030050 |
| “碎星”拉塔恩 | er:npc:904730000 | 47300040 |
| 火焰巨人 | er:npc:904760000 | 47601050 |

这五项仍是明确实例的基础参数，不表示已验证全部阶段、周目、区域、联机或动态效果。419个参数变体的7123次原XML字段/API对照、419次绑定出处核验及21项HTTP检查通过；独立验收脚本同步检查原始part标记，未调用生产映射函数来证明其自身正确。6069个冻结实战字段仍没有完整实战验收结论。剩余43项分为35项无明确参数绑定、6项共用血条阶段冲突、2项血条实例未解决（坠星兽物与DLC大树守卫）；不删减原357分母。

恢复目录：`artifacts/rag/p10/followup-20261005/`。

- 新来源清单：`enemies/source-manifest.json`，继续使用已固定的`local-game-enemies-v1`快照，没有重新采集或改写原始输入。
- 本地详情：`detail/p5-564deb77e0928c9d`，通过通用`audit-detail-v2`六类审计；与上一最终库逐表对照，仅新增5条敌人机械记录，既有业务行零删除、零修改。
- 获取11331条、制作187条、人物484项审核/76条本地关系、Wiki393片段与404阶段均保留。`enemies/acceptance/report.json`为engineering passed/player-data incomplete，按约定退出1；不是测试失败。
- 缺口恢复：`enemies/missing-review.jsonl`（43项）与`enemies/resolved-review.json`（本轮5项）。原48项历史清单不覆盖。
- `focused.xml`记录35项映射/兼容拒绝回归通过；全量`full-suite.xml`为821 passed、2 skipped、1已有弃用警告，764.41s，退出0。完整状态见[当前状态](../../../project/CURRENT-STATE.md)本轮记录。

### 生产检索兼容候选

新增`scripts/rebind_detail_candidate.py`，仅在chunks、chunk_entities完全一致、生产实体名称/类型及来源仍可用、支线引用有效、输入哈希和SQLite完整性通过时，生成新的不可变详情候选。重新计算build ID、内嵌manifest、表哈希和质量报告；拒绝覆盖，不写current指针。不会通过改版本号掩盖实际内容差异，也不会把工程兼容标为数据覆盖验收。

生产兼容候选为`production-candidate/p5-b1892130b36eda85`，绑定生产检索`p1-d0902c127b0685ea`。27张业务表在绑定前后逐行相同，484项人物分页/76条local关系/22条public关系及本地资料隔离通过。用生产RAG分别配对新候选和旧生产详情，两组搜索、43角色的404阶段、10次随机详情、5项敌人状态和支线关闭检查通过；这是本地双库/API回退核验，不是服务器真实切换演练。24个冻结/原始/当前指针保护文件哈希不变。

生产派生RAG只保存SQLite及manifest，没有普通Builder中间件；本地源库采用通用详情审计，重绑定候选采用`reports/compatibility.json`、`production-characters.json`和`candidate-validation.json`的明确契约与接口检查。现有`quest_release.py`是仅增加支线表的旧发布流程，不能拿它发布包含P10多表变化的候选；实际数据激活仍需适用的数据门禁及专用切换/恢复验收。

```powershell
uv run python scripts/build_p10_enemy_sources.py --snapshot data/sources/p10-acquisition/local-game-enemies-v1 --destination artifacts/rag/p10/followup-20261005/enemies/source-manifest.json
uv run python scripts/build_p10_character_reviews.py --enemy-source-manifest artifacts/rag/p10/followup-20261005/enemies/source-manifest.json --output-root artifacts/rag/p10/followup-20261005/detail
uv run python scripts/accept_p10_enemies.py --detail-root artifacts/rag/p10/followup-20261005/detail --destination artifacts/rag/p10/followup-20261005/enemies/acceptance --protected artifacts/rag/p10/p3/enemies-v1/protected.json
uv run python scripts/rebind_detail_candidate.py --rag-dir artifacts/rag/p1-d0902c127b0685ea --detail-dir artifacts/rag/p10/followup-20261005/detail/p5-564deb77e0928c9d --output artifacts/rag/p10/followup-20261005/production-candidate
```

上述已存在产物不覆写；复跑选择新的忽略目录。首轮重绑定在临时目录的reader校验处失败，未生成候选或改变指针；已把临时层级修正为`临时目录/build_id/`，最终构建和全部接口复验通过。首次服务器稳定性探针使用错误用户运行目录，随后通过实际UID重查；未据失败探针下结论。

## 历史：2026-09-27交付

2026-09-27；授权为“完成P3-T3”。本单不启动T4/T5，不激活当前数据或部署。

## 实施计划与恢复点

- 最终目标：冻结357个Boss/生物词条与形态的HP、架势、八类减伤和七类异常抗性有来源、版本及适用条件，免疫/零/未知分别呈现。
- 当前方案：复用schema-v2的detail_records，增加离线、local-only敌人投影和加法详情区块；名称文本ID通过NpcParam.nameId或原版事件血条到地图实例的精确绑定映射。歧义不按名称/数字相似强绑。
- 已完成：核验P3-T2前置；沿原版血条绑定、精确地图实例和参数名称ID实现309/357项基础数值引用、414变体；7038字段及414绑定链独立核验、16 API、67聚焦、Web115测试和8浏览器组合通过。新独立库p5-8424fef250dfdc2d保留原获取/装备投影。冻结分母、原库及当前指针不变；完整数据gate=incomplete。
- 修改文件：具体源码/测试/文档清单及命令见下文；同文件已有P1/P2/P3-T1/T2修改保留。
- 重要决策：血量、架势、减伤、异常阈值分开；NpcParam.toughness不当作架势。未知周目/联机/动态效果不默认为首周目单人。当前两库指针、原P0、冻结v3和public资产保护；新数据仅生成独立忽略目录。
- 当前阻塞：48项无确定映射；已有值仍为基础参数参考，实战条件和免疫未核验，不用数据缺口缩小分母，不把任务标完成。
- 下一步：以missing-review.jsonl和acceptance-v2恢复；补人形敌人/未解血条实例与多阶段的精确参数绑定，审核区域/周目/联机/动态效果、重复异常及免疫。新证据形成新的来源manifest/独立库，再逐357/6069复核；不跳过T3进入T4。

事件指令参数核验依据为维护者发布的[DarkScript3 Elden Ring EMEDF](https://soulsmods.github.io/emedf/er-emedf.html#DisplayBossHealthBar)。仅用于解释本地原版脚本的指令布局，不采集外部游戏数值或导入mod规则。

## 实现、来源与接口边界

新增`src/elden_rag/ingest/enemies.py`、`scripts/build_p10_enemy_sources.py`、`scripts/accept_p10_enemies.py`。只读复用已审核的原版regulation 1.17.1及本地Data0–3/DLC档案；NpcParam读取白名单只含名称ID、HP、superArmorDurability、八类受伤倍率、七类异常阈值。专有输入/投影/报告均位于Git忽略目录，不进入public-demo或生产依赖。来源manifest绑定原始输入、参数定义、采集器/生成器及档案快照哈希。

`scripts/p10_local_source_extractor/Program.cs`新增血条指令采集，沿现有有界字节参数替换和事件调用链；没有执行游戏或事件脚本。新快照`data/sources/p10-acquisition/local-game-enemies-v1`包含524条血条引用，解析错误0。不能把条件共现、相似名称或数字前缀当作绑定。直接NpcParam.nameId关联95项目标；明确血条到地图实例核验后总映射309项。血条、MSB实例、参数行和事件调用链均保留安全来源标记；共用血条的多个名称不能当作已证明的阶段切换。

`DetailSQLiteBuilder`增加默认None的`enemy_source_manifest_path`，只有明确提供已校验manifest才导入敌人记录。新增数据保存在schema-v2现有detail_records的computed.enemy内，列结构/schema版本不改，detail_kind的CHECK加法允许boss/creature。不可变旧库不迁移，未知输入/投影版本拒绝；HEAD原reader已实际读取新库，当前服务已读取旧库。新build manifest增加可选enemy_input_manifest，绑定来源、映射分母、缺口和投影版本；构建ID包含该manifest和记录内容。

`domain/detail_mechanics.py`、`domain/entry_detail.py`和`application/entry_detail_service.py`新增`p10-enemy-v1`/EnemyResistance/EnemyStat/EnemyData/EnemySection。详情默认增加enemy区块；旧字段原义保留，include只请求overview/evidence时不读取敌人投影。public-demo在读本地投影前返回restricted_by_profile，旧库无敌人投影为no_data，错误版本为unsupported_version，未提供的PVP/强化条件为no_data。来源不暴露私有绝对路径或原始行内容。

`web/src/api/types.ts`、`entry-detail/registry.ts`增加敌人展示。每次仅渲染一个变体，通过有标签的select切换；默认文案不展示参数ID、地图代码或内部阶段名。周目/联机/地区适用条件为未知，页面明确“基础参考，不能作为最终实战数值”。基础HP用HP、架势用点数、减伤用百分比、异常阈值用点数；负减伤保留，0显示0，缺失显示尚未核验。架势负哨兵不当作0，NpcParam.toughness不作架势。阈值999仍是基础参数阈值，不推断免疫；类型与夹具支持单独immune状态，当前导入器没有伪造免疫结论。

新增`tests/rag/ingest/test_enemies.py`、`web/src/entry-detail/enemy.test.ts`并扩展`tests/rag/application/test_entry_detail.py`。覆盖名称ID与参数ID区分、精确实例与共享阶段负例、重复实例、0/999/未知/负值、来源变更/路径越界/重复角色/公有范围拒绝、版本/条件/旧库和纯文本安全。新增文件之外，只修改以上直接相关源码、builder/schema及P10五份追踪文档；不处理已有部署修改或Basic Auth测试。

## 固定分母与验收结论

| 对象 | 本轮结果 | 门禁解释 |
|---|---|---|
| 冻结敌人/Boss | 357项：本体297、DLC60 | 原冻结目录不改，原变体文件没有敌人周目变体，不能伪称这些变体已冻结验收 |
| 可追溯基础映射 | 309项：本体256、DLC53；414参数变体 | 7038次原XML字段比较、414次独立名称ID或血条/实例/参数出处链核验通过 |
| 冻结数值字段 | 6069项：5253仅partial基础引用，816缺映射 | 最终实战字段accepted=0；基础引用不替代完整语义验收 |
| 缺失实体 | 48项：35无直接绑定、7血条实例未解、6共用血条阶段冲突 | 全部保留分母；包括16条Someone Yet Unseen文本，未证明不适用就不能排除 |
| 适用条件 | 区域效果、周目、联机、动态效果、重复异常阈值和免疫尚未核验 | 不默认为首周目单人，不把基础HP乘猜测倍率或999当免疫 |
| 工程门禁 | passed | 全357详情状态、16 HTTP、兼容/隔离、页面/审计通过 |
| 玩家数据门禁 | incomplete；验收脚本退出1 | P3-T3保持阻塞，REQ-022/FB-014未完成，P3阶段未关闭 |

代表走读：蕾娜菈两阶段绑定20300024/20310024不同参数行，基础HP为1452/1703，第一阶段架势-1保留未知，第二阶段基础架势80；梅瑟莫两形态和拉塔恩DLC两形态各自绑定不同原版行，未串用数值。玛莲妮亚两阶段、蒙葛特两个血条名、葛孚雷/荷莱·露共用血条的6项保持无数据，不能拿首个实例值套后续阶段。上述只是原版绑定/基础字段走读，不是游戏内实测、最终HP核验或玩家盲验。

完整原始字段对照不含战斗修正公式：HP直接原行；架势仅superArmorDurability非负值；减伤=(1−原行受伤倍率)×100；异常阈值直接原行。参数定义中的默认值在XML格式层正确展开，但不当作已核验的实战默认场景。报告明确combat_review=pending，避免默认值冒充完整验收。

## 命令与恢复证据

恢复根目录为`artifacts/rag/p10/p3/enemies-v1`。最终新库`detail/p5-8424fef250dfdc2d/knowledge.sqlite3`约235.6 MiB，1935个机械记录（原1626+敌人309）；装备83506独立数值行、获取11331条、配方187条和原RAG投影保持。首版p5-9ef91a9e7aa93183及acceptance-v1/browser.json保留为历史；最终版补齐MSB/事件调用链出处，未改变基础数值或分母。

- `uv run python scripts/collect_p10_local_sources.py --game-root <已授权本地游戏目录> --tool-root artifacts/rag/p10/p3/priority-expansion-v1/local-extractor-v1 --destination data/sources/p10-acquisition/local-game-enemies-v1`：退出0，档案/工具/生成器变化检查通过，0解析错误。原版快照manifest、私有目录仅留本地。
- `uv run python scripts/build_p10_enemy_sources.py --snapshot data/sources/p10-acquisition/local-game-enemies-v1 --destination artifacts/rag/p10/p3/enemies-v1/source-manifest.json`：退出0，8个输入角色/hash绑定；[来源manifest](../../../../artifacts/rag/p10/p3/enemies-v1/source-manifest.json)。
- `DetailSQLiteBuilder(p0_root=.../priority-expansion-v1/package-v6/p0, output_root=.../enemies-v1/detail, include_crafting=True, enemy_source_manifest_path=.../enemies-v1/source-manifest.json).build()`：只生成独立目录内指针；[最终build manifest](../../../../artifacts/rag/p10/p3/enemies-v1/build-v2.json)。
- `uv run python scripts/accept_p10_enemies.py --detail-root artifacts/rag/p10/p3/enemies-v1/detail --destination artifacts/rag/p10/p3/enemies-v1/acceptance-v2 --protected artifacts/rag/p10/p3/enemies-v1/protected.json`：退出1，engineering_gate=passed、player_data_gate=incomplete；[报告](../../../../artifacts/rag/p10/p3/enemies-v1/acceptance-v2/report.json)、[6069字段](../../../../artifacts/rag/p10/p3/enemies-v1/acceptance-v2/fields.jsonl)、[414变体](../../../../artifacts/rag/p10/p3/enemies-v1/acceptance-v2/variants.jsonl)、[16 HTTP](../../../../artifacts/rag/p10/p3/enemies-v1/acceptance-v2/api.json)、[响应样本](../../../../artifacts/rag/p10/p3/enemies-v1/acceptance-v2/examples.json)、[48项后续清单](../../../../artifacts/rag/p10/p3/enemies-v1/missing-review.jsonl)。
- `uv run pytest tests/rag/ingest/test_enemies.py tests/rag/ingest/test_equipment.py tests/rag/ingest/test_detail_mechanics.py tests/rag/application/test_entry_detail.py tests/rag/interfaces/test_search_interfaces.py -q`：最终67 passed/1 warning，17.16s；[聚焦日志](../../../../artifacts/rag/p10/p3/enemies-v1/focused-v2.log)。
- `uv run pytest -q --junitxml=artifacts/rag/p10/p3/enemies-v1/pytest.xml`：661 passed/1 failed/1 skipped/1 warning，615.30s；[全量日志](../../../../artifacts/rag/p10/p3/enemies-v1/pytest.log)。唯一失败为已有tests/rag/interfaces/test_private_deployment.py:31的Basic Auth断言，跳过为符号链接权限。全量后增加4项独立来源拒绝测试、修正出处链；上述最终67聚焦和最终库/414绑定/16 HTTP再核验通过，未重跑无关全量。
- `npm --prefix web run verify`：17文件115测试、typecheck/build/audit:release通过；[日志](../../../../artifacts/rag/p10/p3/enemies-v1/web-verify.log)。真实Edge验证本体两阶段、DLC形态、缺失阶段×1440/360，共8组合无溢出；[最终浏览器报告](../../../../artifacts/rag/p10/p3/enemies-v1/browser-v2.json)和截图留本地，两视口截图已目视检查。
- `uv run elden-rag audit-detail-v2 --output-root artifacts/rag/p10/p3/enemies-v1/detail --project-root . --report artifacts/rag/p10/p3/enemies-v1/detail-audit-final.json`：六类门禁、SQLite/哈希/RAG/public通过；[审计](../../../../artifacts/rag/p10/p3/enemies-v1/detail-audit-final.json)。HEAD原reader读取最终新库、当前服务读取装备旧库均通过；public不触发本地读取的负例通过。`audit-release`9文件0违规；compileall、实际diff空白、文档/绑定/链接/P1-T1与六阶段21任务检查见最终检查记录。

[最终检查记录](../../../../artifacts/rag/p10/p3/enemies-v1/final-checks.json)保留源码哈希、设计语义/绑定审计、26个本地链接、P1-T1原文哈希、六阶段21任务、24个保护文件及diff/compileall结果。

## 回滚与下一步输入

未切当前运行指针，回退继续读旧指针即可。撤下本任务的可选敌人导入、enemy区块和renderer时保留同文件中的装备/获取/P1/P2修改，不能重置整个工作树。独立新库和快照保留供复核，不改旧数据库或游戏文件，不删除已生成来源。schema-v2列结构和旧接口保留，旧reader兼容已核验；旧客户端可显式include原有区块，Web也有未知section回退。

继续T3需要的是48项精确绑定和各变体的实战条件证据，不是重新跑同一来源或放宽验收。尤其人形敌人不能套普通NPC默认值，共用血条需要真实阶段参数/效果关系；未引用文本是否不适用也要独立证据。已有基础字段可继续作参考，任何后续数据补全均生成新来源manifest/新库并保持完整分母复核。没有模型调用、外发、Git提交、发布、线上数据激活或部署。
