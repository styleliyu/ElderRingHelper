# P5 schema v2 构建、审计与回滚

> 更新：2026-10-23。本页维护详情投影的构建与激活方法，P5 金样本/表计数按该阶段输入读取，不作为当前内容覆盖率。当前只支持 local-full，离线合成审计不再是可启动的 public-demo 模式。实际运行输入及绑定先查 [工作区说明](WORKSPACE.md)，线上整版恢复见 [部署手册](../deployment-linux.md)。

schema v2 是独立的详情投影，默认发布到 `artifacts/detail-v2/`；现有 RAG/schema v1 仍位于 `artifacts/rag/`。构建器不会原位修改或删除 v1 build，也不会把机械、配方或关系数据写回 `documents.jsonl`、chunks 或向量索引。

## 构建与迁移门禁

在仓库根目录执行：

```powershell
uv run elden-rag build-detail-v2
uv run elden-rag audit-detail-v2
```

构建流程先在输出目录内的临时目录完成 SQLite、外键/完整性校验、表级记录哈希和 `reports/data-quality.json`，全部通过后才把完整 build 目录原子发布，再原子更新 `current-manifest.json`。确定性 build ID 对应不可变内容；如果同一 ID 的既有目录内容不同，构建失败且不覆盖旧文件。

质量报告固定检查：

- 187 个配方、458 条材料到产物边、39 个沿用 `er:weapon:<game_id>` 的弹药实体；
- 22 条审核关系及直接事实/剧情推断边界；
- 月隐、DLC 盾牌和 DLC 魔法的代表机械金样本；
- SQLite 表计数、表级记录哈希、来源可见性和 schema 版本；
- 原 RAG build manifest、`documents.jsonl` 和 `chunks.jsonl` 的哈希与记录数不变；
- 合成测试资产的离线发布边界审计通过，不含本地路径、本地参数记录 ID 或 `local_only` 详情行。

门禁失败返回非零退出码。报告可显式保存：

```powershell
uv run elden-rag audit-detail-v2 --report artifacts/detail-v2/migration-audit.json
```

## build 激活与固定读视图

切换到一个已发布且通过验证的 v2 build：

```powershell
uv run elden-rag activate-detail-v2 --build p5-0123456789abcdef
```

命令会重新校验数据库、build manifest 和质量报告，然后原子替换 v2 的 current manifest。已经打开的只读仓储仍绑定原 build；新请求进程或新仓储实例才读取切换后的 current manifest，避免单次运行中混用 build。

## 回滚到 schema v1

回滚不改写数据库，按以下顺序执行：

1. 在本地配置副本中设置 `[detail].enabled = false`，关闭新增 `/v1/entries/...` 三个 REST 端点。
2. 设置 `[ui].enabled = false` 移除可选 `/ui` 静态挂载，再设置 `[mcp].enabled = false` 关闭 MCP HTTP 与 stdio；旧 Demo 不受这两个开关影响。
3. 重启服务并显式使用 `--output-root artifacts/rag`。该目录的 `current-manifest.json` 始终保留 schema v1，旧 `/v1/search`、`/v1/answer`、`/v1/entities/{id}` 和旧 Demo 继续工作。
4. 验证 `/v1/health`、搜索和旧实体详情为 200，新详情路径与 `/mcp` 为 404。

恢复时重新启用开关，并让详情服务使用已审计的 `artifacts/detail-v2/current-manifest.json`。不要让 schema v1 通过兼容分支冒充 v2，也不要删除任一旧 build；需要回到较早 v2 build 时使用 `activate-detail-v2` 指定其 ID。

`local-full` 的运行配置使用独立详情根目录：

```toml
[detail]
enabled = true
output_root = "artifacts/detail-v2"
```

启动时检索仍读取 `--output-root artifacts/rag`，详情、人物关系和制作服务则读取上述 schema v2 根目录。`/v1/diagnostics` 的 `detail` 字段会报告实际 schema 版本、build ID、配方/材料边/关系计数和 `crafting_ready`；缺失或校验失败时显示 `schema_unavailable`，不会再伪装成普通空结果。

自动化演练覆盖：关闭详情只移除加法式路由、旧 REST 保持可用；current manifest 切换后已打开仓储仍固定旧 build；重新激活旧 v2 build 后新仓储读取旧 build；schema v1/v2 仓储互相拒绝。
