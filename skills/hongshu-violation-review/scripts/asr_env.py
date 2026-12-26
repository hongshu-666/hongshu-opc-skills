"""Offline media support. Only the worker imports inference libraries."""
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import hashlib
import json
import math
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

SR = 16000
HOME_CACHE = Path.home() / ".cache"
_BASE = Path(os.getenv("VR_CACHE_DIR")).expanduser() if os.getenv("VR_CACHE_DIR") else HOME_CACHE
SHARED_ROOT = _BASE / "hongshu-shared"
SHARED_ASR = SHARED_ROOT / "state/asr-ready.json"
LOCAL = SHARED_ROOT / "state/hongshu-violation-review.json"
WORK_ROOT = _BASE / "hongshu-work/hongshu-violation-review"
LEGACY_LOCAL = _BASE / "violation-review/env-ready.json"
LEGACY_SHARED = HOME_CACHE / "reach-tools/env-ready.json"
LEGACY_TOOLS = HOME_CACHE / "reach-tools"
LEGACY_MODELS = HOME_CACHE / "reach-models"
PROTECTED_TEXT = (
    "PROTECTED: 洪树跨 Skill 受保护公共资产目录（models/、runtimes/、state/）。\n"
    "请勿作为普通缓存清理或移动虚拟环境；如需释放过程缓存，请清理 ~/.cache/hongshu-work/。\n"
)


def _inside(path, root):
    p, r = path.resolve(), root.resolve()
    return p == r or r in p.parents


@contextmanager
def asr_lock(timeout=1800):
    """与采集端共用系统文件锁。关闭即释放，不删除锁文件。"""
    path = SHARED_ASR.with_name("asr.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as f:
        deadline = time.monotonic() + timeout
        while True:
            try:
                f.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise RuntimeError("等待共享 ASR 锁超时，请稍后重试") from None
                time.sleep(0.25)
        yield


def shared_snapshot():
    try:
        st = SHARED_ASR.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(st.st_mode):
        raise OSError("共享凭证不是普通文件，请核实原件")
    return st.st_dev, st.st_ino, SHARED_ASR.read_bytes()


def _write_atomic(path, text, *, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
            tmp = Path(f.name)
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if exclusive:
            os.link(tmp, path)  # 只发布已写完整的新文件，不能覆盖并发写入的凭证
        else:
            tmp.replace(path)
            tmp = None
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def read(path):
    try:
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def check_destination(path):
    for d in (LEGACY_TOOLS, LEGACY_MODELS, HOME_CACHE / "violation-review", LEGACY_LOCAL.parent,
              HOME_CACHE / "hongshu-work", WORK_ROOT.parent):
        if _inside(path, d):
            raise ValueError("旧共享、历史或过程缓存目录禁止写入凭证")


def save(path, data, *, exclusive=False):
    check_destination(path)
    if _inside(path, SHARED_ROOT) and not (SHARED_ROOT / "PROTECTED.txt").is_file():
        _write_atomic(SHARED_ROOT / "PROTECTED.txt", PROTECTED_TEXT)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if path != SHARED_ASR:
        return _write_atomic(path, text, exclusive=exclusive)
    # 共享记录只补缺。独占发布还能挡住不遵守文件锁的并发创建者。
    before = shared_snapshot()
    with asr_lock(timeout=2):
        if shared_snapshot() != before:
            return "changed"
        if before is not None:
            return "preserved"
        _write_atomic(path, text, exclusive=True)
        return "created"


def make_work_dir(prefix):
    for base in (WORK_ROOT, Path(tempfile.gettempdir()) / "hongshu-work/hongshu-violation-review"):
        try:
            base.mkdir(parents=True, exist_ok=True)
            return Path(tempfile.mkdtemp(prefix=prefix, dir=base))
        except OSError:
            continue
    return Path(tempfile.mkdtemp(prefix=prefix))


def rec_path(rec, key):
    alias = "asr_runtime" if key == "asr_python" else key
    for group in (rec, rec.get("tools"), rec.get("resolved_tools")):
        if isinstance(group, dict):
            val = group.get(key) or group.get(alias)
            if isinstance(val, str) and val.strip():
                try:
                    return str(Path(val).expanduser())
                except RuntimeError:
                    continue
    return ""


def run(args):
    try:
        p = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace")
        if not p.returncode:
            return p
        error = p.stderr or f"进程失败 {p.returncode}"
    except PermissionError as exc:
        error = str(exc)
    hint = ""
    if re.search(r"Metal|IOAccelerator|kIOGPU|GPU|Operation not permitted|Permission denied", error, re.I):
        hint = "\n疑似 macOS 命令沙箱拦截 GPU 或本机权限，请脱离沙盒/申请权限后重试，勿误判缺少硬件或重下模型"
    raise RuntimeError(error[-1200:].rstrip() + hint)

SILENCE_HALLUCINATION_RE = re.compile(
    r"^(?:优优独播剧场.*|YoYo Television Series.*|请不吝点赞.*订阅.*转发.*|"
    r"字幕由.*提供.*|Subtitles by .*|Amara\.org.*|Thanks for watching[.!]*|"
    r"谢谢(?:大家)?观看[。!！]*)$",
    re.I,
)
MLX_FILES = ("config.json", "generation_config.json", "chat_template.json", "merges.txt", "vocab.json",
             "model.safetensors", "model.safetensors.index.json", "preprocessor_config.json", "tokenizer_config.json")
ONNX_FILES = ("conv_frontend.onnx", "encoder.int8.onnx", "decoder.int8.onnx",
              "tokenizer/merges.txt", "tokenizer/vocab.json", "tokenizer/tokenizer_config.json")
VAD_SHA256 = "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6"
ASR_VERSIONS = {"mlx-audio": "0.6.10", "sherpa-onnx": "2.0.4"}


def _sha256(path):
    with path.open("rb") as handle:
        digest = hashlib.sha256()
        for block in iter(lambda: handle.read(1048576), b""):
            digest.update(block)
        return digest.hexdigest()


def readable_model_file(path: Path) -> None:
    with path.open("rb") as handle:
        prefix = handle.read(256)
    if not prefix or prefix.startswith(b"version https://git-lfs.github.com/spec/v1"):
        raise RuntimeError(f"模型文件为空或仅为下载指针：{path}")


def required_files(rt):
    model, aux = rt["model"], rt["aux"]
    if rt["backend"] == "mlx-audio":
        return [root / name for root in (model, aux) for name in MLX_FILES]
    return [model / name for name in ONNX_FILES] + [aux]


def paths_ready(rt):
    try:
        return all(f.is_file() and f.stat().st_size for f in [Path(rt["asr_python"]), *required_files(rt)])
    except OSError:
        return False


def verify_model_files(rt):
    model, aux, backend = rt["model"], rt["aux"], rt["backend"]
    if backend == "mlx-audio":
        for root, size, digest in (
            (model, 2463307541, "bf304b009cc7eca79283056f787b44c952d24ac22cec787b39732bba3c23c13c"),
            (aux, 1271924386, "be19ef8ac4326d032e7673342930b14c2df30bd68c1632493b0f563e30829f91"),
        ):
            weight = root / "model.safetensors"
            if not weight.is_file() or weight.stat().st_size != size or _sha256(weight) != digest:
                raise RuntimeError(f"权重大小或散列不符：{root.name}")
    elif not aux.is_file() or _sha256(aux) != VAD_SHA256:
        raise RuntimeError("Silero VAD 模型 SHA-256 不符")
    for file in [Path(rt["asr_python"]), *required_files(rt)]:
        if not file.is_file() or not file.stat().st_size:
            raise RuntimeError(f"缺少完整运行文件：{file.name}")
        readable_model_file(file)


def probe_asr_runtime(rt):
    python, backend = rt["asr_python"], rt["backend"]
    probe = """
import sys, platform, importlib.metadata as meta
backend = sys.argv[1]
if backend == 'mlx-audio':
    import mlx, mlx_audio
    ok = sys.version_info >= (3,12)
else:
    import sherpa_onnx
    ok = sys.version_info[:2] == (3,12) and meta.version('sherpa-onnx-core') == sys.argv[2]
if not (ok and meta.version(backend) == sys.argv[2] and platform.system() == sys.argv[3]
        and platform.machine().lower() == sys.argv[4] and sys.maxsize > 2**32):
    raise RuntimeError('请核对转写环境的系统架构、Python 和依赖版本')
"""
    run([python, "-B", "-c", probe, backend, ASR_VERSIONS[backend], rt["os"], rt["arch"]])


def _mlx_segments(samples, rt, recovery, bypass_vad):
    import numpy as np
    from mlx_audio.stt import load

    model, aligner = load(str(rt["model"])), load(str(rt["aux"]))
    low, high, tail = (60, 80, 90) if recovery else (105, 130, 145)
    chunks, words, start = [], [], 0
    while start < len(samples):
        end = len(samples)
        if end - start > tail * SR:
            a = start + low * SR
            power = np.square(samples[a:start + high * SR].reshape(-1, 320)).mean(axis=1)
            end = a + (int(np.argmin(np.convolve(power, np.ones(10), "valid"))) + 5) * 320
        clip = samples[start:end]
        rms = float(np.sqrt(np.mean(clip ** 2)))
        if rms == 0.0:
            chunks.append(dict(sample_start=start, sample_end=end, rms=rms, tokens=0, language=[None]))
            start = end
            continue
        cap = 256 if len(clip) <= 16 * SR else 8192
        result = model.generate(clip, language=None, temperature=0.0, max_tokens=cap)
        if result.generation_tokens >= cap:
            raise RuntimeError(f"转写触及生成上限，疑似截断（{start/SR:.2f}s）")
        chunks.append(dict(sample_start=start, sample_end=end, rms=rms, tokens=result.generation_tokens, language=result.language))
        text = result.text
        empty = not text.strip()
        if empty and result.language != [None]:
            raise RuntimeError(f"检出语种但转写为空，请复核 {start/SR:.2f}–{end/SR:.2f}s")
        if empty or (not bypass_vad and rms < 0.002 and len(text) <= 32 and SILENCE_HALLUCINATION_RE.fullmatch(text)):
            start = end
            continue
        items = aligner.generate(clip, text=text, language="Chinese").items
        pos, first = 0, len(words)
        for item in items:
            i = text.find(item.text, pos)
            if not item.text or i < 0 or re.search(r"[^\W_]", text[pos:i]):
                raise RuntimeError("对齐词与转写原文不一致")
            if len(words) > first:
                words[-1]["word"] += text[pos:i]
            left, right = item.start_time, item.end_time
            if not 0 <= left <= right <= len(clip) / SR + 0.1 or (words and start / SR + left < words[-1]["start"]):
                raise RuntimeError("词级时间轴倒退或越界")
            pos = i + len(item.text)
            words.append(dict(word=text[:pos] if len(words) == first else item.text,
                              start=min(start / SR + left, end / SR), end=min(start / SR + right, end / SR)))
        if first == len(words) or re.search(r"[^\W_]", text[pos:]):
            raise RuntimeError("非空转写未完整对齐")
        words[-1]["word"] += text[pos:]
        start = end
    segments, group = [], []
    for word in words + [None]:
        if group and (word is None or word["start"] - group[-1]["end"] >= 1.5
                      or word["end"] - group[0]["start"] > 20 or re.search(r"[。！？!?]", group[-1]["word"])):
            segments.append(dict(start=group[0]["start"], end=group[-1]["end"],
                                 text="".join(w["word"] for w in group), words=group))
            group = []
        if word is not None:
            group.append(word)
    return segments, chunks


def _sherpa_segments(samples, rt, recovery, bypass_vad):
    import sherpa_onnx as so

    root = rt["model"]
    cap, limit = 512, (12 if recovery else 24) * SR
    recognizer = so.OfflineRecognizer.from_qwen3_asr(
        conv_frontend=str(root / "conv_frontend.onnx"), encoder=str(root / "encoder.int8.onnx"),
        decoder=str(root / "decoder.int8.onnx"), tokenizer=str(root / "tokenizer"),
        provider="cpu", num_threads=4, max_total_len=1024, max_new_tokens=cap)

    def regions():
        if bypass_vad:
            yield 0, len(samples)
            return
        config = so.VadModelConfig()
        config.sample_rate = SR
        config.silero_vad.model = str(rt["aux"])
        config.silero_vad.max_speech_duration = limit / SR
        config.silero_vad.min_silence_duration = 0.5
        vad = so.VoiceActivityDetector(config, buffer_size_in_seconds=60)
        size = config.silero_vad.window_size
        for i in range(0, len(samples), size):
            vad.accept_waveform(samples[i:i + size])
            if i + size >= len(samples):
                vad.flush()
            while not vad.empty():
                row = vad.front
                yield row.start, min(len(samples), row.start + len(row.samples))
                vad.pop()

    segments, chunks = [], []
    prev_end = empty_samples = 0
    for a, b in regions():
        a = max(a, prev_end)
        if a >= b:
            continue
        prev_end = b
        for start in range(a, b, limit):
            end = min(start + limit, b)
            stream = recognizer.create_stream()
            stream.accept_waveform(SR, samples[start:end])
            recognizer.decode_stream(stream)
            result = stream.result
            if len(result.tokens) >= cap:
                raise RuntimeError(f"语音区间 {start/SR:.2f}–{end/SR:.2f}s 转写触及上限")
            empty = not result.text.strip()
            chunks.append(dict(sample_start=start, sample_end=end, tokens=len(result.tokens), empty=empty))
            if empty:
                empty_samples += end - start
                continue
            segments.append(dict(start=start / SR, end=end / SR, text=result.text, words=[]))
    if not bypass_vad and not segments and empty_samples >= 8 * SR:
        raise RuntimeError(f"语音区间累计 {empty_samples/SR:.2f}s，转写全部为空，请复核")
    return segments, chunks


def _asr(media, ffmpeg, mode):
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    import numpy as np
    rt = runtime()
    pcm = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", media, "-vn", "-ac", "1",
                          "-ar", str(SR), "-f", "s16le", "-"], check=True, stdout=subprocess.PIPE).stdout
    if not pcm:
        raise RuntimeError("未解码到音频")
    samples = np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768
    infer_fn = _mlx_segments if rt["backend"] == "mlx-audio" else _sherpa_segments
    segments, chunks = infer_fn(samples, rt, mode == "recover", mode == "clip")
    return dict(text="".join(s["text"] for s in segments), segments=segments, no_speech=not segments,
                backend=rt["backend"], audio_duration=len(samples) / SR, chunks=chunks)


def validate_asr(data):
    duration, segments, text = data["audio_duration"], data["segments"], data["text"]
    if not isinstance(segments, list) or not isinstance(text, str) or not isinstance(duration, (float, int)) or not 0 < duration < float("inf"):
        raise RuntimeError("本次转写结果结构损坏")
    if not segments and not text.strip() and data.get("no_speech") is True:
        raise ValueError("未检测到有效口播，请核实原音及画面文字")
    last = 0
    for s in segments:
        if not (isinstance(s, dict) and isinstance(s.get("text"), str) and s["text"].strip()
                and all(isinstance(s.get(k), (int, float)) for k in ("start", "end"))
                and last <= s["start"] <= s["end"] <= duration):
            raise RuntimeError("转写段落为空或时间轴无效")
        last = s["end"]
    if not segments or not text.strip() or text != "".join(s["text"] for s in segments):
        raise RuntimeError("转写全文与分段不一致")


def proof_sources():
    return (("local", LOCAL), ("shared_asr", SHARED_ASR), ("legacy_local", LEGACY_LOCAL), ("legacy_reach", LEGACY_SHARED))


def runtime():
    system, arch = platform.system(), platform.machine().lower()
    mac = system == "Darwin" and arch in ("arm64", "aarch64")
    if not mac and not (system == "Windows" and arch in ("amd64", "x86_64")):
        raise ValueError("本地转写仅支持 Apple Silicon 或 Windows x64")
    backend = "mlx-audio" if mac else "sherpa-onnx"
    base = dict(os=system, arch=arch, backend=backend)
    py_rel = Path(backend) / ("bin/python" if mac else "Scripts/python.exe")
    main_rel = "qwen3-asr-1.7b-8bit" if mac else "qwen3-asr-0.6b-int8"
    aux_rel = "qwen3-forced-aligner-0.6b-8bit" if mac else "silero-vad/silero_vad.onnx"
    env_get = lambda *ns: next((v.strip() for n in ns if (v := os.getenv(n)) and v.strip()), "")
    py_env = env_get("HONGSHU_ASR_PYTHON", "REACH_ASR_PYTHON")
    model_env = env_get("HONGSHU_ASR_MODEL", "REACH_ASR_MODEL")
    aux_env = env_get("HONGSHU_ALIGNER_MODEL", "REACH_ALIGNER_MODEL") if mac else env_get("HONGSHU_VAD_MODEL", "REACH_VAD_MODEL")
    fallback = {}
    for source, path in proof_sources():
        rec = read(path)
        candidate = proof_runtime(rec, base)
        if not candidate:
            continue
        fallback = fallback or candidate
        if ((not py_env or os.path.abspath(Path(py_env).expanduser()) == os.path.abspath(candidate["asr_python"]))
                and (not model_env or Path(model_env).expanduser().resolve() == candidate["model"])
                and (not aux_env or Path(aux_env).expanduser().resolve() == candidate["aux"])):
            return dict(candidate, source=source, proof=rec)

    def pick(override, key, shared, legacy):
        if override:
            return Path(override).expanduser()
        if fallback:
            return Path(fallback[key])
        exists = Path.is_file if key == "asr_python" or (key == "aux" and not mac) else Path.is_dir
        return legacy if not exists(shared) and exists(legacy) else shared

    py = pick(py_env, "asr_python", SHARED_ROOT / "runtimes" / py_rel, LEGACY_TOOLS / py_rel)
    model = pick(model_env, "model", SHARED_ROOT / "models" / main_rel, LEGACY_MODELS / main_rel)
    aux = pick(aux_env, "aux", SHARED_ROOT / "models" / aux_rel, LEGACY_MODELS / aux_rel)
    return dict(base, asr_python=str(py), model=model.resolve(), aux=aux.resolve())


def binaries(rt=None):
    if rt is None:
        try:
            rt = runtime()
        except (OSError, ValueError, RuntimeError):
            rt = {}
    keys = ("ffmpeg", "ffprobe")
    if rt.get("proof"):
        return {k: rec_path(rt["proof"], k) for k in keys}
    # 抽帧和首次验收也能在没有完整 ASR 凭证时使用媒体工具。
    records = [read(path) for _, path in proof_sources()]
    return {k: next((p for r in records if (p := rec_path(r, k)) and Path(p).is_file()), shutil.which(k))
            for k in keys}


def proof_runtime(rec, host):
    """按记录自己的路径独立验收，不把另一套可用路径当成凭证失效。"""
    if not isinstance(rec, dict) or rec.get("asr_smoke_verified") is not True:
        return None
    smoke = rec.get("asr_smoke")
    if not isinstance(smoke, dict) or smoke.get("passed") is False:
        return None
    text = smoke.get("text")
    if smoke.get("passed") is not True and not (isinstance(text, str) and text.strip()):
        return None
    if any(rec.get(k) != host[k] for k in ("os", "arch", "backend")):
        return None
    try:
        py, model, aux, ff, fp = (rec_path(rec, k) for k in ("asr_python", "model_path", "aligner_or_vad_path", "ffmpeg", "ffprobe"))
        if not all((py, model, aux, ff, fp)) or not all(p.is_file() and p.stat().st_size for p in (Path(ff), Path(fp))):
            return None
        rt = dict(os=rec["os"], arch=rec["arch"], backend=rec["backend"],
                  asr_python=py, model=Path(model).resolve(), aux=Path(aux).resolve())
        return rt if paths_ready(rt) else None
    except (OSError, RuntimeError, ValueError):
        return None


def valid_proof(rec, rt):
    candidate = proof_runtime(rec, rt)
    if not candidate or os.path.abspath(candidate["asr_python"]) != os.path.abspath(rt["asr_python"]):
        return False
    if candidate["model"] != rt["model"] or candidate["aux"] != rt["aux"]:
        return False
    smoke = rec["asr_smoke"]
    if smoke.get("passed") is not True or not isinstance(smoke.get("text"), str):
        return False
    clean = "".join(c for c in smoke["text"] if not c.isspace() and not unicodedata.category(c).startswith("P"))
    return all(k in clean for k in ("环境", "测试", "通过"))


def asr_payload(rt, tools, smoke, *, diarization=None):
    data = {
        "schema_version": 1, "os": rt["os"], "arch": rt["arch"], "backend": rt["backend"],
        "asr_python": rt["asr_python"], "model_path": str(rt["model"]), "aligner_or_vad_path": str(rt["aux"]),
        "ffmpeg": tools["ffmpeg"], "ffprobe": tools["ffprobe"], "asr_smoke_verified": True,
        "asr_smoke": smoke, "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if isinstance(diarization, dict):
        data["diarization"] = diarization
    return data


def status():
    try:
        rt, error = runtime(), ""
    except (OSError, ValueError, RuntimeError) as e:
        rt, error = {}, str(e)
    tools = dict(python=sys.executable, **binaries(rt))
    missing = [k for k, v in tools.items() if not v]
    state = "text_ready" if sys.version_info >= (3, 9) else "not_ready"
    if state == "not_ready":
        missing.append("Python 3.9+")
    info = dict(tools=tools, missing=missing, shared_root=str(SHARED_ROOT), work_root=str(WORK_ROOT))
    info.update(local_ready=rt.get("source") == "local",
                shared_ready=bool(rt and proof_runtime(read(SHARED_ASR), rt)))
    if not info["shared_ready"] and os.path.lexists(SHARED_ASR):
        info["shared_warning"] = "已有共享凭证暂不可用，保留原件，请核对路径、权限或补验，不要重下模型"
    if rt:
        tools["asr_runtime"] = rt["asr_python"]
        info.update(os=rt["os"], arch=rt["arch"], backend=rt["backend"], asr_python=rt["asr_python"],
                    model_path=str(rt["model"]), aligner_or_vad_path=str(rt["aux"]))
        if not missing and rt.get("source"):
            if info["local_ready"] and info["shared_ready"]:
                return dict(info, status="full_ready")
            return dict(info, status="reuse_ready", reuse_source=rt["source"])
        if any(os.path.lexists(p) for _, p in proof_sources()):
            error = "已有凭证无法复用，请核对路径和权限，保留原件并补验，不要重下模型"
        else:
            error = "需要验收转写" if paths_ready(rt) else "缺少本地转写环境或模型"
    missing.append(error)
    return dict(info, status=state)


@asr_lock()
def infer(media_file, ffmpeg, recovery=False):
    p = run([runtime()["asr_python"], "-B", "-X", "utf8", __file__, str(media_file), ffmpeg,
             "recover" if recovery else "normal"])
    if re.search(r"Result is truncated|Truncating .*audio|exceeds max_total_len", p.stderr, re.I):
        raise ValueError("转写截断")
    data = json.loads(p.stdout)
    validate_asr(data)
    return data


def environment(a):
    if a.action == "status":
        return status()
    if a.action == "check" and a.asr_proof:
        if not a.smoke:
            raise ValueError("生成验收凭证需要 --smoke")
        check_destination(a.asr_proof)
        if (_inside(a.asr_proof, SHARED_ROOT) or os.path.lexists(a.asr_proof)
                or any(os.path.lexists(p) and not p.is_dir() for p in a.asr_proof.parents)):
            raise ValueError("请另选系统临时目录下的空白凭证路径")
    rt = runtime()
    tools = binaries(rt)
    if a.action == "mark-ready":
        if a.reuse_asr:
            record = rt.get("proof")
            if not record:
                raise ValueError("未找到可复用的已验收 ASR 凭证")
        else:
            record = read(a.asr_proof)
            if not valid_proof(record, rt):
                raise ValueError("验收凭证不匹配或未通过中文冒烟")
    for k, v in tools.items():
        if not v:
            raise ValueError("缺少 " + k)
        run([v, "-version"])
    if a.action == "mark-ready":
        local_data = asr_payload(rt, tools, record["asr_smoke"])
        if not a.reuse_asr or rt.get("source") != "local":
            save(LOCAL, dict(local_data, skill="hongshu-violation-review", python=sys.executable,
                             shared_asr_state=str(SHARED_ASR)))
        if isinstance(record.get("diarization"), dict):
            local_data["diarization"] = record["diarization"]
        try:
            write = save(SHARED_ASR, local_data)
        except (OSError, RuntimeError, ValueError) as exc:
            return dict(status(), shared_write="blocked", shared_warning=f"共享凭证未发布，请核实：{exc}")
        return dict(status(), shared_write=write)
    verify_model_files(rt)
    probe_asr_runtime(rt)
    info = dict(schema_version=1, os=rt["os"], arch=rt["arch"], backend=rt["backend"], asr_python=rt["asr_python"],
                model_path=str(rt["model"]), aligner_or_vad_path=str(rt["aux"]),
                ffmpeg=tools["ffmpeg"], ffprobe=tools["ffprobe"], python=sys.executable)
    if a.smoke:
        sample = Path(__file__).parent.parent / "assets/asr-smoke.wav"
        value = infer(sample, tools["ffmpeg"])["text"]
        info = asr_payload(rt, tools, dict(passed=True, text=value, audio="assets/asr-smoke.wav"))
        if not valid_proof(info, rt):
            raise ValueError("中文测试音频识别失败")
        if a.asr_proof:
            save(a.asr_proof, info, exclusive=True)
    return info


def stamp(t):
    if t < 0:
        return "-" + stamp(-t)
    s, ms_val = divmod(round(t * 1000), 1000)
    h, s = divmod(s, 3600)
    return f"{h:02}:{s//60:02}:{s%60:02},{ms_val:03}"


def media(a):
    start_time = time.monotonic()
    tools = binaries()
    if not all(tools.values()):
        raise ValueError("需要 FFmpeg 和 ffprobe")
    src = a.file.resolve(strict=True)
    duration = float(run([tools["ffprobe"], "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", src]).stdout)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("无效媒体时长")
    if (a.start is None) != (a.end is None):
        raise ValueError("--start 和 --end 必须成对使用")
    start, end = (0, duration) if a.start is None else (a.start, a.end)
    if not 0 <= start < end <= duration:
        raise ValueError("无效时间范围")
    ff = [tools["ffmpeg"], "-nostdin", "-v", "error", "-n"]
    if a.command == "extract-frames":
        return extract_frames(a, ff, src, start, end)
    if a.tail is not None:
        if not math.isfinite(a.tail) or a.tail <= 0:
            raise ValueError("尾段时长必须为正数")
        start = max(0, round(duration - a.tail, 9))
    if status()["status"] not in ("full_ready", "reuse_ready"):
        raise ValueError("请先完成转写验收")
    for forbidden in (SHARED_ROOT, HOME_CACHE / "hongshu-shared", WORK_ROOT.parent, HOME_CACHE / "hongshu-work",
                      LEGACY_TOOLS, LEGACY_MODELS):
        if _inside(a.out, forbidden):
            raise ValueError("交付成稿不能写入共享资产或过程缓存目录")
    raw = a.out.with_suffix(".asr.json")
    if a.out.suffix.lower() != ".srt" or a.out.exists() or raw.exists():
        raise ValueError("需新的 .srt 及对应原始附件路径")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    tmp_work = make_work_dir("asr-")
    try:
        wav = tmp_work / "audio.wav"
        run(ff + ["-ss", str(start), "-i", src, "-t", str(end - start), "-vn", "-ac", "1", "-ar", "16000", wav])
        data = infer(wav, tools["ffmpeg"], a.recover)
    finally:
        shutil.rmtree(tmp_work, ignore_errors=True)
    meta = dict(source="本地转写", media_duration=duration, start=start, end=end,
                timeline="SRT 原视频绝对秒，原始 ASR 相对切片起点", backend=data["backend"],
                elapsed_s=round(time.monotonic() - start_time, 3), raw=str(raw), srt=str(a.out))
    segments, limit, rows, carry = data["segments"], math.floor(end * 1000), [], ""
    meta["adjusted_zero_duration_segments"] = 0
    for i, seg in enumerate(segments):
        left, right = (min(limit, round((start + seg[k]) * 1000)) for k in ("start", "end"))
        text, carry = carry + seg["text"].strip(), ""
        if left == right:
            meta["adjusted_zero_duration_segments"] += 1
            bound = limit if i + 1 == len(segments) else min(limit, round((start + segments[i + 1]["start"]) * 1000))
            if left < bound:
                right = left + 1
            elif i + 1 < len(segments):
                carry = text
                continue
            elif rows:
                rows[-1][2] += text
                continue
            else:
                left -= 1
        if left < 0 or left >= right or not text or (rows and rows[-1][1] > left):
            raise ValueError("无法生成有效字幕区间")
        rows.append([left, right, text])
    if not rows:
        raise ValueError("没有可写入的字幕")
    body = "\n".join(f"{i}\n{stamp(l/1000)} --> {stamp(r/1000)}\n{text}\n"
                     for i, (l, r, text) in enumerate(rows, 1))
    with tempfile.TemporaryDirectory(dir=a.out.parent) as tmp:
        stage = Path(tmp)
        (stage / "sub").write_text(body, encoding="utf-8")
        (stage / "raw").write_text(json.dumps(dict(meta=meta, asr=data), ensure_ascii=False), encoding="utf-8")
        created = []
        try:
            for src_file, dest in ((stage / "raw", raw), (stage / "sub", a.out)):
                try:
                    os.link(src_file, dest)
                except FileExistsError:
                    raise
                except OSError:
                    with dest.open("x", encoding="utf-8", newline="") as out:
                        created.append((dest, os.fstat(out.fileno())))
                        with src_file.open(encoding="utf-8", newline="") as inp:
                            shutil.copyfileobj(inp, out)
                else:
                    created.append((dest, src_file.stat()))
        except BaseException:
            for dest, identity in reversed(created):
                if dest.exists() and os.path.samestat(dest.stat(), identity):
                    dest.unlink()
            raise
    return meta


def extract_frames(a, ff, src, start, end):
    if a.at is not None:
        points = a.at
        if a.count is not None:
            raise ValueError("指定时间点时不用 --count")
    else:
        n = 3 if a.count is None else a.count
        points = [start + (i + .5) * (end - start) / n for i in range(n)] if 1 <= n <= 5 else []
    if not 1 <= len(points) <= 5 or any(not start <= t < end for t in points):
        raise ValueError("仅允许媒体范围内 1–5 帧")
    if a.out is None:
        out_dir = make_work_dir("frames-")
    else:
        for forbidden in (SHARED_ROOT, LEGACY_TOOLS, LEGACY_MODELS, HOME_CACHE / "violation-review"):
            if _inside(a.out, forbidden):
                raise ValueError("受保护或旧共享目录禁止写入抽帧")
        a.out.mkdir(parents=True, exist_ok=True)
        out_dir = a.out
    result = []
    for i, t in enumerate(points, 1):
        dest = out_dir / f"frame-{i}.jpg"
        if dest.exists() or dest.is_symlink():
            raise ValueError("帧输出已存在")
        shot = run(ff + ["-v", "info", "-ss", str(t), "-copyts", "-start_at_zero", "-i", src,
                         "-vf", "showinfo", "-frames:v", "1", dest])
        match = re.search(r"Parsed_showinfo[^\n]+?\bn:\s*0\s+pts:\s*-?\d+\s+pts_time:(\S+)", shot.stderr)
        if not match:
            raise ValueError("无法核实抽帧时间")
        actual = float(match.group(1))
        if not dest.stat().st_size:
            raise ValueError("未提取到画面")
        result.append(dict(path=str(dest), requested=t, seconds=actual, timecode=stamp(actual)))
    return dict(out_dir=str(out_dir), frames=result)


if __name__ == "__main__":
    if sys.argv[1:] in (["-h"], ["--help"]):
        print("这是内部转写程序，请通过 review_materials.py --help 查看可用命令。")
        sys.exit(0)
    if len(sys.argv) != 4 or sys.argv[3] not in ("normal", "recover", "clip"):
        print("内部用法：asr_env.py 媒体文件 FFmpeg路径 normal|recover|clip，请使用 review_materials.py。", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(_asr(*sys.argv[1:]), ensure_ascii=False))
