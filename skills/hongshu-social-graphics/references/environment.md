# 首次排版与环境检查
仅 macOS、Windows x64。Python 3.12+、Pillow 13.x 最新稳定版、pillow-heif、中文字体。依赖只装预编译包，仅本地作画需 NumPy。纯查询读[技能信息与更新](info-and-update.md)，不安装。

`$SKILL_DIR`（技能根）、`$PYTHON`（专用解释器）、`$UV` 均用绝对路径，含空格或中文分参数传递。下例为 macOS。Windows PowerShell 先设 `$env:PYTHONUTF8 = "1"`，行首 `"$PYTHON"` 换 `& $PYTHON`，`$UV`、`$BASE_PY` 同理，路径用反斜杠。逐步查退出码，失败即停。

## 1. 只读探测
先读表中 `env-ready.json` 的 `python`，限可信无参数可执行路径。缺失、损坏、跨平台、失效或复检失败保留原件，按序查找。
- macOS　`~/.cache/social-graphics-tools/venv-312/bin/python`、`~/.cache/social-graphics-tools/venv/bin/python`、`command -v python3.12`、`command -v python3`、`command -v uv`。跳过会弹开发工具安装框的系统占位程序。
- Windows x64　`$env:USERPROFILE\.cache\social-graphics-tools\venv-312\Scripts\python.exe`、`$env:USERPROFILE\.cache\social-graphics-tools\venv\Scripts\python.exe`、`py -0p`、`Get-Command uv -CommandType Application`。跳过 WindowsApps 占位程序，核实 x64。

各跑首行记版本，跳过 <3.12。合格专用环境再跑后两行。
```sh
"$PYTHON" -B -c "import sys,platform,struct; print(sys.executable,sys.version_info[:2],platform.machine(),struct.calcsize('P')*8,sys.prefix!=sys.base_prefix)"
"$PYTHON" -B -c "import PIL,pillow_heif; print(PIL.__version__,pillow_heif.__version__)"
"$PYTHON" -B "$SKILL_DIR/scripts/render.py" --env-check
```
`ready` 仅指基础排版。第 3 节全通过即复用，免联网升级。否则按第 2 节补缺。

查原生生图工具，免试画。看图、提示词、代码均不算。首次明确没有则让用户选「仅排版」或「排版加本地插画」，其余按需准备。

## 2. 用户同意后准备环境
缺 Python 3.12+ 或 Pillow 13+ 须主动提醒。缺项填「未找到」，列本次写入的绝对路径。

> 这台电脑上检测到的环境为 Python {版本}、Pillow {版本}、pillow-heif {版本}。新版排版需要 Python 3.12 或更高版本、Pillow 13.x 最新稳定版和 pillow-heif。若不安装或升级，当前环境无法运行新版排版引擎，无法正常出图。我会在你的用户目录中配置独立环境，写入{各组件及其具体路径}，不改动系统原有 Python。是否允许我自动帮你安装/升级这套独立环境？

新装用 3.12。只缺组件也须说明用途和影响。获准后 Agent 自动安装或升级并验收，不交用户操作。

### 用户目录内的独立路径

| 写入项 | macOS | Windows x64 |
|---|---|---|
| 专用环境 `$VENV` | `~/.cache/social-graphics-tools/venv` | `%USERPROFILE%\.cache\social-graphics-tools\venv` |
| 原目录被旧环境占用时 | `~/.cache/social-graphics-tools/venv-312` | `%USERPROFILE%\.cache\social-graphics-tools\venv-312` |
| 验收后写入的就绪记录 | `~/.cache/social-graphics-tools/env-ready.json` | `%USERPROFILE%\.cache\social-graphics-tools\env-ready.json` |
| uv 默认可执行文件 | `~/.local/bin/uv` | `%USERPROFILE%\.local\bin\uv.exe` |
| uv 新装的独立 Python 3.12 | `~/.local/share/uv/python/` | `%APPDATA%\uv\python\` |
| 缺失的中文字体 | `~/.config/social-graphics/fonts/` | `%USERPROFILE%\.config\social-graphics\fonts\` |

保留旧目录，`venv-312` 也被占用就另选同级空目录。PowerShell 用 `$env:USERPROFILE`、`$env:APPDATA` 展开。已有 uv 跑 `uv python dir` 核路径，复用合格解释器。Windows 新装 Python 只在安装和建环境子进程将 `UV_PYTHON_INSTALL_DIR` 设为表中展开路径。

### 建专用环境
已有合格解释器用 `"$BASE_PY" -m venv "$VENV"`。否则用 uv。探测和默认路径均无 uv，获准后按平台下载运行 [uv 官方脚本](https://docs.astral.sh/uv/getting-started/installation/)。
- macOS 用 `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Windows x64 用 `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`

按探测、默认路径、安装提示找 `$UV`，绝对路径验 `--version`，免等 PATH 刷新。
```sh
"$UV" python install 3.12
"$UV" venv --python 3.12 "$VENV"
```
macOS 设 `PYTHON="$VENV/bin/python"`，Windows 设 `$PYTHON = Join-Path $VENV "Scripts\python.exe"`。按第 1 节核版本、架构和虚拟环境身份。

### 分步安装
依次设 `$PKG` 为 `"pillow==13.*"`、`"pillow-heif"`，每步二选一。uv venv 默认无 pip，或 `-m pip --version` 报 `No module named pip` 时用首行，缺 uv 先补。有 pip 用次行。
```sh
"$UV" pip install --python "$PYTHON" --only-binary=:all: --upgrade "$PKG" -i https://pypi.tuna.tsinghua.edu.cn/simple
"$PYTHON" -m pip install --only-binary=:all: --upgrade "$PKG" -i https://pypi.tuna.tsinghua.edu.cn/simple
```
清华源不可用、校验失败或缺包，仅该步换 `-i https://pypi.org/simple` 重试一次。保留证书校验。仍失败报缺项，不写就绪记录。

### 补中文字体
重跑快检，三款黑体、两款宋体只补 `required_fonts_missing` 缺项。说明用途并获准后跑 `"$PYTHON" -B "$SKILL_DIR/scripts/skill_tools.py" --install-fonts`。先查清华，再查 Adobe 官方 GitHub，核固定 SHA-256 后原子写表中字体目录。`failed` 时保留成功项，报缺项。

## 3. 验收与复用
最终 `$PYTHON` 重跑第 1 节，核 Pillow 主版本 13、pillow-heif 可导入、`ready=true`、`heic_ready=true`、`chinese_trial_ok=true`、`required_fonts_missing=[]`。首次用苹果原照另验解码。同环境预览实稿，核中文、标点、页眉和重点。

通过才原子写 UTF-8 就绪记录 `{"python":"虚拟环境解释器绝对路径","fonts_dir":"快检返回目录","tool":"本次工具名"}`，勿解析到系统 Python。有效不重写。配置、字体、图库、累计数据留在 `~/.config/social-graphics/`。

## 4. 权限与交付
Codex 在授权区读输入。下载、读指定照片、写用户环境或桌面受阻，按宿主流程说明用途，仅申请本步权限，不重复索权。费用、协议或提权另说明。受限时报缺口和可访问位置。

临时输入、试绘和预览放 `~/.cache/hongshu-work/hongshu-social-graphics/`，不可写时用系统临时目录。成品另存交付目录。验收前保留输入和预览锁。

## 5. 按需验证本地插画

`--env-check` 仅探测 numpy。本地作画前在技能根目录实际导入。
```sh
"$PYTHON" -B -c "import sys; sys.path.insert(0,'scripts'); import numpy, art; print(numpy.__version__)"
```
获准补装时按第 2 节设 `$PKG` 为 `numpy`，沿用预编译及换源规则。复验导入后按[刊物参考](journal.md)试绘。已装却导入失败先查环境和错误。拒装或无法验通保留基础排版，按参考用暖纸掀页。
