# 项目整理、CI 排查与发布（2026-10-22）

用户授权整理本项目文件与 CodeGraph、推送 GitHub 并同步现有服务器；随后明确先处理截图中的 CI 问题，再推送。沿用已完成的检索质量验证，不扩展功能、不切换知识库、不合并人物图分支。

## 执行顺序与完成标准

1. 排查截图对应的 `styleliyu/NEWGasCheck` Windows CI，保留失败日志，取得修复前后证据；同时确认 ElderRingHelper 是否有相同故障。不得用关闭测试或隐藏失败解决。
2. 整理 ElderRingHelper 失效入口与可再生缓存，保留原始输入、不可变构建、质量报告、反馈、模型与恢复点。刷新现有 CodeGraph，并确认查询能反映当前源码。
3. 审查并提交已验证的本轮改动，正常推送；人物图保留独立分支，不合并进 main。
4. 通过现有 CI 部署流程更新服务器，保留回滚点及原数据；验证应用 revision、健康状态、检索/详情、静态资源和撤页结果。区分源站成功与公网可达。

## 当前证据与进度

- 当前项目 main 起点 `6b35237`；工作区保留上一轮检索质量源码、测试、评测脚本和文档改动。
- 截图运行 [38867615530](https://github.com/styleliyu/NEWGasCheck/actions/runs/38867615530)：构建成功，Debug 测试 `test_replay_csv` 失败、`test_site_inputs` 抛出 C++ 异常，Release 阶段跳过；同提交 main 运行 `38868093346` 同样失败。原因排查中。
- ElderRingHelper 最近 5 次远端运行均成功，当前无证据表明两仓库有同一 CI 故障。
- 本机 gh 旧令牌无效；GitHub 连接器可读日志，二者认证状态独立，不把 gh 登录失败当作远端 CI 根因。
- My-skill 的缓存哈希修复 `86e1952` 已推送，[完整 CI 39723534639](https://github.com/styleliyu/My-skill/actions/runs/39723534639) 通过；原有全局规则修改保留本地，未部署本机 Skill。
- GasCheck 换行/Unicode 路径修复 `12881bc` 已推送，[CI 39723528217](https://github.com/styleliyu/NEWGasCheck/actions/runs/39723528217) 运行中；本地英文代码页+CRLF 的 Debug 与常规 Release 相关测试通过。
- 本项目在干净签出预演 CI 时发现两个支线开关测试仍读本机默认 artifacts；已改为临时目录中显式复制合成夹具，保持原有开关断言。首次 2 失败、237 通过，修复后 239 通过、1 Windows 环境跳过、3 按现有 CI 规则排除；未让运行时回退到夹具。证据在忽略目录 `artifacts/rag/release-20261022/clean-ci-tests*.log`。
- 将新增证据准入/复用的独立测试节点纳入现有 CI；同文件原有三个真实数据库集成测试继续留在本机全量验证，不假称可离线运行。最终 CI 集合在干净签出下 247 通过、1 Windows 环境跳过、3 按原 CI 规则排除，日志 `clean-ci-tests-selected.log`。没有删除原测试或修改运行时数据边界。
- 25 个 Python/pytest 缓存目录（393 文件、8,925,635 bytes）已可恢复移至仓库外同级 `elderring-cache-archive-20261022-124432/`，附清单。原始数据、模型、知识库、反馈和评测/恢复证据保留。
- 本项目 CodeGraph 完整重建后状态为 up to date：369 个文件，7,846 节点、26,284 边；查询能定位本轮新增描述分路方法。索引属于本机派生缓存，不提交 Git。
- 主机只读预检：应用 `99a5523da388aab2e93286362eb766e518af897f`，local-full/hybrid/healthy，检索 `p1-0d775fe66c5c919f`、详情 `p5-ec97c0f387025d57`。容器旧镜像名带 public-demo，但实际运行 profile 为 local-full；不能据镜像名判断数据模式。本次将按现有流程发布 local-full 镜像。
- ElderRingHelper 暂未推送或部署，数据未清理/切换。
