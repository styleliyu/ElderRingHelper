# v0.3.1 重回巅峰标准模式执行与验收记录

基线提交：`920ccd9`（含 `a0d93ea`）。本文件按阶段记录各轮开发、测试、验收证据与本地 Git 提交。详细过程与指标持续追加，私有产物均存放于 `artifacts/rag/v031-tht/`。

## 阶段 1：输入审计（已完成）

- **交付代码与文档**：
  - `src/elden_rag/ingest/tht_audit.py`：只读输入审计器（ME3 加载顺序解析、原版基线 6 项 SHA-256 校验、随机模式参数/生成物污染拦截、ZIP CRC32 全量校验、生效/参考/排除/缺失文件分类，输出不含本机绝对路径）。
  - `scripts/audit_tht_input.py`：隔离复制与 WitchyBND 解包脚本（标准模式 `regulation.bin`、简繁 `item/menu` 消息包、14 个详情增量图标 TPF，以及独立负例目录解包 `mod/bin/randomizer/regulation.bin`）。
  - `tests/rag/ingest/test_tht_audit.py`：先写失败测试确认红灯后实现，覆盖正常树、缺失 `engus` 报告、随机参数覆盖拦截、随机生成物拦截与基线不匹配检测。
  - `docs/releases/v0.3.1/PLAN.md`、`docs/releases/v0.3.1/AUDIT.md`。
- **验证命令与结果**：
  - `uv run --locked --group onnx pytest tests/rag/ingest/test_tht_audit.py -q` → `5 passed`。
  - `uv run --locked --group onnx python scripts/audit_tht_input.py ... --output artifacts/rag/v031-tht/audit` → `status=passed`、`baseline_exact_match=true`、`archive_exact_match=true`、`standard_regulation_version=11711000`、`changed_binary_param_tables_count=96`、`randomizer_diff_tables=["SpEffectParam.param"]`（202 行 `spCategory` 差异）、`solo_icon_tpf_count=14`、`missing_inputs_count=4`。
  - 私有输出：`artifacts/rag/v031-tht/audit/audit-manifest.json`、`artifacts/rag/v031-tht/audit/decoded/`。
  - 本地提交：`6b52a13`。

## 阶段 2：适配与模板（已完成）

- **交付代码与测试**：
  - `src/elden_rag/ingest/tht_adapter.py`：重回巅峰标准模式独立适配器，按第三范式直接写入标准知识层 `knowledge.sql`（实体、简繁名称、武器质变形态与骨灰强化链、武器/防具/护符/法术/骨灰同配置数值与机械参数、默认战技与兼容战灰推导、12 个初始职业与实际初装、普通商店/兑换/赐福万能商人/制作配方与材料/地图拾取/敌人掉落、异常行定位入 `import_issues`）。
  - 关键防御性修复：
    - `_read_tht_texts` 阻止 `*_dlc02.fmg.xml` 中的 `DLC dummy`（共 42 条）擦除底层 `layer 0` 真实名称（如 `ArtsName#10`「无战技」）。
    - 解析 `SwordArtsParam.textId` 间接指针（如 `4990 -> 503` 踢击、`8000 -> 4200` 盾牌攻击），使全部 489 把主武器/盾牌默认战技与 119 个战灰实现 0 未映射。
    - 严格分离 `ShopLineupParam` 中常规商店/龙飨/追忆/战灰复制（`id < 9080000`）与赐福万能商人（`id >= 9080000`，`method="omnipotent_merchant"`）。
    - `PlaceName` 严格排除 `90000–90099` 地图图例与 `>= 9000000` 地图标记文本；无英文消息包时不臆造或未审继承任何英文展示名。
  - `scripts/import_tht_standard.py`：隔离导入脚本，先校验阶段 1 审计清单与 `regulation.bin` SHA-256，再写入独立预览标准库并输出分来源导入统计报告。
  - `tests/rag/ingest/test_tht_adapter.py`：TDD 先红后绿，覆盖全品类实体、繁中别名、无英文臆造、dlc02 占位保护、`SwordArtsParam.textId`、固定/可换战技约束、万能商人隔离、配方/掉落/初装、异常行定位与参数哈希不符拒收。
- **真实数据导入统计（`artifacts/rag/v031-tht/stage2-standard-v2/`）**：
  - 实体总量：**8,187**（主实体 **4,490**，`ambiguous_primaries = 0`）：武器 2,541（含质变形态）、盾牌 873、骨灰 924（含 +0～+10）、地点 795、防具 739、物品 599、NPC 489、消耗品 296、战技 279、材料 149、祷告 132、战灰 119、魔法 84、护符 156、职业 12。
  - 结构化记录：`configurations = 12,103`、`measurements = 222,144`、`mechanics = 4,525`、`defaults = 489`（未映射 0）、`ashes = 119`（未映射 0）、`compatible_ashes = 9,410`、`crafts = 187`、`ingredients = 458`、`drops = 3`、`classes = 12`、`import_issues = 4,453`（均含表名+行号定位）。
  - 分来源核心审计：`WeaponName`（原始 4,077 / 导入 3,414 / 拒收 663）、`ProtectorName`（817 / 739 / 78）、`EquipParamProtector`（842 / 739 / 103 含 4 条无名新增行）、`AccessoryName`（159 / 156 / 3）、`GoodsName`（2,344 / 2,184 / 160）、`GemName`（250 / 119 / 131）、`ArtsName`（277 / 275 / 2）、`PlaceName`（3,475 / 795 / 2,680 含 2,462 条地图图例/标记）、`CharaInitParam`（12 / 12 / 0）、`ShopLineupParam`（3,609 / 3,586 / 拒收 3 / 未映射 20）、`ShopLineupParam_Recipe`（188 / 187 / 未映射 1）、`ItemLotParam_map`（5,638 / 5,091 / 拒收 547 / 未映射 376）、`ItemLotParam_enemy`（5,135 行，具名 NPC 绑定掉落 3 组，未猜补无名 NPC）。
- **验证命令与结果**：
  - `uv run --locked --group onnx pytest tests/rag/ingest/test_tht_adapter.py -q` → `2 passed`。
  - `uv run --locked --group onnx pytest tests/test_knowledge.py tests/test_dataset_contract.py tests/rag/ingest/test_convergence.py -q` → `33 passed`（旧双库与标准库零受影响）。
  - `PRAGMA foreign_key_check` 与 `PRAGMA integrity_check` 在 `create_store` 事务提交前自动校验全部通过。
  - 本地提交：`019a2ba`（后续阶段 3 前补充了 `tht_adapter.py` 参数列白名单与非主质变子行机械投影去冗余优化）。

## 阶段 3：身份与差异（已完成）

- **交付代码与测试**：
  - `src/elden_rag/ingest/tht_diff.py`：发布版本绑定的双向身份映射、稀疏参数全表与间接依赖对比器、显式审核继承与复核清单生成器（规则版本 `tht-diff-v1-2026-12-20`）。
  - 核心守卫与能力：
    - 对比范围覆盖 17 张原版 1.17.1 vs 重回巅峰参数表（含间接依赖 `ReinforceParamWeapon`、`SpEffectParam`、`AttackElementCorrectParam`、`CalcCorrectGraph`、`Bullet`、`BehaviorParam_PC`、`SwordArtsParam`、`BuddyParam`、`NpcParam`、`BonfireWarpParam`）及完整中文描述。
    - 复用 ID 替换显式审核表（`er:goods:2990` 原初卢恩、9 组骨灰替换含 `+0～+10`、2 个战灰 `10700/21900` 与 3 个战技 `107/219/1181`）：Mod 侧判定为 `new`（拒绝继承原版英文名），原版侧写入独立墓碑 `er:tombstone:*` 并以 `correspondences(status='removed')` 绑定。
    - 拆分与同名异物显式审核：原版 `er:skill:118`「罗蕾塔的斩击」同时正向/反向映射到 Mod `er:skill:118`「盛兮卡利亚」与 `er:skill:1165`「罗蕾塔的斩击」；全库自动扫描 907 组跨库/同库同名异物列入复核清单。
    - 严防误判：对照原版 1.17.1 原始参数/消息包校验未匹配条目，原版已有但历史详情库未收录的 113 条主实体（含 `er:weapon:110000` 徒手、部分箭矢与废案槽）严格记为 `unknown`，绝不误判新增；原版独有手工地点/角色不判删除；NPC、地点与动作未核验战技保持 `partial`，不升级为确认沿用。
    - 显式逐槽继承：仅对 `matched` 且中文名未改名替换的词条，经审核的 ME3 VFS `engus` 回退规则以 `Inherit` 继承原版 `name_en` 并落盘 `resolved_fields`。
  - `scripts/review_tht_diff.py`：阶段 3 离线复核脚本，构建双发布标准库并输出私有 `review-manifest.json`。
  - `tests/rag/ingest/test_tht_diff.py`：TDD 先红后绿，一次性验证新增、复用 ID 替换+墓碑移除、间接 `SpEffectParam` 改动、确认沿用+显式继承、部分比较、未收录记 `unknown`、拆分多目标映射及 `field_comparisons` 视图。
- **真实全库实测结果（`artifacts/rag/v031-tht/stage3-diff-v4/`）**：
  - 全量 8,187 实体（主实体 4,490）：
    - 主实体分布：`added = 45`、`modified = 611`、`unchanged（确认沿用）= 2,274`、`partial（部分比较）= 1,447`、`unknown = 113`；另有 `removed` 墓碑 **14** 条。
    - 全量含形态子行分布：`matched = 4,332`、`new = 136`、`unknown = 3,719`；复用 ID 冲突 105 条；拆分映射 1 组；同名异物复核 907 组。
    - `field_comparisons` 视图四态实测：`equal = 6,028`、`inherited = 4,277`、`modified = 83`、`uncompared = 55`。
    - 间接效果实测案例：19 个护符（如诺克史黛拉之月、四对蝎、硬箭护符等）主表无改但经 `SpEffectParam` 精准检出为 `modified`；玛莲妮亚的义手刀检出 `spEffectBehaviorId0/2` 变动；12 个初始职业中 11 个确认沿用、`3007` 武士因箭矢槽位变动标为 `modified`。
- **验证命令与结果**：
  - `uv run --locked --group onnx pytest tests/rag/ingest/test_tht_adapter.py tests/rag/ingest/test_tht_diff.py -q` → `3 passed`。
  - `$env:ELDEN_RAG_BENCHMARK_ROOT='artifacts/rag/v029/pair'; uv run --locked --group onnx python scripts/review_tht_diff.py --audit-dir artifacts/rag/v031-tht/audit --output artifacts/rag/v031-tht/stage3-diff-v4` → 0 错误通过全库外键与完整性校验。
  - 本地提交：`0a141ce`。

## 阶段 4：专项核对（已完成）

- **交付代码与测试**：
  - `src/elden_rag/ingest/tht_icons.py`：零新增依赖（标准库 `struct` 解析 DDS 头）的图标归属、摘要、多实体共用与权限门禁审计器；按 `game_id` 命名空间精确映射五张装备参数表，默认 `uses=("local",)` 拦截未授权展示绑定，严禁借用原版 `00_solo` 基础图集。
  - 专项核对暴露并修复的真实参数缺陷（`src/elden_rag/ingest/tht_adapter.py`）：
    - 专项 B 验证「长弓 + 战灰：白金射击」时发现 `replaceable` 判定原多加了 `disableGemAttr == 0`，误将 52 把「可换战灰但禁用质变属性」的武器（弓、轻弓、大弓、法杖、圣印记、火把、蚂蚁头盾等）标为固定战技。已修正为 `gemMountType == 2 and cat_rule is not None`，并在 `stage3-diff-v5` 重建标准库后使 `replaceable` 由 219 恢复至 **271**（`compatible_ashes = 9,534`，固定战技违例保持 **0**）。
  - `scripts/verify_tht_special_checks.py`：面向真实重回巅峰标准库（`stage3-diff-v5`）执行 A/B/C/D 四项专项实测并输出私有报告 `artifacts/rag/v031-tht/stage4-checks/special-checks.json`。
  - `tests/rag/ingest/test_tht_special_checks.py`：TDD 先红后绿，覆盖同配置/质变/等级与 `shared/pve/pvp` 隔离、固定战技触发器拒绝、不可质变但可换战灰弓类回归、途径分离与推荐装备不入初装、图标默认权限拦截与 SHA-256 核验、损坏图包清单时文字检索降级。
- **真实数据四项专项实测（`artifacts/rag/v031-tht/stage4-checks/special-checks.json`）**：
  - **专项 A（数值与上下文隔离）**：`configurations = 12,103`（`shared`），长剑 `standard +0/+13/+25`（物攻 110.0→269.5）与 `heavy`（力补正 1.344）跨质变/跨等级混查返回 `0`；`pvp` 上下文查询泄露 `0`；魔像大弓检出 `magic/standard` 双质变；19 个护符经 `SpEffectParam` 间接修改复核通过。
  - **专项 B（战技与兼容战灰）**：固定战技 `218` / 可替换 `271`，`fixed_with_compatible_ashes_violations = 0`；风暴王剑（迅雷疾风）、卡利亚骑士剑（威乎卡利亚）、铁陨石刀（破星）、大龙爪（怒雷霆）、米凯拉骑士剑（魅惑氤氲）、名刀月隐（隙间月影）均验证为固定战技且兼容战灰 0；长剑+癫火侵袭、打刀+死亡一闪、长弓+白金射击、大剑+准备攻击及魔像大弓/熔炉角盾/龙爪盾/蚂蚁头盾均 100% 由 `compatible_ashes` 推导。
  - **专项 C（获取、制造、掉落与初装）**：`routes` 严格分轨（`map_lot=5153`, `omnipotent_merchant=2303`, `merchant=1151`, `ash_duplication=124`, `remembrance_exchange=5`, `dragon_communion_exchange=3`），双途径物品跨途径价格条件串扰 `0`；`crafts=187`、`ingredients=458`、`drops=3`、`classes=12`（武士 `3007` 箭矢确认为 15 火箭，推荐装备混入初装 `0`）。
  - **专项 D（图标归属、权限与缺图回退）**：14 张 Mod 原生 `1024×1024 DX10 (BC7, alpha=true)` DDS 100% 被 94 个实体引用（含 8 组多实体共用图，`missing_mod_overlay_icons = 0`），6,487 条原版图标实体不越权借用；默认 `uses=("local",)` 调用 `Writer.icon` 必触发 `unlicensed` 拦截；损坏图包清单时 `/v1/catalog` 与 `/v1/search` 均保持 `200` 且 `image=null`。
- **验证命令与结果**：
  - `uv run --locked --group onnx pytest tests/rag/ingest/test_tht_audit.py tests/rag/ingest/test_tht_adapter.py tests/rag/ingest/test_tht_diff.py tests/rag/ingest/test_tht_special_checks.py tests/rag/test_entry_images.py -q` → `20 passed, 2 skipped`。
  - `uv run --locked --group onnx python scripts/verify_tht_special_checks.py` → `check_a/b/c/d = true`。
  - `uv run --locked --group onnx python -m compileall -q src tests/rag scripts/verify_tht_special_checks.py` → 0 错误。
  - 本地提交：`d50d52a`。

## 阶段 5：第三库独立构建、隔离接入与前端多 Mod 适配（已完成）

- **产品拍板与架构落地**：
  1. **多 Mod 统一五档差异筛选与切库默认去重**：所有叠加 Mod（`convergence`、`the-hollow-throne` 及后续 Mod）前端统一采用五档差异下拉筛选（全部词条 / 仅新增及修改 / 仅 Mod 新增 / 仅 Mod 修改 / 仅确认沿用原版）；在搜索浏览页切入任意 Mod 时默认自动聚焦 `mod_diff=changed`（优先呈现 Mod 新增与修改，切回原版自动清除 `mod_diff`），同时底层库完整保留全量词条以支撑任意词条搜索与五档核查。
  2. **14 张 Mod 原生高清图标独立打包**：离线借助 `uv run --with pillow`（不改动 `pyproject.toml`/`uv.lock` 运行依赖）将重回巅峰自带的 14 张 `1024×1024 BC7 DDS` 无损解码并生成 `160px` 缩略图与 `1024px` 详情图 WebP，按 `EntryImageStore` 契约写入独立 `images/` 目录并双向绑定 `rag_build_id` 与 `detail_build_ids`（覆盖 94 个新增/替换实体）；其余沿用原版图标的词条安全返回 `image: null`，绝不跨库借用原版图集。
  3. **赐福万能商人源头过滤**：`tht_adapter.py` 在导入 `ShopLineupParam` 时直接跳过 `id >= 9080000` 的赐福万能商人配置（仅在导入报告中保留 `omnipotent_merchant_mod_mechanic` 汇总计数，不再逐条写入标准库 `routes` 或运行库 `acquisitions`）；常规获取仅保留常规商店、龙飨兑换、追忆兑换、战灰复制、地图拾取、敌人掉落、制作配方与初始装备。未来如需展示该 Mod 特性，仅需一句全局机制说明即可。
- **交付代码与测试**：
  - 后端多数据集通用化（保持旧双库零漂移）：`src/elden_rag/domain/entry_detail.py`（放宽 `DatasetDiffData`/`StartingClassData` 数据集 ID 约束）、`src/elden_rag/interfaces/api.py`（`dataset_id != "eldenring"` 透出 `equipment_hint` 与 `mod_diff`）、`src/elden_rag/storage/repository.py`、`src/elden_rag/application/catalog.py`、`src/elden_rag/application/entry_detail_service.py`、`src/elden_rag/application/search_service.py`（泛化 `er:identity:entry:<mod>:(weapon|goods|npc):` 武器质变与骨灰强化折叠）、`src/elden_rag/interfaces/seo_pages.py`（补充重回巅峰标签）。
  - 前端多 Mod 与五档筛选：`web/src/i18n.ts`、`web/src/styles.css`（重回巅峰专属深/浅色强调色）、`web/src/app.ts`（切进 Mod 默认聚焦 `mod_diff=changed`、切回原版清理）、`web/src/search/filters.ts`、`web/src/search/catalog.ts`、`web/src/entry-detail/page.ts`、`web/src/entry-detail/registry.ts`（动态差异表表头、`tht-` 版本号格式化、补齐龙飨兑换/战灰复制/地图拾取中英文标签）、更新 `web/src/search/v024.test.ts` 并新增 `web/src/search/v031.test.ts`。
  - 投影构建与离线图包：`src/elden_rag/ingest/tht_projection.py`（含长度分桶多进程并行 ONNX 向量构建、主实体唯一 `mod_diff` facet 防冲突、武器 `weapon_type` 数值码与 `infusion_enabled` 投影、防具 `$.slots` 映射、`flag_gated` 配方解锁状态规范化）、`scripts/build_tht_dataset.py`（真实 `Writer.bind` 绑定 `standard.sqlite3` 与 `publication.json`，内置随机模式哈希拦截）、`scripts/prepare_tht_images.py`、`scripts/verify_tht_integration.py`、`tests/rag/ingest/test_tht_projection.py`。
  - 阶段 6 独立评测资产与工具预置：`evals/v0.3.1/tht-standard.json`、`scripts/benchmark_tht_datasets.py`、`scripts/check_tht_migration.py`、`scripts/compare_junit_xml.py`。
- **真实候选发布（`artifacts/rag/v031-tht/release-v1b/`）与三库隔离验收（`artifacts/rag/v031-tht/stage5-verify/integration-report.json`）**：
  - 构建标识：`rag_build_id = p1-4e2372d30139eb0d`、`detail_build_id = p5-93e557bcab9cc81b`、`asset_version = ei-176a7c0b2463a100`；`standard.sqlite3` 已通过 `Writer.bind(rag_sha256, detail_sha256)` 真实互锁绑定并通过外键与完整性校验。
  - 运行库规模：实体 `8,187`（主实体 `4,490`，0 墓碑）、`stats = 2,592`、`detail_records = 4,525`、`weapon_skill_relations = 10,023`、`acquisitions = 6,436`（`map_lot=5153, merchant=1151, ash_duplication=124, remembrance_exchange=5, dragon_communion_exchange=3`，`omnipotent_merchant = 0`）、`recipes = 187`、`recipe_ingredients = 458`、`drops = 3`、`enrichments = 4,389`、独立 ONNX 向量 `4,490 × 512`（8 进程长度分桶 122.9s）、14 张原生高清 WebP 图包（94 实体，2.78 MiB，`vanilla_atlas_borrowed = false`）。
  - 三库隔离挂载核验：`/v1/datasets` 精确挂载 `eldenring` + `convergence` + `the-hollow-throne`（`scope="overlay"`, `baseline=eldenring/1.17.1`, `languages=["zh-CN","zh-Hant"]`, `capabilities={hybrid:true, catalog:true, detail:true}`）。
  - 目录五档与组合筛选：`all=4490`、`changed=656`（精确等于 `added=45 + modified=611`）、`unchanged=2274`；直剑 `23`、防具头部槽 `222`、重量 >15 武器 `37`、分页不重叠且尾批次完整（`17` 条）。
  - 中繁英检索与拒识：12 条探针全命中 Top-2（其中 10 条 #1，含繁中 `風暴王劍` #1、继承英文 `Longsword`/`Hand of Malenia`/`Samurai` #1、零检索降级）；虚构名强命中 `0`。
  - 图标与跨库跳转：风暴王剑在目录/搜索/详情三端均正确返回 `/datasets/the-hollow-throne/media/entry-images/ei-176a7c0b2463a100/...webp`（`200 OK`, `image/webp`）；梅琳娜骨灰 11 级强化链 + 原生图且 `name_en=null`；长剑沿用原版图返回 `image=null` 且跳原版 `/v1/entries/er:weapon:2000000/detail` 返回 `200`。
  - 随机模式负例与原始反查：标准适配器实测拦截 `mod/bin/randomizer/regulation.bin`（`randomizer_rejected=true`）；28 条运行详情直接反查 WitchyBND 标准模式 XML，名称与关键数值 28/28 精确一致。
- **验证命令与结果**：
  - `npm --prefix web run verify` → `31 test files, 213 passed`，`typecheck`、`vite build`、`audit:release` 全 0 违例。
  - `uv run --locked --group onnx pytest tests/test_knowledge.py tests/test_dataset_contract.py tests/rag/test_entry_images.py tests/rag/ingest/test_tht_*.py -q` → `43 passed, 2 skipped`。
  - `$env:ELDEN_RAG_BENCHMARK_ROOT='artifacts/rag/v029/pair'; uv run --locked --group onnx python scripts/verify_tht_integration.py --release-dir artifacts/rag/v031-tht/release-v1b --output artifacts/rag/v031-tht/stage5-verify/integration-report.json` → `status=passed`。
  - 本地提交：`f3d4331`（及阶段 6 评测口径精修 `d55aeed`）。

## 阶段 6：旧双库回归、四轮性能基准、换版回退与全量验收（已完成）

全部评测与回放在干净提交树（`f3d4331` / `d55aeed`）及锁定双库基线 `ELDEN_RAG_BENCHMARK_ROOT='artifacts/rag/v029/pair'`、单线程 BLAS/OMP（`OPENBLAS_NUM_THREADS=1; OMP_NUM_THREADS=1; MKL_NUM_THREADS=1; PYTHONUTF8=1`）下独立执行，私有产物全部留存于 `artifacts/rag/v031-tht/stage6/`。

### 1. 旧双库质量零漂移回放（879 项零差异）
- **570 项锁定检索回放**：`compare_search_responses.py artifacts/rag/v031-tht/stage6/final-prepared --reference artifacts/rag/v030/prepared` → **`570 responses`，0 业务差异**。
- **309 项扩展双语目录回放**：`regress_catalog.py artifacts/rag/v031-tht/stage6/final-indexed --reference artifacts/rag/v030/indexed` → **`309 responses 0.3.0`，0 业务差异**。

### 2. 重回巅峰独立验收题集（`evals/v0.3.1/tht-standard.json`，与锁定旧双库评测集严格隔离）
- 共 **30 题**（26 正题涵盖 Mod 新增武器/护符/法术/战灰/战技、复用 ID 替换、拆分改名、繁中别名、已审核继承英文名、间接修改护符、武士职业；4 负例涵盖虚构名称与随机模式污染词）。
- 实测结果（在 `release-v1b` 与 `release-v2b` 三轮挂载中完全复现）：
  - 正题通过率：**26 / 26（100%）**，首位命中 **23 / 26（88.5%）**；其余 3 题均命中第 2 位且均为真实同名并存实体（梅琳娜 NPC vs 骨灰、神皮双人组 Boss vs 骨灰、盛兮卡利亚战灰 vs 战技）。
  - 拒识负例通过率：**4 / 4（100%，强命中 0）**。

### 3. 双库 vs 真实三库四轮交替性能基准（`artifacts/rag/v031-tht/stage6/bench-3ds/summary.json`）
四轮独立进程交替 `(2,3), (3,2), (2,3), (3,2)`，三库挂载真实 `release-v1b`（4,490 主实体、ONNX 向量库、14 张原生 WebP 图包，共享已校验 `OnnxEmbeddingAdapter`）：

| 指标 | 2 库基线（4 轮） | 真实 3 库（4 轮） | 增量 / 结论 |
|---|---:|---:|---|
| 启动时间 P50 / P95 (ms) | `26,907.9 / 28,177.9` | `27,545.9 / 30,917.9` | P50 `+638 ms` |
| 就绪工作集 (MiB) | `606.1–606.3` | `658.5–659.5` | `+53.2 MiB` |
| 进程峰值工作集最大 (MiB) | `792.7` | `882.8` | **`+90.1 MiB`** |
| 结束工作集 (MiB) | `770.6–772.2` | `860.5–862.4` | `+90.2 MiB` |
| 缺页增量范围 | `691,562–692,192` | `829,732–830,450` | `+138k` |
| 串行 1 线程 P50 / P95 (`eldenring`, ms) | `38.9 / 1,120.2` | `40.4 / 1,115.3` | 零退化 |
| 串行 1 线程 P50 / P95 (`convergence`, ms) | `43.4 / 1,308.2` | `40.9 / 1,342.7` | 零退化 |
| 串行 1 线程 P50 / P95 (`the-hollow-throne`, ms) | — | **`29.8 / 40.8`** | 稳定低延迟 |
| 并发 2 线程 P50 / P95 (`eldenring`, ms) | `104.1 / 1,815.6` | `77.3 / 1,603.8` | 稳定 |
| 并发 2 线程 P50 / P95 (`convergence`, ms) | `119.0 / 2,975.0` | `73.9 / 2,848.8` | 稳定 |
| 并发 2 线程 P50 / P95 (`the-hollow-throne`, ms) | — | **`18.3 / 283.1`** | 稳定 |
| 旧双库响应指纹一致性 | 4/4 一致 | 4/4 与双库逐字一致 | **0 漂移、0 串库、0 降级** |

> **1200 MiB Linux 容器容量评估说明**：对照 [SERVER-CAPACITY.md](../../project/SERVER-CAPACITY.md) 的线上硬限制（**1200 MiB 容器内存限制 / 848 MiB Swap**），本机 Windows 观测到增加真实第三库后峰值工作集仅增 `+90.1 MiB`（`792.7 → 882.8 MiB`）。但 **Windows 工作集与缺页计数不能直接等价于 Linux cgroup RSS/PSS 容量承诺**；任何线上部署前，仍须在目标 Linux 容器内以 1200 MiB 限制实测三库冷启动与并发压测内存峰值。

### 4. 五步独立换版、恢复与撤出回退演练（`artifacts/rag/v031-tht/stage6/migration-v3/migration.json`）
构建第二份独立候选 `release-v2b`（`tht-1.17.1-2026.09.28-r2/regulation-11711000`，`rag_build_id = p1-9ca56d8ce1509ad3`，`detail_build_id = p5-48844e3fb184faa2`，`asset_version = ei-5b1bc155c7f9d72b`），执行完整五步状态机：
1. `base_2ds`（旧双库）→ 记录原版与法魂基线指纹；
2. `mount_v1`（挂载 `release-v1b`）→ 三库就绪、目录 `4,490`、30 题全过、14 图直出；
3. `replace_v2`（独立换版至 `release-v2b`）→ 构建 ID 与版本明确切换、30 题全过、14 图直出；
4. `restore_v1`（恢复至 `release-v1b`）→ 精确回到 `p1-4e2372d30139eb0d`；
5. `rollback_2ds`（撤出第三库回退双库）→ `/datasets/the-hollow-throne/v1/health` 返回 `404`。
- **关键不变量**：五轮全程旧双库响应指纹逐字不变；同编号冲突实测验证 `er:weapon:3120000` 在原版返回 `404`、法魂返回「独眼巨人之剑」、重回巅峰返回「风暴王剑」，独有 ID `er:accessory:1500` 与 `er:goods:2007015` 在原版和法魂均返回 `404`。

### 5. 全量自动化测试对照
- **后端全量 pytest**（`artifacts/rag/v031-tht/stage6/acceptance.xml` vs 基线 `artifacts/rag/v030-standard/acceptance.xml`，由 `scripts/compare_junit_xml.py` 逐用例核对输出 `junit-diff.json`）：
  - 基线 v0.3.0：`1111 passed, 43 failed, 18 errors, 5 skipped`（共 1,177 项，含 61 项旧 P1/P9 缺件）。
  - 当前 v0.3.1：**`1125 passed (+14 新增全绿), 43 failed, 18 errors, 5 skipped`**（共 1,191 项）；**`regressions = 0`、`new_failures = 0`、`missing = 0`**，61 项失败/错误与既有 P1/P9 缺件 100% 一致。
- **前端全套检查**：`npm --prefix web run verify` → `31 test files, 213 passed`，`tsc --noEmit`、`vite build`、`audit:release`（0 违例）全绿。

### 6. 本地 Git 提交与未测/后续项
- 本版保留全部 v0.3.0 既有提交（基线 `920ccd9`），新增阶段提交：`6b52a13`（阶段 1）→ `019a2ba`（阶段 2）→ `0a141ce`（阶段 3）→ `d50d52a`（阶段 4）→ `f3d4331`（阶段 5）→ `d55aeed`（阶段 6 评测口径精修）→ 阶段 6 收尾文档提交。
- **未测项与上线前置条件**：
  1. 尚未在目标 Linux 容器（1200 MiB 硬限制 / 848 MiB Swap）实测三库线上负载内存与冷启动；
  2. 重回巅峰 Mod 作者声明“仅用于学习交流，不作商业用途”，且未提供英文覆盖包与原版 `00_solo` 图集，当前所有产物均仅限本地离线验收，未推送、未打标签、未部署、未切换默认指针；
  3. EMEVD/TalkESD 事件脚本与人物关系暂未结构化导入（延续既有边界）；
  4. **后续功能待办**：在未来版本中新增“Mod 专属特性 / Mod 机制”全局介绍或筛选模块（如用一句话说明重回巅峰赐福万能商人机制；逐条 2,303 条万能商人配置已在导入源头 `tht_adapter.py` 彻底移除，不再冗余存储）。
