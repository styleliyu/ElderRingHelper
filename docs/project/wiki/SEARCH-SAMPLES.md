# 独立文本检索的样本预检

[检索回放](SEARCH-CHECKS.md) · [截图预检](VISUAL-SAMPLES.md) · [评测资产](../../../evals/README.md) · [脚本](../../../scripts/check_wiki_search_samples.py) · [合成测试](../../../tests/rag/evaluation/test_wiki_search_samples.py)

2026-12-28 在本机未找到默认候选批次，预检返回 `missing_batch_or_file`。**独立检索验收仍待做。** 本步骤只核对一批玩家原问、授权记录和标注绑定，不发检索请求、不解析答案、不打分。合成测试只验证预检行为。

## 运行方法

每批对应一个资料库和版次。审核人先核对许可、曝光记录、会话与等价问法分组，以及标注者提供的绑定摘要，再独立留存清单原始字节的 SHA-256。复核时从这份记录取得 `$reviewedSha256`，不能直接使用待验目录现算的摘要。批次名 `$batch` 以小写字母或数字开头，可含连字符，最多 64 个字符。

```powershell
uv run --offline --no-sync python -B -m scripts.check_wiki_search_samples --batch $batch --manifest-sha256 $reviewedSha256
uv run --offline --no-sync python -B -m pytest -p no:cacheprovider -q tests/rag/evaluation/test_wiki_search_samples.py
```

不传批次名时检查 `candidate`。退出码 1 表示受阻，只输出固定原因码。退出码 0 表示预检通过，输出问法、会话和等价组的数量。两种结果均保留 `independent_evaluation=incomplete`。不得将原问、标注或许可凭据写入仓库、共享报告或公开站点。

## 私有输入

平放在 Git 忽略的 `artifacts/rag/wiki-search-samples/<批次名>/`，清单和各项凭据均须使用普通文件，不接受符号链接、硬链接或外部路径。清单 `manifest.json` 为 UTF-8，不接受重复键和未定义的字段。所有摘要均为 SHA-256 的 64 位小写十六进制值。

| 清单字段 | 登记内容 |
| --- | --- |
| `format` | 固定为 `wiki-search-samples-v1` |
| `identity` | 对象含 `game`、`dataset`、`release`。游戏为 `eldenring`，库与版次须匹配[当前十库登记](../../../src/elden_rag/evaluation/atlas_release.py) |
| `prior_use` | 对象含历史核对人 `reviewer` 和四个摘要数组 `sessions`、`groups`、`queries`、`annotations`。登记已曝光的会话、等价组、问法与标注。空数组也须逐项核实 |
| `sources` | 对象以会话摘要为键，恰好覆盖全部样本会话。每项含 `kind` 为 `player_query`、`permission` 为 `approved_local_evaluation`、`exposure` 为 `unseen`、审核人 `reviewer` 和许可凭据摘要 `proof_sha256`。仅在实际审核结论相符时登记 |
| `samples` | 非空数组，每项含会话摘要 `session`、等价组摘要 `group`、原问字符串 `query`、标注文件摘要 `annotation_sha256`、标注者留存的 `binding_sha256` |

- `session` 取稳定、非空且已去标识化的会话编号的 UTF-8 摘要。不要用账号、设备号或联系方式。多轮追问留在同一会话，跨批次沿用原编号。
- `group` 用脚本的 `group_digest` 处理人工指定的等价组编号。规范化后须有可见内容。当前与历史的会话、等价组摘要均不得取自空字节串。分组须覆盖中英改写、同义问法和既有开发题。同一会话可有多个等价组，同一问题也可能在多场会话出现。一旦拆分开发集和验收集，凡共享会话或等价组的样本需整体划分。
- 历史问法统一使用 `query_digest`。按服务的[查询标准化](../../../src/elden_rag/retrieval/query.py)处理全半角、大小写、空白和分隔符，另忽略不可见填充符、末尾问叹号和中文句号、运算符旁的空格。保留 `+12`、`12`、`<12`、`>12` 和小数点之间的差别。标注绑定使用原问，不能改用标准化文本。
- 许可凭据名为 `<proof_sha256>.proof`，可供获准的多个会话共用。每问对应一份单独的 `<annotation_sha256>.labels`。只核对非空标注文件的字节摘要。问法、会话或等价组的摘要不可兼作标注或许可凭据，标注与凭据也不能复用同一文件内容。

### 标注者怎样绑定原问

在独立标注环节固定以下数组，依次使用格式版本、游戏、资料库、版次、会话摘要、等价组摘要、原始问法和标注文件摘要。下列 Python 代码中 `identity` 与 `sample` 取自标注者当时的记录。复核时核对标注者先前留存的结果，不能用待验清单重造绑定。

```python
from hashlib import sha256
import json

parts = [
    "wiki-search-samples-v1", identity["game"], identity["dataset"], identity["release"],
    sample["session"], sample["group"], sample["query"], sample["annotation_sha256"],
]
binding_sha256 = sha256(json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
```

## 曝光与验收边界

脚本只从[检索回放](../../../scripts/evaluate_wiki_search.py)读取三组公开开发题和已知产品检查。当前分别为 96、32、16 题，另有 13 条产品检查，去重后自动排除 155 种标准化问法和 143 个已有等价组。任一问法、会话、等价组或标注命中相应历史记录，整批受阻。批内重复的标准化问法和重复标注也会阻断。

其余历史回归、调参、评测和其他已曝光材料由审核人提供摘要。脚本不扫描封存题，不自动推断语义等价，也无法判定历史清单完整、审核真实或答案正确。正式验收另行冻结分组和评分规则，分开统计名称、描述、条件、反查、图片和库外拒识。批次一经使用，后续登记应覆盖会话及等价组内的全部相关材料。
