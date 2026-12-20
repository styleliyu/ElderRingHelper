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
