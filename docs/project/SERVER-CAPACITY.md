# 新服务器资源基准

2026-12-20 12:03–12:05（上海时间）只读核对。适用于当前双库，未部署 v0.3.0，未改容器或线上数据。2026-11-28 的 15 GiB 可用磁盘、298 MiB Swap 与 19.4 秒启动属于旧机。旧机延迟不能用作本机容量承诺。

| 层级 | 实测或来源 | 结果 |
|---|---|---|
| 腾讯云 Lighthouse 上海 | 迁移交接中的控制台规格 | 2 vCPU、4 GB、70 GB SSD、峰值 6 Mbps、600 GB/月。网络规格未实测 |
| 多服务共享主机 | nproc、free -m、df -h / | 2 个逻辑 CPU，系统可见内存 3659 MiB，可用 2380 MiB。根分区 69 GiB，可用 42 GiB，使用率 38% |
| 主机换页 | free -m、vmstat 1 3 | Swap 总计 1987 MiB，已用 495 MiB。两个 1 秒区间 si/so 均为 0。短采样无法排除高负载换页 |
| 应用容器 | Docker inspect、stats | healthy，重启计数 0，镜像 revision a25f905。采样 CPU 0.16%，stats 内存 528.8 MiB。无独立 CPU 配额。内存硬上限 1200 MiB，含 Swap 共 2048 MiB |
| 应用 cgroup v2 | memory.current、memory.stat、memory.peak、memory.events | 当前约 1133.5 MiB，其中匿名页约 522 MiB，文件页约 607 MiB。峰值 1200 MiB，max 56 次，oom 与 oom_kill 均为 0。容器当前 Swap 0 MiB，上限 848 MiB，累计主缺页 58 次 |
| 回环 diagnostics | 原版、法魂均 hybrid | 原版 p1-c56124491f827abd / p5-6c254ba9d28df529，法魂 p1-4c1ec3117d088b8b / p5-3886f3fa905eb6cf |

stats 与 cgroup 对缓存的计量不同，采样时点也不同。max 是触及上限的事件计数，不能等同 OOM 次数。文件缓存可回收，不能用 1200 减 stats 得到安全余量，也不能直接把 Windows 工作集加到 Linux 当前用量。镜像 revision、应用版本、数据构建分别记录。旧源码 a25f905 中 pyproject 仍写 0.1.0，不据此推断产品版本。未验证公网延迟、镜像完整性或私有包逐文件摘要。

## 新版离线观测

[10933 实体三库对照](../archive/releases/v0.3.0/STANDARD.md)中，预建纠错索引后 Windows 最大工作集峰值从 1203.2 降至 931.7 MiB。结束工作集仍约 910 MiB。上线前必须检查每库预建索引文件、构建摘要和实际加载状态。该样例不能用于判定新机容器的安全余量。

## 历史上线前条件（已完成三库短测，详见[复验](../archive/releases/v0.3.1/PERFORMANCE-REVIEW.md)）

先在隔离 Linux 环境使用相同的 1200 MiB 内存和 848 MiB Swap 上限复测完整资料。按启动、各库首次查询、交替切换、并发、空闲再唤醒与重启取样。保留各阶段匿名页、文件页、主缺页与 max 增量、Swap、CPU、请求 P95 及 OOM 记录。另核实同机服务峰值、候选与回退包并存磁盘、恢复时间。发生 OOM、串库、降级或持续换页伴随尾延迟恶化时，停止激活并保留旧组合。服务器当前只承载旧版双库，禁止据本地样例直接批准新库上线。
