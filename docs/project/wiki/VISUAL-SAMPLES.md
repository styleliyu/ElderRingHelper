# 实机截图的独立评测准备

[检索回放](SEARCH-CHECKS.md) · [资料来源与使用边界](SOURCES.md) · [预检脚本](../../../scripts/check_wiki_visual_samples.py) · [合成测试](../../../tests/rag/evaluation/test_wiki_visual_samples.py)

2026-12-27 本机尚无可核实来源、许可、标注与未曝光记录的候选批次。独立评测仍未完成。[旧外观题和菜单图标变换](../../plans/MULTIMODAL-DRAFT.md)只能用于回归。请勿打开历史封存题、复用图库图片或将合成测试当成实机样本。

## 本机预检

每批只对应一个资料库和版次。审核人先确认原图来源、允许本机评测的依据及历史使用清单，再独立保留 `manifest.json` 的 SHA-256。执行时从审核记录取得 `$reviewedSha256`，勿直接对待验目录现算现用。批次名 `$batch` 使用小写字母、数字和连字符，最多 64 个字符，首字符为字母或数字。

```powershell
uv run --offline --no-sync python -B -m scripts.check_wiki_visual_samples --batch $batch --manifest-sha256 $reviewedSha256
uv run --offline --no-sync python -B -m pytest -p no:cacheprovider -q tests/rag/evaluation/test_wiki_visual_samples.py
```

不传批次名时查找 `candidate`。退出码 1 表示预检受阻，例如缺少文件、空批次、版次不符、摘要不符或已曝光。退出码 0 只表示本批结构和文件校验通过，输出截图数与来源组数。两种结果均保留 `independent_evaluation=incomplete`。脚本只读本机文件，无网络请求，不输出文件名、摘要、评审人、标注或图片。

## 私有批次

文件平放在忽略目录 `artifacts/rag/wiki-visual-samples/<批次名>/`，使用普通文件，清单、图片和凭据均不接受符号链接、硬链接或外部路径。每个摘要为原始文件字节的 64 位小写十六进制 SHA-256。`manifest.json` 使用 UTF-8，禁止重复字段及未登记的额外字段。

| 清单字段 | 登记内容 |
| --- | --- |
| `format` | 固定为 `wiki-visual-samples-v1` |
| `identity` | 对象含 `game`、`dataset`、`release`。游戏为 `eldenring`，后两项须与[当前十库登记](../../../src/elden_rag/evaluation/atlas_release.py)一致 |
| `prior_use` | 对象含审核人 `reviewer` 及三个摘要数组 `groups`、`images`、`annotations`。分别登记过去用于开发、调参、评测或已曝光的原图、输入图和标注。输入图同时排除图库内原图。空数组也需要审核 |
| `sources` | 按原图 SHA-256 作键的对象。每组值含 `kind` 为 `game_capture`、`permission` 为 `approved_local_evaluation`、`exposure` 为 `unseen`、审核人 `reviewer` 和本机评测许可凭据摘要 `proof_sha256`。仅在实际审核结论相符时登记 |
| `samples` | 非空数组。每项含 `group` 对应原图摘要、`extension` 为 `png`、`jpg`、`jpeg` 或 `webp`，以及 `image_sha256` 和 `annotation_sha256`。同一截图的压缩版、裁剪版和多个选区必须归在同一组 |

历史使用清单和每组原图都要填写可辨认的审核人名称。预检会拒绝纯隐形字符、纯符号和插入隐形字符的占位词，不改写原名。

输入图命名为 `<image_sha256>.<extension>`，须符合[上传入口](../../../web/src/search/icon-dialog.ts)的 PNG、JPEG 或 WebP 文件头及 2 MiB 大小限制。原图直接作为输入时不必重复保存，也须满足上传限制。单独保存的原图命名为 `<group>.origin`，同样检查这三种文件头，允许超过 2 MiB。

许可凭据为 `<proof_sha256>.proof`。同一份凭据可以覆盖获准的多组原图，接受二进制文件，拒绝空文件和只有空白字符的 UTF-8 文本。每个输入图单独绑定一份非空的 `<annotation_sha256>.labels`，标注内保留对应图片摘要与全部目标框。预检仅核对标注字节摘要，不解析答案。

原图或输入图出现在历史任一图像清单时，整组排除。已用标注、重复输入和重复标注同样阻断。图像、标注和许可凭据三类摘要必须互不重叠，核对范围包含已登记的历史图像和标注。预检无法判断声明是否真实、使用记录是否完整、图片能否解码或标注是否正确。登记不授予公开展示、分发或再训练权限。

## 之后的独立评测

正式评测另行冻结样本和评分规则，按来源组划分，分别核算自动框选、给定正确选区时的识别、同图候选消歧和库外误认。无图库或接口不可用单列，不计作成功拒识。使用后将整组及其派生图和标注加入后续批次的历史使用清单，避免再次作为未曝光样本。
