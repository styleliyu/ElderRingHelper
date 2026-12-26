# v0.3.1 三库发布清单

2026-12-21。当前候选只挂载原版、法魂和重回巅峰标准模式。保留原版独立检索能力，第三库使用方案 B 增量数据。三库已公开上线。项目维护者确认允许在本站展示本次 Mod 的文本、数值与图标。该确认不扩大到源文件或资产包再分发。

## 唯一候选与依赖

以下路径相对于私有的 `artifacts/rag/`。不要把数据库、图集、运行时模型、原始资料、生成注册表或完整日志提交到 Git。

| 数据集 | 目录 | 检索构建 | 详情构建 |
| --- | --- | --- | --- |
| 原版 eldenring | `v029/pair/eldenring` | `p1-c56124491f827abd` | `p5-6c254ba9d28df529` |
| 法魂 convergence | `v029/pair/convergence` | `p1-4c1ec3117d088b8b` | `p5-3886f3fa905eb6cf` |
| 重回巅峰 the-hollow-throne | `v031-overlay-r2/release-ov1` | `p1-b84a9fdf6d1812ac` | `p5-e3f4bf5ab6148a15` |

- `v029/pair` 是前两份现用数据的存储路径。第三库绑定这里的原版 1.17.1，另需 `v031-overlay/shared-baseline/eldenring-1.17.1/baseline-manifest.json`。共享目录中的标准库供离线核验使用。
- 保留 `v031-tht/audit` 及模型、图标与原始来源。重回巅峰图集 `ei-23f2ba67675337b8` 含 14 张原生图，绑定 94 个实体。无对应图片时显示文字。详见[输入审计](AUDIT.md)。
- 只使用标准模式。随机模式有 202 行 SpEffectParam 差异。赐福万能商人已在导入时排除，后续作为[机制](../v0.3.2-remediation/MECHANICS-PLAN.md)说明。
- [身份和增量存储](OVERLAY.md)记录 11 对菜单替代物品归组、五档差异和完整性校验。目录共 4,479 条，其中新增 45、修改 841。

## 使用现成文件验收

从仓库根目录运行。每次为检查和基准指定空的新输出目录。下列命令不会重建游戏数据库。

```powershell
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
uv run --locked --group onnx python scripts/check_tht_release.py artifacts/rag/v031-release/check-next
uv run --locked --group onnx python scripts/verify_tht_special_checks.py
uv run --locked --group onnx python scripts/verify_tht_integration.py
uv run --locked --group onnx python scripts/benchmark_tht_datasets.py artifacts/rag/v031-release/bench-next --rounds 4
npm --prefix web run verify
```

检查入口生成本机专用 `three-datasets-v2.json` 和 `results.json`，校验三库能力、同 ID 隔离、目录、图片、构建及 30 道独立题。容量入口每轮只启动一次三库进程，验证串行和并发响应稳定性。性能与历史对比见[复验记录](PERFORMANCE-REVIEW.md)。

## 清理后复验

三库检查、专项 A–D 和集成通过。独立题 26/26 正例符合名次要求，其中 23 个首位，4/4 负例拒识。清理前后两次检查的结果文件一致。后端 90 项定向测试通过（89 项专项与部署相关测试，加版本一致性测试）。前端 31 个测试文件、214 项通过，构建及静态发布审计通过。未运行旧双库 879 项回放或全量 pytest。

## 生产发布

2026-12-21，应用提交 `8823a87`，镜像 ID 前缀 `4325dbdff725`。复用已验证运行时，在服务器手动发布源码层、网页与私有三库注册表。原版及法魂已有数据的摘要与本地一致，补入各自预建的两份纠错索引文件。第三库仅上传运行投影、图标及共享清单。详情基线使用同文件硬链接，路径限制与摘要验证均保留。

- 先在仅回环可见的隔离容器验证，重启前后各通过 30 题。正式切换后容器启动至首页约 15.38 秒，三库均为 hybrid，正式容器再次通过 30 题。当前和回退快照均已校验，恢复版本为 `a25f905`。
- 公网逐库验证搜索、详情、目录和 WebP。原版及法魂查“名刀月隐”，重回巅峰查“风暴王剑”。目录总数分别为 3,951、5,754、4,479。
- 在 Edge 无头浏览器中使用 390 像素中文和 1366 像素英文视口切换资料集，核对[法魂团队官网](https://www.convergencemod.com/)与[重回巅峰作者主页](https://space.bilibili.com/17365442)链接，回到原版隐藏。未做实体手机测试。
- 私有部署目录保留注册表、Compose、挂载路径映射和额外文件摘要清单。后续发布核对 `private-assets.json` 和实际容器挂载，并检查三库列表，单看主站健康状态可能漏掉第三库挂载失败。
