# ElderRingHelper 交接

当前应用提交为 `1b86e56`。三库图鉴维护、构建标识、图片缺口和验收见[图鉴手册](guides/CATALOG.md)，线上验证与回退版本见[当前状态](project/CURRENT-STATE.md)。

1. 从[项目总指导](PROJECT.md)了解目录和服务分工。新增数据遵循[数据集契约](plans/DATASET-CONTRACT.md)，机制规划的未完成项见[原始规划](releases/v0.3.2/PLAN.md)。
2. 本次使用独立私有发布和三库注册表。保留重回巅峰引用的原版历史基线、两份图片映射、图包与生产反馈目录。按[部署手册](deployment-linux.md)检查挂载和备份。
3. 普通 main 推送会触发部署。代码与私有数据协同切换后，同步记录使用 `[skip ci]`，避免二次切换。应用容器和公网静态资源须分别验证。

[旧版三库发布记录](releases/v0.3.1/EXECUTION.md)保留初始接入和历史性能数据。其固定目录数量不再适用于当前三库。
