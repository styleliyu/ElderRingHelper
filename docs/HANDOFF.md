# ElderRingHelper 交接

当前按 **v0.3.1 三库** 准备发布。原版（含 DLC）、法魂和重回巅峰标准模式同时挂载。检索、详情、目录和图片按当前数据集隔离。生产最近一次记录见[当前状态](project/CURRENT-STATE.md)，源码同步不代表公网已启用第三库。

1. 从[三库发布清单](releases/v0.3.1/EXECUTION.md)核对版本、私有文件和验证命令。使用 R2 ov1，保留它引用的原版文件及共享清单。无需重建旧版或演练库数量切换。
2. 上线前确认重回巅峰资料和图标公开使用范围，在隔离 Linux 容器完成[容量验证](releases/v0.3.1/PERFORMANCE-REVIEW.md)。现有自动部署保留服务器已有数据绑定，新增库需单独准备私有文件和注册表。
3. 正式发布后核对三个数据集的可用性、构建标识、搜索、详情、图标与移动端切库，再更新生产记录。普通推送 main 会触发部署，纯源码同步使用 `[skip ci]`。

[项目总指导](PROJECT.md) · [工作区](guides/WORKSPACE.md) · [跨库契约](plans/DATASET-CONTRACT.md) · [下一版机制规划](releases/v0.3.2/PLAN.md)
