# ElderRingHelper 交接

**v0.3.1 三库已于 2026-12-21 上线**（应用 8823a87）。原版（含 DLC）、法魂和重回巅峰标准模式同时挂载。检索、详情、目录和图片按当前数据集隔离。生产最近一次记录见[当前状态](project/CURRENT-STATE.md)。

1. 从[三库发布清单](releases/v0.3.1/EXECUTION.md)核对版本、私有文件和验证命令。使用 R2 ov1，保留它引用的原版文件及共享清单。无需重建旧版或演练库数量切换。
2. 现网按新三库注册表运行。保留原版索引、详情基线硬链接、预建纠错索引和共享清单。后续升级时先核对[容器和发布记录](releases/v0.3.1/EXECUTION.md)，再确认当前挂载。普通推送 main 会触发部署，纯源码同步使用 `[skip ci]`。
3. 持续关注容器文件页回收、Swap 和尾延迟。确认新增资料可展示后再扩大范围。

[项目总指导](PROJECT.md) · [工作区](guides/WORKSPACE.md) · [跨库契约](plans/DATASET-CONTRACT.md) · [下一版机制规划](releases/v0.3.2/PLAN.md)
