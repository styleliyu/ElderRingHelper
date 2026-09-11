# WitchyBND 使用指南

本项目使用 WitchyBND 将《艾尔登法环》的 `.msgbnd.dcx` 消息包转换为可读取的 FMG XML。它不会自动识别哪些文本适合 RAG，分类和过滤由 `scripts/build_phase1_dataset.py` 完成。

## 安全原则

1. 不要直接处理或覆盖游戏目录中的文件，先复制到单独的工作目录。
2. 只做提取时使用 `-u`，不要使用重新打包参数。
3. 不要把转换后的文件复制回游戏目录；本项目只读取文本。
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

## 命令行用法

在项目根目录打开 PowerShell。下面的命令仅解包，不重新打包：

```powershell
$witchy = '.\tools\WitchyBND-3.0.1.0\WitchyBND.exe'
$inputFile = '.\data\sources\eldenring-local-game\zhocn\item_dlc02.msgbnd.dcx'
& $witchy -c -p -u $inputFile
```

参数含义：

- `-c`：递归处理消息包内部的 FMG 文件，将其继续转换为 XML。
- `-p`：被动模式，不弹出交互询问，适合脚本运行。
- `-u`：只解包，禁止重新打包。

菜单消息包的处理方式相同：

```powershell
$inputFile = '.\data\sources\eldenring-local-game\zhocn\menu_dlc02.msgbnd.dcx'
& $witchy -c -p -u $inputFile
```

成功后会分别生成：

```text
item_dlc02-msgbnd-dcx/
menu_dlc02-msgbnd-dcx/
```

## DLC 文本层说明

- 不带 `_dlc` 后缀：本体文本。
- `*_dlc01.fmg.xml`：《黄金树幽影》文本层，也是当前数据集使用的部分。
- `*_dlc02.fmg.xml`：当前安装中主要是 `DLC dummy` 占位内容，不纳入数据集。

构建程序还会比较本体层与 `dlc01` 的文本 ID，排除针对本体旧条目的覆盖记录，避免误标为 DLC。

## 重新生成数据集

XML 已经存在时，不需要再次运行 WitchyBND。直接在项目根目录运行：

```powershell
python .\scripts\build_phase1_dataset.py
python .\scripts\validate_phase1_dataset.py
```

如游戏更新，应先重新取得原版简体中文的 `item_dlc02.msgbnd.dcx` 和 `menu_dlc02.msgbnd.dcx`，复制到本项目的来源目录后再执行上述解包与构建步骤。不要使用经过模组修改的消息包作为官方语料。
