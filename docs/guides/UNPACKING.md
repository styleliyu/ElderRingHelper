# WitchyBND 与 SoulsFormats 使用指南

更新：2026-10-25。本项目已使用 WitchyBND 将《艾尔登法环》的 `.msgbnd.dcx` 消息包转换为 FMG XML，也通过 SoulsFormats 解析原版归档、参数与纹理。物品图标已按后续实施授权完成独立提取和本地接入，见 [图片工作计划](../archive/changes/entry-images/TASKS.md) 与 [构建及验证记录](../archive/changes/entry-images/IMPLEMENTATION.md)。

## 两者分别能做什么

| 工具 | 定位 | 可以处理的内容 | 使用方式 |
|---|---|---|---|
| WitchyBND | 面向用户的解包、重新打包和格式转换程序 | BND/BXF 容器、DCX 压缩、FMG 文本、PARAM 参数、TPF 纹理等支持格式 | 拖拽副本到 exe、可选右键菜单、命令行 |
| SoulsFormats | 面向开发者的 .NET 格式解析库，不是可直接双击操作的应用 | 以代码读取/写入游戏文件结构；适合按 ID/条目定向提取与批量统计 | C# 程序调用 DLL；兼容版本支持哪些格式应按实际文件验证 |

WitchyBND 可把文本和参数转为可读内容，也支持改后回包；本项目只用提取部分。它不负责自动判断词条身份、生成网页或审核图片是否配错。TPF 解出 DDS 后，还需离线图像转换工具生成 PNG/WebP，不能把“支持 TPF”理解为自动完成全部网页图片处理。

SoulsFormats 存在原始项目、Elden Ring 分支和社区后续版本。项目本地已有可用于现有提取程序的 `SoulsFormats.dll`，不需要为了看图片先替换这个 DLL 或升级整套工具；新的物品图标流程仍须验证兼容性。

## 先分清两层解包

`Data0.bhd`/`Data0.bdt` 等是游戏总资源归档；`*.msgbnd.dcx`、`*.tpfbhd`/`*.tpfbdt`、`*.tpf.dcx` 等是归档内的资源文件。WitchyBND 的普通拖拽工作流从后者开始，不能把 `Data0.bdt` 当 ZIP 拖进去就期待自动得到物品图片。

官方说明先用归档提取工具取得内部文件。我们已有基于 SoulsFormats 的只读定向读取代码，因此本项目取图优先沿用这一方式，避免为几类素材全量展开游戏或修改可执行文件。若手动使用其他总归档工具，它是另一步骤，不是本指南已执行的操作。

本机已核对的原版游戏目录：`D:\SteamLibrary\steamapps\common\ELDEN RING\Game`。物品高清包 `menu/hi/00_solo.tpfbhd` 及配套数据文件已在 Data0 内定位并导出到图片工作目录；这个游戏内部逻辑路径并不表示安装目录存在同名松散文件。实际条目、DLC 图标和缺口见图片实施记录。

## 安全原则

1. 不要直接处理或覆盖游戏目录中的文件，先复制到单独的工作目录。
2. 只做提取时使用 `-u`，不要使用重新打包参数。
3. 不要把转换后的文件复制回游戏目录；本项目只读提取文本、参数与需要的图像素材。
4. `oo2core_6_win64.dll` 来自你自己的游戏安装，只在本机使用，不要分发。

## 当前工具位置

```text
tools/WitchyBND-3.0.1.0/WitchyBND.exe
```

当前版本来自 [WitchyBND 3.0.1.0 官方发布页](https://github.com/ividyon/WitchyBND/releases/tag/3.0.1.0)。工具目录被 Git 忽略。

WitchyBND 处理 Elden Ring 的压缩格式时需要 `oo2core_6_win64.dll`。将游戏目录中的同名文件复制到 `WitchyBND.exe` 旁边即可。本项目已经准备好该文件。

## 最简单的图形界面用法

1. 把目标 `.msgbnd.dcx` 复制到临时工作目录。
2. 将这个副本拖到 `WitchyBND.exe` 上。
3. 工具会在副本旁生成名称类似 `item_dlc02-msgbnd-dcx` 的文件夹。
4. 文件夹中的 `*.fmg.xml` 是可读取的文本；`.fmg` 是二进制中间文件。

首次直接打开 WitchyBND 还可以注册右键菜单，但本项目不需要注册系统菜单。

## 命令行用法：先用已有文本包练习

下面是本机已有输入的可定位示例：先新建练习目录并复制消息包，再只解包副本。示例用于理解工具，不是图片批量提取命令；本次仅编写说明，没有执行解包。

```powershell
$witchy = 'D:\AIdeas\elderring\tools\WitchyBND-3.0.1.0\WitchyBND.exe'
$sourceFile = 'D:\AIdeas\elderring\data\sources\eldenring-local-game\zhocn\item_dlc02.msgbnd.dcx'
$practiceDir = 'D:\AIdeas\elderring\artifacts\rag\witchy-practice-20261025'
if (Test-Path -LiteralPath $practiceDir) { throw '练习目录已存在，请改用一个新的目录名。' }
New-Item -ItemType Directory -Path $practiceDir | Out-Null
Copy-Item -LiteralPath $sourceFile -Destination $practiceDir
$inputFile = Join-Path $practiceDir 'item_dlc02.msgbnd.dcx'
& $witchy -c -p -u $inputFile
if ($LASTEXITCODE -ne 0) { throw '解包失败，请先查看 WitchyBND 的错误信息。' }
```

参数含义：

- `-c`：递归处理消息包内部的 FMG 文件，将其继续转换为 XML。
- `-p`：被动模式，不弹出交互询问，适合脚本运行。
- `-u`：只解包，禁止重新打包。

想查看菜单文本时，把已有菜单包也复制到同一个练习目录后处理：

```powershell
Copy-Item -LiteralPath 'D:\AIdeas\elderring\data\sources\eldenring-local-game\zhocn\menu_dlc02.msgbnd.dcx' -Destination $practiceDir
$inputFile = Join-Path $practiceDir 'menu_dlc02.msgbnd.dcx'
& $witchy -c -p -u $inputFile
if ($LASTEXITCODE -ne 0) { throw '解包失败，请先查看 WitchyBND 的错误信息。' }
```

成功后会在练习目录分别生成：

```text
item_dlc02-msgbnd-dcx/
menu_dlc02-msgbnd-dcx/
```

查看其中的 `.fmg.xml` 即可阅读文本。输出位于本项目已忽略的 `artifacts/rag/`，不会改动原版游戏或既有来源副本。

## 图片应该如何提取

已实施的物品图流程是：原版总归档 → 内部高清 TPF 容器 → 按图标 ID 找到对应纹理 → DDS → 离线转换为 WebP 缩略图和详情图。每一步区分原始素材和转换产物；非零图标引用仍须排除占位与错配。

- 如果已经拿到一个 `*.tpf.dcx` 副本，可像消息包一样交给 WitchyBND 解包；纹理包配对文件如 `.tpfbhd`/`.tpfbdt` 应放在同一工作目录。
- 纹理命名如 `MENU_Knowledge_#####` 的数字是图标索引线索，不是中文物品名。由 `regulation.bin` 已提取的参数及词条关系负责对应；法术和战灰不能仅凭文件名猜测。
- 没有松散 TPF 文件时，需要先从总归档定向读取。现有 `scripts/entry_image_extractor/` 专门处理物品高清包，`scripts/prepare_entry_images.py` 负责引用、离线转码及经审阅的本地候选；实际命令和审核边界见 [实施记录](../archive/changes/entry-images/IMPLEMENTATION.md#本地产物与复现)。不能绕过审核把所有非零引用视作正确图片。
- `scripts/map_asset_extractor/Program.cs` 已展示 `BHD5`、`BXF4`、`TPF` 的读取和 DDS 导出，但目标固定为地图。它的 `list` 参数只列地图条目，不会列全部物品图标。

## SoulsFormats 如何使用

普通手动查看先用 WitchyBND；开发定向提取流程时才直接调用 SoulsFormats。它的基本模式是 `BND4.Read(...)`、`TPF.Read(...)` 等解析方法，再读取其中条目或纹理字节；真正写出文件由调用程序指定。库也支持 `Write`，本项目的来源读取不调用覆盖游戏文件的写入流程。

项目已有示例：

- 地图提取：`scripts/map_asset_extractor/Program.cs`。
- 其他原版来源：`scripts/p10_local_source_extractor/Program.cs`。
- 本地库目录：`artifacts/rag/p10/p3/priority-expansion-v1/local-extractor-v1/`，包含 `SoulsFormats.dll` 和现有解析依赖。

这些程序和 DLL 是底层工具，不自带 PNG/WebP 查看界面，也不替代实体绑定。物品图标另由上述独立工具生成透明 WebP，地图提取器保持原用途。

## DLC 文本层说明

- 不带 `_dlc` 后缀：本体文本。
- `*_dlc01.fmg.xml`：《黄金树幽影》文本层，也是当前数据集使用的部分。
- `*_dlc02.fmg.xml`：当前安装中主要是 `DLC dummy` 占位内容，不纳入数据集。

构建程序还会比较本体层与 `dlc01` 的文本 ID，排除针对本体旧条目的覆盖记录，避免误标为 DLC。

## 重新生成旧文本数据集（不是图片接入步骤）

XML 已经存在时，不需要再次运行 WitchyBND。仅当任务明确要求重建旧文本数据集时，在项目根目录运行：

```powershell
python .\scripts\build_phase1_dataset.py
python .\scripts\validate_phase1_dataset.py
```

如游戏更新，应先重新取得原版简体中文的 `item_dlc02.msgbnd.dcx` 和 `menu_dlc02.msgbnd.dcx`，复制到本项目的来源目录后再执行上述解包与构建步骤。不要使用经过模组修改的消息包作为官方语料。

上述旧构建脚本会移除图片字段，旧验证脚本也检查无图片输入边界，不能把它们作为新图片功能的构建方式。图片素材、绑定和覆盖报告按 [图片工作计划](../archive/changes/entry-images/TASKS.md) 独立处理。

## 上游资料与本次核对

- [WitchyBND 3.0.1.0 说明](https://github.com/ividyon/WitchyBND/blob/3.0.1.0/README.md)：支持格式、拖拽和回包行为。手动操作说明以本机版本为准，不自动升级工具。
- [SoulsFormats 原始项目](https://github.com/JKAnderson/SoulsFormats)、[社区 SoulsFormatsNEXT](https://github.com/soulsmods/SoulsFormatsNEXT)：程序库定位、读写方式与格式支持；不同分支不能当作完全相同的二进制版本。
- [ERDB 图标导出源码](https://github.com/EldenRingDatabase/erdb/blob/master/src/erdb/utils/sourcer.py)：只参考本地提取方法和纹理命名，不从其图片服务采集本期素材。

2026-10-25 前一轮工具说明只做了工具与资料核对，练习命令不是成功记录；后续图片实施已实际只读提取原版物品纹理并在本地验证，证据单独记录在图片专题。未执行重新打包或将转换产物写回游戏目录。
