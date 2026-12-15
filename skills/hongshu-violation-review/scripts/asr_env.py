"""Offline media support. Only the worker imports inference libraries."""
from datetime import datetime, timezone
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

EnvironmentBlocked = RuntimeError
NoSpeechDetected = ValueError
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


def _write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
            tmp = Path(f.name)
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    except BaseException:
        if tmp and tmp.exists():
            tmp.unlink(missing_ok=True)
        raise


def read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(path, data):
    for d in (LEGACY_TOOLS, LEGACY_MODELS, HOME_CACHE / "violation-review", LEGACY_LOCAL.parent,
              HOME_CACHE / "hongshu-work", WORK_ROOT.parent):
        if _inside(path, d):
            raise ValueError("旧共享、历史或过程缓存目录禁止写入凭证")
    if _inside(path, SHARED_ROOT) and not (SHARED_ROOT / "PROTECTED.txt").is_file():
        _write_atomic(SHARED_ROOT / "PROTECTED.txt", PROTECTED_TEXT)
    _write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def make_work_dir(prefix):
    for base in (WORK_ROOT, Path(tempfile.gettempdir()) / "hongshu-work/hongshu-violation-review"):
        try:
            base.mkdir(parents=True, exist_ok=True)
            return Path(tempfile.mkdtemp(prefix=prefix, dir=base))
        except OSError:
            continue
    return Path(tempfile.mkdtemp(prefix=prefix))


def rec_path(rec, key):
    tools = rec.get("tools") if isinstance(rec.get("tools"), dict) else {}
    val = rec.get(key) or tools.get("asr_runtime" if key == "asr_python" else key)
    return str(Path(val).expanduser()) if isinstance(val, str) and val.strip() else ""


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
        raise EnvironmentBlocked(f"模型文件为空或仅为下载指针：{path}")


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


def verify_model_files(rt, *, full=False):
    model, aux, backend = rt["model"], rt["aux"], rt["backend"]
    if backend == "mlx-audio":
        for root, size, digest in (
            (model, 2463307541, "bf304b009cc7eca79283056f787b44c952d24ac22cec787b39732bba3c23c13c"),
            (aux, 1271924386, "be19ef8ac4326d032e7673342930b14c2df30bd68c1632493b0f563e30829f91"),
        ):
            weight = root / "model.safetensors"
            if not weight.is_file() or weight.stat().st_size != size or (full and _sha256(weight) != digest):
                raise EnvironmentBlocked(f"权重大小或散列不符：{root.name}")
    elif full and (not aux.is_file() or _sha256(aux) != VAD_SHA256):
        raise EnvironmentBlocked("Silero VAD 模型 SHA-256 不符")
    for file in [Path(rt["asr_python"]), *required_files(rt)]:
        if not file.is_file() or not file.stat().st_size:
            raise EnvironmentBlocked(f"缺少完整运行文件：{file.name}")
        if full:
            readable_model_file(file)


def probe_asr_runtime(rt):
    python, backend = rt["asr_python"], rt["backend"]
    probe = """
import json, sys, platform, importlib.metadata as meta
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
print(json.dumps(dict(version=meta.version(backend))))
"""
    return json.loads(run([python, "-B", "-c", probe, backend, ASR_VERSIONS[backend], rt["os"], rt["arch"]]).stdout)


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
        raise NoSpeechDetected("未检测到有效口播，请核实原音及画面文字")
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
    proof = {}
    for _, path in proof_sources():
        rec = read(path)
        if not (rec and rec.get("asr_smoke_verified") is True and all(rec.get(k) == v for k, v in base.items())):
            continue
        py_c, m_c, a_c = rec_path(rec, "asr_python"), rec_path(rec, "model_path"), rec_path(rec, "aligner_or_vad_path")
        if py_c and m_c and a_c and paths_ready(dict(base, asr_python=py_c, model=Path(m_c).resolve(), aux=Path(a_c).resolve())):
            proof = rec
            break

    def pick(env_p, proof_p, shared_p, legacy_p, is_file=False):
        exists = (lambda p: p.is_file()) if is_file else (lambda p: p.exists())
        if env_p:
            return Path(env_p).expanduser()
        for cand in ([Path(proof_p)] if proof_p else []) + [shared_p, legacy_p]:
            if exists(cand):
                return cand
        return shared_p

    py = pick(env_get("HONGSHU_ASR_PYTHON", "REACH_ASR_PYTHON"), rec_path(proof, "asr_python"),
              SHARED_ROOT / "runtimes" / py_rel, LEGACY_TOOLS / py_rel, True)
    model = pick(env_get("HONGSHU_ASR_MODEL", "REACH_ASR_MODEL"), rec_path(proof, "model_path"),
                 SHARED_ROOT / "models" / main_rel, LEGACY_MODELS / main_rel).resolve()
    aux = pick(env_get("HONGSHU_ALIGNER_MODEL", "REACH_ALIGNER_MODEL") if mac else env_get("HONGSHU_VAD_MODEL", "REACH_VAD_MODEL"),
               rec_path(proof, "aligner_or_vad_path"), SHARED_ROOT / "models" / aux_rel, LEGACY_MODELS / aux_rel, not mac).resolve()
    return dict(base, asr_python=str(py), model=model, aux=aux)


def binaries():
    records = [read(path) for _, path in proof_sources()]
    return {k: next((p for r in records if (p := rec_path(r, k)) and Path(p).is_file()), shutil.which(k))
            for k in ("ffmpeg", "ffprobe")}


def valid_proof(rec, rt, *, require_smoke_words=False):
    if not isinstance(rec, dict) or rec.get("asr_smoke_verified") is not True:
        return False
    smoke = rec.get("asr_smoke")
    if not isinstance(smoke, dict) or smoke.get("passed") is False:
        return False
    if require_smoke_words:
        text = smoke.get("text")
        clean = "".join(c for c in text if not c.isspace() and not unicodedata.category(c).startswith("P")) if isinstance(text, str) else ""
        if smoke.get("passed") is not True or not all(k in clean for k in ("环境", "测试", "通过")):
            return False
    if any(rec.get(k) != rt[k] for k in ("os", "arch", "backend")):
        return False
    py, model, aux, ff, fp = (rec_path(rec, k) for k in ("asr_python", "model_path", "aligner_or_vad_path", "ffmpeg", "ffprobe"))
    if not all((py, model, aux, ff, fp)):
        return False
    try:
        return (os.path.abspath(py) == os.path.abspath(rt["asr_python"])
                and Path(model).resolve() == rt["model"] and Path(aux).resolve() == rt["aux"]
                and Path(ff).is_file() and Path(fp).is_file() and paths_ready(rt))
    except OSError:
        return False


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
    tools = dict(python=sys.executable, **binaries())
    missing = [k for k, v in tools.items() if not v]
    state = "text_ready" if sys.version_info >= (3, 9) else "not_ready"
    if state == "not_ready":
        missing.append("Python 3.9+")
    info = dict(tools=tools, missing=missing, shared_root=str(SHARED_ROOT), work_root=str(WORK_ROOT))
    try:
        rt = runtime()
        tools["asr_runtime"] = rt["asr_python"]
        info.update(os=rt["os"], arch=rt["arch"], backend=rt["backend"], asr_python=rt["asr_python"],
                    model_path=str(rt["model"]), aligner_or_vad_path=str(rt["aux"]))
        if not missing and state != "not_ready":
            if valid_proof(read(LOCAL), rt) and valid_proof(read(SHARED_ASR), rt):
                return dict(info, status="full_ready")
            for source, path in proof_sources():
                if valid_proof(read(path), rt):
                    return dict(info, status="reuse_ready", reuse_source=source)
        missing.append("需要验收转写" if paths_ready(rt) else "缺少本地转写环境或模型")
    except (OSError, ValueError, RuntimeError) as e:
        missing.append(str(e))
    return dict(info, status=state)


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
    rt, tools = runtime(), binaries()
    for k, v in tools.items():
        if not v:
            raise ValueError("缺少 " + k)
        run([v, "-version"])
    if a.action == "mark-ready":
        if a.reuse_asr:
            record = next((r for _, p in proof_sources() if valid_proof(r := read(p), rt)), None)
            if not record:
                raise ValueError("未找到可复用的已验收 ASR 凭证")
            if not valid_proof(read(SHARED_ASR), rt):
                save(SHARED_ASR, asr_payload(rt, tools, record["asr_smoke"], diarization=record.get("diarization")))
        else:
            record = read(a.asr_proof)
            if not valid_proof(record, rt, require_smoke_words=True):
                raise ValueError("验收凭证不匹配或未通过中文冒烟")
            diar = record.get("diarization") or read(SHARED_ASR).get("diarization")
            save(SHARED_ASR, asr_payload(rt, tools, record["asr_smoke"], diarization=diar))
        local_data = asr_payload(rt, tools, record["asr_smoke"])
        local_data.update(skill="hongshu-violation-review", python=sys.executable, shared_asr_state=str(SHARED_ASR))
        save(LOCAL, local_data)
        return status()
    verify_model_files(rt, full=True)
    probe_asr_runtime(rt)
    if a.asr_proof and not a.smoke:
        raise ValueError("生成验收凭证需要 --smoke")
    info = dict(schema_version=1, os=rt["os"], arch=rt["arch"], backend=rt["backend"], asr_python=rt["asr_python"],
                model_path=str(rt["model"]), aligner_or_vad_path=str(rt["aux"]),
                ffmpeg=tools["ffmpeg"], ffprobe=tools["ffprobe"], python=sys.executable)
    if a.smoke:
        sample = Path(__file__).parent.parent / "assets/asr-smoke.wav"
        value = infer(sample, tools["ffmpeg"])["text"]
        info = asr_payload(rt, tools, dict(passed=True, text=value, audio="assets/asr-smoke.wav"))
        if not valid_proof(info, rt, require_smoke_words=True):
            raise ValueError("中文测试音频识别失败")
        if a.asr_proof:
            if _inside(a.asr_proof, SHARED_ROOT) or a.asr_proof.exists():
                raise ValueError("请另选系统临时目录下的空白凭证路径")
            save(a.asr_proof, info)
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
    print(json.dumps(_asr(*sys.argv[1:]), ensure_ascii=False))
