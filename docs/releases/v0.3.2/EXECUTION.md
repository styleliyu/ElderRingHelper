# v0.3.2 三库质量治理、检索与详情性能优化交付记录

2026-12-24 · 基线提交 `7632ef3` · 本地完成提交序列 `ddc30f6` → `a73bfc7` · **本地隔离全绿验收（未推送远端、未切换线上生产）**

> 原始审查报告、批次 A+B 详细对照与机制初稿已归档至 [v0.3.2 专项治理档案](../../archive/releases/v0.3.2-remediation/THREE-DATASET-AUDIT.md)、[批次 A+B 报告](../../archive/releases/v0.3.2-remediation/BATCH-AB-REPORT.md) 与 [机制原始规划](../../archive/releases/v0.3.2-remediation/MECHANICS-PLAN.md)。

## 1. 提交序列与交付范围

| 批次 | 提交 | 交付范围 | 验收结论 |
|---|---|---|---|
| **A. 测试分层与发布门禁** | `ddc30f6` | `tests/frozen-inputs.json` v2、4 层 pytest marker 与精准 `BLOCKED` 诊断、合成夹具契约测试、独立审核清单 `config/rag/catalog-release.json`、`audit_player_catalog_repair.py` 严格模式 | 历史冻结阻塞 61/61 精准归因且保持非零退出码；旧版 4,479 / `rules_mismatch` 红灯可复现 |
| **B. 恢复 8 份读取投影** | `5f781be` | 修复叠加装备投影 `ordinal` 排序错乱与全仓 POSIX 相对路径写出；隔离重建 8 份 `serving-reads.sqlite3` | 954/954 HTTP 业务 JSON 100% 等价；三库装备数值过滤 P95 降 **80%–86%**；重回巅峰检索 P95 降 **87.4%** |
| **C. 清理占位与范围能力** | `2269743` | 新增 `ingest/tht_placeholders.py` 清理 81 行 `[ERROR]`（保留 2 条咖列支线信件、隔离 31 主条 + 48 质变派生，目录 `4,332 → 4,301`）；新增无 I/O 领域模块 `domain/scope.py` 实现数据驱动 `content_scope` 能力声明与 `strict_scope=true` 422；前端移出 390px 首屏提示条与旧收藏 `missing_ids` 标注 | 后端 46 passed、前端 47 passed + `vite build` / `audit:release` 通过；`player-v4` 搬迁与冒烟全绿 |
| **D. 检索质量与阶段诊断** | `1c0cef8` | 新增无 I/O 离线诊断模块 `retrieval/trace.py`；从句法根源区分纯专名所有格短语与描述定语从句；补全中文疑问量词、官译对齐（`提高→提升`）与口语数词（`两成→20%`、`百分之十二→12%`）；阻断无锚点字面地名误走 `structured`/`vector`；加固 `semantic_leader` 相似度下限 | 12 条虚构名误召 **5/12 → 0/12**；12 条描述题 **Top1 12/12**（`狂龙护符` / `裂石护符` / `暗月秘宝` / `王子秘宝` 均跃升 #1）；重回巅峰 30/30 全绿；全新 24 题三库中英保留集 **22/24**（近邻负例 **0/10 误召**） |
| **E. 详情查询性能优化** | `dd5aaf7` | 抽离 `storage/relation_reads.py` 消除大视图 JOIN 物化与全表扫描（`chunks_for_entity`、`skills_for_weapon`、`weapons_for_skill`、`creatures_for_drop`、`drops_for_creature`、`entities_for_chunk`、`remembrance_rewards` 内存反查缓存、`same_named_entity_ids` 索引引导），保留 `use_legacy_sql=True` 后备路径；在 `release-E` 重建配套 8 份 `serving-reads.sqlite3` | **18/18 详情 HTTP 快照 100% 一致**；重回巅峰详情 P50 **`476.1 → 10.5 ms`（-97.8%）**、原版 `95.2 → 22.2 ms`（-76.7%）、法魂 `122.4 → 21.4 ms`（-82.5%）；SQLite 步数降 **99.9%**；1/2/4 并发线程读一致；`release-E` 8/8 `loaded=true` + 搬迁与 WebP 冒烟全绿 |
| **架构收尾与门禁** | `a73bfc7` | 新增 `config/rag/architecture-boundaries.json` 与 AST 边界测试 `tests/rag/test_architecture_boundaries.py`（锁死 `domain` 层 0 跨层依赖、禁止新增未登记反向引用）；根治 `entry_detail_service.py` 地点消歧读取异常永久缓存空结果隐患；对齐 `.github/workflows/deploy.yml` 离线测试并去重 | 47 passed；`elden-rag config` 与 `audit-public-fixtures` 0 违规 |

## 2. 详情性能前后实测对比（`release-E` 同机回环）

| 指标（单把武器详情） | 原版 旧 → 新 | 法魂 旧 → 新 | 重回巅峰 旧 → 新 |
|---|---|---|---|
| HTTP `/entries/{id}/detail` P50 | `95.2 → 22.2 ms`（**-76.7%**） | `122.4 → 21.4 ms`（**-82.5%**） | `476.1 → 10.5 ms`（**-97.8%**） |
| `remembrance_rewards`（步数 / ms） | `57,000 / 22.8` → `0 / 0.00` | `35,000 / 12.3` → `0 / 0.00` | `244,000 / 71.5` → `0 / 0.00` |
| `skills_for_weapon`（步数 / ms） | `1,000 / 0.26` → `1,000 / 0.30` | `2,000 / 0.27` → `1,000 / 0.27` | `701,000 / 116.8` → `1,000 / 0.45` |
| `creatures_for_drop`（步数 / ms） | `1,000 / 0.05` → `0 / 0.06` | `1,000 / 0.06` → `1,000 / 0.05` | `568,000 / 47.3` → `0 / 0.14` |
| `chunks_for_entity`（步数 / ms） | `221,000 / 44.5` → `0 / 0.27` | `378,000 / 39.0` → `1,000 / 0.47` | `580,000 / 141.4` → `1,000 / 0.43` |
| 1 / 2 / 4 线程并发（16×4 读） | `0.46 / 0.53 / 0.90 ms/项` | `0.59 / 0.68 / 1.26 ms/项` | `0.84 / 1.38 / 2.03 ms/项` |

## 3. 未做项与上线切换前置条件

- **未改动生产与原发布目录**：线上生产容器仍运行 `1b86e56` / `player-v3`（`3,961 / 5,772 / 4,332`）。待推送远端并切换生产数据时，须同步激活 `release-E` 对应的 `player-v4` 三库包（含 8 份新 `_RULES` 对应的 `serving-reads.sqlite3` 与清洗后重回巅峰 `4,301` 目录）并执行 `check_serving_tree.py` + `smoke_catalog_release.py`。
- **暂缓项**：原审计方案批次 F（获取来源排查补全、剩余缺译与图包补缺、差异/机制展示契约精修）与全新保留集 2 条观测项（`增加战技威力的护符叫什么`、`重量小于6的太刀`）已统一登记至 [项目待办](../../project/BACKLOG.md)。
