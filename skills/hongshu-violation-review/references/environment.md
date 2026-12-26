# 本地音视频环境

Apple Silicon Mac 和 Windows x64。下列子命令接在 SKILL.md 入口后。无 Python 先用系统工具核对架构、已有安装路径、目标目录权限及四项组件。Windows 排除商店占位程序，PowerShell 用 & 调用带引号的实测路径。

| 组件 | 用途 | 本机 |
|---|---|---|
| Python | 运行时间和字数工具 | 已有／缺少 |
| FFmpeg 和 ffprobe | 读取时长、提取声音与画面 | 已有／缺少 |
| mlx-audio 或 sherpa-onnx | 本机离线转文字 | 已有／缺少 |
| Qwen3-ASR 和配套模型 | 识别中文并定位时间 | 已有／缺少 |

只展示当前系统适用的名称和核实后的状态。说明来源、位置、预计下载量与系统授权提示。缺项只请回复「确认」一次配齐，已有项直接复用。全部已有就执行验收。权限受阻按宿主流程申请，尤其 macOS 沙盒限制 GPU 或目录访问时，勿误判硬件缺失、重装或重下。禁止提权时说明限制及所需授权。

## 分层、兼容与安装规格

- **受保护公共资产** `~/.cache/hongshu-shared/`：含 `models/<id>/`、`runtimes/<id>/`、`state/`（`asr-ready.json`、`hongshu-violation-review.json`，原子写入），根目录写 `PROTECTED.txt`（标明受保护公共资产，清理过程缓存请清 `~/.cache/hongshu-work/`）。
- **过程缓存** `~/.cache/hongshu-work/hongshu-violation-review/`：仅放临时音频切片、抽帧和转写中间产物，空闲可全删，不可写时回退系统临时目录；禁放公共资产、凭证、登录态、交付成稿及并发锁（并发锁优先系统临时目录、兜底 `hongshu-shared/state/`）。
- **探测顺序**：`HONGSHU_*`（兼容 `REACH_*`：`HONGSHU_ASR_PYTHON`/`REACH_ASR_PYTHON`、`HONGSHU_ASR_MODEL`/`REACH_ASR_MODEL`、`HONGSHU_ALIGNER_MODEL`/`REACH_ALIGNER_MODEL` 或 `HONGSHU_VAD_MODEL`/`REACH_VAD_MODEL`）→ 已核验凭证实路径（`hongshu-shared/state/`、旧 `violation-review/env-ready.json`、旧 `reach-tools/env-ready.json`）→ `~/.cache/hongshu-shared/` → 旧 `~/.cache/reach-models/` 与 `~/.cache/reach-tools/`。新装／升级落 `~/.cache/hongshu-shared/`，严禁自动 `mv` 既有虚拟环境或强建软链；旧目录只读不删改。

先核实已有路径，禁止更改、升级或删除既有共享环境。缺少时经确认在 `~/.cache/hongshu-shared/` 下建目录、独立虚拟环境（`Python -m venv`）并写 `PROTECTED.txt`，包用环境内 `Python -m pip install` 安装（可加 `-i https://pypi.tuna.tsinghua.edu.cn/simple`）。路径含空格须加引号。

- **Apple Silicon Mac**：Python 3.12+ 与 FFmpeg（如 `brew install python@3.12 ffmpeg`）。在 `runtimes/mlx-audio` 装 `mlx-audio==0.6.10`。用 huggingface_hub 按下列 revision 下载两套各 9 个文件（慢可设 `HF_ENDPOINT=https://hf-mirror.com`），完整检查核验权重大小和 SHA-256：
  - `mlx-community/Qwen3-ASR-1.7B-8bit` 固定 `a8379a2e2f9e313c9292cdf1af4055ab56d50d55`，落 `models/qwen3-asr-1.7b-8bit`（2463307541 字节，SHA-256 `bf304b009cc7eca79283056f787b44c952d24ac22cec787b39732bba3c23c13c`）。
  - `mlx-community/Qwen3-ForcedAligner-0.6B-8bit` 固定 `0e1a68e91d815300c7c9754b2a7639378b23db15`，落 `models/qwen3-forced-aligner-0.6b-8bit`（1271924386 字节，SHA-256 `be19ef8ac4326d032e7673342930b14c2df30bd68c1632493b0f563e30829f91`）。
- **Windows x64**：Python 3.12 与 FFmpeg（`winget install --id Python.Python.3.12 -e` 和 `Gyan.FFmpeg`）。在 `runtimes/sherpa-onnx` 装 `sherpa-onnx==2.0.4 sherpa-onnx-core==2.0.4 numpy huggingface_hub tzdata`，主脚本也用其 `Scripts\python.exe`。从 `https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/` 下载以下两件（先 `Get-FileHash -Algorithm SHA256` 核验）：
  - `sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25.tar.bz2`（`393f8a14e2f5fb96746aaab342997a40641001fbd5bf9592a080a8329178ee96`），解压至 `models/qwen3-asr-0.6b-int8`（三份 ONNX 和 `tokenizer/` 直放该目录）。
  - `silero_vad.onnx`（`9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6`），放入 `models/silero-vad/`。

Mac 约 3.75 GB，Windows 压缩包约 840 MB。Windows 正常按 24 秒上限处理，疑似截断可另选输出路径加 `--recover` 按 12 秒复核。

## 验收与互认

- 历史复用按本项、共享、旧本项、旧采集依次核实系统、解释器、模型和媒体工具，兼容顶层、`tools` 与 `resolved_tools`。须有 `asr_smoke_verified=true`，旧 `asr_smoke` 仅含通过标记或非空文本也可，明确失败不复用。缺证据先查实路径与权限，保留原件，按需补验，不重下。
- 首次在系统临时目录选空白路径，依次执行 `env check --smoke --asr-proof "<临时凭证.json>"`、`env mark-ready --asr-proof "<临时凭证.json>"`。固定音频须实际识别出“环境”“测试”“通过”且 `passed=true`。共享记录含 `schema_version, os, arch, backend, asr_python, model_path, aligner_or_vad_path, ffmpeg, ffprobe, asr_smoke_verified, asr_smoke, updated_at`，可含 `diarization`。
- 共享凭证只补缺。写入前在 `state/asr.lock` 下重读文件身份和内容（等锁最多 2 秒），已有、变化、异常或不可读均保留原件及声纹信息。新共享凭证及临时凭证用硬链接独占发布。文件系统不支持硬链接则发布失败，不报 `full_ready`。本项与共享凭证分别有效才报 `full_ready`，路径可不同。
- 与采集共用 `state/asr.lock`。本项冒烟和转写从启动推理子进程到结果校验均持锁（等锁最多 30 分钟），采集的转写和说话人推理与之互斥。锁由系统释放，不删锁文件。查询、抽帧和字幕处理不持推理锁。
- `env status` 分报 `local_ready` 和 `shared_ready`。`reuse_ready` 时执行一次 `env mark-ready --reuse-asr`，仍有共享问题则提示并继续本项可用流程。测试隔离 HOME 与系统临时目录，单设 `VR_CACHE_DIR` 或 `VR_CONFIG_DIR` 不够。
