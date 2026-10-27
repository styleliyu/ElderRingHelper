# 项目整理、CI 排查与发布（2026-10-22）

> 本页是 `5484667` 的历史发布证据。后续 `c8b1771` 首页修正、随机入口及公网复核见 [2026-10-23 记录](../home-search/TASKS.md#发布结果)；最新能力从 [当前状态](../../../project/CURRENT-STATE.md) 读取。

状态：整理、推送与应用部署完成，三库 CI 均通过。用户先要求处理截图中的 CI，随后明确优先完成 ElderRingHelper；另两库修复在 GitHub 后台验证。沿用已完成的检索质量验证，不扩展功能、不切换知识库、不合并人物图分支。

## 执行顺序与完成标准

1. 排查截图对应的 `styleliyu/NEWGasCheck` Windows CI，保留失败日志，取得修复前后证据；同时确认 ElderRingHelper 是否有相同故障。不得用关闭测试或隐藏失败解决。
2. 整理 ElderRingHelper 失效入口与可再生缓存，保留原始输入、不可变构建、质量报告、反馈、模型与恢复点。刷新现有 CodeGraph，并确认查询能反映当前源码。
3. 审查并提交已验证的本轮改动，正常推送；人物图保留独立分支，不合并进 main。
4. 通过现有 CI 部署流程更新服务器，保留回滚点及原数据；验证应用 revision、健康状态、检索/详情、静态资源和撤页结果。区分源站成功与公网可达。

## 应用发布结果

- 实现提交：`5484667d4507b180af0589ba6aac46dc4ac4db93`，已正常推送 origin/main。[Actions 39725249231](https://github.com/styleliyu/ElderRingHelper/actions/runs/39725249231) 的验证与部署均成功。
- 发布 CI：后端 247 通过、1 跳过、3 按既有范围排除；跳过因私有 baseline/reviewed projection 不进入 CI，不是 Windows 限制。Web 176 项、类型检查、构建和静态审计通过，隔离 Docker 镜像/配置/数据指针组合恢复验证通过。此前完整本地回归见 TASKS。
- `codex/character-graph` 已推送到 GitHub，保留 `9cc8ca9` 的未完成分支，未合并至 main。
- 服务器应用从 `99a5523` 更新到 `5484667`，镜像 `elden-rag:local-full`，healthy，端口仅 `127.0.0.1:18081`。检索 `p1-0d775fe66c5c919f`、详情 `p5-ec97c0f387025d57` 以及模型保持；没有切换或清理游戏数据库。
- 当前快照 `/opt/elder-rag-private/releases/release-qd77nyxj`；旧版本恢复点 `/opt/elder-rag-private/releases/release-4ic8ue85`，由 `rollback-release.json` 指向，旧镜像保留为 rollback。快照包含镜像、配置和数据指针，禁止只靠改镜像名回滚。
- 独立线上验证：3939 目录项、406 武器；名刀月隐精确查询命中，虚构名称普通结果 0、弱候选 6；词条详情及人物关系接口正常；人物目录 API 已撤；JS/CSS 与源站有效 TLS 通过，hybrid 无降级。验证没有调用生成 Provider 或提交反馈。
- 验收报告在服务器 `verification-5484667-20261022.json`，本机副本及脚本位于忽略目录 `artifacts/rag/release-20261022/`。首轮脚本未识别 HTML 的相对资源 URL；修正 URL 解析后保持全部资源断言并通过，不修改产品。
- 本机公网 HTTPS 更新前后均握手失败（直接与代理请求均复核过）；源站通过不证明全部公网正常。该问题沿用独立访问待办，未改 Nginx、认证、防火墙或公网策略。
- 最终 Markdown 发布记录使用文档提交，复用上述实现的 CI，不再次部署/重启；文档文件同步服务器源码目录。运行镜像 revision 继续记录实际实现 `5484667`。

## 项目清理与 CI 可复现性

- 本项目 main 起点 `6b35237`，完整保留并提交上一轮源码、测试、评测脚本和文档改动。修正 AGENTS/当前状态中失效的演示运行边界，历史阶段证据保留。
- 干净签出预演发现两个支线开关测试仍读本机默认 artifacts；改为临时目录显式复制合成夹具，保持原断言。首次 2 失败、237 通过；修复后 239 通过。最终加入证据准入/复用的独立测试节点后 247 通过、1 私有资料条件跳过、3 按原范围排除。原始日志 `clean-ci-tests*.log` 均保留。
- 同一证据测试文件中的三个真实数据库集成测试仍在本机全量验证，不假称可离线运行；没有删除测试或增加运行时夹具回退。
- 25 个 Python/pytest 缓存目录（393 文件、8,925,635 bytes）已可恢复移至仓库外同级 `elderring-cache-archive-20261022-124432/`，附清单。原始数据、模型、知识库、反馈和评测/恢复证据保留。
- 额外将仅含 Vitest 缓存的根 node_modules 和空的 demo/public_data 同样归档；web 的实际依赖环境保留。没有破坏性删除。
- 本项目 CodeGraph 完整重建后状态为 up to date：369 个文件，7,846 节点、26,284 边；查询能定位本轮新增描述分路方法。索引属于本机派生缓存，不提交 Git。

## 另外两库 CI

- **GasCheck**：截图 [38867615530](https://github.com/styleliyu/NEWGasCheck/actions/runs/38867615530) 及同提交 main 运行均编译成功、Debug 两项失败。修复样例 LF/CRLF 比较与源快照中文路径转系统代码页问题，补 Unicode/元数据回归及 QtTest 结果工件。`12881bc` 已推送，[39723528217](https://github.com/styleliyu/NEWGasCheck/actions/runs/39723528217) 的 Debug 38/38、Release 38/38、打包全部通过；本机 runtime/便携包未改。
- **My-skill**：本地 pytest 缓存误计入注册哈希，导致干净签出哈希与登记值不符。`86e1952` 统一排除缓存并刷新登记、补回归，已推送，[39723534639](https://github.com/styleliyu/My-skill/actions/runs/39723534639) 全流程通过；原有全局规则改动保留本地，未部署本机 Skill。
- 三者没有同一个 CI 根因。本机 gh 旧令牌无效与上述代码/测试失败也无关；本轮日志经 GitHub 连接器读取，推送经现有 Git 凭据完成，没有修改或公开凭据。
