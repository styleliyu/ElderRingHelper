# 2026-11-25 全站 UI 视觉与导航升级交付记录

本轮为前端源码专项升级，沿用 [v0.2.3](../v0.2.3/EXECUTION.md) 已发布的原版与法魂两套资料构建，不涉及后端检索规则或数据重建。整体项目状态见[当前状态](../../../project/CURRENT-STATE.md)，未尽事项见[项目待办](../../../project/BACKLOG.md)。

## 交付提交

- `f8df73ba4a88e9255283c97b8853285d8627d4fb`（2026-11-25）：`feat: redesign web UI with dual-dataset theme and improved navigation`
- `a8e9d7df1a9ec3ef6e1bb6974b579807dc433c2a`（2026-11-25）：`feat: add custom Grace Rune favicon and web app icons`

两笔提交均已合入并推送到 `main`。

## 主要改动

- **双数据集视觉主题体系**（[`web/src/styles.css`](../../../../web/src/styles.css)）：重构全站设计变量与样式表。原版资料使用黄金树鎏金（Erdtree Gilded Gold）强调色，法魂 Mod 使用翡翠绿（Convergence Emerald / Jade）强调色；继续完整支持深色（默认）、浅色（暖纸）、大字模式与减少动画。
- **搜索与目录体验**：区分搜索页标题样式；将「重新搜索」操作收入结果头部；空结果且存在已选筛选时新增「清除筛选重试」快捷按钮；重排目录行顶部名称与类型标签结构并补充提示样式。
- **词条详情与章节导航**：新增顶部返回导航栏容器；拆分词条类型与数据集/范围标签样式；扩展章节快捷目录覆盖范围，补齐战技、敌人数值、掉落、人物对白、人物关系和制作关系跳转；区分单条获取列表样式，并对缺失值与 0 值提供独立视觉状态。
- **收藏与武器对比**：收藏页改为分栏网格布局，收藏词条补充类型标签；武器对比页为缺失值、0 值、正负差值及口径未对齐提示增加明确视觉区分。
- **品牌图标与 Web App 元数据**：新增赐福符文（Grace Rune）矢量与多尺寸图标（`favicon.svg`、`favicon-32x32.png`、`apple-touch-icon.png`、`icon-192.png`）及 [`site.webmanifest`](../../../../web/public/site.webmanifest)（“交界地手记 · 艾尔登法环资料库”），`theme-color` 调整为 `#0e0f10`。

## 验收与留存边界

- 本轮未更改后端 API、检索逻辑及两套资料构建，沿用 v0.2.3 的数据与回滚基线。
- 生产站 GitHub Actions 部署结果、公网 HTTPS 复验及配套真机移动端走查尚未写入本记录；确认后可补充或直接在后续版本记录中承接。
