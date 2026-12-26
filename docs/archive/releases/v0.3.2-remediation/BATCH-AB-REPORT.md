# 批次 A + B 实施与验收对照报告

2026-12-24 · 基线提交 `7632ef3` · 范围：测试体系与发布检查（批次 A）+ 预计算读取投影恢复与性能基线（批次 B）

## 1. 执行摘要

本轮在不改动线上生产环境、不触碰原发布目录与历史数据指针的前提下，完成了 [三库审查与修改方案](THREE-DATASET-AUDIT.md) 中的批次 A 与批次 B，并额外定位、修复了验证过程中暴露出的两处隐性缺陷：

1. **叠加装备数值投影排序错乱（真实数据不一致缺陷）**：`prepare_overlay(..., detail=True)` 此前为 Mod 修改行分配 `1_000_000+` 的大 `ordinal`，导致如重回巅峰的 `er:weapon:5040000` 修改 `standard` 质变但沿用原版 `cold` 质变时，`ORDER BY context, ordinal` 取前 8 行将 `cold` 排到 `standard` 之前。已修复为优先沿用被替换基线行的原始 `ordinal`（跨顺序重排时回退该实体全量本地保序写入），并补充回归测试，三库仓储对等校验达到 `100%` 一致。
2. **全仓叠加相对路径写出隐患**：`serving_reads.py`、`overlay.py`、`fuzzy.py`、`vector_store.py` 此前使用 `Path.relative_to()` 写出同级基线路径时因无法表示 `..` 而退化为绝对路径（且 `serving_reads.py` 存在一处未关闭的 `sqlite3.connect` 上下文）。已统一改为 POSIX 相对路径写出并完成整体目录树搬迁实测。（`structured.py` 因其规则摘要绑定自身源码哈希，本轮保持未改以兼容既有线上 `structured-search.json` / `structured-overlay.json`。）

## 2. 批次 A 交付：测试体系、历史依赖与发布门禁

### 2.1 测试依赖清单与四层分层

- **版本化依赖清单**：`tests/frozen-inputs.json` 升级至 v2，显式登记历史冻结输入 `p1-4529453fc01e697b` 与 `p9-questlines-p3-t3-check` 的所需哈希、生成入口、允许平台、私有资源需求、实际可用性、归档复核结论与失败行为：
  - `p1-4529453fc01e697b`：核查本地 `artifacts/rag/`、`_history/` 及 `_compressed-data-2026-11-12/p10.zip` 均无存档，且 `data/p0` 已演进，不可替代恢复。
  - `p9-questlines-p3-t3-check`：已用历史提交 `b342745` 代码与配置在隔离目录重跑验证，记录数一致（41/404/404/0），但因本地 `data/p0` 演进导致输入指纹（`3187807b...`）与构建指纹（`fb91796e...`）均不匹配冻结值 `sha256:42fdf844...`，按规未放入冻结测试目录。
- **精准 `BLOCKED` 诊断与四层标记**：
  - 在 `pyproject.toml` 注册 `frozen_input`、`private_current`、`synthetic_contract` markers。
  - 修复 `tests/conftest.py` 沿异常链识别 `FileNotFoundError`、`BuildInputError`、`RepositoryVersionError`、`FinalAuditError`、`P25RepairError`，仅在历史目录真实缺失且异常指向该目录时计为 `BLOCKED`，绝不掩盖真实 `AssertionError` 或更改 pytest 非零退出码。
  - 实测 `uv run pytest -m frozen_input -q --tb=no`：`43 failed, 18 errors`（退出码 `1`），汇总精确输出 `BLOCKED (included in failures/errors, total=61): {'p1-4529453fc01e697b': 60, 'p9-questlines-p3-t3-check': 1}`。
- **最小合成夹具契约测试**：新增 `tests/rag/evaluation/test_synthetic_current_contracts.py`（不依赖 P1/P9 归档），覆盖随机词条 API 与公开过滤边界、search v1 + detail v2 构建隔离、REST 与 MCP 详情/关系/制作业务 JSON 等价与错误/游标契约、支线有序投影与缺表回退、以及只读仓储防篡改 manifest 校验，并纳入 `.github/workflows/deploy.yml` 离线 CI 列表（同批次也纳入了既有的叠加、机制、修补及 Linux 链接/权限测试）。

### 2.2 独立发布清单与红/绿门禁

- 新增独立审核清单 `config/rag/catalog-release.json`（保留 `v031` 历史门槛 `4,479` 与当前 `player-v3` 门槛 `3,961` / `5,772` / `4,332` 及全部数据库与图片别名摘要）与共享校验模块 `src/elden_rag/evaluation/catalog_release.py`。
- 更新 `scripts/check_tht_release.py`、`scripts/benchmark_tht_datasets.py`、`scripts/verify_tht_integration.py`、`scripts/audit_player_catalog_repair.py`，由清单动态驱动 `--catalog-version`，不再将 `4,479` 或 `4,332` 写死在通用脚本。
- `scripts/audit_player_catalog_repair.py` 升级报告至 schema v2 并新增 `--strict`、`--max-skipped` 与 `empty_content` / `wrong_identity` 检查；`tests/rag/evaluation/test_catalog_release.py` 补全错绑定、坏图片、空内容、错误标签、丢失子库、缺图片别名与严格/非严格退出码负向用例。
- 实测红灯复现：
  - 旧版 `v0.3.1` 冻结目录数 `4,479`（当前代码重算 `4,319`）在 `player-v3`（`4,332`）门槛下复现红灯，同时保留 `v031`（`4,479`）历史门槛匹配。
  - 对原发布树只读视图运行 `scripts/check_serving_tree.py` 返回退出码 `1`，准确报告 6 份当前 `serving-reads` 的 `rules_mismatch` 与 2 份叠加基线路径不匹配。

## 3. 批次 B 交付：隔离重建 8 份读取投影与全量装载验证

锁定代码规则摘要 `_RULES = 1ab1e8be773a236000a0cbe1fad72c1cc105a6e387177e4ccca5ea286e439c39`，在隔离目录（本地忽略目录 `artifacts/rag/audit-7632ef3/release-B-final/`）按「历史共享基线 → 展示双库 → 重回巅峰叠加」顺序重建全部 8 份 `serving-reads.sqlite3`，**原发布目录与当前指针零改动**。

| 数据集 | 层 | 构建 ID | 体积 (MiB) | 新建 `serving-reads.sqlite3` SHA-256（前 16 位） | 独立子进程装载 | 目录总数 |
|---|---|---|---:|---|---|---:|
| `baseline`（历史叠加基线） | `rag` | `p1-c56124491f827abd` | 59.28 | `f7163396193f7e02` | `loaded=true` | — |
| `baseline`（历史叠加基线） | `detail` | `p5-6c254ba9d28df529` | 58.18 | `834e90148fdbb04a` | `loaded=true` | — |
| `eldenring` | `rag` | `p1-80ac0be352c3f26d` | 59.30 | `7d9f73fd6c858186` | `loaded=true` | — |
| `eldenring` | `detail` | `p5-91002f0837fc2f6b` | 58.18 | `2eef1482f1cba532` | `loaded=true` | 3,961 |
| `convergence` | `rag` | `p1-eb5f9b1ffde927fb` | 85.48 | `23f05e3713161996` | `loaded=true` | — |
| `convergence` | `detail` | `p5-161bfad16bf0c556` | 50.48 | `6160d97cfe60860d` | `loaded=true` | 5,772 |
| `the-hollow-throne`（叠加） | `rag` | `p1-40f97c46b35297d9` | 9.47 | `4d2c0146e9146f82` | `loaded=true` | — |
| `the-hollow-throne`（叠加） | `detail` | `p5-646d24370a2933fa` | 1.68 | `a6b33b7223dfe423` | `loaded=true` | 4,332 |

- **7 类产物独立子进程核验通过**（`ok=true`，退出码 `0`）：`serving_reads`（8/8）、`catalog`（3/3）、`structured_search`（3/3）、`fuzzy`（3/3）、`vector`（3/3）、`image_mapping`（2/2）与 `overlay`（2/2，相对路径 `../../../baseline/.../serving-reads.sqlite3` 及 SHA-256 精确匹配）全部加载，无回退。
- **整体目录搬迁验证通过**（`relocation_verified=true`）：将整个隔离树临时移动至新目录后在独立子进程中二次打开，8/8 与 2/2 叠加相对路径绑定全部正常加载。
- **只读接口与图片冒烟通过**：运行 `scripts/smoke_catalog_release.py --registry ... --check-images`，三库挂载、构建 ID、目录数、非降级检索、详情与 WebP 200 响应全部通过。

## 4. 业务对等与独立性能基线

### 4.1 仓储级对等与公开边界（`local_full` + `public_only`）

| 资料库 | `chunks` / `evidence` 等价 | `public_only=True` 绑定隔离与过滤等价 | 证据读取（旧 → 新，ms） | 全武器数值条件过滤（旧 → 新，ms） |
|---|---|---|---|---|
| 原版 | 100% 一致（23 条证据） | 通过（`binding_mismatch` 安全回退，过滤结果一致） | `4.24 → 4.37` | **`4,653.26 → 245.19`**（19.0x） |
| 法魂 | 100% 一致（47 条证据） | 通过（`binding_mismatch` 安全回退，过滤结果一致） | `6.83 → 7.60` | **`5,350.42 → 1,087.82`**（4.9x） |
| 重回巅峰 | 100% 一致（6 条证据） | 通过（`binding_mismatch` 安全回退，过滤结果一致） | **`2,154.32 → 2.23`**（966x） | **`14,529.71 → 1,593.20`**（9.1x） |

### 4.2 双进程交替 HTTP A/B 正式性能基线

测试条件：同机 Windows 单进程回环、真实三库 + ONNX、无并发测试干扰、3 轮独立启动交替请求 `before`（旧版 6 份回退源库）与 `after`（新建 8/8 加载），覆盖冷启动、首次（`first`）、稳态预热（`warm`）、15 秒闲置后（`idle`）与三库交替切库。请求集包含 10 类搜索（精确名、英文名、同名、虚构空答、主题词）、4 类目录分页与条件过滤、4 类装备数值条件过滤与 4 把武器详情。

- **业务等价性**：**`954 / 954` 对业务 JSON 100% 一致（0 差异、0 错误）**；仅排除计时字段与内部预读统计节点 `.query_plan.diagnostics.evidence_hydration`（该节点在多候选检索中实测预读行数减少约 68%–80%，如原版 `1,597 → 330`、法魂 `3,462 → 712`）。
- **冷启动耗时**：`before` P50 `25.63 s`（三轮 `9.27 / 25.63 / 26.08 s`），`after` P50 `22.42 s`（三轮 `9.28 / 22.42 / 26.06 s`），无额外启动退化。

| 稳态指标（P50 / P95，ms） | 原版 旧 → 新（P95 变化） | 法魂 旧 → 新（P95 变化） | 重回巅峰 旧 → 新（P95 变化） |
|---|---|---|---|
| 综合检索（`search/warm`，每库 105 次） | `83.8 / 666.9` → `74.6 / 518.7`（**-22.2%**） | `104.2 / 1,581.6` → `86.4 / 1,021.8`（**-35.4%**） | `2,357.1 / 3,417.5` → **`66.1 / 431.8`**（**-87.4%**） |
| 装备数值过滤（`equip_filter/warm`，每库 48 次） | `3,997.0 / 5,461.0` → **`269.9 / 1,024.1`**（**-81.3%**） | `6,077.6 / 8,905.3` → **`1,029.4 / 1,746.2`**（**-80.4%**） | `14,473.8 / 22,095.0` → **`1,808.1 / 3,010.3`**（**-86.4%**） |
| 目录分页过滤（`catalog/warm`，每库 105 次） | `15.2 / 31.5` → `14.3 / 36.3`（+4.8 ms） | `21.1 / 39.5` → `19.4 / 37.7`（**-4.6%**） | `18.4 / 37.4` → `17.2 / 41.3`（+3.9 ms） |
| 武器详情（`detail/warm`，每库 36 次） | `610.8 / 1,006.5` → `617.9 / 1,065.3`（+5.8%） | `750.0 / 1,380.7` → `774.3 / 1,452.3`（+5.2%） | `3,097.2 / 4,383.9` → `3,110.3 / 4,847.9`（+10.6%） |

### 4.3 对原审查第 6.5 节详情疑问的结论

- `detail/serving-reads.sqlite3` 在运行时专门服务于装备数值条件过滤检索（`matching_equipment_configurations`），恢复后三库该类检索 P95 均下降 **80%–86%**。
- 单个武器详情接口 `/entries/{id}/detail` 直接读取源 `detail/knowledge.sqlite3`，不消费 `detail/serving-reads.sqlite3`，因此三库稳态详情 P50 基本持平（原版 +1.2%、法魂 +3.2%、重回巅峰 +0.4%，`first` / `idle` 阶段亦均持平或微降）。重回巅峰详情约 `3.1 s` 的真正瓶颈（大视图物化与全表扫描）将按计划在 **批次 E** 专项优化。

## 5. 定向回归验证与已知边界

- **语法与格式边界**：`uv run python -m compileall -q src tests/rag scripts` 与 `git diff --check` 零错误。
- **后端受影响模块定向回归**：运行 `test_catalog_release.py`、`test_synthetic_current_contracts.py`、`test_overlay_architecture.py`、`test_overlay_performance_sharing.py`、`test_fuzzy.py`、`test_vector.py`、`test_catalog.py`、`test_mechanic_presentation.py` 及 B/C/D/UX 专项测试，共 **103 passed**（0 failed）。
- **历史冻结分层验证**：`uv run pytest -m frozen_input -q --tb=no` 精确报告 `61 / 61` 阻塞（60 个 P1 + 1 个 P9），保持非零退出码 `1`。
- **透明边界说明**：
  - 本次 3 轮 A/B 测量期间，Windows 上 `uv` 的 `.venv\Scripts\python.exe` launcher shim 导致 `summary.json` 中 `memory_by_round` 仅采到父 shim 进程（4.2 MiB）；现已修补 `scripts/benchmark_serving_pair.py` 按进程树求和采集，待下次在 Linux 容器或隔离环境采集真实常驻内存（RSS / Swap）与 24–72 小时观测。
  - 本轮未修改前端代码、未触碰生产服务器、未覆盖线上或本地原发布目录的 `serving-reads.sqlite3`。待决定发布或进入 **批次 C（清理 33 条 `[ERROR]` 占位与范围能力）** 时，需按 [图鉴维护手册](../../../guides/CATALOG.md) 在目标环境同步部署代码与配套 `serving-reads.sqlite3` 并执行 `check_serving_tree.py` + `smoke_catalog_release.py`。
