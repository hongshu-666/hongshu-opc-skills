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
| **必装 2** | 五种版式共用中文字体 | 中文粗细层次（Mac 自带；Win/Linux 免费下思源黑 3 + 宋 2 约 47 MB） | 首次试排缺字重时一次配齐，后续切版式免再下 |
| **必装 3** | 成品输出能力 | 交付成品图与 `发布文案.txt` | 按第 4 节当前工具自动适配 |
| **选配 1** | AI 生图工具 | 仅「刊物 AI 叙事插画」「缺照 AI 生成 1 张长文封面图」「扩图」用到 | 真正用到时再核验，首次不用装 |
| **选配 2** | 本地插画绘图组件（四画风本地代码作画） | 仅在没有原生 AI 生图或调用失败后，用本地脚本画刊物封面插画时用到（约十几 MB） | 不提前装：仅首次裸机且明确无原生 AI 生图时，在首次清单里按下方 A/B 两选一；其余情况真正进入代码作画时按第 5 节询问一次；拒绝或失败回退暖纸掀页封面 |

**首次裸机建 venv 且明确宿主没有原生 AI 生图能力：一次白话授权、技术分两步执行**。在首次白话《环境准备清单》里明确给出两个选项，请用户一次选定：**A（推荐）一次装好排版与本地插画功能**，或 **B 仅装基础排版**。选 A 时，技术上先装并验通基础排版（`--env-check` 的 `ready: true` 并写入就绪记录），再单独装第 5 节的可选预编译本地插画绘图组件；组件装不上、无网络或无兼容预编译包时，一次白话说明并跳过，**不影响已验通的基础排版**。宿主有原生 AI 生图能力、生图能力未知、或已有 0.19 旧环境的用户，都不提前装本地插画绘图组件，也不在首次清单里就它发起安装询问；仅真正进入代码作画时按第 5 节先真实导入自检，再按需询问一次。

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
   - 基础排版 `ready: true` 并写入就绪记录后，若用户已在首次清单选择 A（一次装好排版与本地插画功能），再按第 5 节单独装可选预编译本地插画绘图组件；失败跳过，不影响已验通的基础排版。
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

长文正文与灰旁白用黑体 Regular，封面与暖沙用 Medium，无底色加粗用苹方 Semibold 或本地黑体 Bold，独立标题与对话用宋体 Bold。缺 Medium、粗体等按预检警告检查实际字重，不用描边模拟。

## 3. 验收与写入就绪记录

安装后跑 `--env-check`，确认 `ready=true`、`chinese_trial_ok=true`、`required_fonts_missing=[]` 后写入 `~/.cache/social-graphics-tools/env-ready.json`（Win：`$env:USERPROFILE\.cache\social-graphics-tools\env-ready.json`）：`{"python": "<绝对路径>", "fonts_dir": "<字体目录>", "tool": "<工具名>"}`，立即开工。

`--env-check` 的 `numpy` 字段只对可选组件做轻量 `find_spec` 探测、不导入 `numpy`，不参与 `ready`；`numpy: true` 也不等于能成功导入，进入代码作画前仍须按第 5 节跑真实导入自检。

## 4. 跨工具与沙箱交付

- **可写本地**：默认存桌面（或 `personal.json` 的 `output_dir`），交付 PNG、`总览.png` 与 `发布文案.txt`。
- **桌面沙箱拦截**：先申请权限；若仅能写工作区或云端容器，交付可下载 PNG 与 `发布文案.txt`，**未写桌面绝不宣称“已保存到桌面”**。
- **纯聊天框无 Python**：白话说明不支持本地画图，建议换支持代码执行的桌面或云端工具。

## 5. 可选组件：本地插画绘图组件（四画风本地代码作画）

- `scripts/render.py` 启动与 `--env-check` **绝不导入 `numpy`**，也不得因缺它影响 `ready`；`--env-check` 只新增可选探测字段 `numpy: true/false`（只是 `find_spec`，不代表能导入），不影响非刊物四种版式、已有图片封面或原生 AI 生图路径。
- **什么时候装**：只在**真正进入无原生 AI 生图/调用失败后的四画风本地代码作画**（`scripts/art/draw.py`）时才处理，绝不因普通排版提前装。有原生 AI 生图能力、生图能力未知、或已有 0.19 旧环境的用户，提前不装，真正用到才按需白话询问一次；首次裸机建 venv 且明确无原生 AI 生图的用户，按第 1 节两个选项一次授权（选 A：基础排版验通后，再单独装本组件）。
- **先跑真实导入自检**（在确定进入代码作画、读取 `art-*.md` 与编写场景脚本之前；用当前已验通的同一个 `$PYTHON`，同批可复用结果）：
  - macOS/Linux：`"$PYTHON" -B -c "import numpy as np; assert np.arange(3).sum() == 3"`
  - Windows PowerShell：`& "$PYTHON" -B -c "import numpy as np; assert np.arange(3).sum() == 3"`
  - 退出码 0 → 可继续作画；提示找不到 `numpy`（未安装）→ 按下方三阶安装或回退；**已安装但导入失败**（`ImportError` / `OSError` / 动态库异常等）→ 明确告诉用户“本地插画绘图组件已安装但加载失败”（不是没装），**不反复索要安装、不循环重装**，一次说明后按约定回退暖纸掀页封面。
  - `draw.py` 同口径：缺组件输出 `{"ok": false, "error_code": "missing_numpy", "error": "..."}`；已装但导入失败输出 `error_code: "numpy_import_failed"`；均非零退出、无裸 Traceback。按错误码分流：`missing_numpy` 才走安装/回退，`numpy_import_failed` 明确报错、不反复索装。
- **安装前先用一句白话说明用途与大小（约十几 MB），征得用户同意**（不得静默安装；同一用户不要反复询问）。安装只使用已验通的同一个 `$PYTHON` 解释器，优先预编译 wheel，**拒绝现场源码编译**（不装编译工具链、不省略 `--only-binary=:all:`），**不删除、不重建既有正常虚拟环境**。按以下三阶顺序尝试（前一阶不可用才进下一阶，不裸敲 `pip`；每阶失败如实说明，不无限重试）：
  1. **已装 `uv`（优先）**：优先用装好的 `uv`，包括首次安装后当前终端 `PATH` 未刷新时的绝对路径 `~/.local/bin/uv` / `$env:USERPROFILE\.local\bin\uv.exe`：
     - macOS/Linux：`UV="$HOME/.local/bin/uv"`（`uv` 已在 `PATH` 时可 `UV=uv`），再执行
       ```bash
       "$UV" pip install --python "$PYTHON" --only-binary=:all: numpy -i https://pypi.tuna.tsinghua.edu.cn/simple
       ```
     - Windows PowerShell：
       ```powershell
       $UV = "$env:USERPROFILE\.local\bin\uv.exe"
       & "$UV" pip install --python "$PYTHON" --only-binary=:all: numpy -i https://pypi.tuna.tsinghua.edu.cn/simple
       ```
     - `uv venv` 新建的虚拟环境**默认没有 `pip` 模块**（`"$PYTHON" -m pip --version` 会报 `No module named pip`）：这类环境正应走本阶 `uv pip install --python "$PYTHON"`，不要去修 pip，更不要删掉重建 venv。
  2. **没有 `uv`（或 `uv` 不可用）**：先测 `"$PYTHON" -m pip --version`（Win：`& "$PYTHON" -m pip --version`），**退出码为 0 才继续**用同一个解释器装：
     - macOS/Linux：`"$PYTHON" -m pip install --only-binary=:all: numpy -i https://pypi.tuna.tsinghua.edu.cn/simple`
     - Windows PowerShell：`& "$PYTHON" -m pip install --only-binary=:all: numpy -i https://pypi.tuna.tsinghua.edu.cn/simple`
     - `-m pip --version` 失败（如该 venv 本来就没有 pip）时不要硬敲 pip，直接进入第 3 阶。
     - 镜像超时/连不上可把 `-i https://pypi.tuna.tsinghua.edu.cn/simple` 换成官方 `-i https://pypi.org/simple` 重试一次；主路径保持清华镜像，重试与结果如实记录。
  3. **都不可用，或没有兼容的预编译 wheel**：**不现场编译**、**不删除/重建既有正常虚拟环境**；用一句白话说明“这台电脑暂时装不上本地插画绘图组件”，一次说明后按约定回退到 `"cover_origin": "folio", "cover_style": "folio"` 暖纸掀页封面，**禁止循环重试或反复索取安装**。
- **装好后的验收**：先重跑真实导入自检命令（退出码 0），再跑 `--env-check` 确认 `numpy: true` 且 `ready` 仍为 `true`，然后才作画：`"$PYTHON" scripts/art/draw.py --scene <场景.py> --out-art <底图.png>`。用户拒绝、安装失败、无网络或无兼容预编译包时，一次白话说明后按约定回退暖纸掀页封面，不反复索取安装、不循环重试。
- 四画风脚本只在 75 秒硬超时子进程中运行，仅允许导入 `math`/`numpy`/`art` 并拦截文件 IO/网络/反射；仍需 Pillow 与基础字体；Windows/Linux 与 macOS 等价适用，无需 Chrome 或浏览器。
