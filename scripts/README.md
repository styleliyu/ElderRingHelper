# `scripts/` 工具脚本目录说明

本目录包含数据构建、十库验收、检索评测与部署恢复脚本。当前十库用 `verify_catalog_release.py --current-atlas --deep`。`--player-v5` 单独使用时核对历史七库。早期工具归入 `scripts/legacy/`。

| Wiki 复验 | 入口与输入说明 |
|---|---|
| 阅读与跨库切换 | `smoke_wiki_browser.py`、`smoke_wiki_switches.py`、`smoke_wiki_public_reading.py` 和[浏览器验收](../docs/project/wiki/PROGRESS.md#如何复核) |
| 目录、身份与图鉴 | `audit_wiki_inventory.py`、`audit_wiki_identity.py`、`prepare_wiki_identity_review.py`、`audit_wiki_guide_gaps.py` 和[本机复核工作台](../docs/project/wiki/REVIEW.md#打开本机复核工作台) `build_wiki_review_desk.py` |
| 地图与获取 | [本机底图和点位](../docs/project/wiki/POINTS.md)、[拾取复核](../docs/project/wiki/PICKUP-PROJECTION.md)、[商人和首领](../docs/project/wiki/PROVIDERS.md) |
| 搜索和性能 | `evaluate_wiki_search.py` 和[样本口径](../docs/project/wiki/SEARCH-CHECKS.md)、`benchmark_wiki_reads.py` 和[测量范围](../docs/project/wiki/PERFORMANCE.md) |
| 支线来源 | `audit_wiki_quest_sources.py` 只读[核对同版来源、双语攻略字段及步骤转移](../docs/project/wiki/SOURCES.md#支线来源离线复核) |
| 装备与战技 | [`review_entry_links.py`](review_entry_links.py) 按登记版次列出关系和证据。草稿、复核与撤回只写本机意见，不能据此开放公开访问。用法见[版本计划](../docs/project/wiki/DELIVERY.md) |
| 独立样本 | `check_wiki_search_samples.py` 做[文本问题预检](../docs/project/wiki/SEARCH-SAMPLES.md)，`check_wiki_visual_samples.py` 做[实机截图预检](../docs/project/wiki/VISUAL-SAMPLES.md) |

保留核验记录、素材和输入摘要在本机忽略目录。审查脚本不签发公开许可。

## 一、游戏数据库与可选指南的发布检查

| 脚本 | 用途 |
|---|---|
| `local_atlas.py` / `verify_catalog_release.py` / `compare_atlas_inventory.py` | 在本机按清单加载资料，逐库检查详情、检索、图标，并比较两份目录 |
| `prepare_mod_collection.py` / `build_mod_visuals.py` | 生成单库候选与独立图标索引，仅处理已核对的本地资料 |
| `reuse_guide_visuals.py` / `reuse_illustrated_vectors.py` | 校验后复用已有的视觉索引或向量 |
| `estimate_guide_vectors.py` / `benchmark_guide_projection.py` | 估算向量规模并测量指南投影 |
| `prepare_scaling_indexes.py` | 从已核对的三个游戏数据库离线生成[补正索引及独立清单](../docs/deployment-linux.md#构建与校验补正索引)。使用新的树外输出目录，缺少可用索引时按原始配置核对 |
| `check_public_pages.py` | [本地核验](../docs/guides/PUBLIC-PAGES.md)公开目录、站点地图、规范网址、双语互链、指南引文与撤回后的清单 |
| `check_serving_tree.py` | 用 `--build-to` [重建读取投影](../docs/deployment-linux.md#重建与验收读取投影)。计入独立基线后，三库 8 份，七库 16 份。独立子进程核验运行产物绑定和整树搬迁（`--verify-relocation`） |
| `smoke_catalog_release.py` | 只读端到端冒烟，挂载独立指南时逐份传入 `--guide-pin`（目录数、`content_scope` 能力与 422 严格模式、详情与 WebP 图片 200） |
| `benchmark_serving_pair.py` | 双进程交替 HTTP A/B 性能与业务 JSON 逐字段等价校验 |
| `audit_player_catalog_repair.py` | 玩家侧目录严格审计（schema v2，`--strict`、`--max-skipped`、空内容与错绑定校验） |
| `check_tht_release.py` / `verify_tht_integration.py` / `verify_tht_special_checks.py` | 重回巅峰（THT）三库发布门槛、集成与专项校验（由 `config/rag/catalog-release.json` 驱动） |
| `benchmark_tht_datasets.py` | 三库独立进程启动、首查、稳态与小并发基准 |
| `audit_tht_input.py` / `audit_tht_overlay.py` | 重回巅峰原始输入与叠加表完整性审计 |

## 二、数据构建、索引与图片准备

| 脚本 | 用途 |
|---|---|
| `check_mod_versions.py` / `mod_versions/` | [对比登记版本与上游记录](../docs/guides/MOD-VERSIONS.md)，默认离线。可按需读取法魂正式版本、汉化与重回巅峰教程 |
| `prepare_mod_guide.py` | 检查[双语玩法指南](../docs/guides/MOD-GUIDES.md)，生成独立索引、核验文件和可撤回的候选注册表 |
| `prepare_reforged.py` | 核对法环重铸移交包、构建隔离候选、预演加入或撤回。不会激活候选 |
| `build_p0_knowledge.py` / `build_phase1_dataset.py` / `build_convergence_dataset.py` | 原版与法魂知识库构建入口 |
| `import_tht_standard.py` / `build_tht_overlay.py` / `review_tht_diff.py` | 重回巅峰标准库导入、叠加层构建与差异复核 |
| `build_player_repair_v2_candidates.py` / `rebind_detail_candidate.py` | 玩家图鉴修复候选构建与详情重绑 |
| `build_serving_vectors.py` / `export_p23_onnx_embedding.py` | 精简共享编码器向量与 ONNX 模型导出 |
| `prepare_visual_encoder.py` | 构建[文字搜图外置词表](../docs/deployment-linux.md#七库视觉与容量)所需的四份文件，输出 `layout_sha256` |
| `prepare_serving_catalog.py` / `prepare_fuzzy_index.py` | 预建目录与纠错索引 |
| `prepare_catalog_images.py` / `prepare_entry_images.py` / `prepare_tht_images.py` / `dedup_entry_images.py` / `extract_convergence_native_images.py` | 三库图包提取、绑定清单与硬链接去重 |
| `audit_dataset_schema.py` / `audit_detail_compatibility.py` / `check_dataset_migration.py` / `verify_standard.py` / `describe_standard_store.py` | 离线标准库 Schema 与迁移兼容性检查 |

## 三、部署、回滚与运维

| 脚本 | 用途 |
|---|---|
| `deploy_source.py` / `deployment_state.py` / `prepare_source_release.py` | [源码发布](../docs/deployment-linux.md#github-actions-自动更新)、容器运行态快照与恢复点保存 |
| `verify_visual_capacity.py` | [隔离容量演练](../docs/guides/VISUAL-REHEARSAL.md)，按候选核验视觉、外置词表、意图分类器和补正索引 |
| `verify_deployment_rollback.py` / `verify_linux_capacity.sh` | 隔离 Docker 回滚演练与 Linux 内存/容量检查 |
| `backup_feedback.py` / `quest_release.py` / `workspace_fingerprint.py` | 私有反馈备份、支线激活与工作区指纹 |

## 四、检索评测与回归工具

| 脚本 | 用途 |
|---|---|
| `train_search_intent.py` / `score_search_intent.py` | 用私有开发集训练可选的意图分类器，独立对比预测和真值。部署开关见[隔离验收说明](../docs/deployment-linux.md#检索的两个可选组件) |
| `holdout_0210.py` / `regress_catalog.py` / `release_metrics.py` | 历史锁定评测、目录回归与指标汇总 |
| `compare_search_responses.py` / `search_p0_knowledge.py` / `search_source_dataset.py` | 业务 JSON 等价对照与本地命令行查询 |

## 五、历史归档与解包器源码

- `scripts/legacy/`：已结束的 P0 / P1 / P2.4 / P2.5 / P10 / v0.2.4–v0.2.5 阶段一次性导入与验收脚本（保留 Git 历史可追溯）。
- `scripts/*_extractor/`：用于本地游戏资源解包的 C# 工具工程源码（仅线下使用，其 `bin/`、`obj/` 编译产物不纳入 Git）。
