# 法魂完整接入的上线前置工作

> 后续本地规范词条、数值及多数据集/问答接入见 [IMPLEMENTATION.md](IMPLEMENTATION.md)。下方“实体为 0”等数字是准备阶段快照；2026-10-26 用户选择暂不配置真实模型，保持不上线。

日期：2026-10-25。用户要求准备部署上线前置工作，并确认：完整词条、数值和问答做好后再上线。当前不是发布授权，不部署、不推送 main、不切换线上 current。

## 已确认范围

- 法魂为独立数据集，复用现有 BGE；不以独立原文检索页替代完整接入。
- 原始重复与来源层保留；原版/Mod 查重分离及对照继续后置。
- 完整接入仍需确定法魂自身的有效文本层、参数身份和计算依赖；这些工作不同于与原版查重，不能跳过后把候选当生效数据。
- 现有 UI 改动和其他未提交内容保持；源码、私有数据/模型和线上配置分别交付，不把原始游戏包放进代码镜像或 Git。

## 本轮可观察的完成标准

1. 从实际数据库/配置核查当前能力，形成带证据的发布缺口清单，缺少实体/详情/问答时明确禁止发布。
2. 生成独立、可迁移的私有原文资产包：相对配置路径、固定 BGE、数据库/向量绑定、预生成正文缓存和文件完整性清单；拒绝覆盖现有输出。
3. 在改换目录、改换工作目录后用实际名称和语义查询验证包可读，并验证损坏/错绑时拒绝；不把 Windows 检查当 Linux 容器验收。
4. 记录后续完整接入的依赖顺序、验收和回滚边界，不激活仅有原文的数据集。

## 执行状态

私有原文资产已打包、迁移和实测；完整应用仍不具备发布条件。没有启动服务器操作、提交、推送或发布；不将历史服务器健康记录当成本轮检查。

## 已完成的部署前资产准备

- 工具：[prepare_source_release.py](../../../../scripts/prepare_source_release.py)，提供 `build` 和 `verify`。数据集配置中的向量/运行时路径支持相对所选数据集根解析；旧本地绝对路径继续可用。没有改变检索算法、向量或模型。
- 私有候选：`artifacts/rag/convergence-deployment-prep-20261025/source-assets/`，13 个资产文件共 317509366 字节（约 302.8 MiB），另有 `bundle-manifest.json`。包含活动只读 SQLite、构建清单、NumPy 向量/sidecar、同版本 BGE ONNX/tokenizer 和预生成正文缓存。
- 候选配置使用相对路径。原始构建中记录的历史来源路径保留为追溯信息，不用这些路径查找运行时资源。原始游戏文件、全量解包资料、日志、Key 和原版数据库不进入此候选。
- 文件清单校验大小和 SHA-256，验证数据库/向量/模型协议及身份绑定；缺文件、内容损坏、未列入清单的文件、非法路径、已有输出和来源目录重叠均拒绝。失败候选没有最终清单，不覆盖或清理旧资料。
- 完成后将 `staging-source-assets` 改名到 `source-assets`，再从 `C:\Users\11476` 工作目录运行：精确名称“弯刃大刀”命中；描述查询实际执行本地 BGE，BM25 和向量各产生 80 个候选；正文缓存命中。此检查证明资源可迁移/可运行，不是描述准确率或完整游戏覆盖验收。
- 包内始终 `activation_allowed=false`。该字段是资产候选的用途标记，不是已经接入生产的发布开关，也没有新增线上激活器。
- [search_source_dataset.py](../../../../scripts/search_source_dataset.py) 新增 `--cache-root`，支持显式使用已准备的缓存，避免只读部署时向源码目录生成缓存。尚未验证 Linux 权限和容器运行，不能称为只读容器验收通过。
- 既有发布 workflow 的离线测试名单已加入来源检查、来源查询和资产打包测试；只改本地流程文件，未触发 GitHub Actions。

在项目根重建到一个全新目录：

需要既有 `onnx` 依赖组和固定模型文件；本机已具备，候选镜像的 `requirements-runtime.txt` 已包含 NumPy/ONNX Runtime/tokenizers。本轮未新增生产依赖。

```powershell
uv run python scripts/prepare_source_release.py build --dataset-root artifacts/rag/convergence-initial-20261025 --output artifacts/rag/convergence-deployment-prep-next/source-assets
uv run python scripts/prepare_source_release.py verify --bundle-root artifacts/rag/convergence-deployment-prep-next/source-assets --name-query '弯刃大刀' --description-query '什么护符可以提升跳跃攻击的伤害'
```

`verify` 不写报告或修改候选，输出可重定向到候选目录之外；不把额外报告放进文件清单已封闭的资产目录。完整应用完成后需重新构建配套实体/详情/向量发布包，当前原文包不能直接替换生产 current。

## 实际数据缺口

数据库实读：40266 条来源、40266 个证据块；实体、别名、事实、数值、获取、关系和证据块实体绑定均为 0。独立 detail schema v2 尚未构建。原文条数不能当作完整词条数。

对已收录中文名称及参数表做只读候选核查：

| 名称族 | 名称出现次数 | 同表参数 ID 候选 | 没有同 ID 参数 |
|---|---:|---:|---:|
| 武器 | 5081 | 4650 | 431 |
| 防具 | 881 | 880 | 1 |
| 护符 | 213 | 211 | 2 |
| 道具 | 3115 | 3069 | 46 |

这些是保留来源层的出现次数；同 ID 只提供待审核线索，不证明实体身份、有效层或可用物品。不能删除未匹配名称，不能从原版补参数。法术/战技/骨灰还需要按各自真实引用链绑定，不能把以上四类做法直接推广。

关键参数已具备：武器 4872 行、防具 978 行、道具 3791 行、Magic 736 行、战技 393 行、强化 926 行、SpEffect 16080 行。仍须审核强化/质变、效果引用和曲线依赖，不能据“文件都有”宣称数值已经可展示。敌人掉落表 ID `340051304` 仍有两次冲突出现，当前不选取其中一行或整表丢弃来制造确定获取结论。

本次代码核查发现：

- [DetailParamImporter](../../../../src/elden_rag/ingest/detail_mechanics.py) 固定原版 `1.17.1`，依赖既有原版来源清单；[equipment.py](../../../../src/elden_rag/ingest/equipment.py) 包含原版质变标志和行号步长假设。Mod 版本标记 `3.0.2.0` 不是可直接替代游戏版本的值，不能通过简单改常量绕过校验。
- [entry_detail.py](../../../../src/elden_rag/domain/entry_detail.py) 的部分身份契约限定 `er:`；[answer.py](../../../../src/elden_rag/domain/answer.py) 的搜索请求引用没有完整数据集选择契约。需要统一设计选择和绑定，不能仅在首页增加选择器。
- [SearchCache](../../../../web/src/search/cache.ts) 当前基于 profile/构建版本；[当时的玩家进度实现](https://github.com/styleliyu/ElderRingHelper/blob/b032601dc603a4ba0f89e9d4687bb8d1adfe680e/web/src/quest-player/storage.ts) 基于 profile/任务/版本。`local-full` 是运行模式，不能当作原版/法魂标识；反馈、引用和进度均须一并核查。

## 完整接入的实施顺序与完成标准

以下为实施方案，尚未声称已实现：

类别按现有 [EntityType](../../../../src/elden_rag/domain/p0.py) 逐项核查：人物、生物、首领、武器、防具、盾牌、护符、魔法、祷告、战灰、骨灰、消耗品、材料、地点、其他物品和战技。先出各类“可构建 / 待绑定 / 来源不足”清单，再形成业务词条；内部行、占位和不明记录保留在来源层。数值只应用于有相应字段的类别，不为人物/地点制造装备面板。

| 阶段 | 工作与依赖 | 可观察的完成标准 |
|---|---|---|
| 1. 法魂实体与来源 | 按表族、参数身份和来源记录建立稳定条目；确定法魂自己的文本层生效规则；保留重复/未知，不要求先完成原版对照 | 各计划收录类别有覆盖清单；同名、同 ID 不同表/层、重复 ID、名称无参数等均有明确状态；资料条数与实际条目数分开 |
| 2. 数值与详情 | 为法魂建立独立来源清单、受支持的字段/公式版本和 detail 构建；复用现有导入器中已验证的部分，单独审核 Mod 假设 | 样本能追到参数行与依赖；零/未知/单位保留；强化、质变、固有效果及无法解析依赖有检查；不把装备自身数值写成实战伤害 |
| 3. 获取与关系 | 从法魂自身掉落/商店/地图/事件建立可核实证据；保留重复掉落冲突，不根据名字或邻近关系推断阵营 | 计划收录字段有来源/缺口清单；冲突数据保持未知；目录和详情对同一条目一致 |
| 4. 多数据集应用 | 服务器按允许的数据集 ID 选择独立 RAG/detail/vector 组合；原版默认入口保持可用；贯穿目录、筛选、搜索、详情、随机、图片和设置 | 法魂请求不访问原版资料兜底；同名/同实体 ID 跨集隔离；切换时取消旧请求；URL、后退和缓存恢复正确；不暴露文件路径选择 |
| 5. 问答与状态隔离 | 复用现有 Provider、证据组装和引用审计，将所选数据集传入问答链；同步隔离引用、分页、反馈和玩家进度 | 名称/说明/数值/获取问题有固定用例；引用全部归属当前数据集；缺资料、错误前提和混集输入明确拒绝或降级；真实生成验收单独记录，不能用 mock 通过替代 |
| 6. 发布候选与演练 | 生成完整配套私有包，在 Linux 隔离容器中挂载；核查原版回归、内存/并发/超时、健康与恢复；最后形成可审核发布组合 | 代码、配置、数据集与 RAG/detail/vector/图片版本可追溯；复用单 worker/回环监听；只读资产验证通过；操作前捕获真实生产恢复点；正式发布另行执行 |

建议以数据集为外层命名空间，先保留已有稳定实体地址；新公开接口或数据迁移在实施时明确兼容影响，不为接入法魂批量改写原版 ID。原版对应关系、差异页面和全局去重继续后置。未知值不要求通过推断填满，但不能把尚未完成整个类别投影伪装成普通未知字段。

## 发布门槛与恢复边界

- 本轮不开放法魂原文试用入口。上述完整接入阶段完成并有逐类验收后，再准备正式发布。
- 当前原文资产校验通过；实体/数值/获取构建未完成，多数据集/问答验收待做，Linux 容器未测，生产切流与回滚未执行。机器可读状态位于 `readiness-report.json`，明确 `activation_allowed=false`。
- 不覆盖原版 RAG/detail 指针、图片或反馈资料；完整候选须独立目录、独立构建绑定，并保留旧版资料。
- 正式发布前用既有 [deployment_state.py](../../../../scripts/deployment_state.py) 从当时实际健康容器捕获镜像、配置和数据指针；若增加数据集注册配置/挂载，先扩展快照覆盖并隔离验证回滚。当前恢复工具只明确捕获原版 RAG/detail 指针，不能假设已覆盖未来新增法魂组合。
- 服务器现状未在本轮重新核验，不沿用历史构建 ID 作为新恢复点。切流前后均检查原版功能和法魂隔离；失败恢复完整组合，不单独回退前端而留下新数据。

## 验证与证据

- 最终专项（含发布名单新增的来源检查）：44 项通过，0.85 秒；覆盖相对路径/异工作目录、旧本地路径、生命周期、预制缓存、资产损坏/缺失/额外文件/越界/覆盖拒绝及真实失败分类。
- 全量回归：`uv run python -u -m pytest -q --durations=5`，941 项通过、2 项跳过，784.29 秒；1 条既有 Starlette/AnyIO 弃用警告。本轮新增用例已包含在此次全量收集中。Web 未改变，沿用前轮相同源码的 183 项及类型/构建/发布审计结果，不把它们写成本轮重新执行。
- 当前 Windows 环境没有 Docker 可执行文件，Linux 容器与生产检查未执行；ONNX 在本机执行成功不等于 Linux 环境通过。
- 证据根：`artifacts/rag/convergence-deployment-prep-20261025/`。包含 `build-result.json`、`relocation-verification.json`、`readiness-report.json`、只读候选核查入口 `audit_inputs.py`、`backend-full.log` 和 `verification.json`。本地文档链接及 `git diff --check` 通过。既有数据/检索成绩见 [FIXES.md](FIXES.md)，本轮未改排序或重测相关性。

后续 Linux 资产预检可使用候选源码构建的独立镜像执行下列命令；此处尚未执行。该命令不启动网站、不开放端口、不接触生产卷。镜像仅含程序；脚本单独只读挂载，因为现有 Dockerfile 不复制 `scripts/`。

```bash
docker build -t elden-rag:convergence-preflight /path/to/candidate-repository
docker run --rm --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges \
  --mount type=bind,source=/path/to/source-assets,target=/bundle,readonly \
  --mount type=bind,source=/path/to/candidate-repository/scripts/prepare_source_release.py,target=/check.py,readonly \
  --entrypoint python elden-rag:convergence-preflight /check.py verify \
  --bundle-root /bundle --name-query '弯刃大刀' \
  --description-query '什么护符可以提升跳跃攻击的伤害'
```

只有此资产检查还不能满足完整接入的发布门槛；完整 RAG/detail 组合、Web、问答及隔离/恢复仍按上表验收。
