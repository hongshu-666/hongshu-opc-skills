# 首次排版与环境检查

本地排版只维护 macOS 和 Windows x64。统一用 **Python 3.12+、Pillow 13 系列最新稳定版、pillow-heif 和中文字体**，Python 依赖只装预编译包。NumPy 仅本地代码插画需要。纯查询直接读[技能信息与更新](info-and-update.md)，不触发安装。

`$SKILL_DIR` 是当前技能根目录，`$PYTHON` 是专用虚拟环境里的解释器，`$UV` 是核实过的 uv 可执行文件。都用绝对路径，保留虚拟环境入口，路径有空格或中文时分参数传递。Windows 使用 PowerShell，先设 `$env:PYTHONUTF8 = "1"`。

## 1. 只读探测

先读 `~/.cache/social-graphics-tools/env-ready.json` 的 `python`。只接受来源可信、没有附加参数的可执行文件路径。记录缺失、损坏、换平台、路径失效或复检失败时保留原文件，重新探测。依次查已有专用环境、用户安装的 Python 和 uv。

- macOS 先查 `~/.cache/social-graphics-tools/venv-312/bin/python`，再查 `~/.cache/social-graphics-tools/venv/bin/python`，随后查 `command -v python3.12`、`command -v python3` 和 `command -v uv`。跳过会弹开发工具安装框的系统占位程序。
- Windows x64 先查 `$env:USERPROFILE\.cache\social-graphics-tools\venv-312\Scripts\python.exe`，再查 `$env:USERPROFILE\.cache\social-graphics-tools\venv\Scripts\python.exe`，随后查 `py -0p` 和 `Get-Command uv -CommandType Application`。跳过 WindowsApps 占位程序，核实解释器为 x64。

对每个候选解释器先运行 `-B -c "import sys,platform,struct; print(sys.executable,sys.version_info[:2],platform.machine(),struct.calcsize('P')*8,sys.prefix!=sys.base_prefix)"`。记下实测版本，跳过低于 3.12 的解释器。对满足版本要求的专用环境用下列命令核验组件和中文试排，均不可用时转第 2 节。

macOS

```sh
"$PYTHON" -B -c "import PIL,pillow_heif; print(PIL.__version__,pillow_heif.__version__)"
"$PYTHON" -B "$SKILL_DIR/scripts/render.py" --env-check
```

Windows x64

```powershell
& $PYTHON -B -c "import PIL,pillow_heif; print(PIL.__version__,pillow_heif.__version__)"
& $PYTHON -B "$SKILL_DIR\scripts\render.py" --env-check
```

`ready` 只反映基础排版。版本、苹果原照支持及第 3 节各项均通过才复用。缺包时只准备缺项，已有合格环境无需每次联网升级。

检查本次会话是否有可调用的原生生图工具。看图、写提示词或代码作画均不能代替原生生图能力。无需为体检创建图片。首次配置且明确没有原生生图时，向用户提供「仅排版」和「排版加本地插画」两种选择。可用或暂不能判定时，等确需本地插画再准备。

## 2. 用户同意后准备环境

复查后若未找到 Python、现有 Python 低于 3.12，或 Pillow 缺失或低于 13，必须主动提醒。按实际结果一次讲清并询问授权，缺项写「未找到」，路径展开为本机绝对路径，只列本次要写入的项。

> 这台电脑上检测到的环境为 Python {版本}、Pillow {版本}、pillow-heif {版本}。新版排版需要 Python 3.12 或更高版本、Pillow 13.x 最新稳定版和 pillow-heif。若不安装或升级，当前环境无法运行新版排版引擎，无法正常出图。我会在你的用户目录中配置独立环境，写入{各组件及其具体路径}，不改动系统原有 Python。是否允许我自动帮你安装/升级这套独立环境？

新装 Python 用 3.12。已有合格解释器直接复用。仅缺个别组件时据实说明用途和影响。用户同意后由 Agent 自动安装或升级并验收，不让用户手工执行命令。

### 用户目录内的独立路径

| 写入项 | macOS | Windows x64 |
|---|---|---|
| 专用环境 `$VENV` | `~/.cache/social-graphics-tools/venv` | `%USERPROFILE%\.cache\social-graphics-tools\venv` |
| 原目录被旧环境占用时 | `~/.cache/social-graphics-tools/venv-312` | `%USERPROFILE%\.cache\social-graphics-tools\venv-312` |
| 验收后写入的就绪记录 | `~/.cache/social-graphics-tools/env-ready.json` | `%USERPROFILE%\.cache\social-graphics-tools\env-ready.json` |
| uv 默认可执行文件 | `~/.local/bin/uv` | `%USERPROFILE%\.local\bin\uv.exe` |
| uv 新装的独立 Python 3.12 | `~/.local/share/uv/python/` | `%APPDATA%\uv\python\` |
| 缺失的中文字体 | `~/.config/social-graphics/fonts/` | `%USERPROFILE%\.config\social-graphics\fonts\` |

合格专用环境只补组件。新建时保留原目录，`venv-312` 也被占用就另选同级空闲目录。PowerShell 用 `$env:USERPROFILE` 和 `$env:APPDATA` 展开路径。已有 uv 先用其绝对路径运行 `uv python dir` 核实实际位置，复用已装的合格解释器。Windows 新装 Python 时，仅在本次安装和建环境的子进程中把 `UV_PYTHON_INSTALL_DIR` 设为表中展开后的目标目录。

### 建专用环境

已有 Python 3.12+ 时，把核实的解释器路径记为 `$BASE_PY`。macOS 运行 `"$BASE_PY" -m venv "$VENV"`，Windows 运行 `& $BASE_PY -m venv "$VENV"`。

缺合格解释器时用 uv 建独立 Python 3.12 环境。探测结果和表中默认路径均未找到 uv 时，经同意按系统选一条 [uv 官方安装命令](https://docs.astral.sh/uv/getting-started/installation/)，会下载并运行安装脚本。

- macOS 用 `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Windows x64 用 `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`

定位 `$UV` 先用探测结果，再查表中默认路径，必要时看安装提示。用绝对路径核验 `--version`，无需等待当前终端刷新 PATH。按系统运行下列命令，逐步检查退出码，失败先停。

```sh
"$UV" python install 3.12
"$UV" venv --python 3.12 "$VENV"
```

```powershell
& $UV python install 3.12
& $UV venv --python 3.12 "$VENV"
```

建好后，macOS 设 `PYTHON="$VENV/bin/python"`，Windows 设 `$PYTHON = Join-Path $VENV "Scripts\python.exe"`。按第 1 节复核版本、架构与虚拟环境身份。

### 分步安装预编译包

先装最新稳定的 Pillow 13.x，再装 pillow-heif。清华源不可用、校验失败或缺对应包时，只把该步的 `-i` 地址换为 `https://pypi.org/simple` 重试一次。保留证书校验。两源均无可用包时说明具体缺项，不写就绪记录。

**uv venv 默认无 pip**。这类环境直接用 uv 指定原虚拟环境解释器。其他专用环境若 `-m pip --version` 返回 `No module named pip` 也走此路径，缺 uv 按上文补齐。

```sh
"$UV" pip install --python "$PYTHON" --only-binary=:all: --upgrade "pillow==13.*" -i https://pypi.tuna.tsinghua.edu.cn/simple
"$UV" pip install --python "$PYTHON" --only-binary=:all: --upgrade pillow-heif -i https://pypi.tuna.tsinghua.edu.cn/simple
```

```powershell
& $UV pip install --python "$PYTHON" --only-binary=:all: --upgrade "pillow==13.*" -i https://pypi.tuna.tsinghua.edu.cn/simple
& $UV pip install --python "$PYTHON" --only-binary=:all: --upgrade pillow-heif -i https://pypi.tuna.tsinghua.edu.cn/simple
```

**已带 pip 的专用环境**直接用下面两步，无需另装 uv。

```sh
"$PYTHON" -m pip install --only-binary=:all: --upgrade "pillow==13.*" -i https://pypi.tuna.tsinghua.edu.cn/simple
"$PYTHON" -m pip install --only-binary=:all: --upgrade pillow-heif -i https://pypi.tuna.tsinghua.edu.cn/simple
```

```powershell
& $PYTHON -m pip install --only-binary=:all: --upgrade "pillow==13.*" -i https://pypi.tuna.tsinghua.edu.cn/simple
& $PYTHON -m pip install --only-binary=:all: --upgrade pillow-heif -i https://pypi.tuna.tsinghua.edu.cn/simple
```

### 补中文字体

重新快检。三款黑体、两款宋体只补 `required_fonts_missing` 中的缺项。先说明用途，获准后 macOS 运行 `"$PYTHON" -B "$SKILL_DIR/scripts/skill_tools.py" --install-fonts`，Windows 运行 `& $PYTHON -B "$SKILL_DIR\scripts\skill_tools.py" --install-fonts`。脚本先查清华镜像，再查 Adobe 官方 GitHub，按固定 SHA-256 核验后原子写入 `~/.config/social-graphics/fonts/`。如有 `failed`，保留成功项并说明缺项。

## 3. 验收与复用

用最终的 `$PYTHON` 重跑第 1 节。确认 Pillow 主版本为 13、pillow-heif 可导入，且 `ready=true`、`heic_ready=true`、`chinese_trial_ok=true`、`required_fonts_missing=[]`。首次用苹果原照另验真实解码。用同一解释器生成实稿预览，核对中文、标点、页眉与重点。

验通后原子写入 UTF-8 的 `~/.cache/social-graphics-tools/env-ready.json`，形如 `{"python":"虚拟环境解释器绝对路径","fonts_dir":"快检返回目录","tool":"本次工具名"}`。保留虚拟环境入口，不解析到系统 Python。有效记录不重复写。配置、字体、图库和累计数据留在 `~/.config/social-graphics/`。

## 4. 权限与交付

Codex 先在获准工作区读输入。下载、读取指定照片、写入用户环境或保存桌面受阻时，按宿主流程说明用途并只申请本步权限。已同意的范围不重复询问。新增费用、协议或提权单独说明。无法执行或交付时如实说明缺口与可访问位置。

临时输入、试绘和预览放 `~/.cache/hongshu-work/hongshu-social-graphics/`，不可写时用系统临时目录。成品另存交付目录。验收前保留输入和预览锁。

## 5. 按需验证本地插画

`--env-check` 的 `numpy` 只表示发现组件。本地作画前切到技能根目录，macOS 运行 `"$PYTHON" -B -c "import sys; sys.path.insert(0,'scripts'); import numpy, art; print(numpy.__version__)"`，Windows 在该命令前加 `&`。

缺组件且已获同意时，用第 2 节对应环境的单包命令，将 `pillow-heif` 换成 `numpy`，沿用预编译及换源规则。复核实际导入后按[刊物参考](journal.md)试绘。已装却无法导入先查环境和错误。拒绝安装或无法验通时保留基础排版，按刊物参考采用暖纸掀页。
