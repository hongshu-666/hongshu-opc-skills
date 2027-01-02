#!/usr/bin/env python3
"""Shared offline ASR, optional diarization, media fetch, quality gate, and note saver."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager, suppress
import datetime as dt
import errno
import hashlib
import html
import io
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from urllib.parse import parse_qs, unquote, urlsplit
import wave
from zoneinfo import ZoneInfo

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36"
PLATFORM_REFERERS = {"douyin": "https://www.douyin.com/", "xiaohongshu": "https://www.xiaohongshu.com/", "bilibili": "https://www.bilibili.com/"}
VISUAL_FILE = r"visual/[0-9a-f]{12}(?:-\d+\.jpg|\.(?:mp4|mkv|webm))"
FRESH_FILE = r"visual/fresh-[0-9A-Za-z._-]+\.json"
B_PAYLOAD = r"browser-media\.json"
PLATFORM_ORIGINS = {k: v.rstrip("/") for k, v in PLATFORM_REFERERS.items()}
# Optional rules come from the installed skill tree, never from a job input or the user's environment.
NOTE_PLATFORMS = tuple(
    json.loads(path.read_text(encoding="utf-8"))
    for path in sorted(Path(__file__).resolve().parents[1].glob("*/*/platform.json"))
)
CANONICAL_FIELDS = ["发布日期", "平台", "原文链接", "作者", "点赞数", "内容类型", "标签"]
VALID_PLATFORMS = {"抖音", "B站", "小红书", "微信公众号"} | {rule["name"] for rule in NOTE_PLATFORMS}
MULTI_SPEAKER_RE = re.compile(r"对谈|访谈|专访|对话|连麦|采访|问答|街访|帮粉丝|播客|嘉宾|主持人|共创")
BAD_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
CONTROL_WS_RE = re.compile(r"[\u200b-\u200f\ufeff]")
PLATFORM_BOT_RE = re.compile(r"(?<![A-Za-z0-9._-])@(?:抖音小助手|DOU\+小助手|巨量引擎小助手|小红书(?:成长|创作)?助手|薯队长|哔哩哔哩创作中心)\s*", re.I)
MENTION_BOUNDARY = r"""\s#@，。！？!?；;：:、"'”’()（）\[\]【】"""
PRONOUN_MENTION = rf"[我你他她](?:一下|一声|[啦呀啊哦吧嘛呢了])?(?=[{MENTION_BOUNDARY}]|$)"
ACCOUNT_MENTION = rf"@(?!{PRONOUN_MENTION})([^{MENTION_BOUNDARY}]+)"
TRAILING_ATTACH_RE = re.compile(rf"(?:[\s，,、|｜\-—]*(?:#[^\s#]+|(?<![A-Za-z0-9._-]){ACCOUNT_MENTION}))+\s*$")
CJK_BEFORE_INLINE_MENTION_RE = re.compile(rf"(?<=[\u4e00-\u9fff])\s+(?={ACCOUNT_MENTION})")
INLINE_MENTION_RE = re.compile(rf"(?<![A-Za-z0-9._-]){ACCOUNT_MENTION}(?:\s+(?=[\u4e00-\u9fff，。！？!?；;：:、]))?")
SITE_NAMES = ("抖音", "小红书", "哔哩哔哩", "bilibili", *(rule["title_suffix"] for rule in NOTE_PLATFORMS))
TRAILING_SITE_RE = re.compile(r"\s*[-_|｜]\s*(?:" + "|".join(map(re.escape, SITE_NAMES)) + r")\s*$", re.I)
LEADING_JUNK_RE = re.compile(r"^[，,、|｜\-—\s:：;；]+")
TRAILING_JUNK_RE = re.compile(r"[，,、|｜\-—\s:：;；]+$")
SILENCE_HALLUCINATION_RE = re.compile(
    r"^(?:优优独播剧场.*|YoYo Television Series.*|请不吝点赞.*订阅.*转发.*|"
    r"字幕由.*提供.*|Subtitles by .*|Amara\.org.*|Thanks for watching[.!]*|"
    r"谢谢(?:大家)?观看[。!！]*)$",
    re.I,
)


class EnvironmentBlocked(RuntimeError):
    pass


class PlatformDenied(RuntimeError):
    """Explicit platform restriction, including a verified denial body."""


class DirectMediaForbidden(RuntimeError):
    """Only an unauthenticated download returned HTTP 403, without a platform denial."""


class NoSpeechDetected(RuntimeError):
    pass


def read_json(path: Path | str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: Path | str, data: dict) -> None:
    _write_atomic(Path(path), json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def run(argv: list) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(arg) for arg in argv], check=True, text=True, capture_output=True,
        encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )


SMOKE_KEYWORDS = ("环境", "测试", "通过")
TOOL_PROBES = {"ffmpeg": ["-version"], "ffprobe": ["-version"], "curl": ["--fail-with-body", "--version"], "yt-dlp": ["--version"]}
PROTECTED_TEXT = (
    "PROTECTED: 洪树跨 Skill 受保护公共资产目录（models/、runtimes/、state/）。\n"
    "请勿作为普通缓存清理或移动虚拟环境；如需释放过程缓存，请清理 ~/.cache/hongshu-work/。\n"
)


def shared_root() -> Path:
    return Path.home() / ".cache/hongshu-shared"


def shared_asr_path() -> Path:
    return shared_root() / "state/asr-ready.json"


def env_ready_path() -> Path:
    return shared_root() / "state/hongshu-content-collect.json"


def legacy_env_ready_path() -> Path:
    return Path.home() / ".cache/reach-tools/env-ready.json"


def _inside(path: Path, root: Path) -> bool:
    return path.resolve().is_relative_to(root.resolve())


def _replace(tmp, path):
    for retry in range(6):
        try:
            return tmp.replace(path)
        except PermissionError:
            if os.name != "nt" or retry == 5:
                raise
            time.sleep(.04 * (retry + 1))


def _write_atomic(path: Path, text: str | bytes, *, exclusive=False, before_replace=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="wb") as handle:
            tmp = Path(handle.name)
            handle.write(text if isinstance(text, bytes) else text.replace("\n", os.linesep).encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        if exclusive:
            os.link(tmp, path)  # Publish only a complete file and never replace a concurrent writer.
        else:
            if before_replace:
                before_replace(tmp)
            _replace(tmp, path)
            tmp = None
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def _take_lock(f, timeout, message):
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
                raise EnvironmentBlocked(message) from None
            time.sleep(min(.05, max(0, deadline - time.monotonic())))


_local = threading.local()


@contextmanager
def file_lock(path, timeout=30):
    key = hashlib.sha256(str(Path(path).resolve()).encode()).hexdigest()[:24]
    held = _local.__dict__.setdefault("held", {})
    owner = (os.getpid(), key)
    if owner in held:
        yield held[owner]
        return
    fallback = shared_root() / "state/locks"
    try:
        folder = Path("/tmp" if os.name == "posix" else tempfile.gettempdir()) / "hongshu-content-collect-locks"
        if (_inside(folder, Path.home() / ".cache/hongshu-work")
                or Path(path).name == "manifest.json" and _inside(folder, Path(path).resolve().parent)):
            raise PermissionError
        folder.mkdir(parents=True, exist_ok=True)
        handle = (folder / (key + ".lock")).open("a+b")
    except OSError:
        fallback.mkdir(parents=True, exist_ok=True)
        handle = (fallback / (key + ".lock")).open("a+b")
    with handle:
        _take_lock(handle, timeout, "同一文件正在写入，等待超时，请稍后续跑")
        held[owner] = Path(handle.name)
        try:
            yield held[owner]
        finally:
            del held[owner]


def alive(pid):
    if type(pid) is not int or not 0 < pid <= 0x7fffffff:
        return True  # Legacy or unknown owner. Never reclaim on a timer.
    if os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x100000, False, pid)
        if not handle:
            return ctypes.get_last_error() != 87
        with_handle = ctypes.c_void_p(handle)
        try:
            return kernel.WaitForSingleObject(with_handle, 0) != 0
        finally:
            kernel.CloseHandle(with_handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def retry_in_progress(data, *, interrupted=False):
    sig = data.get("media_sig")
    return any(r.get("status") == "started" and (not sig or r.get("media_sig") in (None, "", sig))
               and (not interrupted or not alive(r.get("pid"))) for r in data.get("excerpt_retries") or [])


def in_progress(data, *, interrupted=False):
    check, budget = data.get("recheck") or {}, data.get("acquisition") or {}
    return (retry_in_progress(data, interrupted=interrupted)
            or check.get("status") == "pending" and (not interrupted or not alive(check.get("pid")))
            or not interrupted and any(a.get("outcome") == "pending" for a in [*(budget.get("attempts") or []), budget.get("visual") or {}]))


def active_flags(lock):
    for flag in lock.parent.glob(lock.name + ".*"):
        if (m := re.fullmatch(r"\.(?:edit|render)\.(\d+)-\d+", flag.name[len(lock.name):])) and not alive(int(m[1])):
            continue
        yield flag


@contextmanager
def state_lock(path, *, allow_render=False):
    with file_lock(path) as lock:
        own = f"{os.getpid()}-{threading.get_ident()}"
        for flag in active_flags(lock):
            if flag.name.endswith("." + own) or allow_render and ".render." in flag.name:
                continue
            raise RuntimeError("同篇正在处理，保留现场，完成后重试")
        yield lock


@contextmanager
def activity(path, *, render=False, accept_pending=False):
    # A transient intent, not an open lock. Other renders and excerpt jobs may overlap.
    with state_lock(path, allow_render=render) as lock:
        data = read_json(path) if path.is_file() else {}
        if not render and not accept_pending and in_progress(data):
            raise RuntimeError("获取或补转在途，不能改写同篇材料")
        kind = "render" if render else "edit"
        flag = lock.with_name(f"{lock.name}.{kind}.{os.getpid()}-{threading.get_ident()}")
        if flag.exists():
            fd = None
        else:
            fd = os.open(flag, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_TEMPORARY", 0), 0o600)
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
            if os.name != "nt":
                flag.unlink(missing_ok=True)


def update_manifest(path, updater, *, create_if_missing=False):
    path = Path(path)
    with state_lock(path, allow_render=True):
        data = {} if create_if_missing and not path.exists() else read_json(path)
        saved = data.get("status") == "saved"
        changes = updater(data)
        if isinstance(changes, dict):
            data.update(changes)
        if saved and data.get("status") != "saved":
            raise ValueError("已保存任务不能回退")
        write_json(path, data)
        return data


def _save_state(path: Path, data: dict) -> None:
    cache = Path.home() / ".cache"
    for forbidden in (cache / "reach-tools", cache / "reach-models", cache / "hongshu-work"):
        if _inside(path, forbidden):
            raise ValueError("旧共享或过程缓存目录禁止写入凭证")
    sroot = shared_root()
    if _inside(path, sroot) and not (sroot / "PROTECTED.txt").is_file():
        _write_atomic(sroot / "PROTECTED.txt", PROTECTED_TEXT)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if path == shared_asr_path():
        with asr_lock(timeout=2):
            try:
                path.lstat()
            except FileNotFoundError:
                _write_atomic(path, text, exclusive=True)
        return
    if path.is_symlink():
        raise ValueError("请核对本项凭证路径")
    _write_atomic(path, text)


def persistent_app_dir() -> Path:
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library/Application Support/HongshuCollect"
    if system == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local"))
        return base / "HongshuCollect"
    return Path.home() / ".local/share/hongshu-collect"


def dedicated_chrome_profile() -> Path:
    recorded = (_read_state(env_ready_path()) or _read_state(legacy_env_ready_path())).get("chrome_profile")
    if recorded and Path(recorded).is_dir():
        return Path(recorded)
    app_dir = persistent_app_dir()
    saved = _read_state(app_dir / "launcher-meta.json").get("profile")
    return Path(saved) if saved and Path(saved).is_dir() else app_dir / "chrome-profile"


def dedicated_chrome_launcher() -> Path:
    names = {"Darwin": "采集浏览器.app", "Windows": "采集浏览器.lnk"}
    return persistent_app_dir() / names.get(platform.system(), "open-collect-browser.sh")


def _default_chrome_path() -> str:
    if recorded := _recorded_tool("chrome"):
        return recorded
    system = platform.system()
    if system == "Darwin":
        p = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        return str(p) if p.is_file() else ""
    if system == "Windows":
        for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            if root:
                p = Path(root) / "Google/Chrome/Application/chrome.exe"
                if p.is_file():
                    return str(p)
        return ""
    return shutil.which("google-chrome") or shutil.which("chromium") or ""


def work_dir_with_fallback(target: Path, fallback_dir: Path, *, resolve_first: bool = False) -> Path:
    try:
        if resolve_first:
            target = target.resolve()
        target.mkdir(parents=True, exist_ok=True)
        if not os.access(target, os.W_OK):
            raise PermissionError(f"目录不可写：{target}")
        return target if resolve_first else target.resolve()
    except OSError:
        fallback = Path(tempfile.gettempdir()).resolve() / fallback_dir
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def default_work_root(platform_key: str, item_key: str = "") -> Path:
    suffix = Path(platform_key) / item_key
    return work_dir_with_fallback(
        Path.home() / ".cache/hongshu-work/hongshu-content-collect" / suffix,
        Path("hongshu-work/hongshu-content-collect") / suffix,
    )


def _probe_local_chrome(node: str, *, wait_for_launch: bool = False) -> dict:
    cmd = [node, str(Path(__file__).with_name("browser_collect.js")), "probe"]
    if wait_for_launch:
        cmd.append("wait")
    env = {k: v for k, v in os.environ.items() if k not in ("HONGSHU_CHROME_URL", "REACH_CHROME_URL")}
    result = subprocess.run(cmd, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=40)
    if not result.stdout.strip():
        raise EnvironmentBlocked(safe_error(RuntimeError(result.stderr or "无法核验专用浏览器")))
    data = json.loads(result.stdout)
    if data["status"] == "connected":
        data["port"] = urlsplit(data["endpoint"]).port
    return data


CHROME_FLAGS = ("--profile-directory=Default --remote-debugging-port=0 --mute-audio --no-first-run "
                "--no-default-browser-check --disable-backgrounding-occluded-windows about:blank")


def _shortcut(script, link, **env):
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, capture_output=True,
                   text=True, env={**os.environ, "REACH_LNK": str(link), **env})


def env_browser_launcher(chrome_path: str = "", launch: bool = False, node_path: str = "") -> dict:
    chrome = str(Path(chrome_path).expanduser().resolve()) if chrome_path else _default_chrome_path()
    if not chrome or not Path(chrome).is_file():
        raise EnvironmentBlocked("缺 Google Chrome，请先确认安装官方版")
    app_dir = persistent_app_dir()
    profile = dedicated_chrome_profile()
    launcher = dedicated_chrome_launcher()
    base = {"launcher": str(launcher), "profile": str(profile), "chrome": chrome, "port": 0}
    try:
        app_dir.mkdir(parents=True, exist_ok=True)
        profile.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        denial = exc
        if not isinstance(exc, PermissionError) and exc.errno == errno.EEXIST and exc.filename:
            try:
                os.stat(exc.filename)
            except OSError as probe_error:
                denial = probe_error
        if isinstance(denial, PermissionError) or denial.errno in (errno.EACCES, errno.EPERM):
            return {"status": "needs_permission", **base, "message": "当前会话缺少访问采集浏览器目录的权限"}
        return {"status": "launcher_build_failed", **base, "message": f"未能准备专用采集浏览器目录：{safe_error(exc)}"}
    meta_path = app_dir / "launcher-meta.json"
    meta = {**base, "flags": CHROME_FLAGS}
    system = platform.system()
    if not launcher.exists() or not meta.items() <= _read_state(meta_path).items():
        try:
            with tempfile.TemporaryDirectory(dir=app_dir) as tmp_dir:
                staged = Path(tmp_dir) / launcher.name
                cmd = f"{shlex.quote(chrome)} --user-data-dir={shlex.quote(str(profile))} {CHROME_FLAGS} >/dev/null 2>&1 &"
                if system == "Darwin":
                    run(["osacompile", "-o", str(staged), "-e", "do shell script " + json.dumps(cmd, ensure_ascii=False)])
                    if not (staged / "Contents/MacOS").is_dir():
                        raise RuntimeError("osacompile 未生成有效应用包")
                elif system == "Windows":
                    ps = """$ws=New-Object -ComObject WScript.Shell
$sc=$ws.CreateShortcut($env:REACH_LNK)
$sc.TargetPath=$env:REACH_CHROME
$sc.Arguments=$env:REACH_ARGS
$sc.IconLocation=$env:REACH_CHROME+',0'
$sc.Save()"""
                    args = f'--user-data-dir="{profile}" {CHROME_FLAGS}'
                    _shortcut(ps, staged, REACH_CHROME=chrome, REACH_ARGS=args)
                    if not staged.is_file():
                        raise RuntimeError("快捷方式生成失败")
                else:
                    staged.write_text(f"#!/bin/sh\nexec {cmd}\n", encoding="utf-8")
                    staged.chmod(0o755)
                if system == "Darwin" and launcher.exists():
                    backup = app_dir / f".{launcher.name}.prev"
                    shutil.rmtree(backup, ignore_errors=True)
                    launcher.rename(backup)
                    try:
                        staged.rename(launcher)
                    except Exception:
                        if not launcher.exists():
                            backup.rename(launcher)
                        raise
                    shutil.rmtree(backup, ignore_errors=True)
                else:
                    staged.replace(launcher)
            write_json(meta_path, meta)
        except Exception as exc:
            return {"status": "launcher_build_failed", **base, "message": f"启动器生成失败，勿改 Chrome 参数：{safe_error(exc)}"}
    if not launch:
        return {"status": "ready", **base}
    node = node_path or executable("node")
    probe = _probe_local_chrome(node)
    if probe["status"] != "needs_launch":
        return {**base, **probe}
    try:
        if system == "Darwin":
            run(["open", str(launcher)])
        elif system == "Windows":
            _shortcut("Start-Process -FilePath $env:REACH_LNK", launcher)
        else:
            subprocess.Popen([str(launcher)], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as exc:
        detail = str(getattr(exc, "stderr", "") or exc)
        launch_denied = is_environment_error(exc) or (
            system == "Darwin" and bool(re.search(
                r"(?<!\d)-(?:10810|10826|1743)(?!\d)|kLSNoLaunchPermissionErr|not allowed to send Apple events"
                r"|\b(?:EPERM|EACCES)\b|access (?:is )?denied|sandbox.{0,60}(?:den(?:y|ied)|violation)", detail, re.I | re.S,
            ))
        ) or (
            system == "Windows" and (getattr(exc, "winerror", None) in (5, 740, 1260) or bool(re.search(
                r"Access is denied|UnauthorizedAccess|\b0x(?:80070005|800702e4|800704ec)\b", detail, re.I,
            )))
        )
        if launch_denied:
            return {"status": "needs_permission", **base, "message": "当前会话缺少打开采集浏览器的权限"}
        return {"status": "needs_manual_launch", **base, "message": f"自动启动失败，请点击打开：{launcher}"}
    probe = _probe_local_chrome(node, wait_for_launch=True)
    if probe["status"] == "needs_launch":
        return {"status": "needs_manual_launch", **base, "message": f"未连上，请点击打开 {launcher}，勿加 --no-sandbox"}
    return {**base, **probe}


def smoke_audio_path() -> Path:
    return Path(__file__).resolve().parents[1] / "assets/asr-smoke.wav"


def _read_state(path: Path) -> dict:
    with suppress(Exception):
        data = read_json(path) if path.is_file() else None
        if isinstance(data, dict):
            return data
    return {}


def _rec_path(rec: dict, key: str) -> str:
    if not isinstance(rec, dict):
        return ""
    alias = "asr_runtime" if key == "asr_python" else key
    for source in (rec, rec.get("tools"), rec.get("resolved_tools")):
        if isinstance(source, dict):
            value = source.get(key) or source.get(alias)
            if isinstance(value, str) and value.strip():
                with suppress(RuntimeError):
                    return str(Path(value).expanduser())
    return ""


def _recorded_tool(name: str) -> str | None:
    key = "asr_python" if name == "asr_runtime" else name
    sources = (env_ready_path(), legacy_env_ready_path())
    if key in ("ffmpeg", "ffprobe", "asr_python"):
        with suppress(OSError, ValueError, RuntimeError):
            if record := reach_runtime()["asr_proof"]:
                return _rec_path(record, key)
        sources = (shared_asr_path(), *sources)
    for path in sources:
        if (recorded := _rec_path(_read_state(path), key)) and Path(recorded).is_file():
            return recorded
    return None


MLX_FILES = ("config.json", "generation_config.json", "chat_template.json", "merges.txt", "vocab.json",
             "model.safetensors", "model.safetensors.index.json", "preprocessor_config.json", "tokenizer_config.json")
ONNX_FILES = ("conv_frontend.onnx", "encoder.int8.onnx", "decoder.int8.onnx",
              "tokenizer/merges.txt", "tokenizer/vocab.json", "tokenizer/tokenizer_config.json")
VAD_SHA256 = "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6"
ASR_VERSIONS = {"mlx-audio": "0.6.10", "sherpa-onnx": "2.0.4"}


def _sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _asr_required_files(runtime: dict) -> list[Path]:
    model, aux = runtime["model"], runtime["aux"]
    if runtime["backend"] == "mlx-audio":
        return [root / name for root in (model, aux) for name in MLX_FILES]
    return [model / name for name in ONNX_FILES] + [aux]


def asr_identity(runtime, *, full=False):
    model, aux, backend = runtime["model"], runtime["aux"], runtime["backend"]
    if full:
        if backend == "mlx-audio":
            for root, size, digest in (
                (model, 2463307541, "bf304b009cc7eca79283056f787b44c952d24ac22cec787b39732bba3c23c13c"),
                (aux, 1271924386, "be19ef8ac4326d032e7673342930b14c2df30bd68c1632493b0f563e30829f91"),
            ):
                weight = root / "model.safetensors"
                if not weight.is_file() or weight.stat().st_size != size or _sha256(weight) != digest:
                    raise EnvironmentBlocked(f"权重大小或散列不符：{root.name}")
        elif not aux.is_file() or _sha256(aux) != VAD_SHA256:
            raise EnvironmentBlocked("Silero VAD 模型 SHA-256 不符")
    for file in [Path(runtime["asr_python"]), *_asr_required_files(runtime)]:
        if not file.is_file() or not file.stat().st_size:
            raise EnvironmentBlocked(f"缺少完整运行文件：{file.name}")
        if full:
            readable_model_file(file)
    return {
        **{k: runtime[k] for k in ("os", "arch", "backend", "asr_python")},
        "model_path": str(model),
        "aligner_or_vad_path": str(aux),
    }


def _proof_paths(proof, host):
    if not isinstance(proof, dict) or proof.get("asr_smoke_verified") is not True:
        return None
    smoke = proof.get("asr_smoke")
    if not isinstance(smoke, dict) or smoke.get("passed") is False:
        return None
    text = smoke.get("text")
    if smoke.get("passed") is not True and not (isinstance(text, str) and text.strip()):
        return None
    if any(proof.get(k) != host[k] for k in ("os", "arch", "backend")):
        return None
    try:
        py, model, aux, ff, fp = (_rec_path(proof, k) for k in ("asr_python", "model_path", "aligner_or_vad_path", "ffmpeg", "ffprobe"))
        if not all((py, model, aux, ff, fp)) or not all(p.is_file() and p.stat().st_size for p in (Path(ff), Path(fp))):
            return None
        paths = dict(asr_python=py, model=Path(model).resolve(), aux=Path(aux).resolve())
        asr_identity({**host, **paths})
        return paths
    except (OSError, ValueError, RuntimeError):
        return None


def same_asr(proof, runtime, *, require_smoke_passed: bool = False) -> bool:
    paths = _proof_paths(proof, runtime)
    return bool(paths and (not require_smoke_passed or proof["asr_smoke"].get("passed") is True)
                and os.path.abspath(paths["asr_python"]) == os.path.abspath(runtime["asr_python"])
                and paths["model"] == runtime["model"] and paths["aux"] == runtime["aux"])


def executable(name: str) -> str:
    if recorded := _recorded_tool(name):
        return recorded
    win = platform.system() == "Windows"
    runtime = "sherpa-onnx/Scripts" if win else "mlx-audio/bin"
    dirs = [shared_root() / "runtimes" / runtime, Path.home() / ".cache/reach-tools" / runtime, Path.home() / ".local/bin"]
    if python := _recorded_tool("asr_python"):
        dirs.insert(0, Path(python).parent)
    if not win:
        dirs.append(Path("/opt/homebrew/bin"))
    elif local := os.getenv("LOCALAPPDATA"):
        dirs.append(Path(local) / "Microsoft/WinGet/Links")
    for directory in dirs:
        for suffix in (".exe", ".cmd", "") if win else ("",):
            if (candidate := directory / (name + suffix)).is_file():
                return str(candidate)
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"缺少运行时：{name}")
    return path


def safe_error(exc: Exception) -> str:
    message = exc.stderr if isinstance(exc, subprocess.CalledProcessError) else str(exc)
    cleaned = re.sub(r"https?://\S+", "[URL]", message or type(exc).__name__)
    cleaned = re.sub(r"(?im)^.*(?:authorization|cookie|api[_ -]?key|secret).*$", "[敏感行已隐藏]", cleaned)
    return cleaned.strip()[-1800:]


def brief_error(exc):
    message = exc.stderr if isinstance(exc, subprocess.CalledProcessError) else str(exc)
    detail = re.sub(r"""(?i)(?:https?|wss?)://\S+|(?<=["'])(?:[a-z]:)?[/\\][^"'\r\n]+|(?<![\w/\\])(?:[a-z]:)?[/\\]\S+""",
                    "[已隐藏]", str(message or type(exc).__name__))
    detail = re.sub(r"""(?i)(?:cookie|authorization|token|secret|signature|password|api[_ -]?key)["']?\s*[:=：]\s*\S.*|\bBearer\s+\S+""",
                    "[已隐藏]", detail)
    return " ".join(detail.split())[-180:]


def work_identity(url: str) -> tuple[str, ...]:
    u = urlsplit(str(url).replace("&amp;", "&"))
    if u.scheme not in ("http", "https"):
        raise ValueError("仅接受作品网页链接")
    host, path, q = (u.hostname or "").lower(), unquote(u.path), parse_qs(u.query)
    if host in ("douyin.com", "www.douyin.com"):
        m = re.fullmatch(r"/(?:video|note)/(\d+)/?", path)
        if m:
            return ("douyin", m[1])
    if host in ("xiaohongshu.com", "www.xiaohongshu.com"):
        m = re.fullmatch(r"/(?:explore|discovery/item|user/profile/[0-9a-fA-F]{24})/([0-9a-fA-F]{24})/?", path)
        if m:
            return ("xiaohongshu", m[1].lower())
    if host in ("bilibili.com", "www.bilibili.com"):
        m = re.fullmatch(r"/video/(BV[0-9A-Za-z]{10}|av\d+)/?", path)
        part = q.get("p", ["1"])
        if m and len(part) == 1 and part[0].isdigit() and int(part[0]) > 0:
            return ("bilibili", m[1], str(int(part[0])))
    for rules in NOTE_PLATFORMS:
        for rule in rules["identities"]:
            if host in rule["hosts"] and (match := re.fullmatch(rule["path"], path)):
                return (rule["kind"], match[1])
    if host == "mp.weixin.qq.com":
        keys = ("__biz", "mid", "idx")
        if path.rstrip("/") == "/s" and all(len(q.get(k, [])) == 1 for k in keys):
            return ("weixin", *(q[k][0] for k in keys))
        if re.fullmatch(r"/s/[\w-]+", path):
            return ("weixin-short", path)
    raise ValueError("链接未解析或作品身份不明确；先核实规范链接，不按标题猜配")


def same_work(left: str, right: str) -> bool:
    if left.replace("&amp;", "&") == right.replace("&amp;", "&"):
        return True
    try:
        return work_identity(left) == work_identity(right)
    except ValueError:
        return False


def _env_first(*names: str) -> str:
    return next((v.strip() for n in names if (v := os.getenv(n)) and v.strip()), "")


def reach_runtime() -> dict:
    system, arch = platform.system(), platform.machine().lower()
    processor = platform.processor().strip() or "未知"
    apple = system == "Darwin" and arch in ("arm64", "aarch64")
    portable = (system == "Linux" and arch in ("x86_64", "amd64", "aarch64", "arm64")) or (
        system == "Windows" and arch in ("amd64", "x86_64")
    )
    if not (apple or portable):
        raise EnvironmentBlocked(f"未配置支持的系统/运行架构：{system}/{arch}；不自动换后端或启用模拟层")
    cache = Path.home() / ".cache"
    sroot, ltools, lmodels = shared_root(), cache / "reach-tools", cache / "reach-models"
    python_tail = Path("Scripts/python.exe" if system == "Windows" else "bin/python")
    backend = "mlx-audio" if apple else "sherpa-onnx"
    main = "qwen3-asr-1.7b-8bit" if apple else "qwen3-asr-0.6b-int8"
    aux = "qwen3-forced-aligner-0.6b-8bit" if apple else "silero-vad/silero_vad.onnx"

    py_env = _env_first("HONGSHU_ASR_PYTHON", "REACH_ASR_PYTHON")
    model_env = _env_first("HONGSHU_ASR_MODEL", "REACH_ASR_MODEL")
    aux_env = _env_first("HONGSHU_ALIGNER_MODEL", "REACH_ALIGNER_MODEL") if apple else _env_first("HONGSHU_VAD_MODEL", "REACH_VAD_MODEL")
    proof, fallback = {}, {}
    host = dict(os=system, arch=arch, backend=backend)
    shared_rec = _read_state(shared_asr_path())
    for rec in (_read_state(env_ready_path()), shared_rec, _read_state(legacy_env_ready_path())):
        if not (paths := _proof_paths(rec, host)):
            continue
        fallback = fallback or rec
        if ((not py_env or os.path.abspath(Path(py_env).expanduser()) == os.path.abspath(paths["asr_python"]))
                and (not model_env or Path(model_env).expanduser().resolve() == paths["model"])
                and (not aux_env or Path(aux_env).expanduser().resolve() == paths["aux"])):
            proof = rec
            break
    chosen = proof or fallback
    diar = next((rec["diarization"] for rec in (proof, shared_rec)
                 if isinstance(rec.get("diarization"), dict) and (rec.get("os"), rec.get("arch")) == (system, arch)), {})
    diar_py = next((str(Path(v).expanduser()) for k in ("python", "speaker_python", "diarization_python") if isinstance(v := diar.get(k), str) and v.strip()), "")
    diar_model = next((str(Path(v).expanduser()) for k in ("model_path", "model", "speaker_model", "diarization_model") if isinstance(v := diar.get(k), str) and v.strip()), "")

    def pick(env_p: str, proof_p: str, shared_p: Path, legacy_p: Path, is_file: bool = False) -> Path:
        if env_p:
            return Path(env_p).expanduser()
        exists = Path.is_file if is_file else Path.exists
        candidates = (Path(proof_p), shared_p, legacy_p) if proof_p else (shared_p, legacy_p)
        return next(filter(exists, candidates), shared_p)

    chosen_asr_py = pick(py_env, _rec_path(chosen, "asr_python"), sroot / "runtimes" / backend / python_tail, ltools / backend / python_tail, True)
    chosen_model = pick(model_env, _rec_path(chosen, "model_path"), sroot / "models" / main, lmodels / main)
    chosen_aux = pick(aux_env, _rec_path(chosen, "aligner_or_vad_path"), sroot / "models" / aux, lmodels / aux, not apple)
    chosen_spk_py = pick(_env_first("HONGSHU_DIARIZATION_PYTHON", "REACH_DIARIZATION_PYTHON"), diar_py,
                         sroot / "runtimes/pyannote-community-1" / python_tail, ltools / "pyannote-community-1" / python_tail, True)
    chosen_spk_model = pick(_env_first("HONGSHU_DIARIZATION_MODEL", "REACH_DIARIZATION_MODEL"), diar_model,
                            sroot / "models/pyannote-community-1", lmodels / "pyannote-community-1")
    return {
        **host, "processor": processor,
        "cpu_class": "Apple Silicon" if apple else "x86-64（按运行架构）" if arch in ("x86_64", "amd64") else "ARM64（按运行架构）",
        "asr_python": str(chosen_asr_py), "asr_proof": proof,
        "aux": chosen_aux.resolve(),
        "model": chosen_model.resolve(),
        "speaker_python": str(chosen_spk_py),
        "speaker_model": chosen_spk_model.resolve(),
        "speaker_device": "mps" if apple else "cpu",
    }


def readable_model_file(path: Path) -> None:
    with path.open("rb") as handle:
        prefix = handle.read(256)
    if not prefix or prefix.startswith(b"version https://git-lfs.github.com/spec/v1"):
        raise EnvironmentBlocked(f"模型文件为空或仅为下载指针：{path}")


def check_speaker_files(runtime: dict) -> dict:
    code = r"""import json,sys,yaml
from pathlib import Path
root=Path(sys.argv[1]).resolve()
config=yaml.safe_load((root/'config.yaml').read_text(encoding='utf-8'))
params=config['pipeline']['params']
if config.get('device') not in (None, sys.argv[2]):
    raise ValueError('声纹配置固定了不适用设备；完整性/适配未通过，需获准调整配置')
files=[root/'config.yaml']
for key in ('segmentation','embedding','plda'):
    ref=params.get(key)
    if isinstance(ref,str) and ref.startswith('$model/') and '@' not in ref:
        target=root/ref[len('$model/'):]
    elif isinstance(ref,str) and Path(ref).is_absolute():
        target=Path(ref)
    elif isinstance(ref,dict) and isinstance(ref.get('checkpoint'),str) and Path(ref['checkpoint']).is_absolute() and ref.get('revision') is None:
        target=Path(ref['checkpoint'])/(ref.get('subfolder') or '')
    else:
        raise ValueError(f'{key} 不是可确认的完整本地引用；完整性未核验，不联网补取')
    if key=='plda':
        files.extend([target/'plda.npz',target/'xvec_transform.npz'])
    else:
        files.append(target/'pytorch_model.bin' if target.is_dir() else target)
for path in files:
    with path.open('rb') as handle:
        prefix=handle.read(256)
    if not prefix or prefix.startswith(b'version https://git-lfs.github.com/spec/v1'):
        raise ValueError(f'本地模型文件为空或仅为下载指针：{path}')
print(json.dumps({'path':str(root),'config_references':'checked','files':[str(p) for p in files],'model_load':'not_run'}))
"""
    return json.loads(run([runtime["speaker_python"], "-c", code, str(runtime["speaker_model"]), runtime["speaker_device"]]).stdout)


def speaker_ready_hint(runtime: dict) -> bool:
    if not Path(runtime["speaker_python"]).is_file() or not (Path(runtime["speaker_model"]) / "config.yaml").is_file():
        return False
    with suppress(Exception):
        check_speaker_files(runtime)
        return True
    return False


def probe_tool(name, tools, lookup, *, check_version=True):
    path = lookup(name)
    result = run([path, *TOOL_PROBES[name]])
    version = result.stdout.splitlines()[0] if check_version else None
    tools[name] = path
    return {"path": path, "version": version}


def probe_asr_runtime(runtime, tools):
    python, backend = runtime["asr_python"], runtime["backend"]
    probe = """
import json, sys, platform, importlib.metadata as meta
from zoneinfo import ZoneInfo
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
print(json.dumps(dict(version=meta.version(backend),timezone=str(ZoneInfo('Asia/Shanghai')))))
"""
    result = run([python, "-B", "-c", probe, backend, ASR_VERSIONS[backend], runtime["os"], runtime["arch"]])
    tools["asr_runtime"] = python
    return json.loads(result.stdout)


def check_runtime(directories: list, lookup=executable, speakers: bool = False, downloader: bool = False, require_downloader: bool = False, smoke: bool = False) -> dict:
    runtime = reach_runtime()
    errors, details, resolved_tools = [], {}, {"python": sys.executable}

    def inspect(label, action, *, optional=False):
        try:
            details[label] = action()
            if optional:
                details[label + "_ready"] = True
        except Exception as exc:
            if optional:
                details[label + "_ready"] = False
                return
            msg = str(getattr(exc, "stderr", None) or exc)
            if platform.system() == "Darwin" and re.search(r"Metal|IOAccelerator|kIOGPU|No GPU|GPU|Operation not permitted|Permission denied", msg, re.I):
                msg += "（疑似 macOS 命令沙箱拦截 GPU 或本机权限；请先申请脱离命令沙箱执行后重试，勿误判为缺少硬件或重下模型）"
            errors.append(f"{label}：{msg}")

    def writable(directory: Path | str) -> str:
        target = Path(directory).expanduser().resolve()
        target.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix=".reach-write-probe-", dir=target) as probe:
            probe.write(b"probe")
            probe.flush()
            os.fsync(probe.fileno())
        return str(target)

    if sys.version_info < (3, 11):
        errors.append("主脚本需要 Python 3.11+，请使用已配置解释器")
    inspect("timezone", lambda: str(ZoneInfo("Asia/Shanghai")))
    for index, directory in enumerate(directories):
        inspect(f"directory_{index + 1}", lambda directory=directory: writable(directory))

    for name in ("ffmpeg", "ffprobe", "curl"):
        inspect(name, lambda name=name: probe_tool(name, resolved_tools, lookup))
    if require_downloader or downloader:
        inspect("yt_dlp", lambda: probe_tool("yt-dlp", resolved_tools, lookup), optional=not require_downloader)
    inspect("asr_model", lambda: asr_identity(runtime, full=True))
    inspect("asr_runtime", lambda: probe_asr_runtime(runtime, resolved_tools))
    if speakers:
        inspect("speaker_model", lambda: check_speaker_files(runtime))
        probe = (
            "import os; os.environ['HF_HUB_OFFLINE']='1'; os.environ['PYANNOTE_METRICS_ENABLED']='0'; "
            "import json,sys,numpy,torch; from pyannote.audio import Pipeline; device=sys.argv[1]; "
            "assert device != 'mps' or torch.backends.mps.is_available(), 'MPS not available'; "
            "print(json.dumps({'python':sys.executable,'torch':torch.__version__,'device':device}))"
        )
        inspect("speaker_runtime", lambda: json.loads(run([runtime["speaker_python"], "-c", probe, runtime["speaker_device"]]).stdout))
    else:
        details["speaker_ready_hint"] = speaker_ready_hint(runtime)
    if smoke and not errors:
        def _run_smoke() -> dict:
            audio = smoke_audio_path()
            if not audio.is_file():
                raise EnvironmentBlocked(f"缺少固定中文验收音频：{audio}")
            sample, elapsed = infer_asr(audio, lookup)
            text = sample["text"].strip()
            compact = re.sub(r"[\s，。！？!?、,.：:；;\"'“”‘’]", "", text)
            if not all(keyword in compact for keyword in SMOKE_KEYWORDS):
                raise EnvironmentBlocked(f"固定短音频转写未包含预期关键词（{''.join(SMOKE_KEYWORDS)}），实得：{text!r}")
            details["asr_model"]["model_load"] = "verified"
            return {"passed": True, "text": text, "elapsed_s": round(elapsed, 2), "audio": "assets/asr-smoke.wav"}
        inspect("asr_smoke", _run_smoke)
    if errors:
        raise EnvironmentBlocked("完整后端检查未通过；先说明用途和拟配置并取得授权，不自动安装或下载：\n" + "\n".join(errors))
    return {
        "status": "ready", **asr_identity(runtime),
        "ffmpeg": resolved_tools.get("ffmpeg"), "ffprobe": resolved_tools.get("ffprobe"),
        **({"asr_smoke_verified": True, "asr_smoke": details["asr_smoke"]} if smoke else {}),
        "processor": runtime["processor"], "cpu_class": runtime["cpu_class"], "speakers_checked": speakers,
        "resolved_tools": resolved_tools, "checks": details,
        "desktop_browser_note": "抖音／小红书批量清单与媒体取源通过 browser_collect.js 连接本机已运行的专用桌面 Chrome；浏览器连接与读写需另由 browser_collect.js verify 独立验证",
        "scope": "已完成本地依赖与固定中文短音频真实转写校验；需待 browser_collect.js verify 通过后方可统一写入本机就绪记录" if smoke else "仅后端依赖和本地文件检查；浏览器、来源网络、模型加载和完整业务运行不由此证明",
    }


SHARED_TOOL_KEYS = ("chrome", *TOOL_PROBES, "asr_runtime")


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _asr_payload(runtime: dict, tools: dict, smoke: dict, *, diarization: dict | None = None, updated_at: str | None = None) -> dict:
    data = {
        "schema_version": 1, "os": runtime["os"], "arch": runtime["arch"], "backend": runtime["backend"],
        "asr_python": runtime["asr_python"], "model_path": str(runtime["model"]), "aligner_or_vad_path": str(runtime["aux"]),
        "ffmpeg": tools["ffmpeg"], "ffprobe": tools["ffprobe"], "asr_smoke_verified": True,
        "asr_smoke": smoke, "updated_at": updated_at or _utc_now(),
    }
    if isinstance(diarization, dict):
        data["diarization"] = diarization
    return data


def _share_asr(record):
    path = shared_asr_path()
    try:
        if not os.path.lexists(path):
            _save_state(path, record)
    except FileExistsError:
        pass  # A concurrent publisher won. Validate its record below.
    except (OSError, EnvironmentBlocked) as exc:
        return {"shared_ready": False, "shared_warning": f"未发布共享凭证，请核对权限与原件：{safe_error(exc)}"}
    if not _proof_paths(_read_state(path), record):
        return {"shared_ready": False, "shared_warning": "共享凭证暂不可用，保留原件，请核对路径、权限或补验，不重下模型"}
    return {"shared_ready": True}


def _local_payload(runtime: dict, tools: dict, *, agents: dict, chrome_profile: str, chrome_launcher: str, updated_at: str | None = None) -> dict:
    return {
        "schema_version": 1, "skill": "hongshu-content-collect", "os": runtime["os"], "arch": runtime["arch"],
        "browser_verified": True, "chrome": tools["chrome"], "chrome_profile": chrome_profile,
        "chrome_launcher": chrome_launcher, "node": tools.get("node", ""), "python": tools.get("python", ""),
        "curl": tools["curl"], "yt-dlp": tools["yt-dlp"], "agents": agents,
        "shared_asr_state": str(shared_asr_path()), "updated_at": updated_at or _utc_now(),
    }


def _merge_tools(browser_rec, asr_rec):
    tools = {key: _rec_path(browser_rec, key) for key in ("chrome", "node", "python", "curl", "yt-dlp")}
    for key in ("ffmpeg", "ffprobe", "asr_python"):
        tools["asr_runtime" if key == "asr_python" else key] = _rec_path(asr_rec, key) or _rec_path(browser_rec, key)
    return {key: value for key, value in tools.items() if value}


def same_browser(data, runtime):
    chrome = _rec_path(data, "chrome")
    return (isinstance(data, dict) and data.get("browser_verified") is True
            and all(data.get(k) == runtime[k] for k in ("os", "arch"))
            and bool(chrome) and Path(chrome).is_file())


def _browser_record(runtime):
    for path in (env_ready_path(), legacy_env_ready_path()):
        if same_browser(record := _read_state(path), runtime):
            return record
    return {}


def env_status(agent: str | None = None) -> dict:
    path = env_ready_path()
    try:
        runtime = reach_runtime()
        browser_rec = _browser_record(runtime)
    except Exception as exc:
        return {"status": "not_ready", "reason": safe_error(exc), "path": str(path)}
    if not browser_rec:
        return {"status": "not_ready", "reason": "未找到本机有效浏览器验收记录", "path": str(path)}
    asr_rec = runtime["asr_proof"]
    tools = _merge_tools(browser_rec, asr_rec)
    if not asr_rec:
        reason = ("保留已有共享记录，先核对所选环境、路径和权限，不重下模型" if os.path.lexists(shared_asr_path())
                  else "保留浏览器验收，仅升级转写组件并验证中文短音频")
        return {"status": "asr_upgrade_required", "reason": reason,
                "tools": {k: tools.get(k) for k in ("chrome", "node", "python")}, "agents": list(browser_rec.get("agents") or {})}
    check_keys = SHARED_TOOL_KEYS if agent else (*SHARED_TOOL_KEYS, "node", "python")
    missing = [key for key in check_keys if not tools.get(key) or not Path(tools[key]).is_file()]
    if missing:
        return {"status": "not_ready", "reason": f"登记路径无效：{', '.join(missing)}", "missing": missing}
    chrome_profile = browser_rec.get("chrome_profile") or str(dedicated_chrome_profile())
    chrome_launcher = browser_rec.get("chrome_launcher") or str(dedicated_chrome_launcher())
    shared = _share_asr(_asr_payload(runtime, tools, asr_rec["asr_smoke"], diarization=asr_rec.get("diarization")))
    with suppress(OSError):
        if not same_browser(_read_state(path), runtime):
            _save_state(path, _local_payload(runtime, tools, agents=dict(browser_rec.get("agents") or {}),
                                             chrome_profile=chrome_profile, chrome_launcher=chrome_launcher))
        elif not (shared_root() / "PROTECTED.txt").is_file():
            _write_atomic(shared_root() / "PROTECTED.txt", PROTECTED_TEXT)
    status, effective_tools = "ready", dict(tools)
    if agent:
        entry = (browser_rec.get("agents") or {}).get(agent) or {}
        agent_tools = {key: entry.get(key) or tools.get(key) for key in ("node", "python")}
        if entry.get("browser_verified") and entry.get("tools_verified") and all(p and Path(p).is_file() for p in agent_tools.values()):
            effective_tools.update(agent_tools)
        else:
            status = "needs_agent_verify"
            effective_tools = {key: tools[key] for key in SHARED_TOOL_KEYS}
    return {
        **shared, "status": status, "machine_ready": True, "agent": agent, "tools": effective_tools, "model_path": str(runtime["model"]),
        "chrome_profile": chrome_profile, "chrome_launcher": chrome_launcher,
        "path": str(path if path.is_file() else legacy_env_ready_path()),
    }


def env_mark_ready(browser_proof_path, asr_proof_path, reuse_machine_asr, agent, chrome_path, node_path, reuse_machine_browser=False):
    runtime, stamp_path = reach_runtime(), env_ready_path()
    existing = _browser_record(runtime)
    agents = dict(existing.get("agents") or {})
    if reuse_machine_browser:
        if not existing or browser_proof_path or not asr_proof_path:
            raise EnvironmentBlocked("轻升级须有本机浏览器验收记录和新转写凭证")
        chrome_path, node_path = (_rec_path(existing, key) for key in ("chrome", "node"))
    else:
        browser = read_json(browser_proof_path)
        channel = str(browser.get("channel") or "cdp-script")
        if not (channel in ("cdp-script", "host-browser") and browser.get("status") == "verified"
                and all(browser.get(k) is True for k in ("browser_connected", "page_read_ok", "file_write_ok"))
                and all(str(browser.get(k) or "").strip() for k in ("page_title", "url_checked"))):
            raise EnvironmentBlocked("浏览器读写验收凭证未通过，拒绝写入就绪记录")
        if existing and Path(chrome_path).resolve() != Path(_rec_path(existing, "chrome")).resolve():
            agents = {}
    if bool(asr_proof_path) == bool(reuse_machine_asr):
        raise ValueError("请提供 --asr-proof 或 --reuse-machine-asr，二选一")
    if reuse_machine_asr:
        asr_source = runtime["asr_proof"]
        if not asr_source:
            raise EnvironmentBlocked("缺少本机新引擎的有效验收记录，无法跳过转写验收")
        ZoneInfo("Asia/Shanghai")
        resolved = {"python": sys.executable}
        for name in TOOL_PROBES:
            probe_tool(name, resolved, executable, check_version=False)
        probe_asr_runtime(runtime, resolved)
        smoke_info = asr_source["asr_smoke"]
        diar = asr_source.get("diarization")
    else:
        asr = read_json(asr_proof_path)
        smoke_info = asr.get("asr_smoke") or (asr.get("checks") or {}).get("asr_smoke") or {}
        resolved = dict(asr.get("resolved_tools") or {})
        if not (asr.get("status") == "ready" and smoke_info.get("passed") is True
                and same_asr(asr, runtime, require_smoke_passed=True)):
            raise EnvironmentBlocked("中文短音频验收未通过或引擎、模型、运行环境与凭证不符")
        diar = asr.get("diarization") or runtime["asr_proof"].get("diarization")
    tools = {**resolved, "chrome": chrome_path if reuse_machine_browser else str(Path(chrome_path).resolve()),
             "node": node_path if reuse_machine_browser else str(Path(node_path).resolve())}
    missing = [k for k in (*SHARED_TOOL_KEYS, "node", "python") if not tools.get(k) or not Path(tools[k]).is_file()]
    if missing:
        raise EnvironmentBlocked(f"就绪登记缺少有效可执行路径：{', '.join(missing)}")
    now = _utc_now()
    if reuse_machine_browser:
        old_py, old_asr_py = _rec_path(existing, "python"), _rec_path(existing, "asr_python")
        for entry in agents.values():
            old = entry.get("python")
            if old and (runtime["os"] == "Windows" or old == old_py or not Path(old).is_file()
                        or Path(old).parent == Path(old_asr_py or "").parent):
                entry["python"] = tools["python"]
    else:
        agents[agent] = {
            "browser_verified": True, "tools_verified": True, "channel": channel,
            "node": tools["node"], "python": tools["python"],
            "verified_at": now, "endpoint": browser.get("endpoint"), "browser": browser.get("browser"),
        }
    accepted = _asr_payload(runtime, tools, smoke_info, diarization=diar, updated_at=now)
    chrome_profile = existing.get("chrome_profile") if reuse_machine_browser else str(dedicated_chrome_profile())
    chrome_launcher = existing.get("chrome_launcher") if reuse_machine_browser else str(dedicated_chrome_launcher())
    local = _local_payload(runtime, tools, agents=agents, chrome_profile=chrome_profile, chrome_launcher=chrome_launcher, updated_at=now)
    _save_state(stamp_path, {**local, **accepted})
    return {"status": "ready", "path": str(stamp_path), "shared_asr_state": str(shared_asr_path()),
            "agent": agent, "tools": tools, **_share_asr(accepted)}


def is_environment_error(exc: Exception) -> bool:
    detail = str(getattr(exc, "stderr", "") or exc)
    return isinstance(exc, (EnvironmentBlocked, PermissionError)) or bool(
        re.search(r"No module named|DLL load failed|cannot open shared object|No Metal device|MPS.*not available|Operation not permitted|Permission denied|Cannot write video metadata|file-unlink|\[sandbox\]|Read-only file system|缺少.*(?:依赖|运行时|模型)|out of memory|std::bad_alloc", detail, re.I)
    )


SR = 16000


def _mlx_segments(samples, runtime, recovery, bypass_vad):
    import numpy as np
    from mlx_audio.stt import load

    if "engine" not in runtime:
        runtime["engine"] = load(str(runtime["model"])), load(str(runtime["aux"]))
    model, aligner = runtime["engine"]
    low, high, tail = (60, 80, 90) if recovery else (105, 130, 145)
    chunks, words, pending, start = [], [], [], 0
    while start < len(samples):
        end, depth = pending.pop() if pending else (len(samples), 0)
        if not depth and end - start > tail * SR:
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
        runtime["inference"] = True
        result = model.generate(clip, language=None, temperature=0.0, max_tokens=cap)
        text = result.text if result.generation_tokens < cap else ""
        error = "转写触及生成上限，疑似截断" if result.generation_tokens >= cap else ""
        if not error and not text.strip() and result.language != [None]:
            raise RuntimeError(f"检出语种但转写为空，请复核 {start/SR:.2f}–{end/SR:.2f}s")
        empty = not text.strip() or (not bypass_vad and rms < 0.002 and len(text) <= 32 and SILENCE_HALLUCINATION_RE.fullmatch(text))
        if not error and not empty:
            items = aligner.generate(clip, text=text, language="Chinese").items
            def timeline(items, offset=0):
                return [(w.start_time + offset, w.end_time + offset) for w in items]
            def bad(times):
                return next((i for i, (a, b) in enumerate(times) if not 0 <= a <= b <= len(clip)/SR + 0.1
                             or i and (a < times[i-1][0] or b < times[i-1][1])), None)
            times = timeline(items)
            fault = bad(times)
            if fault is not None:
                # Re-align only the suspect suffix with a trusted lead-in, once.
                anchor = times[fault-1][0] if fault else 0
                split = next((i for i in range(fault) if anchor - 20 <= times[i][0] < len(clip)/SR), 0)
                sample = round(times[split][0] * SR) if split else 0
                offset = sample / SR
                suffix = [w.text for w in items[split:]]
                retry = aligner.generate(clip[sample:], text=" ".join(suffix), language="Chinese").items
                items = [*items[:split], *retry]
                times[split:] = timeline(retry, offset)
                if [w.text for w in retry] != suffix or any(w.start_time < 0 for w in retry) or bad(times) is not None:
                    error = "重对齐词序不一致或词级时间轴倒退或越界"
        if error:
            if depth >= 3 or end - start < 30 * SR:
                raise RuntimeError(f"{error}（{start/SR:.2f}–{end/SR:.2f}s）")
            pending.extend(((end, depth + 1), ((start + end) // 2, depth + 1)))
            continue
        chunks.append(dict(sample_start=start, sample_end=end, rms=rms, tokens=result.generation_tokens, language=result.language))
        if empty:
            start = end
            continue
        pos, first = 0, len(words)
        for k, item in enumerate(items):
            i = text.find(item.text, pos)
            if not item.text or i < 0 or re.search(r"[^\W_]", text[pos:i]):
                raise RuntimeError("对齐词与转写原文不一致")
            if len(words) > first:
                words[-1]["word"] += text[pos:i]
            left, right = times[k]
            pos = i + len(item.text)
            words.append(dict(word=text[:pos] if len(words) == first else item.text,
                              start=min(start/SR+left, end/SR), end=min(start/SR+right, end/SR)))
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


def _sherpa_segments(samples, runtime, recovery, bypass_vad):
    import sherpa_onnx as so

    root = runtime["model"]
    cap, limit = 512, (12 if recovery else 24) * SR
    if "engine" not in runtime:
        runtime["engine"] = so.OfflineRecognizer.from_qwen3_asr(
            conv_frontend=str(root / "conv_frontend.onnx"), encoder=str(root / "encoder.int8.onnx"),
            decoder=str(root / "decoder.int8.onnx"), tokenizer=str(root / "tokenizer"),
            provider="cpu", num_threads=4, max_total_len=1024, max_new_tokens=cap)
    recognizer = runtime["engine"]

    def regions():
        if bypass_vad:
            yield 0, len(samples)
            return
        config = so.VadModelConfig()
        config.sample_rate = SR
        config.silero_vad.model = str(runtime["aux"])
        config.silero_vad.max_speech_duration = limit / SR
        config.silero_vad.min_silence_duration = 0.5
        vad = so.VoiceActivityDetector(config, buffer_size_in_seconds=60)
        size = config.silero_vad.window_size
        for i in range(0, len(samples), size):
            vad.accept_waveform(samples[i:i+size])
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
            end = min(start+limit, b)
            stream = recognizer.create_stream()
            stream.accept_waveform(SR, samples[start:end])
            runtime["inference"] = True
            recognizer.decode_stream(stream)
            result = stream.result
            if len(result.tokens) >= cap:
                raise RuntimeError(f"语音区间 {start/SR:.2f}–{end/SR:.2f}s 转写触及上限")
            empty = not result.text.strip()
            chunks.append(dict(sample_start=start, sample_end=end, tokens=len(result.tokens), empty=empty))
            if empty:
                empty_samples += end - start
                continue
            segments.append(dict(start=start/SR, end=end/SR, text=result.text, words=[]))
    if not bypass_vad and not segments and empty_samples >= 8 * SR:
        raise RuntimeError(f"语音区间累计 {empty_samples/SR:.2f}s，转写全部为空，请复核")
    return segments, chunks


def _decode_pcm(media, ffmpeg):
    import numpy as np
    pcm = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", media, "-vn", "-ac", "1",
                          "-ar", str(SR), "-f", "s16le", "-"], check=True, stdout=subprocess.PIPE).stdout
    if not pcm:
        raise RuntimeError("未解码到音频")
    samples = np.frombuffer(pcm, dtype="<i2").astype("float32")
    samples /= 32768
    return samples


def _asr(media, ffmpeg, mode, runtime=None):
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    runtime = runtime or reach_runtime()
    samples = _decode_pcm(media, ffmpeg)
    infer = _mlx_segments if runtime["backend"] == "mlx-audio" else _sherpa_segments
    segments, chunks = infer(samples, runtime, mode == "recover", mode == "clip")
    return dict(text="".join(s["text"] for s in segments), segments=segments, no_speech=not segments,
                backend=runtime["backend"], audio_duration=len(samples)/SR, chunks=chunks)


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


def asr_handle():
    path = shared_asr_path().with_name("asr.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path.open("a+b")


@contextmanager
def asr_lock(timeout=1800):
    # The OS owns liveness: process exit releases the lock even after a crash. Never unlink its inode.
    with asr_handle() as f:
        _take_lock(f, timeout, "其他任务仍在转写或识别说话人，等待超时，请稍后续跑")
        f.truncate(0)
        f.write(json.dumps(dict(pid=os.getpid(), started_at=time.time())).encode())
        f.flush()
        yield


def check_truncation(stderr):
    if re.search(r"Result is truncated|Truncating .*audio|exceeds max_total_len", stderr, re.I):
        raise RuntimeError("转写触及上下文或生成上限，请复核该音频")


@asr_lock()
def infer_asr(media, lookup, mode="normal"):
    started = time.perf_counter()
    runtime = reach_runtime()
    result = run([runtime["asr_python"], "-B", Path(__file__).resolve(), "_asr", media, lookup("ffmpeg"), mode])
    check_truncation(result.stderr)
    data = json.loads(result.stdout)
    validate_asr(data)
    return data, time.perf_counter() - started


def run_asr(media: Path, work: Path, lookup=executable, *, recovery=False, bypass_vad=False) -> tuple[Path, float]:
    sig = media_signature(media)
    data, elapsed = infer_asr(media, lookup, "clip" if bypass_vad else "recover" if recovery else "normal")
    output, manifest = work / "asr.json", work / "manifest.json"
    with state_lock(manifest):
        check_edit(manifest, media, sig)
        write_json(output, data)
    return output, elapsed


def run_clip_asr(media: Path, work: Path, start: float, end: float, lookup=executable, *, runtime=None) -> tuple[Path, Path, float]:
    clip = work / "clip.wav"
    run([lookup("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error", "-ss", str(start), "-i", str(media), "-t", str(end - start), "-vn", "-ac", "1", "-ar", "16000", str(clip)])
    asr_path = work / "asr.json"
    if runtime is None:
        asr, seconds = infer_asr(clip, lookup, "clip")
    else:
        tick = time.perf_counter()
        # Include native backend warnings in the current clip only.
        with tempfile.TemporaryFile() as log, os.fdopen(os.dup(2), "wb") as original:
            os.dup2(log.fileno(), 2)
            try:
                asr = _asr(clip, lookup("ffmpeg"), "clip", runtime)
            finally:
                sys.stderr.flush()
                os.dup2(original.fileno(), 2)
            log.seek(0)
            check_truncation(log.read().decode("utf-8", "replace"))
        validate_asr(asr)
        seconds = time.perf_counter() - tick
    for seg in asr["segments"]:
        for unit in [seg, *(seg.get("words") or [])]:
            for key in ("start", "end"):
                unit[key] = round(float(unit[key]) + start, 3)
    write_json(asr_path, asr)
    draft_path = work / "draft.txt"
    _write_atomic(draft_path, format_segments(asr["segments"]) + "\n")
    return asr_path, draft_path, seconds


def format_segments(segments: list[dict]) -> str:
    return "\n\n".join(f"[{s['start']:.2f}–{s['end']:.2f}s] {s['text'].strip() or '【空文本】'}" for s in segments)


@asr_lock()
def diarize(media: Path | str, work: Path | str) -> dict:
    work = Path(work)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
    runtime = reach_runtime()
    import torch
    from pyannote.audio import Pipeline

    started = time.perf_counter()
    audio = _decode_pcm(media, executable("ffmpeg"))
    converted = time.perf_counter()
    pipeline = Pipeline.from_pretrained(str(runtime["speaker_model"]))
    pipeline.to(torch.device(runtime["speaker_device"]))
    loaded = time.perf_counter()
    with torch.inference_mode():
        result = pipeline({"waveform": torch.from_numpy(audio).unsqueeze(0), "sample_rate": SR}, max_speakers=3)
    if runtime["speaker_device"] == "mps":
        torch.mps.synchronize()
    rows = [{"start": float(turn.start), "end": float(turn.end), "speaker": speaker} for turn, _, speaker in result.speaker_diarization.itertracks(yield_label=True)]
    write_json(work / "speakers.json", rows)
    return {
        "speaker_limit": 3, "speaker_limit_is_not_actual_count": True, "duration": len(audio) / SR,
        "conversion": converted - started, "model_load": loaded - converted,
        "inference": time.perf_counter() - loaded, "total": time.perf_counter() - started,
    }


def merge_transcript(asr: dict, rows: list | None = None, duration: float | None = None, *, evidence=None) -> tuple[str, int]:
    if not str(asr.get("text") or "").strip() or not asr.get("segments"):
        raise NoSpeechDetected("没有可用口播；若为无口播画面视频，请按画面原字录入并注明无口播")

    speakers = {row["speaker"] for row in (rows or []) if row.get("speaker") is not None}
    if evidence is not None:
        evidence.update(raw_speaker_count=len(speakers), unaligned_speaker_spans=[])
    if not rows or len(speakers) <= 1:
        paragraphs, current, prev_end = [], [], 0.0
        for segment in asr["segments"]:
            text = str(segment.get("text") or "")
            if not text.strip():
                continue
            start = float(segment.get("start") or 0.0)
            end = float(segment.get("end") or start)
            if not current and prev_end == 0.0 and start >= 10.0:
                paragraphs.append(f"【未覆盖 0.0–{start:.1f}s】")
            elif current and start - prev_end >= 8.0:
                paragraphs.extend(["".join(current).strip(), f"【未覆盖 {prev_end:.1f}–{start:.1f}s】"])
                current = []
            elif current and start - prev_end >= 1.5:
                paragraphs.append("".join(current).strip())
                current = []
            current.append(text)
            prev_end = max(prev_end, end)
        if current:
            paragraphs.append("".join(current).strip())
        if duration is not None and float(duration) - prev_end >= 10.0:
            paragraphs.append(f"【未覆盖 {prev_end:.1f}–{float(duration):.1f}s】")
        return ("\n\n".join(p for p in paragraphs if p) or str(asr["text"]).strip()), 1

    segments, covered = [], 0.0
    for segment in asr["segments"]:
        start, end = round(segment["start"], 2), round(segment["end"], 2)
        gap_limit = 10.0 if covered == 0.0 else 8.0
        if start >= covered + gap_limit:
            tag = f"【未覆盖 {covered:.1f}–{start:.1f}s】"
            segments.append(dict(start=covered, end=start, text=tag, uncovered=True))
        segments.append(segment)
        covered = max(covered, end)
    if duration is not None and round(duration, 2) >= covered + 10.0:
        end_d = round(duration, 2)
        tag = f"【未覆盖 {covered:.1f}–{end_d:.1f}s】"
        segments.append(dict(start=covered, end=end_d, text=tag, uncovered=True))

    utterances = []
    for segment in segments:
        if segment.get("uncovered") or not str(segment.get("text") or "").strip():
            utterances.append([None, str(segment.get("text") or "").strip() or "【空文本】"])
            continue
        words = segment.get("words") if asr.get("source") != "bilibili_subtitle" else None
        if not words:
            active = {r["speaker"] for r in rows if r["start"] < segment["end"] and r["end"] > segment["start"]}
            if len(active) != 1:
                utterances.append([None, f"【跨说话人待复核 {segment['start']:.1f}–{segment['end']:.1f}s】" + segment["text"]])
                continue
            words = [dict(segment, word=segment["text"])]
        for word in words:
            overlap = defaultdict(float)
            for row in rows:
                overlap[row["speaker"]] += max(0.0, min(word["end"], row["end"]) - max(word["start"], row["start"]))
            if max(overlap.values()) > 0:
                speaker = max(overlap, key=overlap.get)
            else:
                center = (word["start"] + word["end"]) / 2
                speaker = min(rows, key=lambda row: min(abs(center - row["start"]), abs(center - row["end"])))["speaker"]
            if utterances and utterances[-1][0] == speaker:
                utterances[-1][1] += word["word"]
            else:
                utterances.append([speaker, word["word"]])

    labels = {speaker: f"说话人{i}" for i, speaker in enumerate(dict.fromkeys(u[0] for u in utterances if u[0] is not None), 1)}
    if evidence is not None and len(labels) < len(speakers):
        evidence["unaligned_speaker_spans"] = [[r["start"], r["end"]] for r in rows if r["speaker"] not in labels]
    body = "\n\n".join(f"{(labels[speaker] + '：') if speaker is not None else ''}{text.strip()}" for speaker, text in utterances)
    return body, len(speakers) if "【跨说话人待复核" in body else len(labels)


def review_hints(data):
    if not data.get("diarized"):
        return {}
    count = data.get("speaker_count") or 0
    hints = {"multiple_speakers": count} if isinstance(count, int) and count >= 3 else {}
    if count == 1:
        hints["single_cluster"] = True
    try:
        work = Path(data["draft"]).parent
        rows = read_json(work / "speakers.json")
        evidence = data
        raw = data.get("raw_speaker_count")
        if raw is None:
            raw = len({r["speaker"] for r in rows if r.get("speaker") is not None})
            if raw > max(count, 1):
                evidence = {}
                merge_transcript(read_json(work / "asr.json"), rows, evidence=evidence)
        if max(count, raw) >= 3:
            hints["multiple_speakers"] = max(count, raw)
        if spans := evidence.get("unaligned_speaker_spans"):
            hints.update(raw_speaker_count=raw, unaligned_speaker_spans=spans)
        short = sum(r["end"] - r["start"] < .5 for r in rows)
        switches = sum(a["speaker"] != b["speaker"] for a, b in zip(rows, rows[1:]))
        if short >= max(8, len(rows) * .2):
            hints["short_spans"] = short
        if switches >= max(20, (len(rows) - 1) * .6):
            hints["switches"] = switches
    except (KeyError, TypeError, ValueError, RuntimeError, OSError, AttributeError):
        hints["speaker_evidence_incomplete"] = True
    return hints


def _next_acquisition_route(attempts: list[dict], default_first: str = "A") -> str | None:
    if len(attempts) >= 4:
        return None
    if not attempts:
        return default_first
    nxt = "A" if attempts[-1].get("route") == "B" else "B"
    return nxt if sum(a.get("route") == nxt for a in attempts) < 2 else None


def download_source(url, work, *, audio=False, save_info=False):
    options = ["-f", "bestaudio"] if audio else []
    if save_info:
        options.append("--write-info-json")
    pattern = "audio.%(ext)s" if audio else "source.%(ext)s"
    result = run([executable("yt-dlp"), "--ignore-config", "--no-playlist", *options,
                  "--retries", "0", "--extractor-retries", "0", "--fragment-retries", "0",
                  "--socket-timeout", "20", "--print", "after_move:filepath", "-o", work / pattern, url])
    if acquisition_denied(result.stderr, unauthenticated_cli=True) or not result.stdout.strip():
        raise RuntimeError(result.stderr or "yt-dlp 未产出媒体文件")
    return Path(result.stdout.strip().splitlines()[-1]).resolve()


def acquisition_failure(path, exc, *, saved_audio=False):
    if is_environment_error(exc):
        cancel_pending_acquisition(path)
        raise EnvironmentBlocked(f"本地工作目录权限或临时文件清理受限，请改用缓存工作目录或申请本机权限后重试：{safe_error(exc)}") from None
    denied = acquisition_denied(exc, unauthenticated_cli=True)
    acquisition(path, "finish", outcome="denied" if denied else "failed", detail=safe_error(exc), saved_audio=saved_audio)
    return denied


@contextmanager
def staged_links(folder):
    placed = {}
    def link(source, dest):
        stamp = source.stat()
        if dest.parent != folder or folder.resolve() != folder or not regular(source) or not stamp.st_size:
            raise ValueError("暂存文件或目录异常")
        os.link(source, dest)
        placed[dest] = stamp
    try:
        yield link
    except BaseException:
        for dest, stamp in placed.items():
            if dest.parent.resolve() == folder and dest.exists() and os.path.samestat(dest.lstat(), stamp):
                dest.unlink()
        raise


def _ensure_subtitle_audio(manifest_path: Path, data: dict, purpose: str) -> tuple[Path | None, dict | None]:
    work = manifest_path.parent
    media = Path(data.get("media") or "")
    if media.is_file():
        return media, None
    if not (data.get("subtitle_source") and data.get("url")):
        raise RuntimeError(f"缺少已保存的媒体文件，无法{purpose}")
    budget = data.get("acquisition", {})
    attempts = budget.get("attempts", [])
    if budget.get("blocked"):
        raise RuntimeError("本条获取已明确受限；不切换路线重试")
    side = budget.get("visual", {})
    nxt = _next_acquisition_route(attempts, default_first="A")
    if nxt is None or side.get("outcome") == "pending" or used_slots(budget) >= 4 or any(a["outcome"] == "pending" for a in attempts):
        raise RuntimeError("四次完整获取预算已用尽")
    if nxt == "B":
        return None, {"status": "needs_media", "route": "B", "manifest": str(manifest_path), "url": data["url"], "note": f"已保留现成字幕，请走路线 B 下载同篇音频后复跑{purpose}"}
    saved_audio = purpose == "diarize" and data.get("status") == "saved"
    with state_lock(manifest_path):
        if saved_audio and read_json(manifest_path) != data:
            raise ValueError("补音频前任务已变化")
        pending_data = acquisition(manifest_path, "begin", route="A", saved_audio=saved_audio)
    try:
        if saved_audio:
            with tempfile.TemporaryDirectory(dir=work, prefix=".audio-") as tmp:
                source = download_source(str(data["url"]), Path(tmp), audio=True)
                if source.is_symlink() or source.resolve().parent != Path(tmp) or not source.stat().st_size:
                    raise ValueError("补取音频路径或内容异常")
                media = work / ("source" + source.suffix)
                with state_lock(manifest_path), staged_links(work) as link:
                    if read_json(manifest_path) != pending_data:
                        raise ValueError("补音频期间任务已变化")
                    link(source, media)
                    data.update(acquisition(manifest_path, "finish", outcome="success", media=media, saved_audio=True))
        else:
            media = download_source(str(data["url"]), work, audio=True)
            data.update(acquisition(manifest_path, "finish", outcome="success", media=media))
        return media, None
    except Exception as exc:
        if acquisition_failure(manifest_path, exc, saved_audio=saved_audio):
            raise RuntimeError(safe_error(exc)) from None
        return None, {"status": "needs_media", "route": "B", "manifest": str(manifest_path), "url": data["url"], "error": safe_error(exc)}


def non_formal_output(output, manifest, directory=None):
    roots = (manifest.resolve().parent, Path.home() / ".cache/hongshu-work", directory)
    # Check the entry point too: resolving a directory link can leave the working tree.
    return output.is_symlink() or any(
        _inside(output, root) or _inside(output.parent, root)
        or any(_inside(p.parent, root) for p in output.parents if p.is_symlink())
        for root in roots if root is not None)


def checked_output(path, manifest, data, digest):
    if (not regular(path) or non_formal_output(path, manifest) or _sha256(path) != digest
            or work_identity(note_url(path)) != manifest_identity(data)):
        raise ValueError("正式原稿路径、身份或散列不符，停止操作")


def check_saved_audio(path, data):
    if data.get("status") != "saved" or in_progress(data) or data.get("diarized") or data.get("content_type", "视频") != "视频":
        raise ValueError("仅可为无在途操作且未分声纹的已保存视频补声纹")
    if not data.get("output") or not checked_draft(data) or not (data.get("draft_quality") or {}).get("draft_sha256"):
        raise ValueError("缺少可核验的原始底稿")
    checked_output(Path(data["output"]).expanduser(), path, data, data.get("output_sha256"))
    if data.get("media"):
        media = Path(data["media"])
        if not original_available(data) or not media.stat().st_size:
            raise ValueError("已登记媒体缺失或变动")
    elif data.get("media_sig") or not data.get("subtitle_source") or work_identity(data["url"])[0] != "bilibili":
        raise ValueError("缺少同篇媒体，不能补声纹")


def _speaker_rows(runtime, media, work):
    speech = json.loads(run([runtime["speaker_python"], "-B", str(Path(__file__).resolve()),
                             "_diarize", str(media), str(work)]).stdout)
    return speech, read_json(work / "speakers.json")


def diarize_existing(manifest_path: Path, allow_saved=False) -> dict:
    path = manifest_path.resolve()
    work, started = path.parent, time.perf_counter()
    with activity(path):
        with state_lock(path):
            data = read_json(path)
            saved = data.get("status") == "saved"
            if saved and not allow_saved:
                raise ValueError("已保存稿补声纹须显式加 --allow-saved")
            asr = Path(data.get("asr") or work / "asr.json")
            if not asr.is_file():
                raise RuntimeError("缺少已保存的 asr.json，无法就地补跑声纹")
            if saved:
                check_saved_audio(path, data)
            else:
                check_edit(path)
            digest = _sha256(asr)
        runtime = reach_runtime()
        if not speaker_ready_hint(runtime):
            return dict(status="speaker_unavailable", manifest=str(path), asr=str(asr),
                        note="当前环境未配置完整本地声纹模型或运行环境，已保留单轨文本；请依据问答语义与 asr.json 停顿切分对话并在简报说明")
        media, pending = _ensure_subtitle_audio(path, data, "diarize")
        if pending:
            return pending
        sig = media_signature(media)
        def current():
            latest = read_json(path) if saved else check_edit(path, media, sig)
            if latest != data or _sha256(asr) != digest:
                raise ValueError("补声纹期间任务或转写已变化")
            if saved:
                check_saved_audio(path, latest)
            return latest
        with state_lock(path):
            current()
        with tempfile.TemporaryDirectory(dir=work, prefix=".diarize-staging-") as tmp:
            stage = Path(tmp)
            speech, rows = _speaker_rows(runtime, media, stage)
            duration, evidence = speech["duration"], {}
            body, count = merge_transcript(read_json(asr), rows, duration, evidence=evidence)
            with state_lock(path), staged_links(work) as link:
                latest = current()
                latest.update(evidence, speaker_count=count, speaker_limit=3, diarized=True)
                timings = latest.setdefault("timings", {})
                timings["diarization_followup"] = round(time.perf_counter() - started, 3)
                if saved:
                    draft = work / "draft.speakers.txt"
                    _write_atomic(stage / draft.name, body + "\n")
                    link(stage / "speakers.json", work / "speakers.json")
                    link(stage / draft.name, draft)
                    latest["draft_quality"]["speakers_sha256"] = _sha256(work / "speakers.json")
                    latest.update(speaker_draft=str(draft), speaker_draft_sha256=_sha256(draft), pending_finalize="diarization")
                    extra = dict(pending_finalize=True, speaker_draft=str(draft), speaker_draft_sha256=latest["speaker_draft_sha256"],
                                 note="声纹参考稿已生成，核对后请重新 finalize")
                else:
                    draft = Path(latest.get("draft") or work / "draft.txt")
                    backup = work / "draft.single.txt"
                    if draft.is_file() and not backup.exists():
                        shutil.copy2(draft, backup)
                    (stage / "speakers.json").replace(work / "speakers.json")
                    quality = write_draft(draft, body, duration, speaker_work=work)
                    latest.update(media_sig=sig, duration=duration, draft=str(draft), draft_quality=quality)
                    extra = dict(draft=str(draft), draft_quality=quality, timings=timings)
                (write_json if saved else commit_prepared)(path, latest)
        return dict(status="diarized", manifest=str(path), speaker_count=count,
                    review_hints=review_hints(latest), **extra, **evidence)


def used_slots(budget):
    side, checks = side_count(budget.get("visual")), budget.get("recheck_count", 0)
    if any(type(n) is not int or n < 0 for n in (side, checks)) or budget.get("visual") and not side:
        raise ValueError("获取计数异常")
    return len(budget.get("attempts", [])) + side + checks


def can_fetch_side(budget, refresh):
    side, attempts = budget.get("visual", {}), budget.get("attempts", [])
    return (not budget.get("blocked") and used_slots(budget) < 4
            and not any(a["outcome"] == "pending" for a in attempts)
            and (not side or refresh and side_count(side) == 1 and side["outcome"] == "failed"))


def side_count(side):
    return side.get("count", 1) if side else 0


def discard_side(folder, stem, f):
    with suppress(OSError):
        if f and f.parent == folder and f.stem == stem and not f.is_symlink() and f.resolve() == f and f.is_file() and f.stat().st_nlink == 1:
            f.unlink(missing_ok=True)


def check_side_track(track, data, strict=None):
    if strict is None:
        strict = data.get("acquisition", {}).get("visual", {}).get("strict")
    if strict is not None:
        duration = float(data["duration"])
        if not track or not abs(track["duration"] - duration) <= (0.6 if strict else max(3.0, duration * .05)):
            raise ValueError("旁路视频轨或时长不符")


def transfer_failure(exc, platform):
    if not (isinstance(exc, (EnvironmentBlocked, OSError)) or is_environment_error(exc)):
        denied = isinstance(exc, PlatformDenied) if platform == "douyin" else acquisition_denied(exc) or acquisition_denied(exc, True)
        return "denied" if denied else "failed"


def fetch_side_visual(path, folder, binding, probe, data, download, *, refresh=False):
    if folder.is_symlink() or (folder := folder.resolve()) != path.resolve().parent / "visual":
        raise ValueError("旁路视频须放入本篇画面目录")
    folder.mkdir(exist_ok=True)
    stem, f = os.urandom(6).hex(), None
    with state_lock(path, allow_render=True):
        data = read_json(path)
        duration = float(data.get("duration") or 0)
        if not 0 < duration < float("inf") or visual_binding(data) != binding:
            raise ValueError("任务、画面身份或时长不符")
        budget = data.setdefault("acquisition", {})
        side = budget.get("visual", {})
        if in_progress(data) or not can_fetch_side(budget, refresh):
            raise RuntimeError("已补取、受限、存在待核获取或预算已用尽")
        pending = dict(outcome="pending", count=side_count(side)+1)
        budget["visual"] = pending
        write_json(path, data)
    outcome = None
    try:
        f, strict = download(folder, stem)
        if f.parent != folder or f.resolve()!=f or f.stem!=stem or f.suffix not in (".mp4",".webm",".mkv") or f.stat().st_nlink != 1:
            raise ValueError("旁路文件与本篇不符")
        meta = probe_media(f, expected_duration=duration, strict_duration=strict)
        if "video" not in meta["streams"] or not meta["duration"]:
            raise ValueError("旁路视频轨或时长不符")
        rel, sig, digest = "visual/"+f.name, media_signature(f), _sha256(f)
        # One verified transfer. Retry only local decoding, never another download.
        outcome = "local_check"
        t = probe(f)
        outcome = "failed"
        check_side_track(t, data, strict)
        outcome = "success"
    except Exception as exc:
        if outcome == "local_check" and not isinstance(exc, PlatformDenied):
            raise
        discard_side(folder, stem, f)
        outcome = transfer_failure(exc, binding["identity"][0])
        raise
    finally:
        def finish(latest):
            budget = latest["acquisition"]
            if budget.get("visual") != pending or visual_binding(latest) != binding or latest.get("duration") != data.get("duration"):
                raise RuntimeError("任务已变化，停止登记")
            if outcome:
                budget["visual"]["outcome"] = outcome
            elif side:
                budget["visual"] = side
            else:
                budget.pop("visual")
            if outcome == "denied":
                budget["blocked"] = True
            if outcome in ("success", "local_check"):
                budget["visual"]["strict"] = strict
                v = current_visual(latest, binding, folder.parent)
                v.update(binding=binding, stream=rel, media_sig=sig, status="pending_review")
                v.setdefault("files", {})[rel] = digest
        try:
            update_manifest(path, finish)
        except Exception:
            discard_side(folder, stem, f)
            raise
    return f, t


def acquisition(path: Path | str, action: str, route: str | None = None, outcome: str | None = None, detail: str = "", media: Path | str | None = None, info: dict | None = None, *, fetched=None, saved_audio=False) -> dict:
    path = Path(path)
    with state_lock(path):
        data = {} if not path.is_file() and action in ("begin", "skip") else read_json(path)
        if saved_audio and (data.get("status") != "saved" or data.get("media") or data.get("media_sig")
                            or not data.get("subtitle_source") or work_identity(data["url"])[0] != "bilibili"):
            raise ValueError("仅允许为已保存的 B 站纯字幕补取音频")
        if (data.get("status") == "saved" and not saved_audio) or retry_in_progress(data):
            raise RuntimeError("已保存或仍在补转，不能改写媒体")
        budget = data.setdefault("acquisition", {"attempts": []})
        attempts = budget.setdefault("attempts", [])
        if budget.get("blocked"):
            raise RuntimeError("本条获取已明确受限；不切换路线重试")
        pending = attempts and attempts[-1]["outcome"] == "pending"
        side = budget.get("visual", {})
        if action in ("begin", "skip") and (side.get("outcome") == "pending" or used_slots(budget) >= 4):
            raise RuntimeError("获取尚未结束或共享预算已用尽")
        if action == "begin":
            if pending:
                raise RuntimeError("上次获取结果未知；先核实并结束该次，不重复获取")
            if attempts and attempts[-1]["outcome"] == "success":
                raise RuntimeError("本条已取得媒体；复用现有材料")
            if route not in ("A", "B") or sum(a.get("route") == route for a in attempts) >= 2:
                raise RuntimeError("四次完整获取预算已用尽或路线参数无效")
            if attempts:
                last = attempts[-1]
                douyin = last.get("plain_403") or str(data.get("url", "")).startswith("https://www.douyin.com/")
                if route == "B" and douyin and last.get("plain_403_verified") is not True:
                    raise RuntimeError("未核实普通 403 响应，暂停 B 路线")
                expected = _next_acquisition_route(attempts)
                if route != expected:
                    raise RuntimeError(f"下一次只能使用实际可用的 {expected} 路径；没有该能力则保留缺口")
            attempts.append({"route": route, "outcome": "pending"})
        elif action == "skip":
            nxt = _next_acquisition_route(attempts, default_first="B")
            if pending or (attempts and attempts[-1]["outcome"] == "success") or nxt != "B" or not detail:
                raise RuntimeError("仅能说明实际缺失原因后跳过尚未开始的 B 槽位")
            attempts.append({"route": "B", "outcome": "unavailable", "detail": detail})
        elif action == "finish":
            if not pending:
                raise RuntimeError("没有等待核实的获取尝试")
            if outcome not in ("success", "failed", "denied"):
                raise ValueError("outcome 必须为 success/failed/denied")
            if outcome == "success":
                file = Path(media).expanduser().resolve() if media else None
                if file is None or not file.is_file() or not file.stat().st_size:
                    raise ValueError("成功须提供实际非空媒体文件")
                signature = media_signature(file)
                if data.get("media_sig") and data["media_sig"] != signature:
                    raise ValueError("媒体已变化，请通过 prepare 显式换媒体")
                data["media"] = str(file)
                if saved_audio:
                    data["media_sig"] = signature
                if fetched or (fetched is None and (attempts[-1]["route"] == "A" or data.get("import_target") == str(file))):
                    attempts[-1]["download_sig"] = signature
                if info is not None:
                    data["source_info"] = info
            attempts[-1].update(outcome=outcome, detail=detail)
            if outcome == "denied":
                budget["blocked"] = True
        else:
            raise ValueError("action 必须为 begin/finish/skip")
        write_json(path, data)
        return data


def cancel_pending_acquisition(path: Path):
    with state_lock(path):
        data = read_json(path)
        attempts = (data.get("acquisition") or {}).get("attempts") or []
        if attempts and attempts[-1].get("outcome") == "pending":
            attempts.pop()
            write_json(path, data)


def acquisition_denied(exc: Exception | str, unauthenticated_cli: bool = False) -> bool:
    if isinstance(exc, PermissionError):
        return False
    detail = str(getattr(exc, "stderr", "") or exc)
    if unauthenticated_cli:
        return bool(re.search(r"付费|试看|会员专享|仅限会员|only the preview|supporter-only|premium members only|members-only|video is private|HTTP (?:Error )?404|已删除|does not exist", detail, re.I))
    return bool(re.search(r"access denied|forbidden|HTTP (?:Error )?(?:401|403)|login required|sign in|captcha|安全|拒绝|风控|付费|试看|only the preview|supporter-only|premium members only", detail, re.I))


def probe_media(path: Path, *, require_audio: bool = False, expected_duration: float | None = None, strict_duration: bool = False) -> dict:
    meta = json.loads(run([executable("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-show_entries", "stream=codec_type,codec_name,duration:stream_disposition=attached_pic", "-of", "json", str(path)]).stdout)
    streams = meta.get("streams") or []
    types = [s.get("codec_type") for s in streams if not s.get("disposition", {}).get("attached_pic")]
    if not any(t in ("audio", "video") for t in types):
        raise RuntimeError("媒体文件不包含可解码音视频轨道")
    if require_audio and "audio" not in types:
        raise RuntimeError("媒体文件缺少音轨（疑似纯画面分轨）")
    dur = float((meta.get("format") or {}).get("duration") or 0)
    if strict_duration and not require_audio and not dur > 0:
        raise RuntimeError("缺少旁路视频容器时长")
    dur = dur or max((float(s.get("duration") or 0) for s in streams), default=0.0) or None
    if strict_duration and (expected_duration is None or float(expected_duration) <= 0 or dur is None):
        raise RuntimeError("未确认归属的备用音轨缺少精确播放器时长供交叉核对，拒绝盲用")
    if expected_duration is not None and float(expected_duration) > 0 and dur is not None:
        exp = float(expected_duration)
        tol = 0.6 if strict_duration else max(3.0, exp * 0.05)
        if not abs(dur - exp) <= tol:
            raise RuntimeError(f"媒体时长（{dur:.1f}s）与当前作品播放器时长（{exp:.1f}s）不符，疑似混入相邻视频")
    return {"duration": dur, "streams": types}


def _douyin_403(raw: bytes) -> str:
    text = html.unescape(raw.decode("utf-8-sig", errors="replace"))
    if len(raw) > 16384 or "\0" in text or "\ufffd" in text:
        return "unknown"
    if re.search(r"login required|sign in|access denied|unauthorized|permission denied|captcha|rate limit|too many requests|"
                 r"付费|试看|会员|私密|风控|验证|安全|受限|拒绝|登录|频繁|已删除|video is private|members-only|"
                 r"only the preview|supporter-only|premium members only|does not exist", " ".join(text.split()), re.I):
        return "denied"
    visible = re.sub(r"<[^<>]*>|\s+", "", text).lower()
    standard = re.fullmatch(r"(?:403|forbidden|403forbidden)(?:403forbidden)?(?:(?:nginx|tengine|openresty|cdn)(?:/\d+(?:\.\d+)*)?)?", visible)
    return "plain" if not text.strip() or standard else "unknown"


def fetch_verified_media(urls: str | list[str], platform: str, output: Path, state_path: Path | None = None, route: str | None = "auto", timeout: int = 180, *, require_audio: bool = False, expected_duration: float | None = None, attributed_urls: set[str] | None = None, info_json: Path | None = None) -> dict:
    if platform not in PLATFORM_REFERERS:
        raise ValueError(f"platform 必须为 {sorted(PLATFORM_REFERERS)} 之一")
    candidates = []
    for item in [urls] if isinstance(urls, str) else urls or []:
        url = str(item or "").strip()
        if url not in candidates and (parsed := urlsplit(url)).scheme in ("http", "https") and parsed.hostname:
            candidates.append(url)
    if not candidates:
        raise ValueError("仅接受完整 http/https 媒体直链（不能传空值或 blob: 地址）")
    output = Path(output).expanduser()
    if not output.is_absolute():
        raise RuntimeError("媒体输出必须为绝对路径")
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    part = output.with_suffix(output.suffix + ".part")

    if state_path is not None:
        sp = Path(state_path)
        chosen_route = route
        if chosen_route in (None, "", "auto"):
            attempts = ((read_json(sp).get("acquisition") or {}).get("attempts") or []) if sp.is_file() else []
            chosen_route = _next_acquisition_route(attempts, default_first="A")
            if chosen_route is None:
                raise RuntimeError("四次完整获取预算已用尽")
        acquisition(sp, "begin", route=chosen_route)
    try:
        errors: list[str] = []
        forbidden = 0
        douyin = platform == "douyin"
        flags = ["--fail-with-body", "-w", "%{http_code}"] if douyin else ["--fail"]
        for candidate in candidates:
            if douyin:
                part.unlink(missing_ok=True)
            res = subprocess.run(
                [
                    executable("curl"), "--disable", "--silent", "--show-error", *flags, "--location", "--retry", "0",
                    "--connect-timeout", "15", "--max-time", str(timeout),
                    "-H", f"Referer: {PLATFORM_REFERERS[platform]}", "-H", f"Origin: {PLATFORM_ORIGINS[platform]}",
                    "-H", f"User-Agent: {USER_AGENT}", "-o", str(part), candidate,
                ],
                text=True, capture_output=True, encoding="utf-8", errors="replace",
            )
            if res.returncode != 0:
                if res.returncode == 23 or is_environment_error(RuntimeError(res.stderr or "")):
                    raise EnvironmentBlocked(f"本地目录写入或清理受限（{output.parent}）：{safe_error(RuntimeError(res.stderr.strip() or f'curl 写入失败 ({res.returncode})'))}")
                detail = f"curl 退出码 {res.returncode}: {res.stderr.strip()}"
                if douyin:
                    code, raw = res.stdout.strip(), b""
                    if res.returncode == 22 and part.is_file():
                        with part.open("rb") as stream:
                            raw = stream.read(16385)
                        part.unlink(missing_ok=True)
                    if res.returncode == 22 and code == "403":
                        reason = _douyin_403(raw)
                        detail = f"HTTP 403 ({reason})"
                        forbidden += reason == "plain"
                        denied = reason == "denied"
                    else:
                        denied = (code in ("401", "404", "429") or acquisition_denied(detail, True) or acquisition_denied(detail)
                                  or re.search(r"rate limit|受限|验证|私密|登录|频繁", detail, re.I))
                    if denied:
                        if state_path is not None:
                            acquisition(state_path, "finish", outcome="denied", detail=safe_error(RuntimeError(detail)))
                        raise PlatformDenied(detail)
                errors.append(detail)
                continue
            if not part.is_file() or not part.stat().st_size:
                errors.append("下载结果为空文件")
                continue
            try:
                unattr = attributed_urls is not None and candidate not in attributed_urls
                probed = probe_media(part, require_audio=require_audio, expected_duration=expected_duration, strict_duration=unattr)
            except Exception as probe_exc:
                if douyin and (is_environment_error(probe_exc) or isinstance(probe_exc, OSError)):
                    raise
                errors.append(safe_error(probe_exc))
                continue
            with state_lock(state_path or output):
                if state_path:
                    current = read_json(state_path)
                    attempts = current["acquisition"]["attempts"]
                    if (current.get("status") == "saved" or current.get("media_sig")
                            or not attempts or attempts[-1] != dict(route=chosen_route, outcome="pending")):
                        raise ValueError("媒体或获取状态已变化，停止替换")
                _replace(part, output)
                if state_path is not None:
                    acquisition(state_path, "finish", outcome="success", media=output, fetched=True, info=read_json(info_json) if info_json else None)
            return {"status": "downloaded", "media": str(output), "url_used": candidate, "bytes": output.stat().st_size, "duration": probed["duration"], "streams": probed["streams"]}
        if douyin and forbidden == len(candidates):
            raise DirectMediaForbidden("；".join(errors))
        raise RuntimeError("；".join(errors) if errors else "全部候选直链下载失败")
    except Exception as exc:
        with suppress(OSError if douyin else PermissionError):
            part.unlink(missing_ok=True)
        if is_environment_error(exc) or (douyin and isinstance(exc, OSError)):
            if state_path is not None:
                with suppress(Exception):
                    cancel_pending_acquisition(Path(state_path))
            if isinstance(exc, EnvironmentBlocked):
                raise
            raise EnvironmentBlocked(f"本地目录写入或清理受限（{output.parent}）：{safe_error(exc)}") from None
        if state_path is not None:
            with suppress(Exception):
                attempts = (read_json(state_path).get("acquisition") or {}).get("attempts") or []
                if attempts and attempts[-1].get("outcome") == "pending":
                    acquisition(state_path, "finish", outcome="denied" if acquisition_denied(exc, unauthenticated_cli=True) else "failed", detail=safe_error(exc))
        raise


# 只折叠部首。补充区里缺乏确定对应字的异体部件原样保留。
_RADICALS = {n: unicodedata.normalize("NFKC", chr(n)) for n in range(0x2E80, 0x2FE0)}
_RADICALS.update(str.maketrans("⺅⺉⺊⺖⺘⺜⺝⺡⺣⺦⺨⺫⺭⺰⺲⺹⺾⻂⻄⻅⻆⻈⻉⻋⻌⻏⻐⻓⻔⻖⻗⻘⻙⻚⻛⻜⻝⻠⻢⻣⻤⻥⻦⻧⻨⻩⻬⻮⻰",
                                 "亻刂卜忄扌日月氵灬丬犭目礻纟罒耂艹衤西见角讠贝车辶阝钅长门阝雨青韦页风飞食饣马骨鬼鱼鸟卤麦黄齐齿龙"))


def clean_topic_title(raw: str) -> str:
    text = re.sub(r"\s+", " ", CONTROL_WS_RE.sub("", html.unescape(str(raw or "")))).strip().translate(_RADICALS)
    if not text:
        return ""
    for _ in range(3):
        updated = PLATFORM_BOT_RE.sub("", text)
        updated = TRAILING_SITE_RE.sub("", updated)
        no_attach = TRAILING_ATTACH_RE.sub("", updated)
        if no_attach.strip():
            updated = no_attach
        updated = CJK_BEFORE_INLINE_MENTION_RE.sub("", updated)
        updated = INLINE_MENTION_RE.sub(r"\1", updated)
        updated = re.sub(r"\s+", " ", updated).strip()
        updated = TRAILING_JUNK_RE.sub("", LEADING_JUNK_RE.sub("", updated))
        if updated == text:
            break
        text = updated
    return text.strip()


def has_multi_speaker_hint(*texts: str) -> bool:
    return bool(MULTI_SPEAKER_RE.search(" ".join(str(t or "") for t in texts)))


def media_signature(path: Path) -> str:
    resolved = Path(path).expanduser().resolve()
    size = resolved.stat().st_size
    digest = hashlib.sha256()
    with resolved.open("rb") as handle:
        digest.update(handle.read(65536))
        if size > 65536:
            handle.seek(max(65536, size - 65536))
            digest.update(handle.read(65536))
    return f"{resolved}:{size}:{digest.hexdigest()[:16]}"


def recorded_media_evidence(data: dict) -> tuple[str, bool]:
    live = Path(data["media"]) if data.get("media") else None
    signature = media_signature(live) if live and live.is_file() else str(data.get("media_sig") or "")
    silence = bool(data.get("verified_silence")) and "verified_silence_sig" in data and str(data["verified_silence_sig"] or "") == signature
    return signature, silence


def explicit_media_changed(media: Path, previous: dict) -> bool:
    old_media = Path(previous["media"]).resolve() if previous.get("media") else None
    new_sig = media_signature(media) if media.is_file() and media.stat().st_size else None
    return old_media != media or bool(new_sig and previous.get("media_sig") and previous["media_sig"] != new_sig)


def saved_directory(data):
    if data.get("output"):
        return Path(data["output"]).expanduser().resolve().parent
    if data.get("output_dir"):
        return Path(data["output_dir"]).expanduser().resolve()
    raise ValueError("已保存稿缺少登记目录")


def retarget_prepared(manifest: Path, data: dict, output: Path, *, process_root: bool = False) -> None:
    with state_lock(manifest):
        latest = check_edit(manifest, replacing=True)
        if latest.get("media_sig") and recorded_media_evidence(latest)[0] != latest["media_sig"]:
            raise ValueError("原媒体已变动，停止换目录")
        if latest.get("status") != data.get("status") or latest.get("media_sig") != data.get("media_sig"):
            raise ValueError("任务已变化，停止换目录")
        if latest.get("status") == "saved":
            if saved_directory(latest) != output.expanduser().resolve():
                raise ValueError("已保存稿不能换目录，请核实原稿后用 finalize 受控替换")
            process_root = process_root or "process_root" in latest
        if process_root:
            latest["process_root"] = str(output)
        latest["output_dir"] = str(output)
        write_json(manifest, latest)
        data.clear()
        data.update(latest)


def image_count(data):
    count = data.get("expected_image_count")
    return max(count if type(count) is int else 0, len(data.get("image_urls") or []))


def image_text_count(texts):
    return len(texts) if isinstance(texts, list) and all(isinstance(t, str) for t in texts) else -1


def image_draft_body(text, images: list, *, heading: bool) -> str:
    blocks = [f"## 笔记正文\n\n{text.strip()}" if heading else str(text)] if str(text).strip() else []
    blocks.extend(f"## 【图{i}】\n\n{str(value).strip()}" for i, value in enumerate(images, 1) if str(value).strip())
    return "\n\n".join(block.strip() for block in blocks)


def write_draft(path: Path, body: str, duration: float | None = None, *, quality=None, speaker_work=None) -> dict:
    _write_atomic(path, body + "\n")
    quality = dict(quality or inspect_draft_quality(body, duration), draft_sha256=_sha256(path))
    if speaker_work:
        quality["speakers_sha256"] = _sha256(speaker_work / "speakers.json")
    return quality


def checked_draft(data: dict) -> str | None:
    path = Path(data.get("draft") or "")
    raw = path.read_bytes() if path.is_file() else None
    quality = data.get("draft_quality") or {}
    if "draft_sha256" in quality and (raw is None or hashlib.sha256(raw).hexdigest() != quality["draft_sha256"]):
        raise ValueError("原始底稿缺失或已改动，请保留现场并核对原稿，校对需使用副本")
    return raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n") if raw is not None else None


def inherit_wav(work, data, quality):
    old = data.get("draft_quality") or {}
    if "speakers_sha256" in old:
        if not regular(work / "speakers.json") or _sha256(work / "speakers.json") != old["speakers_sha256"]:
            raise ValueError("声纹记录已变化")
        quality["speakers_sha256"] = old["speakers_sha256"]
    sig = old.get("speaker_wav_sig")
    wav = work / "audio.wav"
    if (sig and wav.is_file() and not wav.is_symlink() and data.get("media_sig")
            and recorded_media_evidence(data)[0] == data["media_sig"] and media_signature(wav) == sig):
        quality["speaker_wav_sig"] = sig


def reassess_repetition(manifest, prior, output, **fields):
    with state_lock(manifest):
        prior = check_edit(manifest)
        if prior.get("status") != "invalid_draft":
            return prior
        previous = prior.get("draft_quality") or {}
        issues, digest = previous.get("issues"), previous.get("draft_sha256")
        if digest and issues and all(re.fullmatch(r"repetition_loop\(.+\)", issue) for issue in issues):
            quality = recheck_quality(prior, checked_draft(prior), manifest.parent)
            if quality["usable"]:
                return record_manifest(manifest, prior, status="prepared", draft_quality=quality, output_dir=str(output), **fields)
        return prior


def recheck_quality(data, draft, work):
    duration = None if data.get("content_type") in ("图文", "纯文字") else data.get("duration")
    quality = inspect_draft_quality(draft, duration, data)
    inherit_wav(work, data, quality)
    if "draft_sha256" in (old := data.get("draft_quality") or {}):
        quality["draft_sha256"] = old["draft_sha256"]
    return quality


def resume_task(path, old, output, platform, *, replace=False, rebuild=False, video=True):
    """Verify before retargeting. Image rebuilds and replacement media never adopt a stale draft."""
    douyin = platform == "douyin"
    state, reuse = old.get("status"), not (replace or rebuild)
    if reuse and state == "invalid_draft" and video and old.get("content_type", "视频") == "视频":
        return reassess_repetition(path, old, output, **({"process_root":str(output)} if douyin else {}))
    draft = checked_draft(old) if reuse and state in ("prepared", "saved") else None
    moved = Path(old.get("output_dir") or ".").resolve() != output
    if douyin:
        moved = old.get("id") and (old.get("output_dir") != str(output) or old.get("process_root") != str(output))
    if moved and (platform != "xiaohongshu" or reuse):
        retarget_prepared(path, old, output, process_root=douyin)
    if replace:
        return None
    if old.get("status") == "prepared" and draft is not None:
        if douyin and (quality := recheck_quality(old, draft, path.parent)) != old.get("draft_quality"):
            record_manifest(path, old, status="prepared" if quality["usable"] else "invalid_draft", draft_quality=quality)
        return old
    if old.get("status") == "no_speech" or douyin and (state == "invalid_draft" or old.get("recovery_used")):
        return old
    saved = Path(old.get("output") or "")
    if old.get("status") == "saved" and saved.is_file() and (saved.parent.resolve() == output if douyin else not moved):
        return old


def check_edit(path, media=None, signature=None, *, replacing=False):
    current = read_json(path) if path.is_file() else {}
    if in_progress(current) or current.get("status") == "saved" and not replacing:
        raise ValueError("已保存或有在途任务，停止改写")
    old = current.get("media_sig")
    if (not replacing and old and (recorded_media_evidence(current)[0] != old or signature and signature != old)
            or media and media_signature(media) != signature):
        raise ValueError("媒体已变化，停止改写")
    return current


def record_manifest(path, data, **fields):
    def merge(latest):
        if not latest:
            latest.update(data)
        if (in_progress(latest) and set(fields) != {"source_info"}
                or latest.get("media_sig") != data.get("media_sig") or latest.get("status") != data.get("status")):
            raise ValueError("任务状态已变化，停止更新")
        latest.update(fields)
    with state_lock(path):
        latest = update_manifest(path, merge, create_if_missing=True)
    data.clear()
    data.update(latest)
    return data


def commit_prepared(path, data, *, replacing=False, **fields):
    # Only the active producer owns the draft. Keep independent evidence from disk.
    with state_lock(path):
        latest = check_edit(path, replacing=replacing)
        if data.get("media_sig") and recorded_media_evidence(data)[0] != data["media_sig"]:
            raise ValueError("媒体已变化，停止登记")
        for key in ("excerpt_retries", "visual", "cleanup_artifacts", "recovery_used", "video_track",
                    "media_cleaned", "retired", "recheck", "interrupted_rechecks"):
            if key in latest:
                data[key] = latest[key]
        if latest.get("acquisition") and "acquisition" not in data:
            data["acquisition"] = latest["acquisition"]
        if replacing:
            for key in ("output", "output_sha256", "verified_silence", "verified_silence_sig", "audio_source_kind", "audio_source_sig", "video_track"):
                data.pop(key, None)
            if v := data.pop("visual", None):
                data.setdefault("cleanup_artifacts", {}).update(v.get("files", {}))
        data.update(fields)
        if data.get("status") in ("prepared", "no_speech") and data.get("content_type", "视频") == "视频":
            from visual_sheet import scenes
            visual = data.get("visual") or {}
            sig = visual["media_sig"] if visual.get("stream") else data.get("media_sig")
            cache = latest.get("scene_hint") or {}
            data["scene_hint"] = cache if sig and cache.get("signature") == sig else dict(
                scenes(data, visual, path.parent, False, cached=False), signature=sig)
        write_json(path, data)
        return data


_HAN = r"\u3400-\u9fff\U00020000-\U000323af"


def _compact(text):
    return re.sub(r"[\s，,。．.！？!?、；;：:…—\-~～()（）\[\]【】「」『』“”\"'‘’]+", "", text)


def _repetition_loops(text: str):
    compact = _compact(text)
    # 倍增排名支持两侧等长块精确比较。两种字典序的最近较小后缀给出最短周期（Lyndon 根）。
    n, ranks, levels, runs = len(compact), list(map(ord, compact)), [], set()
    while len(set(ranks)) < n:
        width = 1 << len(levels)
        levels.append((width, ranks))
        base = max(ranks) + 2  # Pack rank pairs in lexicographic order, including the -1 sentinel.
        pairs = [x * base + y for x, y in zip(ranks, ranks[width:] + [-1] * width)]
        order = {pair: i for i, pair in enumerate(sorted(set(pairs)))}
        ranks = [order[pair] for pair in pairs]
    for sign in (1, -1):
        stack = []
        for j, rank in enumerate(ranks):
            while stack and sign * ranks[stack[-1]] > sign * rank:
                i = stack.pop()
                period, left, right = j - i, i, i
                for w, block in reversed(levels):
                    if left >= w and block[left - w] == block[left - w + period]:
                        left -= w
                    if right + period + w <= n and block[right] == block[right + period]:
                        right += w
                if right - left >= period:
                    runs.add((left, period, right + period))
            stack.append(j)
    consumed = 0
    for left, size, end in sorted(runs):
        start = max(consumed, left)
        count = (end - start) // size
        if count < 2 or (size > 30 and size * count < 150):
            continue
        unit = compact[start:start + size]
        if size == 1:
            minimum = 40 if unit == "哈" else 16
        elif size <= 6 and (re.fullmatch(f"[{_HAN}]+", unit) or re.fullmatch("[A-Za-z]{2,6}", unit)):
            minimum = 8 if size == 2 or size == 3 and not unit.isascii() else 6
        else:
            minimum = 4 if size <= 30 else 2
        if count >= minimum and (size <= 30 or count * _effective_chars(unit) >= 150):
            yield unit, count
            consumed = start + size * count


def timed_tokens(asr, coarse=False):
    for seg in asr.get("segments", []):
        for w in [seg] if coarse else seg.get("words") or [seg]:
            yield float(w["start"]), float(w["end"]), w.get("word") or w.get("text", ""), w is seg


def retry_files(data):
    sig = data.get("media_sig")
    if sig and data.get("draft") and recorded_media_evidence(data)[0] == sig:
        work = Path(data["draft"]).resolve().parent
        if data.get("work_dir") and Path(data["work_dir"]).resolve() != work:
            return
        for r in data.get("excerpt_retries") or []:
            if r.get("status") != "completed" or r.get("media_sig") != sig:
                continue
            with suppress(ValueError, OSError, TypeError, KeyError):
                if files := retry_evidence(retry_folder(work, r), r):
                    yield r["start"], r["end"], *files


def phrase_span(asr, phrase, unit=None):
    spans, chars = [], []
    for a,b,text,_ in timed_tokens(asr):
        fragment = _compact(text)
        chars.append(fragment)
        spans.extend([(a,b)] * len(fragment))
    stream = "".join(chars)
    i = stream.find(phrase)
    if i < 0 or unit and stream != _compact(asr["text"]):
        return
    end = i + len(phrase)
    # Treat overlapping matches in one uninterrupted retry run as one occurrence.
    while unit and stream.startswith(unit, end):
        end += len(unit)
        if end-i > 72 or len(unit) > 1 and end-i >= 16*len(unit):
            return
    if stream.find(phrase, end-len(phrase)+1) < 0:
        return spans[i][0], spans[end-1][1]


def repeated_in_clip(data, unit, count, body):
    # Only a unique, bounded repetition independently decoded at the same time.
    phrase = unit * count
    if (not data or not data.get("asr") or not data.get("excerpt_retries") or not data.get("draft")
            or len(phrase) > 72 or len(unit) > 30
            or len(unit) > 1 and count >= 16 or _compact(body).count(phrase) != 1):
        return False
    original = Path(data["asr"])
    if (original.is_symlink() or original.resolve().parent != Path(data["draft"]).resolve().parent
            or phrase not in _compact(checked_draft(data) or "")):
        return False
    span = phrase_span(read_json(original), phrase)
    for a,b,draft,asr in retry_files(data):
        if not span or not a <= span[0] < span[1] <= b:
            continue
        proof = read_json(asr)
        match = phrase_span(proof, phrase, unit)
        if (match and a <= match[0] < span[1] and span[0] < match[1] <= b and proof.get("chunks")
                and draft.read_text(encoding="utf8").strip() == format_segments(proof["segments"])
                and proof["text"] == "".join(s["text"] for s in proof["segments"]) and phrase in _compact(proof["text"])
                and all(c["tokens"] < (512 if proof["backend"] == "sherpa-onnx" else
                        256 if c["sample_end"]-c["sample_start"] <= 16*SR else 8192) for c in proof["chunks"])):
            return True
    return False


def _has_repetition_loop(text, data=None):
    for unit, count in _repetition_loops(text):
        if not repeated_in_clip(data, unit, count, text):
            return unit * 12 if len(unit) == 1 else unit


def unverified_loop(audio, draft, data):
    return _has_repetition_loop(audio, data) or _has_repetition_loop(draft or "", data)


def _low_text_ratio(effective: int, duration: float | None) -> str | None:
    seconds = float(duration or 0)
    if seconds >= 8.0 and effective / seconds < 1.0:
        return f"low_text_ratio({effective}字/{seconds:.2f}s)"
    return None


def inspect_draft_quality(text: str, duration: float | None = None, evidence=None) -> dict:
    body = str(text or "").strip()
    issues: list[str] = []
    effective = _effective_chars(body)
    if not body:
        issues.append("empty_draft")
    elif effective == 0:
        issues.append("no_effective_text")
    bad_repl = body.count("\ufffd")
    if bad_repl > 3 or (body and bad_repl * 20 > len(body)):
        issues.append(f"replacement_chars({bad_repl})")
    fullwidth_b = body.count("\uff22")
    if "\uff22\uff22\uff22" in body or fullwidth_b >= 5:
        issues.append(f"fullwidth_B_noise({fullwidth_b})")
    loop = _has_repetition_loop(body, evidence)
    if loop:
        issues.append(f"repetition_loop({loop[:12]})")
    gaps = re.findall(r"【未覆盖[^】]*】", body)
    warning = _low_text_ratio(effective, duration)
    return {"usable": not issues, "has_loop": bool(loop), "uncovered_gaps": gaps, "issues": issues,
            "warnings": [warning] if warning else []}


def _effective_chars(text: str, *, dedupe_loops: bool = False) -> int:
    cleaned = re.sub(r"\[\d+(?:\.\d+)?[–-]\d+(?:\.\d+)?s\]", "", str(text or ""))
    cleaned = re.sub(r"(?m)^说话人\d+[：:]\s*", "", cleaned)
    cleaned = re.sub(r"【(?:(?:未覆盖|跨说话人待复核)[^】]*|空文本)】", "", cleaned)
    total = len(re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", cleaned))
    if dedupe_loops:
        total -= sum((n - 1) * _effective_chars(unit) for unit, n in _repetition_loops(cleaned))
    return total


def visual_cues(data):
    path = Path(data.get("asr") or "")
    spans, chars, hits = [], [], []
    asr = read_json(path) if path.is_file() else {}
    for a,b,text,coarse in timed_tokens(asr, asr.get("source") == "bilibili_subtitle" or data.get("subtitle_source")):
        if spans and a - spans[-1][1] > 1.5:
            chars.append("|"); spans.append((a, b, False))
        text = re.sub(r"\s+", "", text)
        chars.extend(text); spans.extend([(a, b, coarse)] * len(text))
    for m in re.finditer(r"(截图|看屏幕|打在上面|插件名字|提示词|文案模板|思维导图|"
                         r"画(?:了)?[一这那]?[个张幅]?图|画出来|坐标轴|[XY横纵]轴|柱状图|折线图|饼图|示意图|流程图|架构图|漏斗图|象限图|曲线图|"
                         r"如图所示|看[这那]?[个张幅]?图|图中(?:可以)?看到|(?:屏幕上|下面|上面|这份|这张|完整|看)(?:的)?(?:清单|表格|表))|清单|表格|插件|目录|参数|步骤|PPT", "".join(chars), re.I):
        a, b, coarse = spans[m.start()][0], spans[m.end()-1][1], any(x[2] for x in spans[slice(*m.span())])
        pad = 7 if coarse else 5
        if not hits or hits[-1]["end"] < a-pad:
            hits.append(dict(start=max(0,a-pad), end=0, strong=False, clues=[]))
        h = hits[-1]
        h.update(end=max(h["end"], b+pad), strong=h["strong"] or bool(m[1]))
        h["clues"].append(dict(term=m[0], start=a, end=b, level="segment" if coarse else "word"))
    return sorted(hits, key=lambda h: not h["strong"])


def current_visual(data, binding, work):
    v = data.setdefault("visual", {})
    old = v.get("binding") or {}
    if v and old != binding:
        files = v.get("files", {}) if dict(old, draft_sha256=binding["draft_sha256"]) == binding else {}
        stream = v.get("stream")
        keep = {}
        if stream in files and files[stream] and artifact_hash(work, stream, VISUAL_FILE) == files[stream]:
            keep = dict(stream=stream, media_sig=v["media_sig"], files={stream: files[stream]})
        for rel, digest in files.items():
            if rel != stream and digest and artifact_hash(work, rel, VISUAL_FILE) == digest:
                data.setdefault("cleanup_artifacts", {})[rel] = digest
        data["visual"] = v = keep
    return v


def track_proof(track, sig):
    return dict(media_sig=sig, duration=track["duration"], frames=track.get("nb_frames"),
                last_frame_ms=track["last_frame_ms"])


def visual_media(data, v, work):
    stream = v.get("stream")
    path = work / stream if stream else Path(data.get("media") or "")
    sig = (v if stream else data).get("media_sig")
    if path.is_symlink() or stream and (not sig or not re.fullmatch(VISUAL_FILE, stream)
            or path.resolve() != path or not sig.startswith(str(path) + ":") or not v.get("files", {}).get(stream)):
        raise ValueError("旁路路径、签名异常或媒体为软链")
    if path.is_file() and (sig and media_signature(path) != sig or stream and _sha256(path) != v["files"][stream]):
        raise ValueError("视频轨凭证已变化")
    return path, sig


def video_track(data):
    # Only a decoded V:0 stream counts. Keep the signature-bound proof after cleanup.
    from visual_sheet import probe
    v, proof = data.get("visual") or {}, data.get("video_track")
    stream = v.get("stream")
    work = Path(data.get("work_dir") or Path(data.get("draft") or data.get("asr") or "").parent).resolve()
    path, sig = visual_media(data, v, work)
    if path.is_file():
        track = probe(path)
        if stream:
            check_side_track(track, data)
        if track:
            if not sig:
                raise ValueError("缺少视频轨签名")
            for recorded in (v.get("track") or {}, proof or {}):
                if "last_frame_ms" in recorded and recorded["last_frame_ms"] != track["last_frame_ms"]:
                    raise ValueError("末帧时间与视频轨不符")
            return track_proof(track, sig)
        if stream or proof:
            raise ValueError("视频轨已失效")
    elif proof:
        track = v.get("track") or {}
        if (not sig or proof.get("media_sig") != sig or data.get("status") != "saved"
                or track.get("duration") != proof.get("duration") or track.get("nb_frames") != proof.get("frames")
                or track.get("last_frame_ms") != proof.get("last_frame_ms")):
            raise ValueError("无法核对视频轨")
        return proof
    elif (sig or stream or data.get("media")) and data.get("status") != "saved":
        raise ValueError("媒体缺失，不能跳过画面核查")


def read_frames(v, *, exclude_tail=False):
    files, read = v.get("files", {}), v.get("read", {})
    return sorted({ms for page, times in v.get("pages", {}).items()
                   if page not in v.get("crops", {}) and read.get(page) and read[page] == files.get(page)
                   and (not exclude_tail or page not in v.get("tail_pages", [])) for ms in times})


def tail_covered(v, track):
    end = round(track["duration"] * 1000)
    last = track.get("last_frame_ms", end)
    if type(last) is not int or not 0 <= last <= end:
        return False
    frames = [ms for ms in read_frames(v) if 0 <= ms < end]
    if not frames or frames[-1] > last:
        return False
    # A held final image must actually have been read, even if the preceding frame is close.
    if last <= end - 200 and frames[-1] != last:
        return False
    count = int(track.get("frames") or 0)
    if 0 < count <= 30 and len(frames) == count:
        return True
    start = max(0, end - 2000)
    if last <= start:
        return frames[-1] == last
    points = [start, *(t for t in frames if t >= start), last]
    # Window targets land on the next decoded frame. Bound rounding by one frame and 100 ms.
    gap = min(600, 501 + end // count) if count > 0 else 600
    return len(points) > 2 and frames[-1] >= min(last, end - 500) and all(b-a <= gap for a,b in zip(points, points[1:]))


def needs_overview(data, text):
    duration = float(data.get("duration") or 0)
    return (data["status"] == "no_speech" or data.get("audio_source_kind") or 0 < duration <= 30
            or _low_text_ratio(_effective_chars(text or ""), duration))


def overview_read(v, *, legacy=False):
    pages = v.get("overview_pages")
    if pages:
        return all(p in v["pages"] and p not in v.get("crops", {}) and p not in v.get("tail_pages", [])
                   and v.get("read", {}).get(p) == v["files"][p] for p in pages)
    full = read_frames(v, exclude_tail=True)
    end = (v.get("track") or {}).get("duration", 0) * 1000
    if legacy:
        return any(0 <= t < max(end-2000, end/2) for t in full)
    return end > 0 and len(full) >= 8 and max(b-a for a,b in zip([0]+full, full+[end])) <= end/8


def missing_cues(v, hits):
    frames = read_frames(v, exclude_tail=True)
    return [h for h in hits if h["strong"] and not any(h["start"]*1000 <= t <= h["end"]*1000 for t in frames)]


def visual_plan_hint(data, hits=None):
    v = data.get("visual") or {}
    if v and v.get("binding") != visual_binding(data):
        v = {}
    if needs_overview(data, checked_draft(data)) and not overview_read(v):
        return "overview"
    if missing_cues(v, visual_cues(data) if hits is None else hits):
        return "cues"
    track = video_track(data)
    return "tail" if track and not tail_covered(v, track) else "audio"


def prepare_result(data, **fields):
    result = fields or data
    if data.get("content_type", "视频") == "视频":
        result = dict(result, review_hints=review_hints(data))
        if data.get("status") in ("prepared", "no_speech"):
            from visual_sheet import scenes
            result["visual_hint"] = visual_plan_hint(data)
            work = Path(data.get("work_dir") or Path(data.get("draft") or "").parent)
            result.update(scenes(data, data.get("visual") or {}, work, False))
    return result


def visual_binding(data):
    return _visual_binding(data, checked_draft(data))


def manifest_identity(data, *, require_id=False):
    key = work_identity(data["url"])
    field, expected = ("key", f"{key[1]}-p{key[2]}") if key[0] == "bilibili" else ("id", key[1])
    if key[0] not in PLATFORM_ORIGINS or (require_id or field in data) and str(data.get(field)) != expected:
        raise ValueError("凭证与作品身份不符")
    return key


def _visual_binding(data, verified_text):
    key = manifest_identity(data, require_id=True)
    bili = key[0] == "bilibili"
    sig = data.get("media_sig")
    if sig and (recorded_media_evidence(data)[0] != sig or (data.get("media") and not sig.startswith(str(Path(data["media"]).resolve()) + ":"))):
        raise ValueError("原媒体已更换")
    sub = bili and data.get("subtitle_source")
    draft = (data.get("draft_quality") or {}).get("draft_sha256")
    if not (sig or sub) or (verified_text and not draft):
        raise ValueError("缺少同篇媒体或底稿签名")
    return dict(identity=list(key), media_sig=None if sub else sig, draft_sha256=draft, subtitle_sha256=_sha256(Path(data["asr"])) if sub else None)


def video_parts(body, data, draft, *, verified_text=..., check_punctuation=False):
    parts, fence, name = {"": []}, "", ""
    for line in body.splitlines():
        if fence:
            if re.fullmatch(r" {0,3}" + fence + fence[0] + r"*\s*", line):
                fence = ""
        elif m := re.match(r" {0,3}(\x60{3,}|~{3,})", line):
            fence = m[1]
        elif m := re.fullmatch(r"\s*#+\s*(画面文字|作品文案|背景音频|画面补充)\s*#*\s*", line):
            name = m[1]
            if name in parts or not re.fullmatch(r" {0,3}##[ \t]+" + name + r"\s*", line):
                raise ValueError("画面分区标题重复或格式错误")
            parts[name] = []
            continue
        elif r"\n" in line and re.search(
                r"\\n\s*#+\s*(?:画面文字|作品文案|背景音频|画面补充)|^\s*#+\s*(?:画面文字|作品文案|背景音频|画面补充)\s*(?:\\r)?\\n",
                re.sub(r"\x60+[^\x60]+\x60+", "", line)):
            raise ValueError("画面分区标题请用真实换行，不能用字面量 \\n")
        elif check_punctuation and name in ("", "背景音频") and re.search(r"[，；、]。|。，", line):
            raise ValueError("口播出现冲突标点，请核对原句后再保存")
        parts[name].append(line)
    if fence:
        raise ValueError("代码围栏未闭合")
    mixed = len(parts) > 1
    if mixed and not data:
        raise ValueError("画面分区须用原任务 finalize 核验")
    data = data or {}
    silent = data.get("status") == "no_speech" or bool(data.get("audio_source_kind"))
    if silent and ((draft or "").strip() or not data.get("media_sig") or (data.get("status") != "no_speech" and
            (data.get("status") != "saved" or data["audio_source_kind"] != "no_speech" or data.get("audio_source_sig") != data["media_sig"]))):
        raise ValueError("无口播凭证与底稿或媒体冲突")
    v = data.get("visual") or {}
    if mixed or silent or v:
        if (v.get("status") != "reviewed" or not v.get("pages")
                or v.get("binding") != (visual_binding(data) if verified_text is ... else _visual_binding(data, verified_text))
                or not v.get("read") or v["read"] != {p: v.get("files",{}).get(p) for p in v["pages"]}
                or not all(v["pages"].values()) or not all(v["read"].values())):
            raise ValueError("须完成同篇画面核查")
    if data.get("status") in ("prepared", "saved", "no_speech"):
        if missing_cues(v, visual_cues(data)):
            raise ValueError("强画面线索须逐窗核查全画幅并登记 review")
        track = video_track(data)
        if track:
            legacy = data["status"] == "saved" and "overview_pages" not in v and not data.get("visual_version")
            if needs_overview(data, draft) and not overview_read(v, legacy=legacy):
                raise ValueError("须先完成非片尾全画幅 overview 核查")
            if not tail_covered(v, track):
                raise ValueError("最后两秒全画幅覆盖不足，请核查 tail 并登记 review")
            if "last_frame_ms" in track:
                data["visual"] = dict(v, track=dict(v["track"], last_frame_ms=track["last_frame_ms"]))
            data["video_track"] = track
    if not mixed and not silent:
        return body, False
    p = {k: "\n".join(lines).strip() for k, lines in parts.items() if k or "".join(lines).strip()}
    layout = ["画面文字"] + (["作品文案"] if "作品文案" in p else []) + ([] if silent else ["背景音频"])
    if (list(p) != layout and (silent or list(p) != ["", "画面补充"])) or not all(p.values()) or (not silent and not _effective_chars(draft or "")):
        raise ValueError("画面分区顺序、正文或音频底稿不完整")
    audio = p.pop("", "") or p.pop("背景音频", "")
    for value in p.values():
        validate_reviewed_body(value, is_transcript=False)
    return audio, True


def song_note(body, audio):
    return body.lstrip().startswith("## 画面文字") and re.fullmatch(
        r"(?:仅有|仅为|纯)?(?:背景歌曲?|背景音乐|配乐)[，、。；：\s]*无(?:作者)?口播[。！]?", audio)


def short_audio(body, audio, mixed, base, data, confirmed=True):
    if not (mixed and song_note(body, audio)):
        return (mixed or base >= 150) and 100 * _effective_chars(audio) < base * 78
    v = data.get("visual") or {}
    track = data.get("video_track")
    return not (confirmed and 0 < base < 150 and 0 < float(data.get("duration") or 0) <= 60
                and track and 0 < track["duration"] <= 60 and data.get("media_sig")
                and data.get("verified_silence_sig") == data["media_sig"] and recorded_media_evidence(data)[1]
                and overview_read(v) and tail_covered(v, track))


def validate_reviewed_body(body: str, draft_text: str | None = None, is_transcript: bool = True, *, verified_gaps: list[tuple[float, float]] | None = None, verified_silence: bool = False, duration: float | None = None, video_manifest=None) -> dict:
    text = str(body or "").strip()
    mixed = False
    if is_transcript:
        text, mixed = video_parts(text.lstrip("\ufeff").strip(), video_manifest, draft_text, check_punctuation=True)
        if mixed and not text:
            return {"reviewed_chars": len(body), "effective_chars": 0, "paragraphs": 0, "draft_effective_chars": None, "longest_unpunctuated_han": 0}
    if not text:
        raise ValueError("复核正文为空，拒绝写入")
    gap_marker = re.search(
        r"[【〔\[（(][^】〕\]）)\n]{0,40}(?:跨说话人待复核|未覆盖|空文本|原音(?:缺失|损坏|不清)|大段缺失|音频(?:缺失|损坏)|漏转|未转出)[^】〕\]）)\n]{0,40}[】〕\]）)]",
        text,
    )
    if gap_marker:
        raise ValueError(f"正文残留未核实的空档或缺失标记（{gap_marker.group(0)}）；请调 retry-excerpt 核对该时段（确系纯音乐/停顿可删标记，确有口播请补齐；若原音大段损坏缺失请停止写入正式库并单列报告）")
    bad_repl = text.count("\ufffd")
    if bad_repl > 3 or bad_repl * 20 > len(text):
        raise ValueError(f"正文包含过多替换符（{bad_repl} 处），疑似坏稿，拒绝写入")
    fullwidth_b = text.count("\uff22")
    if "\uff22\uff22" in text or fullwidth_b >= 3:
        raise ValueError(f"正文残留全角Ｂ乱码（{fullwidth_b} 处），请先清理或恢复后再保存")
    loop = unverified_loop(text, draft_text, video_manifest) if is_transcript and video_manifest else _has_repetition_loop(text)
    if loop:
        raise ValueError(f"正文检测到异常连续重复循环片段（{loop[:15]}），请先核清原音后保存")

    non_ws = re.sub(r"\s+", "", text)
    body_eff = _effective_chars(text)
    if body_eff == 0 or (len(non_ws) >= 20 and body_eff < len(non_ws) * 0.25):
        raise ValueError("正文缺少有效中英文或数字内容（疑似全角符号或占位符坏稿），拒绝写入")
    if body_eff >= 80:
        eff_only = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", text)
        if eff_only and max(Counter(eff_only).values()) > len(eff_only) * 0.45:
            raise ValueError("正文单一字符占比异常过高，疑似占位符刷屏坏稿，拒绝写入")

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    longest_unpunctuated_han = 0
    if is_transcript:
        for idx, para in enumerate(paragraphs, 1):
            p_len = len(re.sub(r"\s+", "", para))
            if p_len > 900:
                raise ValueError(f"第 {idx} 段达 {p_len} 字，超出单段 900 字上限；请按完整话题与论点自然分段")
            spans = re.sub(r'https?://[^\s<>“”"。，！？、；：（）【】\u3400-\u9fff]+', lambda m: " 链接." if m[0].endswith(".") else " 链接 ", para, flags=re.I)
            spans = re.sub(r"(?<=\d)[.,](?=\d)", "_", spans)
            for sent in re.split(r"[。！？!?]+|\.(?=\s|$|[\x22\x27”’）)\]])", spans):
                s = re.sub(r"\s+", "", sent)
                if not s:
                    continue
                commas = s.count("，") + s.count(",")
                if len(s) > 240 or (len(s) >= 160 and commas >= 16):
                    raise ValueError(f"第 {idx} 段存在连续 {len(s)} 字（{commas} 个逗号）无句末标点（。！？），疑似连写或一逗到底；请补齐句末标点并合理断句")
            # Punctuation inside an inline code span cannot mark a pause in the spoken text.
            clauses = re.sub(r"\x60+([^\x60\n]+)\x60+", lambda m: re.sub(f"[^{_HAN}]", "", m[1]), spans)
            longest = max(len(re.findall(f"[{_HAN}]", clause)) for clause in
                          re.split(r"""[，。！？、；：,.!?;:（）()《》“”"'‘’]""", clauses))
            if longest > 90:
                raise ValueError(f"第 {idx} 段连续 {longest} 个汉字无停顿标点，请按语义核对并补齐标点")
            longest_unpunctuated_han = max(longest_unpunctuated_han, longest)

    draft_eff = _effective_chars(draft_text) if draft_text else None
    draft_base_eff = _effective_chars(draft_text, dedupe_loops=True) if draft_text else None
    if draft_base_eff and short_audio(body, text, mixed, draft_base_eff, video_manifest or {}, verified_silence):
        raise ValueError(f"成稿有效字数（{body_eff}）低于草稿去重基准（{draft_base_eff}）的 78%（{body_eff / draft_base_eff:.1%}），疑似实质删段或摘要化；请保留完整原话后再保存")

    draft_gaps = [(float(a), float(b)) for a, b in re.findall(r"【未覆盖\s*(\d+(?:\.\d+)?)[–-](\d+(?:\.\d+)?)s】", str(draft_text or ""))]
    if video_manifest and video_manifest.get("verified_silence"):
        verified_silence = verified_silence or recorded_media_evidence(video_manifest)[1]
    if is_transcript and draft_gaps and not verified_silence:
        checked = list(verified_gaps or [])
        unverified: list[tuple[float, float]] = []
        for ga, gb in draft_gaps:
            spans = sorted((max(ga, va), min(gb, vb)) for va, vb in checked if min(gb, vb) > max(ga, va))
            covered_len, cur_e = 0.0, ga
            for sa, sb in spans:
                if sb > cur_e:
                    covered_len += sb - max(sa, cur_e)
                    cur_e = sb
            gap_len = gb - ga
            if covered_len < min(max(0.5, gap_len - 2.0), gap_len * 0.8):
                unverified.append((ga, gb))
        if unverified:
            ga, gb = unverified[0]
            raise ValueError(f"草稿存在长空档（{ga:.1f}–{gb:.1f}s）缺少覆盖该时段的有效补转记录；请先调 retry-excerpt --clip {ga:.1f} {gb:.1f} 核实，若确系纯配乐/静音可在 finalize 加 --verified-silence 登记放行")

    if is_transcript and not verified_silence and (warning := _low_text_ratio(body_eff, duration)):
        raise ValueError(f"{warning}：请复核原音或画面并补齐口播，确认所有空档及全篇均无遗漏口播后，才可带 --verified-silence 保存")

    return {"reviewed_chars": len(text), "effective_chars": body_eff, "draft_effective_chars": draft_eff,
            "paragraphs": len(paragraphs), "longest_unpunctuated_han": longest_unpunctuated_han}


def normalize_published_date(raw: str | int | float | None, *, allow_edited: bool = False, anchor_epoch: float | None = None) -> tuple[str, dt.date, bool]:
    tz, orig = ZoneInfo("Asia/Shanghai"), str(raw).strip() if raw is not None else ""
    today = dt.datetime.now(tz).date()
    if not orig or (orig.startswith("编辑于") and not allow_edited):
        return "", today, True
    prefix_re = r"^(?:编辑于|发布于)\s*" if allow_edited else r"^发布于\s*"
    text = re.sub(r"\s+[\u4e00-\u9fa5A-Za-z]+$", "", re.sub(prefix_re, "", orig)).strip()
    def _epoch(v):
        try:
            s = float(v)
            s = s / 1000 if s >= 1e11 else s
            return dt.datetime.fromtimestamp(s, tz) if 946684800 <= s <= 4102444800 else None
        except (TypeError, ValueError, OSError, OverflowError):
            return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text) and len(text.split(".")[0]) >= 9:
        dtv = _epoch(text)
        return (dtv.date().isoformat(), dtv.date(), False) if dtv else (text or orig, today, True)
    if re.fullmatch(r"\d{8}", text):
        text = f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    try:
        if m := re.fullmatch(r"(\d{2}|\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text):
            d = dt.date(int(m[1]) + (2000 if len(m[1]) == 2 else 0), int(m[2]), int(m[3]))
            return d.isoformat(), d, False
        if allow_edited and (anchor := _epoch(anchor_epoch)):
            ad = anchor.date()
            if m := re.fullmatch(r"刚刚|(\d+)\s*(秒|分钟|小时|天)前|(今天|昨天|前天)(?:\s+\d{1,2}:\d{2})?", text):
                d = (ad - dt.timedelta(days={"今天": 0, "昨天": 1, "前天": 2}[m[3]]) if m[3]
                     else (anchor - dt.timedelta(**{{"秒": "seconds", "分钟": "minutes", "小时": "hours", "天": "days"}[m[2]]: int(m[1])})).date() if m[1] else ad)
                return d.isoformat(), d, False
            if m := re.fullmatch(r"(\d{1,2})-(\d{1,2})", text):
                d = dt.date(ad.year, int(m[1]), int(m[2]))
                return (d.isoformat(), d, False) if d <= ad else (text or orig, today, True)
        p = dt.datetime.fromisoformat(text)
        d = (p.astimezone(tz) if p.tzinfo else p).date()
        return d.isoformat(), d, False
    except (ValueError, OverflowError):
        return text or orig, today, True


def yaml_value(raw: str) -> str:
    """Read a one-line scalar, preserving URL fragments and quoted # signs."""
    raw = raw.strip()
    if not raw.startswith(('"', "'")):
        return re.split(r"[ \t]+#", raw, maxsplit=1)[0] if not raw.startswith("#") else ""
    match = re.fullmatch(r"""("(?:[^"\\]|\\.)*"|'(?:[^']|'')*')(?:[ \t]+#.*)?""", raw)
    if match:
        value = match[1]
        if value.startswith("'"):
            return value[1:-1].replace("''", "'")
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            pass
    raise ValueError("属性引号或行尾格式错误，请核对原件")


def note_url(path, text=None, *, lookup=False, required=()):
    """Scan the whole header once. A second source is ambiguous even if the first matched."""
    link, fields = None, set()
    with (io.StringIO(text) if text is not None else Path(path).open(encoding="utf-8-sig")) as note:
        if note.readline().lstrip("\ufeff").strip() == "---":
            for line in note:
                if line.strip() == "---":
                    if link and fields.issuperset(required) and any(row.strip() for row in note):
                        return link
                    break
                key, sep, value = line.partition(":")
                if sep:
                    key = key.strip().strip("'\"")
                    fields.add(key)
                    if key == "原文链接":
                        if link is not None:
                            raise ValueError(f"{Path(path).name} 的原文链接重复或冲突，请核对原件")
                        link = yaml_value(value)
    if lookup:
        return ""
    raise ValueError("成稿缺少属性、原文链接或正文，不能标记")


def find_existing_work(directory: Path, url: str) -> Path | None:
    if not directory.is_dir():
        return None
    for path in sorted(directory.rglob("*.md")):
        if any(part.startswith(".") for part in path.relative_to(directory).parts):
            continue
        link = note_url(path, lookup=True, required=("发布日期", "作者"))
        if link and same_work(link, url):
            return path
    return None


def clean_douyin_author(value) -> str:
    name = str(value if value is not None else "").strip().removeprefix("@").strip()
    name = re.split(r"[\r\n\u2028\u2029]", name, maxsplit=1)[0].strip()
    return name.partition("认证徽章")[0].rstrip() or name


def yaml_line(key: str, value) -> str:
    return f"{key}:" if value is None or value == "" else f"{key}: {json.dumps(value, ensure_ascii=False)}"


def save_standard_note(*, url: str, platform: str, title: str, author: str, published: str | int | float | None, like_count, content_type: str, tags: list[str], body: str, output_dir: Path, work_id: str = "", draft_text: str | None = None, is_transcript: bool = True, replace_path: Path | None = None, clean_title_flag: bool = True, backup_dir: Path | None = None, verified_silence: bool = False, filename_suffix: str = "", duration: float | None = None, replace_sha=None, video_manifest=None, anchor_epoch: float | None = None, dry_run=False) -> dict:
    if platform not in VALID_PLATFORMS:
        raise ValueError(f"平台必须为 {sorted(VALID_PLATFORMS)} 之一")
    if content_type not in ("视频", "图文"):
        raise ValueError("内容类型只用 视频 或 图文")
    raw_tags = [str(t).strip() for t in (tags or [])]
    clean_tags = list(dict.fromkeys(p.strip() for t in raw_tags for p in re.split(r"[,，、/／]", t) if p.strip()))
    if not all(raw_tags) or not 1 <= len(clean_tags) <= 2:
        raise ValueError("按正文提供 1–2 个非空主题 tags")

    checked_gaps = [(a,b) for a,b,_,_ in retry_files(video_manifest or {})] if "【未覆盖" in (draft_text or "") else []
    if content_type == "视频":
        is_transcript = True
        body = body.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    stats = validate_reviewed_body(body, video_manifest=video_manifest, draft_text=draft_text, is_transcript=is_transcript, verified_gaps=checked_gaps, verified_silence=verified_silence, duration=duration)
    output_dir = Path(output_dir).expanduser().resolve()
    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
    elif any(p.exists() and not p.is_dir() for p in (output_dir, *output_dir.parents)):
        raise NotADirectoryError(output_dir)
    final_title = clean_topic_title(title) if clean_title_flag else re.sub(r"\s+", " ", str(title or "")).strip()
    pub_value, fname_date, used_entry_date = normalize_published_date(published, allow_edited=(platform == "小红书"), anchor_epoch=anchor_epoch)
    if platform == "抖音":
        author = clean_douyin_author(author)
    values = (pub_value, platform, url, str(author or ""), like_count, content_type)
    frontmatter = ["---", *(f"{k}: {v}" if k in ("平台", "内容类型") else yaml_line(k, v)
                            for k, v in zip(CANONICAL_FIELDS, values)),
                   CANONICAL_FIELDS[-1] + ":", *(f"  - {json.dumps(t, ensure_ascii=False)}" for t in clean_tags), "---", ""]
    content = "\n".join(frontmatter) + str(body).strip() + "\n"

    def preview(path):
        return dict(status="dry_run_ok", predicted_output=str(path), tags=clean_tags, review_stats=stats,
                    body_sha256=hashlib.sha256(body.strip().encode()).hexdigest())

    def saved(path, raw):
        return {"status": "saved", "output": str(path), "title": final_title, "published": pub_value,
                "tags": clean_tags, "used_entry_date": used_entry_date, "review_stats": stats,
                "output_sha256": hashlib.sha256(raw).hexdigest()}

    existing = find_existing_work(output_dir, url)
    if existing and not replace_path:
        raw = existing.read_bytes()
        if raw.decode("utf-8").replace("\r\n", "\n") == content:
            return preview(existing) if dry_run else saved(existing, raw)
        return {"status": "existing_needs_format_review", "output": str(existing)}

    if replace_path:
        target = Path(replace_path)

        def verify_target():
            if (not replace_sha or target != existing or target.is_symlink() or not target.is_file()
                    or target.stat().st_nlink != 1 or _sha256(target) != replace_sha
                    or not os.path.samestat(initial, target.lstat())):
                raise ValueError("原稿缺失、变动或缺少原散列，停止替换")

        def before_replace(tmp):
            shutil.copymode(target, tmp)
            verify_target()

        with file_lock(target):
            initial = target.lstat()
            verify_target()
            if backup_dir is not None:
                backup = backup_dir / "replaced.md"
                original = backup_dir / "replaced.orig.md"
                if backup.is_symlink() or original.is_symlink() or target in (backup.resolve(), original.resolve()):
                    raise ValueError("备份路径异常")
                previous = target.read_bytes()
                if hashlib.sha256(previous).hexdigest() != replace_sha:
                    raise ValueError("备份前原稿已变动")
                if any(p.exists() and not p.is_file() for p in (backup, original)):
                    raise ValueError("备份路径异常")
                if dry_run:
                    return preview(target)
                if backup.exists() and not original.exists() and (first := backup.read_bytes()) != previous:
                    _write_atomic(original, first, exclusive=True)
                _write_atomic(backup, previous)
            if dry_run:
                return preview(target)
            _write_atomic(target, content, before_replace=before_replace)
    else:
        safe_name = BAD_FILENAME_RE.sub("_", final_title).strip(" .") or work_id or "未命名"
        safe_suffix = BAD_FILENAME_RE.sub("_", filename_suffix).strip(" .")
        base = f"{fname_date:%y.%m.%d}-{safe_name}" + (f"-{safe_suffix}" if safe_suffix else "")
        target = output_dir / f"{base}.md"
        suffix = 2
        while target.exists():
            target = output_dir / f"{base}-{suffix}.md"
            suffix += 1
        if dry_run:
            return preview(target)
        with target.open("xb") as handle:
            handle.write(content.replace("\n", os.linesep).encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())

    raw = target.read_bytes()
    if raw.decode("utf-8").replace("\r\n", "\n") != content:
        raise RuntimeError("保存回读不一致，保留现场")
    return dict(saved(target, raw), output_written=True)


def transcribe_and_merge(
    media: Path, work: Path, *, speakers: bool = False, expected_duration: float | None = None,
    replacing: bool = False, reuse_asr: Path | None = None,
) -> dict:
    signature = media_signature(media)
    manifest = work / "manifest.json"
    with state_lock(manifest):
        before = check_edit(manifest, media, signature, replacing=replacing)
    asr_work = (work / ".replace-staging") if replacing else work
    if replacing:
        shutil.rmtree(asr_work, ignore_errors=True)
        asr_work.mkdir(parents=True, exist_ok=True)
    timings: dict[str, float] = {}
    try:
        if speakers and reuse_asr and reuse_asr.is_file():
            asr_path, asr_sec = reuse_asr, 0.0
        else:
            asr_path, asr_sec = run_asr(media, asr_work, executable)
        timings["asr"] = round(asr_sec, 3)
        duration, rows = expected_duration, None
        if speakers:
            speech, rows = _speaker_rows(reach_runtime(), media, asr_work)
            timings["diarization"] = round(speech["total"], 3)
            duration = speech.get("duration") or expected_duration
    except Exception as exc:
        if replacing:
            shutil.rmtree(asr_work, ignore_errors=True)
            if isinstance(exc, NoSpeechDetected):
                raise RuntimeError("替换媒体未检出有效口播，保留原稿待核") from exc
        raise

    merge_tick = time.perf_counter()
    asr = read_json(asr_path)
    duration = duration or asr.get("audio_duration")
    evidence = {} if speakers else None
    body, speaker_count = merge_transcript(asr, rows, duration, evidence=evidence)
    timings["merge"] = round(time.perf_counter() - merge_tick, 3)
    quality = inspect_draft_quality(body, duration) if replacing else None
    with state_lock(manifest):
        latest = check_edit(manifest, media, signature, replacing=replacing)
        if any(before.get(k) != latest.get(k) for k in ("status", "media_sig", "output_sha256", "draft_quality")):
            raise ValueError("转写期间任务已变动，停止替换")
        if replacing:
            if not quality["usable"]:
                bad = work / "draft-replace-invalid.txt"
                bad.write_text(body + "\n", encoding="utf-8")
                shutil.rmtree(asr_work, ignore_errors=True)
                return {"replaced_invalid": True, "invalid_draft": str(bad), "draft_quality": quality, "timings": timings}
            final_asr = work / "asr.json"
            if Path(asr_path).resolve() != final_asr.resolve():
                Path(asr_path).replace(final_asr)
            asr_path = final_asr
            if speakers and (asr_work / "speakers.json").is_file():
                (asr_work / "speakers.json").replace(work / "speakers.json")
            else:
                (work / "speakers.json").unlink(missing_ok=True)
            shutil.rmtree(asr_work, ignore_errors=True)
        draft = work / "draft.txt"
        quality = write_draft(draft, body, duration, quality=quality, speaker_work=work if speakers else None)
    return {
        **(evidence or {}), "replaced_invalid": False, "asr": str(asr_path), "draft": str(draft), "body": body,
        "draft_quality": quality, "speaker_count": speaker_count, "duration": duration, "timings": timings,
    }


def prepare_transcript(manifest, data, media, speakers, duration, replacing, timings, *, start=None, reuse=None):
    work = manifest.parent
    try:
        tx = transcribe_and_merge(media, work, speakers=speakers, expected_duration=duration, replacing=replacing, reuse_asr=reuse)
    except NoSpeechDetected as exc:
        tx = dict(status="no_speech", note=str(exc))
    if start is not None:
        timings["prepare_total"] = round(time.perf_counter() - start, 3)
    if tx.get("replaced_invalid"):
        timings.update(tx["timings"])
        return dict(status="invalid_draft", attempted_media=str(media), timings=timings,
                    invalid_draft=tx["invalid_draft"], draft_quality=tx["draft_quality"])
    if replacing:
        for key in ("verified_silence", "verified_silence_sig", "output", "note", "error"):
            data.pop(key, None)
        previous = read_json(manifest)
        for key in ("recovery_used", "excerpt_retries", "acquisition"):
            if key in previous:
                data.setdefault(key, previous[key])
    data.update(media=str(media), media_sig=media_signature(media), timings=timings)
    if tx.get("status") == "no_speech":
        data.update(tx)
        return data
    timings.update(tx.pop("timings"))
    tx.pop("body", None)
    tx.pop("replaced_invalid")
    data.update(tx, diarized=speakers, status="prepared" if tx["draft_quality"]["usable"] else "invalid_draft")
    return data


def prepare_images(manifest, data, text, images, expected, started):
    count = image_text_count(images)
    if expected:
        data.update(expected_image_count=expected, provided_image_count=count)
    if count < 0 or expected and count != expected:
        data.pop("draft", None)
        data.pop("draft_quality", None)
        message = f'图文预期 {expected} 张，收到 {count} 项。请按图序补齐 image_texts 字符串列表，无字图用 "" 占位，重跑 prepare'
        return commit_prepared(manifest, data, status="needs_image_ocr", warnings=[message])
    body = image_draft_body(text, images, heading=bool(images))
    if not body:
        raise ValueError("图文／纯文字缺少可用正文")
    draft = manifest.parent / "draft.txt"
    with state_lock(manifest):
        check_edit(manifest)
        quality = write_draft(draft, body)
    return commit_prepared(manifest, data, draft=str(draft), draft_quality=quality,
                           timings=dict(prepare_total=round(time.perf_counter()-started, 3)),
                           status="prepared" if quality["usable"] else "invalid_draft")


def shared_retry_excerpt(manifest_path, start, end=None):
    started = time.perf_counter()
    path = manifest_path.resolve()
    with state_lock(path, allow_render=True):
        data = read_json(path)
    media, pending = _ensure_subtitle_audio(path, data, "retry-excerpt")
    if pending:
        return pending
    clips = [[start, end]] if end is not None else start
    dur = data.get("duration") or probe_media(media, require_audio=True).get("duration")
    if any(not 0 <= a < b < float("inf") or dur is not None and b > float(dur)+1 for a,b in clips):
        raise ValueError("补转范围须在原音频时长内且开始早于结束")
    result = run([reach_runtime()["asr_python"], "-B", Path(__file__).resolve(), "_asr", "batch",
                  path, json.dumps(clips), media_signature(media), json.dumps(work_identity(data["url"]))])
    row = json.loads(result.stdout)
    if row.get("status") == "retry_evidence":
        row["total_seconds"] = round(time.perf_counter() - started, 3)
    return row


def retry_batch(path, clips, sig, identity):
    # The process owning the model also owns the lock and all reservations.
    with asr_handle():
        pass
    runtime, pid = reach_runtime(), os.getpid()
    jobs = {(a,b): dict(start=a, end=b, media_sig=sig, pid=pid, status="started") for a,b in clips}
    results = {}
    duplicate = "该窗口已用过或获取在途，终态不明也不重置次数"
    def register(data):
        if data.get("media_sig") not in (None, "", sig) or media_signature(data["media"]) != sig or json.dumps(work_identity(data["url"])) != identity:
            raise ValueError("媒体已更换，请重新核对补转范围")
        if any(a.get("outcome") == "pending" for a in data.get("acquisition", {}).get("attempts", [])):
            raise RuntimeError("媒体正在获取，停止补转")
        data["media_sig"] = sig
        retries = data.setdefault("excerpt_retries", [])
        for r in retries:
            key = r.get("start"), r.get("end")
            if r.get("media_sig") in (None, "", sig) and jobs.pop(key, None):
                results[key] = dict(status="failed", error=duplicate, range=list(key))
        if not jobs:
            raise RuntimeError(duplicate)
        retries.extend(jobs.values())

    media = Path(update_manifest(path, register)["media"])
    def finish(latest, job, status, **extra):
        if latest.get("media_sig") != sig or json.dumps(work_identity(latest["url"])) != identity or media_signature(media) != sig:
            raise ValueError("媒体已更换，停止回写")
        records = latest["excerpt_retries"]
        if records.count(job) != 1:
            raise RuntimeError("补转登记已变动，停止回写")
        if status == "environment_blocked":
            records.remove(job)
        else:
            records[records.index(job)].update(status=status, **extra)

    running = None
    try:
        with asr_lock():
            for (a,b), job in jobs.items():
                started = time.perf_counter()
                work = path.parent / f"local-retry-{a}-{b}"
                running, runtime["inference"] = job, False
                extra, previous, created = {}, None, False
                try:
                    if work.exists():
                        previous = work.rename(work.with_name("prior-" + work.name + "-" + os.urandom(6).hex()))
                    work.mkdir()
                    created = True
                    asr, draft, seconds = run_clip_asr(media, work, a, b, runtime=runtime)
                    extra = dict(draft_sha256=_sha256(draft), asr_sha256=_sha256(asr), clip_sha256=_sha256(work / "clip.wav"))
                    status = "completed"
                    row = dict(status="retry_evidence", asr=str(asr), draft=str(draft), timestamp_offset=a, end=b,
                               timestamps="原音频绝对秒数", asr_seconds=round(seconds, 3), total_seconds=round(time.perf_counter()-started, 3))
                except NoSpeechDetected as exc:
                    status, row = "no_speech", dict(status="no_speech", note=str(exc))
                except Exception as exc:
                    status = "environment_blocked" if not runtime["inference"] and is_environment_error(exc) else "failed"
                    extra = dict(error=brief_error(exc))
                    row = dict(status=status, **extra)
                if status == "environment_blocked" and not runtime.get("engine"):
                    with suppress(OSError):
                        if created and not work.is_symlink():
                            (work / "clip.wav").unlink(missing_ok=True)
                            work.rmdir()
                        if previous and not work.exists():
                            previous.rename(work)
                    def rollback(latest):
                        for key, pending in jobs.items():
                            if key not in results:
                                finish(latest, pending, status)
                                results[key] = dict(row, range=list(key))
                    update_manifest(path, rollback)
                    break
                update_manifest(path, lambda latest: finish(latest, job, status, **extra))
                results[a,b] = dict(row, range=[a,b])
    except BaseException as exc:
        status = "environment_blocked" if is_environment_error(exc) else "failed"
        def close(latest):
            for job in jobs.values():
                if job in latest["excerpt_retries"]:
                    terminal = "failed" if job == running and runtime.get("inference") else status
                    finish(latest, job, terminal, error=brief_error(exc))
        update_manifest(path, close)
        raise
    if len(clips) == 1:
        return next(iter(results.values()))
    results = [results[a,b] for a,b in dict.fromkeys(map(tuple, clips))]
    statuses = {r["status"] for r in results}
    return dict(status="environment_blocked" if statuses == {"environment_blocked"} else
                "partial" if statuses & {"failed", "environment_blocked"} else "complete", results=results)


def finalize_manifest_note(
    manifest_path: Path, reviewed_path: Path, *, platform: str, output_dir: Path | None = None,
    tags: list[str] | None = None, title_override: str | None = None,
    published_override: str | None = None, verified_silence: bool = False, replace_path: Path | None = None,
    replace_existing: Path | None = None, replace_sha256: str | None = None, dry_run=False,
) -> dict:
    started = time.perf_counter()
    body = (sys.stdin.buffer.read().decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            if str(reviewed_path) == "-" else reviewed_path.read_text(encoding="utf-8"))
    with state_lock(manifest_path):
        data = read_json(manifest_path)
        if in_progress(data):
            raise ValueError("媒体获取或补转未收敛，停止保存")
        if platform == "B站" and data.get("subtitle_source") and not data.get("media") and not (isinstance(data.get("duration"), (int, float)) and data["duration"] > 0):
            raise ValueError("字幕成稿须先提供同篇作品时长")
        status = data.get("status")
        images_missing = "图文尚未核齐，按原图序补齐 image_texts 后重跑 prepare"
        if status == "needs_image_ocr":
            raise ValueError(images_missing)
        if status in ("acquiring", "preparing", "needs_media", "blocked", "failed", "environment_blocked", "invalid_draft") or (data.get("draft_quality") or {}).get("usable") is False:
            raise ValueError("当前任务未就绪或底稿质量不合格，请先核实并恢复原稿")
        draft_text = checked_draft(data)
        if status == "no_speech" and (not Path(data.get("media") or "").is_file() or
                (not data.get("draft") and (manifest_path.parent / "draft.txt").is_file() and (manifest_path.parent / "draft.txt").read_bytes().strip())):
            raise ValueError("请先核对同篇无口播原片及历史底稿")
        if status == "prepared":
            if draft_text is None or not data.get("draft_quality"):
                raise ValueError("底稿文件或质量凭证缺失，请先重跑 prepare")
            if data.get("content_type") == "图文" and (expected := image_count(data)):
                count = data.get("provided_image_count") if platform == "抖音" else image_text_count(data.get("image_texts"))
                if count != expected:
                    raise ValueError(images_missing)
        final_tags = tags if tags is not None else data.get("tags")
        if (replace_existing is None) != (replace_sha256 is None):
            raise ValueError("--replace-existing 与 --replace-sha256 必须成对提供")
        registered = Path(data["output"]).expanduser() if data.get("output") else None
        if replace_existing is not None:
            if not re.fullmatch("[0-9a-fA-F]{64}", replace_sha256):
                raise ValueError("--replace-sha256 须为 64 位十六进制")
            replace_sha256 = replace_sha256.lower()
            target = Path(replace_existing).expanduser()
            replace_path = target.parent.resolve() / target.name
            checked_output(replace_path, manifest_path, data, replace_sha256)
            from account_data import PLATFORMS
            if PLATFORMS[work_identity(data["url"])[0]] != platform:
                raise ValueError("替换平台与本篇不符")
            if find_existing_work(replace_path.parent, data["url"]) != replace_path:
                raise ValueError("替换目标与查重结果不符")
            if (registered and registered.resolve() == replace_path
                    and data.get("output_sha256") and data["output_sha256"] != replace_sha256):
                raise ValueError("与登记的原稿散列不符")
            if registered and registered.resolve() in (manifest_path.resolve().parent / "replaced.md",
                                                         manifest_path.resolve().parent / "replaced.orig.md"):
                raise ValueError("旧成稿占用备份位置，停止替换")
            raw_dir = replace_path.parent
        elif status == "saved" and (registered or data.get("output_dir")):
            if registered and registered.is_symlink():
                raise ValueError("原稿不能为软链")
            raw_dir = saved_directory(data)
        else:
            raw_dir = output_dir or data.get("output_dir") or data.get("process_root") or ""
        if not str(raw_dir):
            raise ValueError("请提供 --output-dir 或在 manifest 中指定输出目录")
        target_dir = Path(raw_dir).expanduser().resolve()
        if output_dir is not None and Path(output_dir).expanduser().resolve() != target_dir:
            raise ValueError("--output-dir 与已登记成稿或替换目标目录不符")
        if platform == "小红书" and data.get("replace") and not registered and replace_existing is None:
            from xiaohongshu_collect import replacement
            replace_path = replacement({**data, "output_dir": str(target_dir)}, find_existing_work(target_dir, data["url"]))
        if published_override is not None:
            raw_pub = published_override
        elif data.get("date_kind") == "edited" and platform != "小红书":
            raw_pub = ""
        elif platform == "小红书" and data.get("date_kind") == "published" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(data.get("published") or "").strip()):
            raw_pub = data["published"].strip()
        else:
            raw_pub = data.get("date") if data.get("date") is not None else (data.get("published") or data.get("published_display") or "")
        like_val = data.get("like_count", data.get("likes", ""))
        content_type = "图文" if data.get("content_type") in ("图文", "纯文字") else "视频"
        cur_sig, confirmed = recorded_media_evidence(data)
        effective_replace, url = replace_path, data["url"]
        if replace_existing is None and registered and registered.parent.resolve() == target_dir:
            effective_replace = target_dir / registered.name
        if effective_replace:
            if not effective_replace.is_file():
                raise ValueError("原稿缺失、变动或缺少原散列，停止替换")
            old = note_url(effective_replace)
            if not same_work(old, url) or effective_replace.parent.resolve() != target_dir:
                raise ValueError("替换目标与本篇不符")
            if urlsplit(old).query and (replace_existing is not None or not urlsplit(url).query):
                url = old
        if verified_silence and cur_sig:
            data.update(verified_silence=True, verified_silence_sig=cur_sig)
        elif (confirmed and status == "saved" and cur_sig == data.get("media_sig") and content_type == "视频"
              and effective_replace and str(effective_replace) == data.get("output")
              and body.lstrip("\ufeff").lstrip().startswith("## 画面文字")):
            raw = effective_replace.read_bytes()
            if hashlib.sha256(raw).hexdigest() == data.get("output_sha256"):
                previous = raw.decode("utf-8-sig").replace("\r\n", "\n").split("---\n", 2)[-1].strip()
                audio, mixed = video_parts(previous, data, draft_text)
                verified_silence = bool(mixed and song_note(previous, audio))
        saved = save_standard_note(
            url=url, replace_sha=replace_sha256 or data.get("output_sha256") or data.get("replace_sha256"), platform=platform, title=title_override if title_override is not None else data.get("title", ""),
            author=data.get("author", ""), published=raw_pub, like_count=like_val, content_type=content_type,
            tags=final_tags, body=body, output_dir=target_dir, work_id=str(data.get("id") or data.get("key") or ""),
            draft_text=draft_text, is_transcript=(content_type == "视频"), replace_path=effective_replace,
            clean_title_flag=(title_override is None), backup_dir=manifest_path.parent, verified_silence=verified_silence,
            duration=data.get("duration"), video_manifest=data, anchor_epoch=data.get("started_at_epoch"), dry_run=dry_run,
        )
        if saved["status"] != "saved":
            return saved
        if content_type == "视频" and status != "saved":
            data["visual_version"] = 2
        if content_type == "视频" and data.get("status") == "no_speech":
            data.update(audio_source_kind="no_speech", audio_source_sig=cur_sig)
        data.update(status="saved", url=url, output_dir=str(target_dir), **{k: saved[k] for k in ("output", "title", "published", "tags", "output_sha256", "review_stats")})
        if "process_root" in data:
            data["process_root"] = str(target_dir)
        data.pop("pending_finalize", None)
        data.pop("replace_sha256", None)
        timings = data.setdefault("timings", {})
        timings["finalize"] = round(time.perf_counter() - started, 3)
        if "started_at_epoch" in data:
            elapsed = round(time.time() - float(data["started_at_epoch"]), 3)
            timings["through_save_wall"] = timings["total_observed"] = elapsed
            if "prepare_total" in timings:
                timings["review_and_finalize"] = round(elapsed - float(timings["prepare_total"]), 3)
        write_json(manifest_path, data)
        if replace_existing is not None and registered and registered.resolve() != replace_path:
            data["previous_output"] = str(registered)
        return {**data, "used_entry_date": saved["used_entry_date"]}


def platform_finalizer(platform):
    def finalize(manifest, reviewed, tags=None, output_dir=None, title_override=None, verified_silence=False,
                 replace_existing=None, replace_sha256=None, dry_run=False):
        return finalize_manifest_note(manifest, reviewed, platform=platform, output_dir=output_dir, tags=tags,
                                      title_override=title_override, verified_silence=verified_silence,
                                      replace_existing=replace_existing, replace_sha256=replace_sha256, dry_run=dry_run)
    return finalize


def media_commands(description, finish, prepare, *, douyin=False, bili=False):
    parser = argparse.ArgumentParser(description=description)
    sub = parser.add_subparsers(dest="action", required=True)
    prep = sub.add_parser("prepare", aliases=["transcribe"] if douyin else [])
    prep.add_argument("--work-dir", type=Path)
    prep.add_argument("--output-dir", type=Path, required=bili)
    prep.add_argument("--speakers", action="store_true")
    if bili:
        for name in ("media", "subtitle", "info-json"):
            prep.add_argument("--" + name, type=Path)
        prep.add_argument("urls", nargs="+")
        prep.set_defaults(run_action=lambda a: prepare(a.urls, a.work_dir, a.output_dir, speakers=a.speakers,
                          media_override=a.media, subtitle_override=a.subtitle, info_override=a.info_json))
    else:
        prep.add_argument("--source", type=Path, required=True)
        prep.set_defaults(run_action=lambda a: prepare(a.source, speakers=a.speakers, work_dir=a.work_dir, output_dir=a.output_dir))
    check = sub.add_parser("check")
    check.add_argument("--output-dir", type=Path, required=True)
    check.add_argument("--speakers", action="store_true")
    check.set_defaults(run_action=lambda a: check_runtime([a.output_dir], executable, speakers=a.speakers, downloader=not douyin))
    diarize = sub.add_parser("diarize")
    retry = sub.add_parser("retry-excerpt")
    finalize = sub.add_parser("finalize")
    for command in (diarize, retry, finalize):
        command.add_argument("--manifest", type=Path, required=True)
    diarize.add_argument("--allow-saved", action="store_true")
    diarize.set_defaults(run_action=lambda a: diarize_existing(a.manifest, allow_saved=a.allow_saved))
    retry.add_argument("--clip", action="append", type=float, nargs=2, required=True, metavar=("START", "END"))
    retry.set_defaults(run_action=lambda a: shared_retry_excerpt(a.manifest, a.clip))
    add = finalize.add_argument
    add("--reviewed", type=Path, required=True)
    add("--output-dir")
    add("--dry-run", action="store_true")
    add("--replace-existing", type=Path)
    add("--replace-sha256")
    add("--tags", nargs="+")
    add("--title")
    add("--verified-silence", action="store_true")
    if douyin:
        add("--published")
        finalize.set_defaults(run_action=lambda a: finish(a.manifest, a.reviewed, a.output_dir, a.title, a.published, a.tags, a.verified_silence, a.replace_existing, a.replace_sha256, dry_run=a.dry_run))
    else:
        finalize.set_defaults(run_action=lambda a: finish(a.manifest, a.reviewed, a.tags, a.output_dir, a.title, a.verified_silence, a.replace_existing, a.replace_sha256, dry_run=a.dry_run))
    return parser, sub


def run_media_cli(parser, *, partial_error=False, compact_errors=False):
    args = parser.parse_args()
    try:
        result = args.run_action(args)
    except Exception as exc:
        blocked = args.action == "check" or is_environment_error(exc)
        result = {"status": "environment_blocked" if blocked else "failed", "error": safe_error(exc)}
        print(json.dumps(result, ensure_ascii=False, indent=None if compact_errors else 2))
        return 2 if blocked else 1
    status = result.get("status")
    if args.action == "finalize" and status == "saved":
        keys = ("status", "id", "key", "url", "title", "published", "tags", "output",
                "output_sha256", "previous_output", "used_entry_date", "review_stats")
        result = {**{k: result[k] for k in keys if k in result}, "manifest": str(args.manifest)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.action == "finalize":
        return int(status not in ("saved", "dry_run_ok"))
    partial_error = partial_error or args.action == "retry-excerpt"
    if partial_error and status == "environment_blocked":
        return 2
    return int(status in ("blocked", "needs_media", "needs_image_ocr", "invalid_draft", "failed") or (partial_error and status == "partial"))


def diarization_intact(data, draft):
    try:
        if "speaker_draft" in data:
            path = Path(data["speaker_draft"])
            if not path.is_file() or path.is_symlink():
                return False
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != data.get("speaker_draft_sha256"):
                return False
            draft = raw.decode("utf-8")
        if data.get("speaker_count", 1) > 1 and "说话人" not in (draft or ""):
            return False
        quality = data.get("draft_quality") or {}
        if "speakers_sha256" in quality:
            path = Path(data.get("work_dir") or Path(data["draft"]).parent) / "speakers.json"
            return regular(path) and _sha256(path) == quality["speakers_sha256"]
        return (not data.get("visual_version") or bool((data.get("draft_quality") or {}).get("speaker_wav_sig"))
                or any(k in (data.get("timings") or {}) for k in ("diarization", "diarization_followup")))
    except (KeyError, TypeError, ValueError, OSError):
        return False


def regular(path):
    return path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1


def seven_fields(header):
    return (re.findall(r"^([^\s:]+):", header, re.M) == CANONICAL_FIELDS
            and bool(re.search(r"^  - \S", header, re.M)))


def task_path(path):
    path = path.expanduser()
    if path.name != "manifest.json" or not regular(path) or path.parent.is_symlink():
        raise ValueError("须指定本篇独立 manifest.json")
    return path.resolve()


def retry_folder(work, r):
    a, b = r["start"], r["end"]
    if not all(type(t) in (float, int) for t in (a, b)) or not 0 <= a < b < float("inf"):
        raise ValueError("补转范围无效")
    return work / f"local-retry-{a}-{b}"


def retirement_proof(path, data, record, directory=None):
    stage = Path(record["stage_root"]) if "stage_root" in record else None
    roots = {r.resolve() for r in (stage, directory) if r}
    if any(not _inside(path, root) for root in roots):
        return False
    out = Path(data["output"]).expanduser() if data.get("output") else None
    if stage and out and any(not _inside(out, root) for root in roots):
        return False
    if data.get("status") == "saved":
        if not out or record["reason"] not in ("removed-ad", "superseded"):
            return False
        if os.path.lexists(out) and (record["reason"] == "removed-ad" or not non_formal_output(out, path, stage)
                                     or any(not _inside(out, root) for root in roots)):
            return False
    if record.get("reason") != "superseded":
        return record["reason"] in ("skipped", "removed-ad") and bool(record.get("note", "").strip())
    note = Path(record["formal_note"])
    if (data.get("status") == "saved" and note.resolve() == out.resolve()
            or any(non_formal_output(note, path, root) for root in roots)):
        return False
    checked_output(note, path, data, record["sha256"])
    _, header, body = note.read_text(encoding="utf-8-sig").split("---\n", 2)
    if "（此处转写存疑）" in body or "【未覆盖" in body:
        return False
    from account_data import PLATFORMS
    return (seven_fields(header) and yaml_value(re.search("^平台:(.*)$", header, re.M)[1]) == PLATFORMS[manifest_identity(data)[0]]
            and yaml_value(re.search("^内容类型:(.*)$", header, re.M)[1]) == data.get("content_type", "视频"))


def retire_stale(manifest, reason, formal_note=None, note="", directory=None):
    path = task_path(manifest)
    with state_lock(path):
        raw = path.read_bytes()
        data, before = json.loads(raw), hashlib.sha256(raw).hexdigest()
        key = manifest_identity(data)
        when = _utc_now()
        if "pending_finalize" in data or Path(data.get("work_dir") or path.parent).resolve() != path.parent:
            raise ValueError("任务未收敛或目录不符")
        if reason == "stale-retry":
            check = data.get("recheck") or {}
            changed = check.get("status") == "pending" and not alive(check.get("pid"))
            if changed:
                check.update(status="interrupted", retired_at=when)
            for r in data.get("excerpt_retries", []):
                if r.get("status") != "started" or "pid" in r:
                    continue
                folder = retry_folder(path.parent, r)
                if (folder.is_symlink() or r.get("media_sig") not in (None, "", data.get("media_sig"))
                        or any(os.path.lexists(folder / name) for name in ("asr.json", "draft.txt"))):
                    raise ValueError("补转仍有证据，须人工复核")
                r.update(status="interrupted_legacy", retired_at=when)
                changed = True
            if not changed:
                raise ValueError("无可核销的旧补转或中断复验")
        else:
            if data.get("status") not in ("saved", "prepared", "failed", "blocked", "invalid_draft", "needs_media",
                                          "needs_image_ocr", "no_speech", "environment_blocked"):
                raise ValueError("任务状态不允许核销")
            if "retired" in data:
                raise ValueError("已核销，保留原记录")
            record = dict(reason=reason, retired_at=when, note=note.strip(), identity=list(key),
                          media_sig=data.get("media_sig"), status=data["status"])
            if directory is not None:
                record["stage_root"] = str(directory.expanduser().resolve(strict=True))
            if reason == "superseded":
                if not formal_note or not regular(formal_note):
                    raise ValueError("须提供同篇正式稿")
                record.update(formal_note=str(formal_note.absolute()), sha256=_sha256(formal_note))
            if not retirement_proof(path, data, record):
                raise ValueError("请核对原稿去向、同篇正式稿七字段与存疑标记，跳过或广告须说明原因")
            data["retired"] = record
        if in_progress(data) or not regular(path) or _sha256(path) != before:
            raise ValueError("存在在途任务或凭证变化，禁止核销")
        write_json(path, data)
        return dict(status="retired", reason=reason, retired_at=when)


def audit_batch(directory: Path, source_list=None, selection=None, *, audited=None, output_dir=None, summary=False) -> dict:
    from source_list import load_table
    from account_data import PLATFORMS
    platforms = {**PLATFORMS, "weixin": "微信公众号", "weixin-short": "微信公众号",
                 **{i["kind"]: p["name"] for p in NOTE_PLATFORMS for i in p["identities"]}}
    if not directory.is_dir():
        raise ValueError("请指定本批过程目录")
    rows = load_table(source_list)[-1] if source_list else None
    plan = selection or directory / "selection.json"
    planned = [work_identity(item["url"]) for item in read_json(plan)["records"]] if selection or plan.exists() else None
    if planned is not None and len(planned) != len(set(planned)):
        raise ValueError("选集作品重复")
    paths = sorted(directory.rglob("manifest.json"))
    counts = dict(saved=0, failed=0, prepared=0, no_speech=0)
    issues, seen, details, hints = defaultdict(list), defaultdict(list), {}, {}
    output_dirs = Counter()
    expected_dir = Path(output_dir).expanduser().resolve() if output_dir is not None else None
    stages = dict(download=0.0, asr=0.0, prepare_total=0.0)
    starts, ends, metrics = [], [], []
    for path in paths:
        item = str(path.relative_to(directory))
        try:
            data = read_json(path)
            timing = data.get("timings", {})
            start = data.get("started_at_epoch")
            duration = timing.get("through_save_wall", timing.get("total_observed"))
            if start is not None and duration is not None and float(duration) >= 0:
                starts.append(float(start))
                ends.append(float(start) + float(duration))
            else:
                issues["timing_missing"].append(item)
            for name in stages:
                value = timing.get(name, timing.get("prepare_wall") if name == "prepare_total" else None)
                if value is not None:
                    stages[name] += float(value)
            key = work_identity(data["url"])
            seen[key].append(item)
            if audited is not None:
                audited[path] = data.copy()
            if hint := review_hints(data):
                hints[item] = hint
            if in_progress(data):
                issues["retry_interrupted" if in_progress(data, interrupted=True) else "in_progress"].append(item)
            if (state := data.get("status")) != "saved":
                counts[state if state in counts else "failed"] += 1
                issues["unfinished"].append(item)
                continue
            if "pending_finalize" in data:
                issues["pending_finalize"].append(item)
            output = Path(data["output"]).expanduser()
            parent = output.resolve().parent
            output_dirs[str(parent)] += 1
            if non_formal_output(output, path, directory):
                issues["non_formal_output"].append(item)
            if expected_dir is not None and parent != expected_dir:
                issues["output_dir_mismatch"].append(item)
            quality = data.get("draft_quality") or {}
            if quality.get("usable") is False:
                issues["draft_quality"].append(item)
            video = data.get("content_type") not in ("图文", "纯文字")
            try:
                draft = checked_draft(data) if video or "draft_sha256" in quality else None
            except (ValueError, OSError) as exc:
                details[item] = brief_error(exc)
                if "draft_sha256" in quality:
                    issues["draft_sha256"].append(item)
                if video:
                    issues["visual"].append(item)
                    video = False
            if (data.get("diarized") and data.get("content_type") not in ("图文", "纯文字")
                    and not diarization_intact(data, draft if video else None)):
                issues["diarization_integrity"].append(item)
            raw = output.read_bytes()
            text = raw.decode("utf-8-sig").replace("\r\n", "\n")
            if work_identity(note_url(output, text)) != key:
                raise ValueError("成稿身份不符")
            _, header, body = text.split("---\n", 2)
            if [v.strip().strip("\"'") for v in re.findall(r"^平台:(.*)$", header, re.M)] != [platforms[key[0]]]:
                issues["platform"].append(item)
            if video:
                try:
                    audio, mixed = video_parts(body.strip().lstrip("\ufeff"), data, draft, verified_text=draft)
                    spoken = _effective_chars(audio or "")
                    if audio and _low_text_ratio(spoken, data.get("duration")) and not recorded_media_evidence(data)[1]:
                        issues["low_text_ratio"].append(item)
                    base = _effective_chars(draft or "", dedupe_loops=True)
                    if not summary and audited is None:
                        metrics.append(dict(id=f"{key[1]}-p{key[2]}" if key[0] == "bilibili" else key[1],
                                            spoken_chars=spoken, draft_chars=base, speaker_count=data.get("speaker_count"),
                                            retention_pct=round(100 * spoken / base, 2) if base else None,
                                            visual_count=len((data.get("visual") or {}).get("read") or [])))
                    if audio and data.get("visual_version") and unverified_loop(audio, draft, data):
                        issues["draft_quality"].append(item)
                    if audio and short_audio(body, audio, mixed, base, data):
                        issues["audio_retention"].append(item)
                except (ValueError, OSError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
                    details[item] = brief_error(exc)
                    issues["visual"].append(item)
        except (KeyError, TypeError, ValueError, AttributeError, OSError):
            counts["failed"] += 1
            issues["invalid"].append(item)
            continue
        counts["saved"] += 1
        if not seven_fields(header):
            issues["fields"].append(item)
        if hashlib.sha256(raw).hexdigest() != data.get("output_sha256"):
            issues["sha256"].append(item)
        if rows is not None and rows.get(key, {}).get("录入状态", "").strip() != "已录入":
            issues["unmarked"].append(item)
        for token, name in (("【未覆盖", "uncovered"), ("（此处转写存疑）", "doubtful")):
            if token in body:
                issues[name].append({"manifest": item, "count": body.count(token)})
    for group in seen.values():
        if len(group) > 1:
            issues["duplicates"].extend(group)
    if planned is not None:
        for name, keys in (("missing", set(planned) - seen.keys()), ("unexpected", seen.keys() - set(planned))):
            if keys:
                issues[name] = sorted(keys)
    hold = defaultdict(list)
    for reason in ("duplicates", "fields", "unmarked", "pending_finalize", "non_formal_output", "output_dir_mismatch", "diarization_integrity",
                   "unfinished", "in_progress", "retry_interrupted", "invalid", "sha256", "platform", "draft_sha256", "draft_quality", "doubtful", "uncovered", "low_text_ratio", "visual", "audio_retention"):
        for entry in issues.get(reason, []):
            hold[entry if isinstance(entry, str) else entry["manifest"]].append(reason)
    passed = lambda name: counts["saved"] - len(issues.get(name, []))
    stamp = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="milliseconds")
    span = ({"start": stamp(min(starts)), "end": stamp(max(ends)), "seconds": round(max(ends) - min(starts), 3)}
            if starts else {})
    return {"status": "ok" if paths and not issues else "review", "planned": len(planned) if planned is not None else None,
            "selection_bound": planned is not None, "review_hints": hints,
            "output_dirs": dict(output_dirs), "visual_errors": details,
            **({} if summary or audited is not None else {"metrics": sorted(metrics, key=lambda m: m["retention_pct"] if m["draft_chars"] else float("inf"))}),
            "media_hold": [{"manifest": item, "reasons": hold[item]} for item in sorted(hold)],
            "discovered": len(paths), **counts, "seven_fields": passed("fields"), "sha256_matched": passed("sha256"),
            "marked": passed("unmarked") if rows is not None else None, "wall": {**span, "timed": len(starts)},
            "stage_seconds": {k: round(v, 3) for k, v in stages.items()},
            **{k: sum(e["count"] for e in issues.get(k, [])) for k in ("doubtful", "uncovered")}, "issues": dict(issues)}


def _trash(path):
    if sys.platform == "darwin":
        run(["/usr/bin/trash", path])
    elif sys.platform == "win32":
        from base64 import b64encode
        name = b64encode(str(path).encode()).decode()
        run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "$ErrorActionPreference='Stop'; Add-Type -AssemblyName Microsoft.VisualBasic; "
             f"$p=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{name}')); if ([IO.DriveInfo]::new([IO.Path]::GetPathRoot($p)).DriveType -ne 'Fixed') {{ throw '非本机磁盘' }}; "
             "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p,'AllDialogs','SendToRecycleBin','ThrowException')"])
    else:
        raise EnvironmentBlocked("此系统未配置可恢复回收方式")
    if os.path.lexists(path):
        raise OSError(f"未移入废纸篓：{path}")


def artifact_hash(work, rel, pattern):
    f = work / rel
    with suppress(OSError, RuntimeError):
        if re.fullmatch(pattern, rel) and f.resolve() == f and regular(f):
            return _sha256(f)


RECHECK_FILE = rf"recheck/(?:{VISUAL_FILE}|(?:audio|video|media)\.(?:mp4|m4a|webm|mkv))"
FRESH_SOURCE = r"(?:(?:recheck|visual)/)?fresh(?:[-_.][\w.-]+)?\.json"


def cleanup_registry(data):
    visual = data.get("visual") or {}
    artifacts = (data.get("cleanup_artifacts") or {}) | (visual.get("files") or {})
    clips = {f"local-retry-{r.get('start')}-{r.get('end')}/clip.wav": r for r in data.get("excerpt_retries") or []}
    return artifacts, clips, (data.get("draft_quality") or {}).get("speaker_wav_sig")


def _cleanup_files(work, data, registry, final, reasons, retired):
    artifacts, clips, wav_sig = registry
    v, media = data.get("visual") or {}, Path(data.get("media") or "")
    label = "核销产物" if retired else "登记产物"
    for rel, digest in artifacts.items():
        current = rel in (v.get("files") or {})
        pattern = VISUAL_FILE if current else f"{VISUAL_FILE}|{FRESH_FILE}|{B_PAYLOAD}|{RECHECK_FILE}|{FRESH_SOURCE}"
        if not digest or artifact_hash(work, rel, pattern) != digest or work / rel == media.resolve():
            continue
        if re.fullmatch(RECHECK_FILE, rel) and (data.get("recheck") or {}).get("files", {}).get(rel) != digest:
            continue
        if current and (rel not in v.get("pages", {}) if rel.endswith(".jpg") else
                        rel != v.get("stream") or media_signature(work / rel) != v.get("media_sig")):
            continue
        yield work / rel, label
    last = ((data.get("acquisition") or {}).get("attempts") or [{}])[-1]
    sig = last.get("download_sig") if last.get("outcome") == "success" else None
    wav = work / "audio.wav"
    if (sig and media.parent == work and regular(media) and media != wav and media_signature(media) == sig
            and (not data.get("media_sig") or data["media_sig"] == sig)
            and re.fullmatch(r"media\.(?:mp4|m4a)|(?:source|audio)\.(?:mp4|m4a|webm|mkv|mov|mp3|aac|wav|flac|ogg|opus)", media.name, re.I)):
        yield media, "主媒体"
    if (wav_sig and media.resolve() != wav and regular(wav) and media_signature(wav) == wav_sig
            and (not final or regular(work / "speakers.json"))):
        redundant = (final and reasons and data.get("status") == "saved" and original_available(data)
                     and not set(reasons).intersection(("duplicates", "fields", "unmarked", "invalid", "sha256",
                                                        "pending_finalize", "diarization_integrity")))
        yield wav, "冗余声纹" if redundant else "声纹音频"
    if final and clips and (retired or data.get("status") == "saved") and data.get("media_sig") == recorded_media_evidence(data)[0]:
        for r in clips.values():
            if r.get("status") == "completed" and r.get("media_sig") and r["media_sig"] == data.get("media_sig"):
                with suppress(ValueError, OSError, KeyError, TypeError):
                    folder = retry_folder(work, r)
                    if valid_clip(folder, r):
                        yield folder / "clip.wav", "补转片段"


def retry_evidence(folder, r):
    files = folder / "draft.txt", folder / "asr.json"
    if folder.resolve() == folder and all(regular(f) and
            (key not in r and "pid" not in r or _sha256(f) == r.get(key))
            for f, key in zip(files, ("draft_sha256", "asr_sha256"))):
        return files


def valid_clip(folder, r):
    clip = folder / "clip.wav"
    if not regular(clip) or not retry_evidence(folder, r):
        return False
    if "clip_sha256" in r:
        return _sha256(clip) == r["clip_sha256"]
    try:
        asr = read_json(folder / "asr.json")
        segments = asr["segments"]
        if (not segments or not asr["text"].strip() or "".join(s["text"] for s in segments) != asr["text"]
                or (folder / "draft.txt").read_text(encoding="utf-8").strip() != format_segments(segments).strip()):
            return False
        with wave.open(str(clip)) as wav:
            n = wav.getnframes()
            if (wav.getparams()[:3] != (1, 2, 16000) or wav.getcomptype() != "NONE"
                    or not n or abs(n / 16000 - (r["end"] - r["start"])) > 1.5):
                return False
            wav.setpos(n - 1)
            return len(wav.readframes(1)) == 2
    except (wave.Error, EOFError, OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def inventory(directory, registry):
    entries = list(directory.rglob("*"))
    owners = {f.parent for f in entries if f.name == "manifest.json"}
    found = {}
    for f in entries:
        if not (f.is_symlink() or f.is_file()):
            continue
        work = next((p for p in f.parents if p in owners), None)
        category, reason = "untracked", "未登记"
        if not regular(f) or work and work not in registry:
            category, reason = "conflict", "链接或任务凭证异常"
        elif work:
            data, (artifacts, clips, wav_sig) = registry[work]
            rel = f.relative_to(work).as_posix()
            if rel in artifacts or rel in clips or rel == "audio.wav" and wav_sig:
                category, reason = "conflict", "登记或文件校验不符"
            elif f.name in ("manifest.json", "draft.txt", "asr.json", "speakers.json", "draft.speakers.txt", "replaced.md", "replaced.orig.md"):
                category, reason = "protected", "任务与校对凭证"
            elif str(f) == data.get("media"):
                category, reason = "protected", "原件或未核实下载"
        found[f] = [category, reason, work, f.lstat().st_size]
    return found


def summarize(found, directory):
    result = {k: dict(files=0, bytes=0, works=set(), reasons={}, types={}, examples=[])
              for k in ("reclaimable", "held", "protected", "untracked", "conflict")}
    for path, (category, reason, work, size) in found.items():
        group = result[category]
        if work:
            group["works"].add(work)
        if len(group["examples"]) < 3 and category in ("conflict", "untracked"):
            group["examples"].append(str(path.relative_to(directory)))
        kind = path.name if path.name in ("audio.wav", "clip.wav") else path.suffix or "other"
        for row in (group, group["reasons"].setdefault(reason, dict(files=0, bytes=0)),
                    group["types"].setdefault(kind, dict(files=0, bytes=0))):
            row["files"] += 1
            row["bytes"] += size
    for group in result.values():
        group["works"] = len(group["works"])
    return result


def cleanup_batch(directory, apply, source_list=None, selection=None, *, output_dir=None, final=False):
    directory = Path(directory).resolve()
    audited = {}
    options = {"output_dir": output_dir} if output_dir is not None else {}
    audit = audit_batch(directory, source_list, selection, audited=audited, **options)
    held = {item["manifest"]: item["reasons"] for item in audit["media_hold"]}
    registry = {p.parent: (data, cleanup_registry(data)) for p, data in audited.items()}
    found = inventory(directory, registry) if final else {}
    selected = set()
    files = []
    for manifest, data in audited.items():
        work = manifest.parent
        item = str(manifest.relative_to(directory))
        reasons = held.get(item, [])
        if (not regular(manifest) or work.resolve() != work or Path(data.get("work_dir") or work).resolve() != work
                or not isinstance(data.get("media_cleaned", []), list)
                or work_identity(data["url"]) in audit["issues"].get("unexpected", [])):
            continue
        retired = None
        if final and (reasons == ["unfinished"] or data.get("status") == "saved"
                      and not {"in_progress", "retry_interrupted", "pending_finalize", "duplicates"}.intersection(reasons)):
            retired = data.get("retired")
        if reasons and not final:
            continue
        output = Path(data.get("output") or "")
        media = Path(data.get("media") or "")
        def unchanged(*, check_output=True):
            try:
                if not regular(manifest) or work.resolve() != work or read_json(manifest) != data:
                    return False
                if not check_output:
                    return True
                if retired:
                    return (retired["identity"] == list(manifest_identity(data)) and retired["status"] == data["status"]
                            and retired["media_sig"] == data.get("media_sig") and "pending_finalize" not in data
                            and retirement_proof(manifest, data, retired, directory))
                return regular(output) and _sha256(output) == data.get("output_sha256")
            except (OSError, KeyError, TypeError, ValueError, IndexError):
                return False

        with file_lock(manifest) as lock:
            if any(active_flags(lock)) or in_progress(data) or not unchanged(check_output=bool(retired)):
                audit["media_hold"].append({"manifest": item, "reasons": ["changed"]})
                continue
            if retired:
                audit["media_hold"] = [row for row in audit["media_hold"] if row["manifest"] != item]
            removed = []
            try:
                for path, reason in _cleanup_files(work, data, registry[work][1], final, reasons, retired):
                    if path in selected or final and (path not in found or found[path][2] != work):
                        continue
                    if reasons and not retired and reason != "冗余声纹":
                        found[path][:2] = ["held", ",".join(reasons)]
                        continue
                    stamp = path.lstat()
                    if apply:
                        sig, digest = media_signature(path), _sha256(path)
                    if (not unchanged() or not regular(path) or path.resolve() != path
                            or not os.path.samestat(stamp, path.lstat()) or stamp.st_mtime_ns != path.stat().st_mtime_ns
                            or reason == "冗余声纹" and not original_available(data)
                            or path != media and media.resolve() == path):
                        audit["media_hold"].append({"manifest": item, "reasons": ["changed"]})
                        break
                    if final:
                        found[path][:2] = ["reclaimable", "声纹音频" if reason == "冗余声纹" else reason]
                    if apply:
                        _trash(path)
                        removed.append(dict(path=path.relative_to(work).as_posix(), media_sig=sig,
                                            sha256=digest, cleaned_at=_utc_now()))
                    selected.add(path)
                    files.append(str(path))
            finally:
                if removed:
                    if not regular(manifest) or read_json(manifest) != data:
                        raise RuntimeError("回收后任务已变化，停止登记")
                    data.setdefault("media_cleaned", []).extend(removed)
                    write_json(manifest, data)
    result = dict(status="applied" if apply else "preview", files=files, media_hold=audit["media_hold"],
                  selection_bound=audit.get("selection_bound", False), source_list_checked=source_list is not None)
    if final:
        result["summary"] = summarize(found, directory)
    return result


def original_available(data):
    path = Path(data.get("media") or "")
    return regular(path) and media_signature(path) == data.get("media_sig")


def cleaned_original(data, work):
    media = Path(data.get("media") or "")
    sig = data.get("media_sig")
    if not sig or media.parent != work or not sig.startswith(str(media) + ":"):
        return None
    return next((r for r in reversed(data.get("media_cleaned", []))
                 if r.get("path") == media.name and r.get("media_sig") == sig
                 and re.fullmatch("[a-f0-9]{64}", r.get("sha256", ""))), None)


def recheck_sources(key, src, duration, need):
    platform, iid = key[:2]
    if platform == "bilibili":
        return {"media": None}
    if (not src or src.get("content_type", "视频") != "视频" or work_identity(src.get("url")) != key
            or str(src.get("id", iid)) != iid):
        raise ValueError("复验凭证与作品或体裁不符")
    if platform == "douyin" or src.get("duration") is not None:
        if not abs(float(src.get("duration") or 0) - duration) <= .6:
            raise ValueError("复验凭证缺少有效同篇时长")
    if platform == "xiaohongshu":
        urls = src.get("stream_urls")
        if not isinstance(urls, list) or not urls or not all(isinstance(u, str) and urlsplit(u).scheme == "https" for u in urls):
            raise ValueError("缺少同篇 stream_urls")
        return {"media": urls}
    from douyin_collect import _candidate_urls, _full_cdn, _select_video, video_candidates
    player = _select_video(src, iid)
    if player and player.get("duration") and not abs(float(player["duration"]) - duration) <= .6:
        raise ValueError("主播放器与本篇时长不符")
    audio = [u for u in _candidate_urls(src, player, iid=iid) if _full_cdn(u, iid)]
    video = video_candidates(src, iid, player)
    mux = [u for u in dict.fromkeys(audio + video) if not re.search("/media-(video|audio)", urlsplit(u).path)]
    if need != "both":
        separate = [u for u in (audio if need == "audio" else video) if "/media-" + need in urlsplit(u).path]
        if separate:
            return {need: separate}
        if not mux:
            raise ValueError("缺少所需分轨")
    if mux:
        return {"media": mux}
    def tags(url):
        query = parse_qs(urlsplit(url).query)
        return {k: query[k] for k in ("__vid", "video_id", "l") if k in query}
    pairs = []
    for a in audio:
        for v in video:
            left, right = tags(a), tags(v)
            shared = left.keys() & right.keys()
            if (all(left[k] == right[k] for k in shared)
                    and (shared or not left and not right and len(audio) == len(video) == 1)):
                pairs.append((a, v))
    if pairs and len({a for a, _ in pairs}) == 1:
        return {"audio": [pairs[0][0]], "video": [v for _, v in pairs]}
    raise ValueError("无法唯一配对同篇音画流")


def media_facts(path, data, need="video", cleanup_receipt=None):
    """Resolve local tracks and eligibility without reserving a slot or fetching a source."""
    work = path.parent
    budget = data.get("acquisition", {})
    key = manifest_identity(data, require_id=True)
    if (data.get("status") != "saved" or data.get("content_type") != "视频" or "pending_finalize" in data
            or in_progress(data) or budget.get("blocked") or Path(data.get("work_dir") or work).resolve() != work):
        raise ValueError("仅支持无在途、未受限、已保存的同篇视频")
    output = Path(data["output"]).expanduser()
    checked_output(output, path, data, data.get("output_sha256"))
    raw_media = data.get("media") or ""
    media, sig = Path(raw_media), data.get("media_sig") or ""
    subtitle_only = key[0] == "bilibili" and data.get("subtitle_source") and not raw_media and not sig
    available = {}
    if raw_media and os.path.lexists(media):
        if media.resolve() != media or not original_available(data):
            raise ValueError("原媒体已变化")
        streams = probe_media(media, expected_duration=data.get("duration"))["streams"]
        available = dict.fromkeys({"audio", "video"}.intersection(streams), str(media))
    proof = cleaned_original(data, work)
    if not available and not proof and not subtitle_only:
        receipt = read_json(cleanup_receipt) if cleanup_receipt and regular(cleanup_receipt) else {}
        if (not sig or media.parent != work or not sig.startswith(str(media) + ":")
                or receipt.get("status") != "applied" or not isinstance(receipt.get("files"), list)
                or str(media) not in receipt["files"]):
            raise ValueError("原件异常缺失或无回收凭证，停止复验")
    v = data.get("visual") or {}
    if v.get("stream"):
        side, _ = visual_media(data, v, work)
        if os.path.lexists(side):
            if not regular(side) or v.get("binding") != visual_binding(data) or not video_track(data):
                raise ValueError("旁路视频与原稿不符")
            available.setdefault("video", str(side))
    missing = ({"audio", "video"} if need == "both" else {need}) - available.keys()
    need = "both" if len(missing) == 2 else next(iter(missing), None)
    duration = float(data.get("duration") or 0)
    if need and (not 0 < duration < float("inf") or used_slots(budget) >= 4):
        raise ValueError("时长无效或四次共享预算已用尽")
    folder = work / "recheck"
    if need and (folder.resolve() != folder or folder.is_symlink() or folder.exists() and not folder.is_dir()):
        raise ValueError("复验目录异常")
    prior = data.get("recheck") or {}
    if need and any(os.path.lexists(work / rel) for rel in prior.get("files", {}) if re.fullmatch(RECHECK_FILE, rel)):
        raise ValueError("已有复验产物，请先复用或核验回收")
    return key, available, need, duration, proof


def recheck_media(manifest, source=None, cleanup_receipt=None, need="both"):
    path = task_path(manifest)
    work = path.parent
    with state_lock(path):
        raw = path.read_bytes()
        data, before = json.loads(raw), hashlib.sha256(raw).hexdigest()
        key, available, need, duration, proof = media_facts(path, data, need, cleanup_receipt)
        sig = data.get("media_sig") or ""
        if not need:
            return dict(status="reused_original", media=data.get("media") or "", media_sig=sig, reused=available)
        budget = data.setdefault("acquisition", {})
        folder = work / "recheck"
        src, consumed = None, {}
        if source:
            if key[0] == "bilibili" or not regular(source) or source.parent.is_symlink():
                raise ValueError("复验来源不适用")
            source_bytes = source.read_bytes()
            src = json.loads(source_bytes)
            if source.resolve().is_relative_to(work):
                rel = source.resolve().relative_to(work).as_posix()
                digest = hashlib.sha256(source_bytes).hexdigest()
                if artifact_hash(work, rel, FRESH_SOURCE) == digest:
                    consumed[rel] = digest
        tracks = recheck_sources(key, src, duration, need)
        if not regular(path) or _sha256(path) != before:
            raise ValueError("复验准备期间任务已变化")
        folder.mkdir(exist_ok=True)
        budget["recheck_count"] = budget.get("recheck_count", 0) + 1
        if (prior := data.get("recheck") or {}).get("status") == "interrupted":
            data.setdefault("interrupted_rechecks", []).append(prior)
        data["recheck"] = dict(status="pending", pid=os.getpid(), original_sig=sig, identity=list(key), files={})
        write_json(path, data)
        result = dict(data["recheck"], files={})
        def finish(failure=None):
            if not regular(path) or read_json(path) != data:
                raise ValueError("复验登记已变动")
            if failure is not None:
                outcome = transfer_failure(failure, key[0])
                if outcome is None:
                    _write_atomic(path, raw)
                    return
                denied = outcome == "denied"
                result.update(status="failed", blocked=denied, files={})
                if denied:
                    budget["blocked"] = True
            artifacts = data.get("cleanup_artifacts", {}) | consumed | result["files"]
            write_json(path, dict(data, recheck=result, cleanup_artifacts=artifacts))

        try:
            with staged_links(folder) as link:
                with tempfile.TemporaryDirectory(dir=folder) as tmp:
                    staged = {}
                    for role, urls in tracks.items():
                        if urls is None:
                            from bilibili_collect import fetch_part, canonical
                            file = fetch_part(Path(tmp), "media", canonical(data["url"])[1], need)
                        else:
                            file = Path(tmp) / (role + (".m4a" if role == "audio" else ".mp4"))
                            fetch_verified_media(urls, key[0], file, expected_duration=duration,
                                                 require_audio=role == "audio" or role == "media" and need != "video",
                                                 attributed_urls=set())
                        rel = "recheck/" + file.name
                        if (not re.fullmatch(RECHECK_FILE, rel) or file.parent != Path(tmp) or not regular(file)
                                or os.path.lexists(work / rel)):
                            raise ValueError("复验文件路径或归属异常")
                        meta = probe_media(file, expected_duration=duration, strict_duration=True)
                        required = need if role == "media" else role
                        if not set(("audio", "video") if required == "both" else [required]) <= set(meta["streams"]):
                            raise ValueError("复验轨不完整")
                        if "video" in meta["streams"]:
                            from visual_sheet import probe
                            check_side_track(probe(file), data, True)
                        staged[role] = (file, rel, meta)
                    if read_json(path) != data or media_facts(path, json.loads(raw), need, cleanup_receipt) != (
                            key, available, need, duration, proof):
                        raise ValueError("复验期间任务已变动")
                    original = (proof or {}).get("sha256") or data.get("media_sha256")
                    if not re.fullmatch("[a-f0-9]{64}", str(original)):
                        original = None
                    for role, (file, rel, meta) in staged.items():
                        dest = work / rel
                        digest = _sha256(file)
                        link(file, dest)
                        result["files"][rel] = digest
                        result[role] = dict(path=rel, sha256=digest, media_sig=media_signature(dest), **meta,
                                            same_bytes_as_original=digest == original if original else None)
                    result.update(status="verified", fetched_at=_utc_now(), reused=available)
                finish()
        except BaseException as exc:
            finish(exc)
            raise
        return dict(status="rechecked", recheck=result, recheck_count=budget["recheck_count"])


def _cli_main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    parser = argparse.ArgumentParser(description=__doc__)
    add = parser.add_argument
    add("command")
    exit_code = 0
    if command == "acquisition":
        add("action", choices=("begin", "finish", "skip"))
        add("path", type=Path)
        add("--route", choices=("A", "B"))
        add("--outcome", choices=("success", "failed", "denied"))
        add("--detail", default="")
        add("--media", type=Path)
        add("--info-json", type=Path)
        args = parser.parse_args()
        result = acquisition(args.path, args.action, args.route, args.outcome, args.detail, args.media, read_json(args.info_json) if args.info_json else None, fetched=False)["acquisition"]
    elif command == "fetch-media":
        add("--url", action="append", required=True)
        add("--platform", choices=tuple(sorted(PLATFORM_REFERERS)), required=True)
        add("--output", type=Path, required=True)
        add("--state", type=Path)
        add("--info-json", type=Path)
        add("--route", choices=("A", "B", "auto"), default="auto")
        add("--timeout", type=int, default=180)
        add("--require-audio", action="store_true")
        add("--expected-duration", type=float)
        args = parser.parse_args()
        result = fetch_verified_media(args.url, args.platform, args.output, args.state, args.route, args.timeout, require_audio=args.require_audio, expected_duration=args.expected_duration, info_json=args.info_json)
    elif command in ("audit-batch", "cleanup-batch", "retire-stale", "recheck-media"):
        if command.endswith("-batch"):
            add("--dir", dest="directory", type=Path, required=True)
            for name in ("--source-list", "--output-dir", "--selection"):
                add(name, type=Path)
            for flag in (("--final", "--apply") if command == "cleanup-batch" else ("--summary",)):
                add(flag, action="store_true")
        else:
            add("--manifest", type=Path, required=True)
            if command == "retire-stale":
                add("--reason", required=True, choices=("superseded", "stale-retry", "skipped", "removed-ad"))
                add("--formal-note", type=Path)
                add("--dir", dest="directory", type=Path)
                add("--note", default="")
            else:
                add("--source", type=Path)
                add("--cleanup-receipt", type=Path)
                add("--need", choices=("both", "audio", "video"), default="both")
        commands = {"audit-batch": audit_batch, "cleanup-batch": cleanup_batch,
                    "retire-stale": retire_stale, "recheck-media": recheck_media}
        options = vars(parser.parse_args())
        result = commands[options.pop("command")](**options)
    elif command == "save-note":
        add("--meta", type=Path, required=True)
        add("--body", type=Path, required=True)
        add("--output-dir", type=Path, required=True)
        add("--verified-silence", action="store_true")
        args = parser.parse_args()
        meta = read_json(args.meta)
        work_identity(meta["url"])
        draft_text = Path(meta["draft"]).read_text(encoding="utf-8") if meta.get("draft") and Path(meta["draft"]).is_file() else None
        content_type = meta.get("content_type") or "图文"
        result = save_standard_note(
            url=meta["url"], platform=meta["platform"], title=meta.get("title") or "", author=meta.get("author") or "",
            published=meta.get("published"), like_count=meta.get("like_count", ""), content_type=content_type,
            tags=meta.get("tags") or [], body=args.body.read_text(encoding="utf-8"), output_dir=args.output_dir,
            work_id=str(meta.get("id") or ""), draft_text=draft_text, is_transcript=(content_type == "视频"),
            clean_title_flag=bool(meta.get("clean_title", True)), backup_dir=args.meta.resolve().parent,
            verified_silence=args.verified_silence or recorded_media_evidence(meta)[1], duration=meta.get("duration"),
            filename_suffix=str(meta.get("filename_suffix") or ""),
        )
    elif command == "env":
        add("action", choices=("status", "check", "mark-ready", "browser-launcher"))
        for option in ("--agent", "--chrome", "--node"):
            add(option, default="")
        for option in ("--output-dir", "--browser-proof", "--asr-proof"):
            add(option, type=Path)
        for flag in ("--smoke", "--speakers", "--reuse-machine-asr", "--reuse-machine-browser", "--launch"):
            add(flag, action="store_true")
        args = parser.parse_args()
        if args.action == "status":
            result = env_status(args.agent or None)
        elif args.action == "browser-launcher":
            result = env_browser_launcher(chrome_path=args.chrome, launch=args.launch, node_path=args.node)
            exit_code = int(result.get("status") not in ("ready", "connected"))
        elif args.action == "check":
            if args.asr_proof and (not args.smoke or os.path.lexists(args.asr_proof) or any(
                    _inside(args.asr_proof, root) for root in (shared_root(), legacy_env_ready_path().parent, Path.home() / ".cache/reach-models"))):
                raise ValueError("验收须带 --smoke，并在系统临时目录另选空白凭证路径")
            result = check_runtime([args.output_dir] if args.output_dir else [], executable, speakers=args.speakers, require_downloader=True, smoke=args.smoke)
            if args.asr_proof:
                _write_atomic(args.asr_proof, json.dumps(result, ensure_ascii=False, indent=2) + "\n", exclusive=True)
        else:
            if not args.reuse_machine_browser and not (args.browser_proof and args.agent and args.chrome and args.node):
                raise ValueError("mark-ready 需要 --browser-proof、--agent、--chrome、--node")
            result = env_mark_ready(args.browser_proof, args.asr_proof, args.reuse_machine_asr, args.agent, args.chrome, args.node, args.reuse_machine_browser)
    elif command == "_asr":
        if sys.argv[2] == "batch":
            try:
                result = retry_batch(Path(sys.argv[3]), json.loads(sys.argv[4]), *sys.argv[5:])
            except Exception as exc:
                result = dict(status="environment_blocked" if is_environment_error(exc) else "failed", error=brief_error(exc))
        else:
            result = _asr(*sys.argv[2:])
    elif command == "_diarize" and len(sys.argv) >= 3:
        result = diarize(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise ValueError("未知 media_common 子命令")
    print(json.dumps(result, ensure_ascii=False, indent=None if command in ("acquisition", "_diarize", "_asr") else 2))
    return exit_code


if __name__ == "__main__":
    try:
        raise SystemExit(_cli_main())
    except Exception as exc:
        if sys.argv[1:2] == ["_asr"]:
            raise
        print(json.dumps({"status": "failed", "error": safe_error(exc)}, ensure_ascii=False))
        raise SystemExit(1)
