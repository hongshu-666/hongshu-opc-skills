# 环境体检、首次配齐与桌面浏览器连接

支持 Apple Silicon Mac 和 Windows x64。沿用 `env status --agent` 实测路径。命令以 macOS 为例，PowerShell 用 `& $PYTHON` 或 `& $NODE`。

## 1. 首次触发全量体检与换端轻量复验

- **`needs_agent_verify`** 同机换端只用本会话实测的 `$NODE` 和 `$PYTHON` 执行两步，无需重下模型或重算散列。凭证放 `$TMPDIR`／`%TEMP%`，通过后清理并续办原任务。
  ```sh
  "$NODE" "$SKILL_DIR/scripts/browser_collect.js" verify "<临时浏览器凭证.json>"
  "$PYTHON" "$SKILL_DIR/scripts/media_common.py" env mark-ready --browser-proof "<临时浏览器凭证.json>" --reuse-machine-asr --agent "<当前Agent>" --chrome "<实测chrome路径>" --node "$NODE"
  ```
- **`not_ready`、尚无记录，或连 Python／Node 都没装时**，走**第 0 层零依赖全量体检**——用当前 Agent 原生系统命令一次摸清：① 系统与芯片架构；② 目标保存目录可写性；③ 官方 Google Chrome；④ 专用 Chrome 能否启动与连接（或宿主内置桌面浏览器是否可用）；⑤ Node.js 22+（WorkBuddy 优先探测 `~/.workbuddy/binaries/node/versions/...` 或 `%USERPROFILE%\.workbuddy\binaries\node\versions\...`，并以当前会话实测版本与 `typeof WebSocket === 'function'` 为准）；⑥ Python（Mac 3.12+、Windows x64 3.12，避开系统占位程序）与 `Asia/Shanghai` 时区；⑦ `curl`（支持 `--fail-with-body`）、`ffmpeg`、`ffprobe`、`yt-dlp`；⑧ 本平台转写程序、主模型及配套模型。先查已登记实路径、标准目录与 PATH，已有合规组件直接复用。

首次全检照表逐项报已有／缺少，保留软件正式名称。第 6 项只列本平台程序。

| 需要准备的工具／组件 | 它是用来干嘛的 | 你的电脑当前状态 |
|---|---|---|
| 1. `Google Chrome` | 目前对主流 AI 智能体和插件兼容性最好的浏览器，用来稳定打开抖音、小红书、B站和公众号 | 已有 ／ 缺少 |
| 2. `Node.js`（22+） | 网页自动读取组件，帮 AI 自动翻页收齐博主作品清单、读取文章和获取视频地址 | 已有 ／ 缺少 |
| 3. `Python`（Mac 3.12+，Windows x64 3.12） | 本地脚本运行组件，驱动内容整理、校对校验与 Markdown 成稿保存 | 已有 ／ 缺少 |
| 4. `FFmpeg` | 音视频处理工具，负责从视频里提取声音、校验时长和核对画面字幕 | 已有 ／ 缺少 |
| 5. `yt-dlp` | 公开视频与字幕下载组件，用于获取 B 站等平台的公开视频和自带字幕 | 已有 ／ 缺少 |
| 6. `mlx-audio`（Mac）／`sherpa-onnx`（Windows） | 在电脑上离线转写，无需上传音频 | 已有 ／ 缺少 |
| 7. `Qwen3-ASR` 和配套模型 | Mac 识别及逐词对齐约 3.75 GB，Windows 识别及人声检测压缩包约 840 MB | 已有 ／ 缺少 |

有缺项时说明官方来源、常规安装位置、总下载量及系统确认提示，只引导「回复『确认』，一次配齐并完成测试」，获用户同意后安装，完成即续原任务。七项已有时直接验收。遇 GPU、端口或目录权限受阻，按宿主机制一次申请，当前会话禁止提权则说明并引导换窗口或授权目录。

### 转写升级

`asr_upgrade_required` 仅核对第 6、7 项及其运行依赖，说明缺项、来源和下载量，获准后配齐。保留旧环境、模型、历史任务与浏览器登录。运行第 4 节的 `env check --smoke` 命令生成新转写凭证，再用 `env mark-ready --reuse-machine-browser --asr-proof "<临时转写凭证.json>"` 登记，复查 `env status --agent <当前Agent>`。新端再按换端流程验证。

## 2. 标准环境安装规格（获准后执行，同会话实路径复检）

- **官方 Google Chrome**：始终提供大陆免翻墙官方页 `https://www.google.cn/chrome/`；获准后可代装——macOS 已有 Homebrew 用 `brew install --cask google-chrome`（无 Homebrew 时可直接从官网下 `.dmg` 拖入“应用程序”，或提前说明装 Homebrew 需管理员密码），Windows 用 `winget install --id Google.Chrome -e`。
- **Node.js 22+**：已有实测通过的 WorkBuddy 内置 Node 直接复用其绝对路径；否则 macOS 用 `brew install node`，Windows 用 `winget install --id OpenJS.NodeJS.LTS -e`（装完直接定位 `%ProgramFiles%\nodejs\node.exe`，不依赖未刷新 `PATH`）。
- **目录分层与环境变量**：全新安装或升级时，本地转写环境放 `~/.cache/hongshu-shared/runtimes/<后端>`，模型放 `~/.cache/hongshu-shared/models/`，共享转写凭证写 `~/.cache/hongshu-shared/state/asr-ready.json`，本技能私有浏览器与工具记录写 `~/.cache/hongshu-shared/state/hongshu-content-collect.json`（根目录写 `PROTECTED.txt` 保护，勿按普通缓存清理或移动虚拟环境）。老环境已有 `~/.cache/reach-tools/` 与 `~/.cache/reach-models/` 时自动原地复用、零重下。过程缓存统一放 `~/.cache/hongshu-work/hongshu-content-collect/`（空闲可整目录清理，禁放公共资产、凭证或交付成稿）。单独建虚拟环境，安装慢可用 `-i https://pypi.tuna.tsinghua.edu.cn/simple`。支持 `HONGSHU_ASR_PYTHON`、`HONGSHU_ASR_MODEL` 和本平台的 `HONGSHU_ALIGNER_MODEL`（目录）或 `HONGSHU_VAD_MODEL`（文件）指定已核实的本地路径（向后兼容旧 `REACH_*`）。
- **Apple Silicon Mac** 用 Python 3.12+ 和 FFmpeg（如 `brew install python@3.12 ffmpeg`）。在 `mlx-audio` 环境装 `mlx-audio==0.6.10 yt-dlp`。用 huggingface_hub 按下列 revision 下载两套各 9 个文件（权重及索引、合词表、词表、配置、生成配置、预处理配置、分词配置、聊天模板），慢可设 `HF_ENDPOINT=https://hf-mirror.com`。完整检查核验权重大小和 SHA-256。
  - `mlx-community/Qwen3-ASR-1.7B-8bit` 固定 `a8379a2e2f9e313c9292cdf1af4055ab56d50d55`，落到 `qwen3-asr-1.7b-8bit`（权重 2463307541 字节）。
  - `mlx-community/Qwen3-ForcedAligner-0.6B-8bit` 固定 `0e1a68e91d815300c7c9754b2a7639378b23db15`，落到 `qwen3-forced-aligner-0.6b-8bit`（权重 1271924386 字节）。
- **Windows x64** 用 Python 3.12 与 FFmpeg（`winget install --id Python.Python.3.12 -e` 和 `winget install --id Gyan.FFmpeg -e`）。在 `sherpa-onnx` 环境装 `sherpa-onnx==2.0.4 sherpa-onnx-core==2.0.4 numpy huggingface_hub yt-dlp tzdata`，主脚本也用该环境的 `Scripts\python.exe`。从 `https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/` 下载以下两个文件，国内可用可信同字节镜像，均先用 `Get-FileHash -Algorithm SHA256` 核验，不符即停止。
  - `sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25.tar.bz2`，`393f8a14e2f5fb96746aaab342997a40641001fbd5bf9592a080a8329178ee96`，解压至 `qwen3-asr-0.6b-int8`，三份 ONNX 和 `tokenizer/` 直接在该目录下。
  - `silero_vad.onnx`，`9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6`，放入 `silero-vad/`。
- **可选声纹（不纳入首次必装）**：`~/.cache/hongshu-shared/runtimes/pyannote-community-1` 与 `~/.cache/hongshu-shared/models/pyannote-community-1`（原地兼容旧 `~/.cache/reach-tools/pyannote-community-1` 与 `~/.cache/reach-models/pyannote-community-1`，支持 `HONGSHU_DIARIZATION_PYTHON`/`HONGSHU_DIARIZATION_MODEL` 及旧 `REACH_*`）为多人声纹选配项；未配不影响单人转写或多人问答语义分段交付。

## 3. 桌面浏览器（统一入口、三态探测与独立持久配置）

首次配置时用 `media_common.py env browser-launcher --chrome "<实测 Chrome 路径>"` 生成启动器，获准后加 `--launch --node "$NODE"` 启动。启动器放应用数据目录，保留独立资料目录、安全保护与静音。

就绪后按 SKILL.md 的 `ready` 行执行。手动启动给启动器链接，端口冲突核实专用实例，登录／验证留前台页。

## 4. 两项最小实跑验收与写入就绪记录（两项全过才标就绪）

同一会话检验浏览器读写和中文短音频，两项通过才登记。凭证放系统临时目录。若本机已由同系技能完成转写验收（存在有效 `~/.cache/hongshu-shared/state/asr-ready.json`），浏览器验收后可直接用 `--reuse-machine-asr` 复用，无需重下或重跑短音频。若使用宿主桌面浏览器，需要同等证明 `channel:"host-browser"`、`status:"verified"`、`browser_connected`、`page_read_ok`、`file_write_ok`、`url_checked`、`page_title`。

```sh
"$NODE" "$SKILL_DIR/scripts/browser_collect.js" verify "<临时浏览器凭证.json>"
"$PYTHON" "$SKILL_DIR/scripts/media_common.py" env check --output-dir "<过程缓存或临时测试目录>" --smoke --asr-proof "<临时转写凭证.json>"
"$PYTHON" "$SKILL_DIR/scripts/media_common.py" env mark-ready --browser-proof "<临时浏览器凭证.json>" --asr-proof "<临时转写凭证.json>" --agent "<当前Agent>" --chrome "<实测chrome路径>" --node "$NODE"
```
