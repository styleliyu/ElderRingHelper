# 词条图片本地实施记录

日期：2026-10-25。代码、原版素材构建与本地验收已完成；用户随后授权上线，应用 `5767546` 已发布，知识库 current 保持。线上检查单独见 [发布记录](RELEASE.md)，本页前半部分保留本地构建口径。

## 展示与接口

用户选择列表 72px、详情 320px、点击放大；随后强调详情内部应使用高清图。最终资源为 160px 缩略图与最长边 1024px 详情图，保持完整比例和透明度，不升采样。详情标题旁直接加载大图，点击用原生 dialog 放大，支持键盘与 Esc；手机端标题、图片、正文上下排列。8 个有真实不同男女图标的成员词条提供外观切换；默认按原参数 `iconIdM`，未用其他物品补图。

浏览 `/v1/catalog`、搜索 `/v1/search` 结果、`/v1/entries/{id}/detail` 增加可选 `image` 元数据。包含 `thumbnail`、`detail` 的同源 URL/宽高，以及有差异时的 `alternatives`；只按稳定实体 ID 查绑定，不使用关键词。未配置或绑定不匹配时文字功能保持可用。未更改数据库 schema、检索排序、范围筛选、数值或现有地图图片。

构建与服务入口：

- `scripts/entry_image_extractor/`：复用已有本地 SoulsFormats DLL，按精确名称只读访问 Data0 归档并导出 DDS。没有新增 NuGet 或生产依赖。
- `scripts/prepare_entry_images.py`：`references` / `render` / `release` 三个独立步骤。Pillow 仅为离线构建工具，本次实际使用 Pillow 13.0.0、libwebp 1.6.0；不加入应用依赖。
- `src/elden_rag/storage/entry_images.py`：显式读取已审阅的图片 manifest，核对 RAG 绑定、资源版本、路径与文件存在性。只允许 manifest 列出的 WebP，通过 API 提供独立文件，不暴露原始归档、DDS、报告或本地路径。
- `ELDEN_RAG_ENTRY_IMAGES_ROOT` 或 `create_app(entry_images_root=...)`：指定候选根目录；默认不自动搜索素材或使用测试数据。资源失败只影响图片。

## 配套输入与结果

本次显式选定 `artifacts/rag/content-completion-20261012/candidate-final/` 下 RAG `p1-0d775fe66c5c919f`、detail `p5-7f8ed373a4c36563`。这是本地配套候选，不是服务器 detail `p5-ec97c0f387025d57`，也不是本机默认 current。图片 manifest 只声明这两个已核对的构建，不能直接宣称与其他 detail 兼容。

本机 Steam 已安装 build `25080141`；游戏 `regulation.bin` 与参数源副本逐字节相同，其 revision 与目录内 local_regulation 来源记录一致。原始来源元数据记录的程序版本 `2.7.1.0` 沿用为来源说明，没有把 exe 文件属性空值当作本次版本复核结果。参数 XML 输入与源副本信息保存在本地 `provenance.json` 和重新核对的引用清单。

Data0 中实存 `/menu/hi/00_solo.tpfbhd`、配套 `.tpfbdt`；包内 3079 个条目。23 个本体/DLC、跨类型实体先验证了 24 张纹理（含 icon 0 对照），再按全量引用提取。实际 DDS 内容解码、WebP 回读、尺寸及透明通道检查均在离线步骤完成。

| 口径 | 数量/结果 |
|---|---|
| 全目录去重实体 | 3939 |
| 首期目标目录实体 / 原始成员 | 2746 / 2795 |
| 非零不同图标引用 | 2631 |
| 实际提取且解码的引用图 | 2628；另提取 icon 0 作为占位对照 |
| 未找到纹理 | 1097、1098、1099，属于通用防具槽位的男性引用 |
| 解码失败 / 全透明图 | 0 / 0；不代表不存在其他语义占位 |
| 最终带图的目录实体 / 成员 | 2742 / 2774 |
| 最终不同静态图 | 2627，每图两种资源 |
| 排除的目录实体 | 头部、身体、腕部、腿部四个通用槽位 |
| 其他成员级缺口 | 17 个非主成员没有可靠非零图标，不按同组其他成员硬填 |
| 图片版本 | `ei-0ba187785621cc83` |
| 发布候选静态文件体积 | 486995848 字节，约 464.44 MiB；不含原始归档/DDS/报告 |

四个通用防具槽位的女性或部分男性引用与 DLC 材料图 ID 冲突。例如“头部”女性图标 1101 实际为深紫睡莲，不能依参数 ID 非零就宣布匹配；只排除错误实体的绑定，保留该图作为睡莲的真实材料图。独立战技、人物、Boss、普通敌人不在本次图集内。

检查了全部 27 张带名称总览，并对跨类型、本体/DLC 代表图做细看。审核依据是稳定 ID 与参数引用、原版纹理及视觉筛查；没有完成每件物品的游戏内实机逐项比较。审核决定绑定原图解码像素指纹，换原图后旧决定不能直接复用。`bindings.candidate.json` 是原始候选，不能跳过审核直接当运行 manifest。

## 本地产物与复现

全部素材和完整报告位于已忽略的 `artifacts/rag/entry-images/run-20261025/`，不提交游戏资源：

- `references/references.json`：原始完整引用；`references-verified/references.json`：增加源副本配套校验后的清单，两者目标和引用集合一致。
- `native/binder-inventory.json`、`native/extracted.json`、`native/dds/`：归档与纹理来源。
- `high-resolution/`：160/1024 资源、逐图解码信息与候选绑定。`sample-render`、`sample-verified`、`rendered` 是此前样例/720px 中间产物，不用于最终候选。
- `review/decisions.json`、`review/sheet-01.jpg` 至 `sheet-27.jpg`：审核与排除记录。
- `release/manifest.json`、`release/ei-0ba187785621cc83/`：可供显式本地加载的独立候选。`release-report.json` 仍是本地报告，不是静态发布入口。
- `coverage-final.json`、`request-size.json`、`browser-report.json`、桌面/手机/放大截图：最终数量、负载和交互证据。

重新构建应选择新的输出目录。以下示例中的 `$runDir` 不应指向已生成目录：

```powershell
$runDir = 'artifacts/rag/entry-images/run-new'
$ragBuild = 'artifacts/rag/content-completion-20261012/candidate-final/rag/p1-0d775fe66c5c919f'
$gameRoot = 'D:\SteamLibrary\steamapps\common\ELDEN RING\Game'
$libraryRoot = 'artifacts/rag/p10/p3/priority-expansion-v1/local-extractor-v1'
uv run python scripts/prepare_entry_images.py references --database "$ragBuild/knowledge.sqlite3" --manifest "$ragBuild/build-manifest.json" --params data/sources/eldenring-local-params/extracted --game $gameRoot --output "$runDir/references"
dotnet run --project scripts/entry_image_extractor/EntryImages.csproj -- $libraryRoot $gameRoot "$runDir/native" "@$runDir/references/requested-icons.txt"
uv run --with pillow==13.0.0 python scripts/prepare_entry_images.py render --references "$runDir/references" --native "$runDir/native" --output "$runDir/high-resolution" --workers 8
```

待生成物完成后审阅图像，另写 `decisions.json`，包含 schema_version=1、配套 build_id、approved_icon_ids、approved_pixel_digests（键为图标 ID 字符串、值来自实际解码像素）以及带理由的 excluded_entity_ids。不能把全部 ID 自动写入审核通过来代替实际检查。`release` 命令只准备本地目录：

```powershell
uv run python scripts/prepare_entry_images.py release --rendered "$runDir/high-resolution" --review "$runDir/review/decisions.json" --detail-manifest artifacts/rag/content-completion-20261012/candidate-final/detail/p5-7f8ed373a4c36563/build-manifest.json --output "$runDir/release"
```

该命令校验审核原图指纹与 detail 的 RAG baseline，为绑定和编码资源生成新的不可变版本；不切换任何 current，也不上传文件。实际启动预览使用本轮忽略目录中的 `preview.py`，绑定端口 `127.0.0.1:18084`，加载配套输入和 `release/`，不会改默认配置。

## 验证与发布准备

已验证浏览和搜索只请求缩略图；详情图片为 1024px 原生资源、320px CSS 展示；放大、Esc、焦点恢复、防具外观切换、缺图文字可读、返回关键词保持，以及 1440px 桌面/390px 手机无横向溢出。已检查实际截图。API 测试覆盖跨查询、浏览/搜索/详情同 ID 同绑定、坏 manifest 降级、错构建拒绝、路径白名单、缓存头及缓存对象不被装饰结果污染。

30 个武器目录响应实测 14969 字节，其中去除图片元数据后相同 JSON 为 7889 字节；图片二进制独立传输。所有候选缩略资源平均约 8800 字节，最大 26638；高清平均约 176527，最大 728260。浏览器已验证 `public, max-age=31536000, immutable` 缓存头；资源内容变化会改变版本 URL。

前端 `npm run verify` 已通过（181 测试、类型检查、构建与项目发布审计）。`uv run pytest -q` 全量后端 896 通过、2 项环境跳过，耗时 936.03 秒；既有 Starlette/anyio 弃用警告 1 条。图片专项最终为 6 项通过，包含全量收集后补充并单独验证的审核过期/排除实体/资源版本回归。最终差异空白检查通过。这是上线前的本地验收口径；后续服务器 Nginx/Compose 和实际加载检查见发布记录，样例请求不等同于服务器容量认证。

`deploy/compose.entry-images.yaml` 提供可选只读挂载，显式指定 `ELDEN_RAG_ENTRY_IMAGES_HOST_ROOT` 并与基础 compose 合用。Nginx 的公开目录为 `/opt/elder-rag-media/entry-images/`，只放版本子目录及审核通过的 WebP；manifest、报告和原始归档留在私有目录。面板站点使用 `deploy/nginx/entry-images.location.conf`，由现有 server 的 extension include 加载；不覆盖证书、面板主配置或已有反代。公开资源与私有资源使用独立路径，避免放宽整个私有资料目录的权限。

## 部署执行（用户随后授权）

用户在本地验收后明确要求“部署上线”。上线前实时确认应用仍为 `c8b1771`、healthy、单回环端口；RAG `p1-0d775fe66c5c919f`、detail `p5-ec97c0f387025d57`，可用空间约 16 GiB。初始应用快照为 `/opt/elder-rag-private/releases/release-6xytgdfe`。

线上与本地 4553 个实体的 ID、game_id、分类、子类、identity_id、主成员标记及 DLC 标记完全相同；线上参数来源 revision 与本机原版参数副本一致，详情 manifest 的 RAG baseline 也匹配。基于该实际核对生成独立线上包 `ei-a84fe1a9f66b1962`，只声明线上详情版本，仍覆盖 2742 个目录词条/2774 个成员、2627 张不同图；不切换数据库。

部署私有证据保存在 `artifacts/rag/entry-images/deployment-20261025/`。图片经 SSH 单独传输并校验；代码按现有 main 发布流程上线，仅提交本次图片功能相关文件，其他工作区文档修改保留。Git 推送传输失败后通过 GitHub 连接器上传，文件树与本地验证提交完全相同；远端应用提交为 `5767546`。CI、服务器与公网浏览器验收均成功，详见发布记录。
