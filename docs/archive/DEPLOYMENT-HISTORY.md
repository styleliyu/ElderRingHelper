# 部署历史

以下是旧站点操作、网络表现及当时演练记录，不作为当前服务器状态。现状见[当前状态](../project/CURRENT-STATE.md)，现行方法见[部署手册](../deployment-linux.md)。被后续步骤替代的裸镜像回滚示例已删除，避免照旧命令丢失挂载。

## 取消站点密码（2026-09-26）

用户明确要求取消密码验证，已移除线上站点和仓库 Nginx 示例的 `auth_basic` / `auth_basic_user_file`。当前页面、静态资源和 API 无需站点密码；HTTPS、noindex、回环上游与原有应用会话机制继续生效。后续部署不得按下文历史 R0 步骤自动恢复 Basic Auth；重新启用须有新的用户要求。

线上仅修改 `/www/server/panel/vhost/nginx/rag.still-fantasy.com.conf`，原配置备份于 `/root/elder-rag-no-auth-20260926T055409Z/`，同目录有原始 SHA256 和 `verification.json`。实际 Nginx `-t` 与 reload 成功；源站使用有效 TLS、无凭据请求 `/` 返回 307，`/ui/`、health、diagnostics、实际 JS/CSS 均为 200，无 `WWW-Authenticate`。原认证文件保留用于必要时恢复，不读取或输出密码。

Windows 独立外网 HTTPS 检查仍为 TLS 握手失败，不能将源站通过等同于公网可达。首次执行的验证脚本因服务器 Python 3.6 不支持 `capture_output` 而失败，已自动恢复配置；调整脚本兼容性后重新应用并完成上述验证。

## P9 总开关与当前面板站点修复（2026-09-26）

`[search].quest_enabled` 是支线总开关，省略或设为 `false` 都关闭支线。
关闭时角色详情不包含 `questline`（包括显式 include 请求），搜索不读取支线投影，问答检索不产生新增支线证据，UI 不渲染支线标题或占位。已有 SQLite 数据保留。
`quest_search_enabled` 只控制总开关开启后的搜索子功能，不能重新打开总开关。
启用必须同时完成分支与数据交付验收；当时两个 profile 都默认关闭。此为 2026-09-26 的记录，当前开关以 local-full.toml 为准。

### R0 历史变更清单（2026-09-26 曾应用，密码验证现已取消）

以下保留当时的实施与验收记录，不代表当前入口策略；当前以本文开头的取消密码验证记录为准。本节变更曾在用户授权后应用，服务器侧验收通过；独立外部验收仍受 TLS/网络问题阻塞。目标站点由面板管理，不能直接用仓库中的完整 Nginx 示例覆盖。首次凭据已由服务器生成高强度随机密码，仅存放于 root-only 文件；后续可在服务器交互修改。密码不通过聊天、Git、命令参数或 CI 日志传递。宿主 Nginx worker 为 `www`，不要套用示例的 `www-data` 组。

1. 备份下列两个精确文件到站点专属、带时间戳的 root-only 备份目录，并记录原始 SHA256；应用前若内容与备份时不同则停止并重新审查。记录当前有效配置和 Nginx master 使用的二进制/配置路径。
   - `/www/server/panel/vhost/nginx/rag.still-fantasy.com.conf`
   - `/www/server/panel/vhost/nginx/proxy/rag.still-fantasy.com/83aec554bd5578569516136d5d735e01_rag.still-fantasy.com.conf`
2. 在 `/etc/nginx/auth/elden-rag.htpasswd` 创建站点凭据；目录 root 与宿主 worker 所属组可访问，文件仅 root 可写、worker 可读。首次采用服务器随机密码与 SHA-512 crypt 哈希，明文仅保留于 `/root/elder-rag-access.txt`（0600）。后续修改使用交互式 `htpasswd`；若已有文件则保留原用户，禁止 `-c` 覆盖。
3. 在站点 `server` 内增加以下配置，保留原证书、面板 include 与监听设置：

```nginx
auth_basic "Elden RAG private";
auth_basic_user_file /etc/nginx/auth/elden-rag.htpasswd;
add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
```

4. 在现有反代 `location ^~ /` 内增加 HTTP 跳转，并在已有 `add_header X-Cache` 同级补齐响应头；该 location 已有自己的 `add_header`，不能仅依赖 server 继承：

```nginx
if ($scheme = http) { return 308 https://$host$request_uri; }
add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
add_header Strict-Transport-Security "max-age=31536000" always;
```

5. 现有 `if ($static_fileosIzHKhu = 0)` 内也声明了 `add_header Cache-Control`，须在该块同时增加上述两条 header，防止非静态路径丢失保护头。检查完整 include 展开结果，无 `auth_basic off` 或其他应用路由绕过；保留 ACME 验证能力。
6. 用实际 Nginx 二进制和配置执行 `-t`，成功后才 reload；语法失败则恢复两个备份文件，不 reload。reload 或冒烟失败时恢复这两个精确文件，再执行 `-t` 与 reload，验证原站点恢复；不删除其他配置或认证文件。
7. 独立外部网络验证 HTTP 仅跳 HTTPS、HTTPS 页面/真实静态资源/API 匿名 401、认证成功、noindex/HSTS 和有效 TLS，宿主应用仍只监听 loopback。服务器自测仅作为预检。当前 Windows 外部 TLS 问题尚待验收，不用 `-k` 代替证书验证。

本次备份目录为 `/root/elder-rag-r0-20260926T042729Z`（0700），原始配置哈希保存在该目录。账号为 `elderrag`，密码通过已有 SSH 权限读取 `/root/elder-rag-access.txt`，不要将输出贴回聊天或纳入日志。Nginx `-t` 与 reload 成功；服务器 HTTPS 页面、真实 JS/CSS、health/diagnostics 匿名均 401，认证分别 200（根路径 307 跳转），均带 noindex；HTTP 308 跳 HTTPS，端口仍为 127.0.0.1:18081，原应用镜像保持 healthy。

独立 Windows 请求：DNS 正确指向服务器；直接 HTTPS、指定 IP/SNI 的 HTTPS 均握手失败。HTTP 403 的正文已核实为 `Non-compliance ICP Filing`，指向阿里云备案拦截页；用户确认域名未备案、供自己与朋友使用。因此 HTTP 阻塞已定位到平台备案拦截，HTTPS 是否同因仍不能仅凭 EOF 确认。Nginx 登录保护不会消除现有平台拦截；公网验收继续阻塞，未关闭 TLS 验证。[阿里云备案信息核查说明](https://help.aliyun.com/en/icp-filing/basic-icp-service/special-verification-icp-registration-information/)可用于核对处理路径；账户侧备案处理或托管变更不在本轮修改范围。应用部署、数据激活仍是另一步授权。

## 组合恢复的发布与演练记录（2026-09-27）

2026-09-27 应用提交 `7f84fe31a1f51a7c045a4039812ecefef88fc80d` 经 [Actions 36306484403](https://github.com/styleliyu/ElderRingHelper/actions/runs/36306484403) 完成验证、隔离回滚演练与生产发布，实机镜像 revision、healthy、搜索/详情/静态资源及源站有效 TLS 检查通过。保留现有生产数据和支线开关；本地 P10 详情候选基线不同，未直接替换。完整缺口与发布记录见 [当前状态](../project/CURRENT-STATE.md)。独立 Windows 公网 HTTPS 握手失败、HTTP 403 仍待处理。

已增加 `scripts/verify_deployment_rollback.py`：使用独立 Compose 项目、独立镜像仓库名、48 MiB/0.15 CPU/32 PID 限额、非 root 用户、无网络/无端口和合成 SQLite 数据执行演练。该演练只复用现有 Python 基础镜像，不挂载正式配置或数据；结束后删除该次项目的容器与镜像标签，保留报告。CI 已增加相同演练门禁。快照工具新增 `--image-repository` 支持隔离标签，默认生产标签行为不变。

演练验证 A→B、重复 B 保留 A 回滚、不健康候选恢复 A 的镜像/配置/SQLite 指针、宿主 B 文件保持不变、恢复后可再次 capture。该结果证明组合回滚机制，不代替候选游戏数据与真实应用的 R6 验收。
