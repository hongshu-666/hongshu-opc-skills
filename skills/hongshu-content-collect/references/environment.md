# 环境体检、首次配齐与桌面浏览器连接

只用白话向用户说明，七项表格左列用正式软件名，隐藏内部状态、路径与端口。支持 Apple Silicon Mac 和 Windows x64，复用 `env status --agent` 返回的实测 Python、Node 与模型。命令示例为 macOS 写法，PowerShell 调用用 `& $PYTHON` 或 `& $NODE`。

## 1. 首次触发全量体检与换端轻量复验

- **`needs_agent_verify`（同机换新 Agent）**：复用本机已装工具与模型，不重下模型也不重跑大模型散列；仅用当前会话实测 `$NODE` / `$PYTHON` 跑以下两步（凭证放 `$TMPDIR`／`%TEMP%`，通过后清理并继续原任务）：
  ```sh
  "$NODE" "$SKILL_DIR/scripts/browser_collect.js" verify "<临时浏览器凭证.json>"
  "$PYTHON" "$SKILL_DIR/scripts/media_common.py" env mark-ready --browser-proof "<临时浏览器凭证.json>" --reuse-machine-asr --agent "<当前Agent>" --chrome "<实测chrome路径>" --node "$NODE"
  ```
- **`not_ready`、尚无记录，或连 Python／Node 都没装时**，走**第 0 层零依赖全量体检**——用当前 Agent 原生系统命令一次摸清：① 系统与芯片架构；② 目标保存目录可写性；③ 官方 Google Chrome；④ 专用 Chrome 能否启动与连接（或宿主内置桌面浏览器是否可用）；⑤ Node.js 22+（WorkBuddy 优先探测 `~/.workbuddy/binaries/node/versions/...` 或 `%USERPROFILE%\.workbuddy\binaries\node\versions\...`，并以当前会话实测版本与 `typeof WebSocket === 'function'` 为准）；⑥ Python（macOS 3.11+，避开系统 3.9 开发者工具弹窗；Windows 固定 **x64 Python 3.12** 以匹配 `ctranslate2==4.6.0` 官方轮子，避开微软商店空壳 `python3.exe`）及 `Asia/Shanghai` 时区；⑦ `curl`（含 `--fail-with-body`）、`ffmpeg`、`ffprobe`、`yt-dlp`（先查 `~/.local/bin`、`~/.cache/reach-tools/*/bin`、`/opt/homebrew/bin` 与 `PATH`）；⑧ 完整 `large-v3-turbo` 本地 ASR 运行时（**macOS 必须先查 `~/.local/bin/mlx_whisper`、`~/.cache/reach-tools/mlx-whisper/bin/mlx_whisper`、`/opt/homebrew/bin/mlx_whisper` 与 `PATH`，已存在可用的直接复用，切勿因不在 `reach-tools` 目录下或不在当前 `python3` 里而误判缺失或重复安装**）与模型权重。

首次采集或安装核查未就绪时，原样用七项表，逐项标已有／缺少。第 6 项只列本平台的转写软件。

| 需要准备的工具／组件 | 它是用来干嘛的 | 你的电脑当前状态 |
|---|---|---|
| 1. `Google Chrome` | 目前对主流 AI 智能体和插件兼容性最好的浏览器，用来稳定打开抖音、小红书、B站、知乎和公众号 | 已有 ／ 缺少 |
| 2. `Node.js`（22+） | 网页自动读取组件，帮 AI 自动翻页收齐博主作品清单、读取文章和获取视频地址 | 已有 ／ 缺少 |
| 3. `Python`（3.11+，Windows 为 3.12） | 本地脚本运行组件，驱动内容整理、校对校验与 Markdown 成稿保存 | 已有 ／ 缺少 |
| 4. `FFmpeg` | 音视频处理工具，负责从视频里提取声音、校验时长和核对画面字幕 | 已有 ／ 缺少 |
| 5. `yt-dlp` | 公开视频与字幕下载组件，用于获取 B 站等平台的公开视频和自带字幕 | 已有 ／ 缺少 |
| 6. `mlx-whisper`（Mac）／`faster-whisper`（Windows） | 本地语音转文字程序，在你电脑离线把视频口播转成中文逐字稿（不花接口费、不上传隐私） | 已有 ／ 缺少 |
| 7. `whisper-large-v3-turbo`（约 1.6 GB） | 离线中文语音包，配合上面的转文字程序高准确度识别中文口播 | 已有 ／ 缺少 |

有缺项时说明官方来源、常规安装位置、总下载量及系统确认提示，只引导「回复『确认』，一次配齐并完成测试」，获用户同意后安装，完成即续原任务。七项已有时直接验收。遇 GPU、端口或目录权限受阻，按宿主机制一次申请，当前会话禁止提权则说明并引导换窗口或授权目录。

## 2. 标准环境安装规格（获准后执行，同会话实路径复检）

- **官方 Google Chrome**：始终提供大陆免翻墙官方页 `https://www.google.cn/chrome/`；获准后可代装——macOS 已有 Homebrew 用 `brew install --cask google-chrome`（无 Homebrew 时可直接从官网下 `.dmg` 拖入“应用程序”，或提前说明装 Homebrew 需管理员密码），Windows 用 `winget install --id Google.Chrome -e`。
- **Node.js 22+**：已有实测通过的 WorkBuddy 内置 Node 直接复用其绝对路径；否则 macOS 用 `brew install node`，Windows 用 `winget install --id OpenJS.NodeJS.LTS -e`（装完直接定位 `%ProgramFiles%\nodejs\node.exe`，不依赖未刷新 `PATH`）。
- **Apple Silicon Mac（Python + 工具 + 完整 `mlx-whisper`）**：
  - 安装 `python@3.12` 与 `ffmpeg`（`brew install python@3.12 ffmpeg`）；
  - 若 `~/.local/bin/mlx_whisper` 或 `PATH` 尚无可用转写程序，建独立虚拟环境 `~/.cache/reach-tools/mlx-whisper` 安装 `mlx-whisper` 与 `yt-dlp`（避开 Homebrew PEP 668；慢则加 `-i https://pypi.tuna.tsinghua.edu.cn/simple`）；已有可用程序直接复用；
  - 下载 `mlx-community/whisper-large-v3-turbo`（约 1.6 GB）至 `~/.cache/reach-models/whisper-large-v3-turbo`（网络受限设 `HF_ENDPOINT=https://hf-mirror.com`）。
- **Windows x64（固定 Python 3.12 + 工具 + 完整 `faster-whisper` + `tzdata`）**：
  - 安装 **x64 Python 3.12**（`winget install --id Python.Python.3.12 -e`）与 `Gyan.FFmpeg`（`winget install --id Gyan.FFmpeg -e`），装完直接定位实际 `python.exe`、`ffmpeg.exe` 与 `ffprobe.exe` 绝对路径；
  - 建独立虚拟环境 `%USERPROFILE%\.cache\reach-tools\faster-whisper`，安装 `faster-whisper==1.2.1 ctranslate2==4.6.0 huggingface_hub yt-dlp tzdata`（慢则加清华源）；**主脚本 `$PYTHON` 统一使用该环境的 `python.exe`**，并在当前会话实测 `ZoneInfo("Asia/Shanghai")` 加载通过；
  - 下载 `mobiuslabsgmbh/faster-whisper-large-v3-turbo`（固定 revision `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf`，约 1.6 GB，校验大小与 SHA-256）至 `%USERPROFILE%\.cache\reach-models\faster-whisper-large-v3-turbo`（网络受限设 `HF_ENDPOINT=https://hf-mirror.com`）。
- **可选声纹（不纳入首次必装）**：`~/.cache/reach-tools/pyannote-community-1` 与 `~/.cache/reach-models/pyannote-community-1` 为多人声纹选配项；未配不影响单人转写或多人问答语义分段交付。

## 3. 桌面浏览器（统一入口、三态探测与独立持久配置）

抖音、小红书用专用 Chrome，抖音短链由 `browser_collect.js` 转成桌面链接，WorkBuddy 禁内置浏览器打开抖音。首次配置用 `media_common.py env browser-launcher --chrome "<实测 Chrome 路径>"` 生成启动器，获准配置后带 `--launch --node "$NODE"` 启动。沿用独立资料目录、安全保护与静音，启动器放应用数据目录。

已就绪任务按 SKILL.md 只探测一次，`needs_launch` 直接调用一次 `env browser-launcher --launch --node "$NODE"`，`connected` 即开始采集。手动启动时直接给启动器链接，权限受阻时按宿主机制处理，端口冲突需核实专用实例。登录／验证时留前台页，完成后带 `--tab` 续跑。完结关任务页，专用窗口可续用。

## 4. 两项最小实跑验收与写入就绪记录（两项全过才标就绪）

同一会话检验浏览器读写和中文短音频，两项通过才登记。凭证放系统临时目录。若使用宿主桌面浏览器，需要同等证明 `channel:"host-browser"`、`status:"verified"`、`browser_connected`、`page_read_ok`、`file_write_ok`、`url_checked`、`page_title`。

```sh
"$NODE" "$SKILL_DIR/scripts/browser_collect.js" verify "<临时浏览器凭证.json>"
"$PYTHON" "$SKILL_DIR/scripts/media_common.py" env check --output-dir "<过程缓存或临时测试目录>" --smoke --asr-proof "<临时转写凭证.json>"
"$PYTHON" "$SKILL_DIR/scripts/media_common.py" env mark-ready --browser-proof "<临时浏览器凭证.json>" --asr-proof "<临时转写凭证.json>" --agent "<当前Agent>" --chrome "<实测chrome路径>" --node "$NODE"
```
