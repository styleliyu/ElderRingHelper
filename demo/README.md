# 本地测试网页与公开演示

> 2026-10-21：旧演示与合成测试说明。用户已提出后续取消 public-demo，当前代码仍保留；本页不再作为产品扩展或自动发布入口。依赖清理尚未实施，见 [讨论记录](../docs/changes/dataset-and-character-graph/DISCUSSION.md)。

这是零新增依赖的静态轻量前端：页面由同一个 FastAPI 进程提供，只通过同源 `/v1` API 获取检索、实体详情、问答、健康和诊断结果。运行命令默认使用已经构建在 `artifacts/rag/` 下的 `local-full` 完整索引；点击任一结果名称可打开带别名、属性、获取方式、关系与文本证据的详情页。

`public-demo` 仍是独立的发布安全模式：`demo/public_data/catalog.json` 是它的唯一事实源，只有 5 个合成实体，不是游戏文本转储；`public-demo.sqlite3` 是可删除重建的只读投影。公开配置不会读取本机完整数据，缺失公开数据库时也不会回退。

通用 `public-demo.toml` 默认仍关闭 Provider；演示启动器在公开索引通过审计并打开后，仅为当前本地进程注入确定性的 FakeProvider，不改变配置语义，也不产生网络请求。

## 启动本机完整索引

在仓库根目录执行：

```powershell
uv run python -m demo.server
```

然后打开 <http://127.0.0.1:8000/>。页面顶部应显示 `local-full`；如果仍显示 `public-demo`，请停止旧进程后重新运行上述命令。默认模式要求 `artifacts/rag/current-manifest.json` 指向一个可用的只读构建。

## 启动 5 条合成数据的公开模式

```powershell
uv run python -m demo.build_public_data
uv run elden-rag audit-release
uv run python -m demo.server --profile public-demo
```

公开模式用于发布边界验证，不适合测试任意游戏词条。如果只想检查发布边界，可以只运行 `uv run elden-rag audit-release`；审计失败时返回非零退出码。

## 代表旅程

页面会根据运行 profile 自动切换示例。`local-full` 可直接输入已收录的人物、物品、地点或主题，例如 `名刀月隐`、`菈妮`、`腐败湖` 和 `火焰`；`public-demo` 才使用下面这 5 个合成示例：

1. `月冠学者`：精确实体与来源证据。
2. `火焰`：主题标签与结构化证据。
3. `雾谷观测台`：位置结果与关联证据。
4. `焰星短刃 雾谷观测台`：多关键词共同相关结果。
5. `焰星短刃在哪里获得`：同一查询同时展示检索和带引用的答案响应。

演示 Provider 是本地确定性的离线适配器；它不代表真实厂商 SDK。页面会保留 `status`、`claims`、`evidence` 和降级/错误信息，不把失败伪装成成功答案。

## 截图与最终审计

公开演示截图见 [`docs/architecture/demo-public.png`](../docs/architecture/demo-public.png)。完整架构、最终指标、失败案例和复现方式分别见[系统架构](../docs/architecture/OVERVIEW.md)与[P1–P3 最终报告](../docs/evaluation/P3-FINAL.md)。

## 与 P6 新 UI 共存

旧 Demo 继续由本目录提供，不会被 `web/dist/` 覆盖或删除。P6 新 UI 默认只挂载在 `/ui/`；`[ui].default_entry = true` 时根路径才会跳转到新入口。若新 build 缺失、`default_entry` 关闭或整个 `[ui]` 关闭，挂载本 Demo 的进程仍以旧页面作为根入口。完整启用与回滚步骤见 [`docs/project/P6-UI.md`](../docs/project/P6-UI.md)。
