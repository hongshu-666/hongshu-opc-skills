# 环境体检、首次字体配齐与跨工具交付

面向用户全程只说**日常白话**（禁抛 `Pillow`、`pillow-heif`、`PEP 668`、`venv`、`~/.config/...`、`~/.cache/...`、`env-ready.json`、`依赖`、`就绪记录` 等术语与路径）。覆盖 **macOS / Windows x64 / Linux**，**不依赖 Chrome 或任何浏览器**；首次验通的 `$PYTHON` 与字体后续复用。
命令口径：macOS/Linux `"$PYTHON" "$SKILL_DIR/scripts/render.py" ...`；Windows PowerShell（先设 `$env:PYTHONUTF8 = "1"`）`& $PYTHON "$SKILL_DIR\scripts\render.py" ...`。

## 1. 裸机只读体检与白话《环境准备清单》

先查 `~/.cache/social-graphics-tools/env-ready.json`（Win：`$env:USERPROFILE\.cache\social-graphics-tools\env-ready.json`），记录有效且 `--env-check` 验通即放行；否则按全新裸机探测：
- **第 0 步：找真实 Python 3（≥ 3.10，零弹窗/零空壳）**：
  - **macOS**：`~/.cache/social-graphics-tools/venv/bin/python` → `/Library/Frameworks/Python.framework/Versions/3.*/bin/python3` → `/opt/homebrew/bin/python3` → `/usr/local/bin/python3` → `~/.local/share/uv/python/*/bin/python3`；**仅 `xcode-select -p >/dev/null 2>&1` 为 0 时**才测 `/usr/bin/python3`（防弹 Xcode 框）。
  - **Windows（PowerShell）**：`$env:USERPROFILE\.cache\social-graphics-tools\venv\Scripts\python.exe` → `$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe` → `C:\Program Files\Python3*\python.exe` → `$env:APPDATA\uv\python\*\python.exe` → `py -3 -c "import sys; print(sys.executable)"`；**严禁采用含 `\WindowsApps\` 的微软商店空壳**。
  - 候选均须实测 `sys.version_info >= (3, 10)`。整机无可用 Python 3 时直记缺引擎，不强跑 `--env-check`；Win/Linux 顺手只读核查 `$env:USERPROFILE\.config\social-graphics\fonts\`（Linux 为 `~/.config/social-graphics/fonts/`），把缺字体合并进下方清单。
- **第 1 步：引擎与字重自检**：有 Python 3 时跑 `--env-check`，一次校验引擎、5 款共用必需字重（3 黑 + 2 宋）及内存试排中文。新建 venv 一并装 `pillow pillow-heif`；已有引擎仅缺苹果原照插件时，非 `.heic` 直接放行，收 `.heic` 再补装。

**确有缺项时，先给下方白话《环境准备清单》一次说明缺项、用途与下载量并请用户同意（禁静默安装），配齐验通后再收稿**：

| 分类 | 准备项 | 用途 | 触发时机 |
|---|---|---|---|
| **必装 1** | 制图运行引擎（含基础运行环境） | 自动排版、裁图并导出高清图（新配自带苹果原照读取） | 缺基础环境/引擎时安装；收 `.heic` 再按需补插件 |
| **必装 2** | 六种版式共用中文字体 | 中文粗细层次（Mac 自带；Win/Linux 免费下思源黑 3 + 宋 2 约 47 MB） | 首次试排缺字重时一次配齐，后续切版式免再下 |
| **必装 3** | 成品输出能力 | 交付成品图与 `发布文案.txt` | 按第 4 节当前工具自动适配 |
| **选配 1** | AI 生图工具 | 仅「刊物 AI 叙事插画」「缺照 AI 封面图」「扩图」或「图解独立插画」用到 | 真正用到时再核验，首次不用装 |

## 2. 获准后标准一键安装

1. **Python 3 + 独立虚拟环境（避 PEP 668 与商店空壳）**：
   - **macOS 裸机无 Python 3**（优先官方轻量 `uv`，免 Homebrew/零 Xcode 弹窗）：
     1. `curl -LsSf https://astral.sh/uv/install.sh | sh`
     2. `"$HOME/.local/bin/uv" venv --python 3.12 "$HOME/.cache/social-graphics-tools/venv"`
     3. `"$HOME/.local/bin/uv" pip install --python "$HOME/.cache/social-graphics-tools/venv/bin/python" pillow pillow-heif -i https://pypi.tuna.tsinghua.edu.cn/simple`
     （网络不便退选已有 `brew install python@3.12` 或官网包，再 `-m venv` + `-m pip install pillow pillow-heif`。）
   - **Windows 裸机无 Python 3（PowerShell）**：
     - 首选 `winget`：`winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements`；勿靠未刷新 `PATH` 敲 `python`：
       1. `$PY = if (Test-Path "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe") { "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" } else { "C:\Program Files\Python312\python.exe" }`
       2. `& "$PY" -m venv "$env:USERPROFILE\.cache\social-graphics-tools\venv"`
       3. `& "$env:USERPROFILE\.cache\social-graphics-tools\venv\Scripts\python.exe" -m pip install pillow pillow-heif -i https://pypi.tuna.tsinghua.edu.cn/simple`
     - 缺 `winget`/源异常改官方 `uv`（`-ExecutionPolicy ByPass` 仅作用于该次进程）：
       1. `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
       2. `& "$env:USERPROFILE\.local\bin\uv.exe" venv --python 3.12 "$env:USERPROFILE\.cache\social-graphics-tools\venv"`
       3. `& "$env:USERPROFILE\.local\bin\uv.exe" pip install --python "$env:USERPROFILE\.cache\social-graphics-tools\venv\Scripts\python.exe" pillow pillow-heif -i https://pypi.tuna.tsinghua.edu.cn/simple`
   - 已有真实 Python 3 仅缺组件：直接建 `~/.cache/social-graphics-tools/venv`（Win：`$env:USERPROFILE\.cache\social-graphics-tools\venv`）装 `pillow pillow-heif`，后续 `$PYTHON` 固定指向该虚拟环境绝对路径。
2. **中文字体（SIL OFL 1.1 免费商用、免管理员）**：
   - **macOS**：自带 `PingFang.ttc` + `Songti.ttc`，免下载。
   - **Win / Linux**（或 `required_fonts_missing` 非空）：下至 `~/.config/social-graphics/fonts/`（Win：`$env:USERPROFILE\.config\social-graphics\fonts\`）并**逐个核对下表 SHA-256**：
     - macOS/Linux：`curl -fsSL --create-dirs "<直链>" -o "<目标>"` + `shasum -a 256`（Linux `sha256sum`）；
     - Win：`curl.exe -fsSL --create-dirs "<直链>" -o "$env:USERPROFILE\.config\social-graphics\fonts\<文件名>"` + `(Get-FileHash "<目标>" -Algorithm SHA256).Hash.ToLower()`（无 `curl.exe` 用 `$PYTHON` 下载校验）。
   - **清华镜像直链公式（大陆直连）**：黑体 `https://mirrors.tuna.tsinghua.edu.cn/adobe-fonts/source-han-sans/SubsetOTF/CN/<文件名>`；宋体 `https://mirrors.tuna.tsinghua.edu.cn/adobe-fonts/source-han-serif/SubsetOTF/CN/<文件名>`。
   - **GitHub 备源**：`https://raw.githubusercontent.com/adobe-fonts/{source-han-sans,source-han-serif}/release/SubsetOTF/CN/<文件名>`。

| 文件名 | 版式 | 版本 | 字节 | SHA-256 校验值 |
|---|---|---|---:|---|
| `SourceHanSansCN-Regular.otf` | 全部 | 2.005 | 8429224 | `e2bc8a2e7f37474b774fff8db758681ece40bb6947a90d571bce9dd60671a8e4` |
| `SourceHanSansCN-Medium.otf` | 全部 | 2.005 | 8406556 | `a94e558a2fe972bee4f46bce0843abff37063fd68c33f1e7d9058f6f09432b01` |
| `SourceHanSansCN-Bold.otf` | 全部 | 2.005 | 8569308 | `62383707c086a32f3afd5e293f34c7eff64c7fea31f579fdc6cbe34d920519a6` |
| `SourceHanSerifCN-Regular.otf` | 长文/刊物 | 2.003 | 11626108 | `3754ea669c530e2473354f8f6d9f79680a44d7e26ec7d00eeabee4a7e0753c5d` |
| `SourceHanSerifCN-Bold.otf` | 长文/刊物 | 2.003 | 12094680 | `4ee555ae58b3d22f6a95c2c494f2c36b7cccfc1d2224635f6461a03756f0e3c1` |

## 3. 验收与写入就绪记录

安装后跑 `--env-check`，确认 `ready=true`、`chinese_trial_ok=true`、`required_fonts_missing=[]` 后写入 `~/.cache/social-graphics-tools/env-ready.json`（Win：`$env:USERPROFILE\.cache\social-graphics-tools\env-ready.json`）：`{"python": "<绝对路径>", "fonts_dir": "<字体目录>", "tool": "<工具名>"}`，立即开工。

## 4. 跨工具与沙箱交付

- **可写本地**：默认存桌面（或 `personal.json` 的 `output_dir`），交付 PNG、`总览.png` 与 `发布文案.txt`。
- **桌面沙箱拦截**：先申请权限；若仅能写工作区或云端容器，交付可下载 PNG 与 `发布文案.txt`，**未写桌面绝不宣称“已保存到桌面”**。
- **纯聊天框无 Python**：白话说明不支持本地画图，建议换支持代码执行的桌面或云端工具。
