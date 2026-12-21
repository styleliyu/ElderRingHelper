# v0.3.1 三库发布清单

2026-12-21。当前候选只挂载原版、法魂和重回巅峰标准模式。保留原版独立检索能力，第三库使用方案 B 增量数据。三库本地可用，公开发布仍待许可和 Linux 容量确认。

## 唯一候选与依赖

以下路径相对于私有的 `artifacts/rag/`。不要把数据库、图集、运行时模型、原始资料、生成注册表或完整日志提交到 Git。

| 数据集 | 目录 | 检索构建 | 详情构建 |
| --- | --- | --- | --- |
| 原版 eldenring | `v029/pair/eldenring` | `p1-c56124491f827abd` | `p5-6c254ba9d28df529` |
| 法魂 convergence | `v029/pair/convergence` | `p1-4c1ec3117d088b8b` | `p5-3886f3fa905eb6cf` |
| 重回巅峰 the-hollow-throne | `v031-overlay-r2/release-ov1` | `p1-b84a9fdf6d1812ac` | `p5-e3f4bf5ab6148a15` |

- `v029/pair` 是前两份现用数据的存储路径。第三库绑定这里的原版 1.17.1，另需 `v031-overlay/shared-baseline/eldenring-1.17.1/baseline-manifest.json`。共享目录中的标准库供离线核验使用。
- 保留 `v031-tht/audit` 及模型、图标与原始来源。重回巅峰图集 `ei-23f2ba67675337b8` 含 14 张原生图，绑定 94 个实体。无对应图片时显示文字。详见[输入审计](AUDIT.md)。
- 只使用标准模式。随机模式有 202 行 SpEffectParam 差异。赐福万能商人已在导入时排除，后续作为[机制](../v0.3.2/PLAN.md)说明。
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

## 生产前置条件

1. 确认重回巅峰文本、数据和图标的公开使用许可。缺少授权时保留私有验收状态。
2. 按[新机限制](../../project/SERVER-CAPACITY.md)在隔离环境实测内存、换页、启动和并发尾延迟。Windows 工作集不能证明 Linux 容器安全。
3. 核对服务器实际挂载的三份检索库、详情库、图片、ONNX 运行时和共享清单。在目标环境生成匹配的注册表，核对容器内路径及反馈写入位置。不要直接上传 Windows 注册表。对照[部署手册](../../deployment-linux.md)保存现网备份及可恢复版本。
4. 源码部署工具会保护原有数据绑定。单独核对私有数据激活后 `/v1/datasets` 三项均可用，核实原版、法魂的名刀月隐和重回巅峰的风暴王剑、原生图标及中英文页面。仅主站健康检查成功不足以验收。
