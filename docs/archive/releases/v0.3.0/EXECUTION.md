# v0.3.0 多数据集架构 · 2026-12-20

从 bdc8f23 继续。仅本地交付，未发布。保留既有检索、Gemini 双语与 HTTP 优化，产品和依赖锁中的项目版本同步到 0.3.0。详见[验收计划和审计](PLAN.md)、[字段字典](SCHEMA.md)、[实体关系图与接入契约](../../../plans/DATASET-CONTRACT.md)、[新服务器资源](../../../project/SERVER-CAPACITY.md)。历史 [v0.2.11 检索指标](../../../METRICS.md)仍由原程序校验。

## 验收对象与证据

- fc2fd12 审计锁定双库。ba18f42 添加适配器校验与 v2 注册。旧 v1 可继续用，v2 声明发布、范围、语言，校验数据库摘要、原版基线、目录隔离，返回实际能力。空来源数组被拒绝。前端选择器支持英文注册名。接口原有检索和详情流程不变。
- ba18f42 对比 v0211 的 prepared、indexed，常规 570 和扩展 309 项均为零差异，忽略计时。已曝光题回放，未新增盲测、重标或调参。保留虚构名称误召、描述漏召、英文缺译、浏览器尾延迟与旧输入缺失。前端 npm verify 的类型、210 项测试、构建和静态审计通过。
- ceda69d 由合成双语名称直接生成隔离 SQLite v1/v2、目录、检索加速文件与独立 ONNX 向量。无真实游戏文本、图标或新 Mod，无 P0 解包及参数导入。2048 实体、2048 分块、约 24.5 MiB，p1-41017648de512534 / p5-effbb84b49bcd150。禁止用作运行回退。
- 2c8842e 四轮双库和四轮三库均成功挂载，诊断能力含 hybrid、详情、目录。切换首查核对响应头和构建号，回到原版结果一致。每轮两旧库各 8 个探针，三库另加 4 个样例探针。重复与并发请求业务摘要一致。预跑发现 evidence_hydration 在热缓存下读行数会变，**仅该组性能摘要**另排除 cache_hits、cache_misses、rows_read、evidence_batch_calls、prefetched_evidence_count。未排除排序和证据。
- 3fca122 迁移演练使用独立应用实例从 v1 双库 → v2 三库 → 128 条替换库 → 恢复 2048 条版本 → v1 双库。替换库 p1-417e97e8322df088 / p5-3c1079f3e8488993。各版等距抽 32 条，限定武器，中英文精确查名各 32/32 首位，恢复后重复通过。护甲范围返回空，跨库详情 404，换版后超出范围的详情 404，回退恢复，撤出后入口 404。旧库控制查询全程一致。没有测试线上重启、持久反馈迁移、真实第三库描述题或浏览器交互。
- ccbd768 覆盖错误 SHA、基线错配和反馈与索引重叠等。26 项契约与路由测试通过。首次全量额外失败来自带评测根目录时的输入漂移测试，c2a5170 已先检查构建 ID 再读预建索引元数据。9 项基线测试通过。最终全量 1100 通过、43 失败、18 准备错误、5 跳过。与 v0211/tests.xml 按 classname、name、failure/error 集合对比双向差集均为空。旧 P1 构建缺失影响 60 项，P9 支线投影缺失影响 1 项，全量仍未通过。

## 双库与三库实测

Windows 10.0.26300、24 逻辑线程、Python 3.11.9。进程顺序 2/3、3/2、2/3、3/2。OS 缓存保留，启动从打开原版服务到 ASGI TestClient 就绪，不含启动解释器、导入、网络或渲染。切库指按不同前缀顺序发起的首个查名。请求含进程内客户端、路由、检索和序列化。每轮预热后先串行再并发 2，每组重复 5 遍。每个旧库每档 160 次，样例每档 80 次。P95 用最近秩。

| 指标 | 双库 | 三库 |
|---|---:|---:|
| 启动中位 / 最大 ms | 1843.8 / 1901.4 | 1909.8 / 1929.6 |
| 就绪工作集范围 MiB | 556.1–556.9 | 572.6–572.9 |
| 峰值工作集最大 MiB | 769.9 | 827.7 |
| 结束工作集范围 MiB | 748.9–749.5 | 780.2–780.9 |
| 进程缺页增量范围 | 701639–703408 | 735664–736576 |
| 原版 → 法魂 → 样例 → 返回原版 各段首查中位 ms | 37.4 / 104.3 / 无 / 7.1 | 37.3 / 105.7 / 14.7 / 6.6 |
| 原版串行 P50 / P95 ms | 6.5 / 192.1 | 6.5 / 179.5 |
| 法魂串行 P50 / P95 ms | 6.6 / 216.9 | 6.5 / 217.8 |
| 原版并发 2 P50 / P95 ms | 12.3 / 292.9 | 13.3 / 284.2 |
| 法魂并发 2 P50 / P95 ms | 13.6 / 487.1 | 14.1 / 439.6 |
| 样例串行、并发 2 P50 / P95 ms | 无 | 4.0 / 4.8，4.9 / 11.0 |

启动中位增加约 66 ms，峰值增加 57.8 MiB，法魂并发尾延迟仍高。三库混合负载含更多轻请求，不能由 P95 下降推断提速。Windows 缺页含软缺页，不能等同磁盘换入。未模拟 Linux cgroup 回收、网络或同机服务争用。新机容器实际内存限制 1200 MiB，双库已有触顶记录。**只通过本地样例验证，未证明完整第三库可在新机稳定运行。**

## 复现

在干净的已提交候选上使用未占用的本地目录。仅私有机器具备 v029/pair、模型、v0211 参考结果与数据。历史审计需原锁定文件，脚本拒绝覆盖既有评测目录。构建脚本将生成器摘要计入构建号，3fca122 增加按规模区分发布后，重新构建会得到不同 ID。取原测 ID 时用 ceda69d 的样例生成器生成 2048 条，替换库用 3fca122。以下在本版直接重跑逻辑验收。

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
$env:PYTHONUTF8='1'
$env:ELDEN_RAG_BENCHMARK_ROOT='artifacts/rag/v029/pair'
$out='artifacts/rag/check030'
uv run --locked --group onnx python scripts/audit_dataset_schema.py
uv run --locked --group onnx python scripts/compare_search_responses.py "$out/prepared" --reference artifacts/rag/v0211/prepared
uv run --locked --group onnx python scripts/regress_catalog.py "$out/indexed" --reference artifacts/rag/v0211/indexed
uv run --locked --group onnx python scripts/build_sample_dataset.py "$out/sample"
uv run --locked --group onnx python scripts/build_sample_dataset.py "$out/replacement" --count 128
uv run --locked --group onnx python scripts/benchmark_datasets.py "$out/bench" --sample "$out/sample"
uv run --locked --group onnx python scripts/check_dataset_migration.py "$out/migration" "$out/sample" "$out/replacement"
uv run --locked --group onnx pytest -q --tb=short -rs --junitxml="$out/final.xml"
npm --prefix web run verify
```

本机私有 artifacts/rag/v030 留存 prepared、indexed、bench、migration1、web.log、final.xml。pilot 和 try 系列为预跑，tests.xml 为修复前记录。未改默认指针、采集新游戏资料、推送、打标签或部署。
