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
