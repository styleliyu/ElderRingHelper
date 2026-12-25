# 公开页面与引用指南

这份说明适用于 v0.7.0。线上启用的资料库可查阅[资料库清单](https://rag.still-fantasy.com/v1/datasets)，部署和本机验证见 [Linux 运行说明](../deployment-linux.md)。

## 如何引用一个词条

1. 在目录中选择实际游玩的资料库和语言。原版、法魂、重回巅峰标准模式的同名条目可能有不同内容。
2. 打开词条页，记录标题、库名、收录版本和网页地址。跨库对照时分别引用两边的词条。同一个网址可能随数据更新，复查历史差异时也要保留查阅日期。
3. 引用数值时写清 PvE 或 PvP、质变和强化等级。引用地点时保留前置、路线与待确认提示。相似的菜单图标只能用于寻找候选。
4. 优先复制正文页的规范链接。只提供检索词或带片段的交互地址，可能无法复现当时选择的资料与配置。未列出版本时写明版本未知。

如果页面标明[玩法指南](MOD-GUIDES.md)，一并记录指南版次与该条引用的资料修订日期。指南详情只展示当前语言的摘要，来源链接可供读者回查。结构化数据使用 [Schema.org 的 citation](https://schema.org/citation) 和 `CreativeWork` 标明出处。引文的存在不代表作者认证本站，也不代表内容覆盖最新主包。

## 可读页面和公共接口

| 入口 | 用途 |
|---|---|
| `/entries/`、`/entries/?lang=en` | 原版中英文目录，无需运行 JavaScript |
| `/datasets/{id}/entries/` | 当前挂载的 Mod 或独立指南目录，可加 `?lang=en`。库标识见 `/v1/datasets` |
| `/entries/{id}`、`/datasets/{id}/entries/{entry_id}` | 词条正文。沿目录链接进入，实体标识按 URL 路径编码 |
| `/ui/` | 交互查找、收藏、对比和分享。不同查询状态共用首页规范链接 |
| `/v1/datasets` | 当前注册的资料库及实际可用能力。上游发布记录另见 [Mod 版本核对](MOD-VERSIONS.md) |
| `/llms.txt` | 中英引用提示和当前资料入口。只列有可用目录的库，已启用 HTTP MCP 时才提供接入链接 |
| `/sitemap.xml`、`/sitemap-{id}.xml` | 小型单库可直接返回网址列表，多个库或超限时返回索引。按索引中的地址取分片 |
| `/robots.txt` | 声明站点地图与抓取偏好。实际访问控制由服务和反向代理负责 |

## 搜索与生成式搜索的可见性

目录以 `CollectionPage` 和 `ItemList` 标注当前页实际链接，词条以 `Article` 和 `BreadcrumbList` 标注标题、所属目录与内容语言。版本来自已挂载、通过校验的发布身份，缺失时省略。标题与公开结构化数据不输出构建机路径或原始私有登记表。空目录标记为不索引，越界分页和不存在的词条返回 404。

每种语言的正文页指向自身的规范地址，并与另一种语言互链。站点地图按中英文成对分片，只有一份交互首页网址。没有可信的内容更新时间时省略 `lastmod`。生成目录只需要当前主条标识，未展开逐条详情。应用为站点地图片段保留至多 2 MiB 压缩缓存，另有地址清单与在途响应开销。

`llms.txt` 给阅读者提供引用路径。它不能保证页面会被检索、收录或引用。可见正文、可访问链接和一致的结构化数据才是核验重点。参考 [Google 生成式搜索指南](https://developers.google.com/search/docs/fundamentals/ai-optimization-guide)、[语言互链](https://developers.google.com/search/docs/specialty/international/localized-versions)、[站点地图与时间戳](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap)及 [OpenAI 搜索抓取说明](https://platform.openai.com/docs/bots)。

## 发布前检查

- 在隔离的服务进程中，核对 `ELDEN_RAG_PUBLIC_BASE_URL` 与外部可访问的 HTTPS 地址一致。没有公开域名的本地检查应使用环回服务的地址。
- 比较 `/v1/datasets`、目录导航和 `/llms.txt`。撤回、不可用或尚未接入的库不能继续出现在可抓取的目录中。
- 遍历站点地图索引，按 UTF-8 XML 解码并核对主条数、中英互链、规范地址与页面实际标题。复查含特殊字符的名称、共享图标与同名武器。
- 断开 JavaScript 后确认中英文目录、详情和切库链接仍可用。针对旧收藏、缺失实体和无效页码检查状态码。
- 定向验证可在仓库根目录运行 `uv run pytest -q tests/rag/interfaces/test_seo_discovery.py tests/rag/interfaces/test_seo_publication.py`。依赖本地索引的集成验证另见 `tests/rag/interfaces/test_seo_pages.py`。

### 在隔离服务上核对公开页面

先按[运行说明](../deployment-linux.md)启动包含交互页面的本机候选服务。七库版本使用 `player-v5`。假设端口为 8788，`BUNDLE` 指向包含四份独立核验文件的候选目录。可在仓库根目录运行

```sh
uv run python scripts/check_public_pages.py --port 8788 --catalog-version player-v5 \
  --guide-pin "$BUNDLE/pins/reforged-guide.json" \
  --guide-pin "$BUNDLE/pins/graceborne-guide.json" \
  --guide-pin "$BUNDLE/pins/clever-guide.json" \
  --guide-pin "$BUNDLE/pins/onimusha-guide.json" --all-guides
```

v0.7.0 七库验收包包含 14,272 个词条。按两种语言逐一核对词条地址，并计入公开首页和资料库目录，共检查 28,559 个网址、7 份站点地图分片。四指南的 476 个中英词条页全部检查。计数只说明站内可读页面和链接的覆盖范围，外部搜索引擎是否抓取、收录或引用需另行观察。

每份在用的指南传入一次 `--guide-pin`。撤回后去掉对应参数，检查目录、导航和公开列表。只挂载三个游戏数据库的 `player-v5` 副本可用下列命令复核。

```sh
uv run python scripts/check_public_pages.py --port 8788 --catalog-version player-v5
```

服务设置了 `ELDEN_RAG_PUBLIC_BASE_URL` 时，传入相同的 `--public-base-url` 值，包括路径前缀。脚本只连接 `127.0.0.1` 上指定的 HTTP 端口，公开域名仅用于比对。脚本不跟随重定向，不访问引用网站。

检查覆盖资料库集合、目录主条与构建、`robots.txt`、`llms.txt` 和各站点地图分片的所有中英地址及互链。每库抽查两种语言的目录首页和一个词条，指南使用核验文件指定的词条。`--all-guides` 会检查每份指南的全部双语词条、正文来源与 JSON-LD 引文。成功时输出 JSON 计数，失败时返回非零退出码。完整的文件绑定、视觉检索与内容审计仍按[指南发布流程](MOD-GUIDES.md)执行。

只验证检查工具本身时，运行 `uv run pytest -q tests/rag/evaluation/test_public_pages.py`。合成测试可离线运行，无需启动服务或准备私有数据。
