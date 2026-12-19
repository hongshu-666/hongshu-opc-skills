#!/usr/bin/env python3
"""draw — scene-script safety runner, artwork metrics critic and cross-platform RSS reporting.

Generates only the 2160x1280 code-art base PNG. Formal journal cover composition belongs
exclusively to render.py. AST whitelist + isolated timed subprocess is an application-layer
guardrail for Agent-authored scene scripts, NOT an OS sandbox.
Adapted from cloveric/claude-drawing-skill (MIT, Copyright (c) 2026 cloveric, commit 6af36dc717b63d6ddafb54d2eaa120cacd99ab4d).
"""
import argparse
import ast
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

np = None  # imported on demand by _load_numpy() so --help / structured errors never need it
ART_SIZE = (2160, 1280)
ALLOWED_IMPORTS = {
    "math", "numpy", "art", "art.core", "art.shapes", "art.lighting",
    "art.editorial", "art.drybrush", "art.watercolor", "art.linocut",
}
FORBIDDEN_CALLS = {
    "open", "eval", "exec", "compile", "__import__", "input", "breakpoint",
    "getattr", "setattr", "delattr", "globals", "locals", "vars", "dir", "help",
    "exit", "quit", "memoryview", "type", "object", "super", "classmethod",
    "staticmethod", "property",
}
FORBIDDEN_ATTR_CALLS = {
    "load", "save", "savez", "savez_compressed", "loadtxt", "savetxt", "fromfile",
    "tofile", "memmap", "genfromtxt", "fromregex", "open", "read", "write", "close",
    "system", "popen", "spawn", "fork", "exec", "eval", "remove", "unlink", "rename",
    "replace", "mkdir", "rmdir", "chdir", "getenv", "putenv", "urlopen", "request",
    "connect", "socket",
}

NUMPY_MISSING_MSG = (
    "未安装 numpy（本地插画绘图组件），无法进行本地代码作画。请先向用户白话说明并征得同意，"
    "按 environment.md 第 5 节用同一已验通解释器安装预编译 numpy（--only-binary=:all:）；"
    "都不可用、无兼容预编译 wheel 或用户拒绝时，不现场编译、不删除重建既有正常虚拟环境，"
    "一次白话说明并回退暖纸掀页封面（cover_origin=folio, cover_style=folio）。"
)
NUMPY_IMPORT_FAILED_MSG = (
    "numpy 已安装但导入失败：{detail}。这属于已装组件加载失败，不是未安装；"
    "请明确告知用户，不反复索要安装、不循环重装，按 environment.md 第 5 节一次说明并回退暖纸掀页封面"
    "（cover_origin=folio, cover_style=folio）。"
)


class NumpyUnavailable(RuntimeError):
    """numpy missing or installed-but-unimportable, with a machine-readable error_code."""

    def __init__(self, error_code, error):
        super().__init__(error)
        self.error_code = error_code


def _load_numpy():
    """Load numpy lazily, distinguishing missing_numpy from numpy_import_failed."""
    global np
    if np is not None:
        return np
    try:
        spec = importlib.util.find_spec("numpy")
    except Exception:
        spec = None
    if spec is None:
        raise NumpyUnavailable("missing_numpy", NUMPY_MISSING_MSG)
    try:
        import numpy as np_mod
    except ModuleNotFoundError as exc:
        if exc.name == "numpy":
            raise NumpyUnavailable("missing_numpy", NUMPY_MISSING_MSG) from exc
        raise NumpyUnavailable(
            "numpy_import_failed",
            NUMPY_IMPORT_FAILED_MSG.format(detail=f"{type(exc).__name__}: {exc}"),
        ) from exc
    except Exception as exc:
        raise NumpyUnavailable(
            "numpy_import_failed",
            NUMPY_IMPORT_FAILED_MSG.format(detail=f"{type(exc).__name__}: {exc}"),
        ) from exc
    np = np_mod
    return np


def audit_scene_ast(src_text):
    """Static allow-list check: only math/numpy/art imports; block I/O, reflection and dangerous calls."""
    tree = ast.parse(src_text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_IMPORTS:
                    raise ValueError(f"场景脚本禁止导入模块：{alias.name}（仅允许 math / numpy / art）。")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level != 0 or mod not in ALLOWED_IMPORTS:
                raise ValueError(f"场景脚本禁止 from-import：{mod}（仅允许 math / numpy / art）。")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                raise ValueError(f"场景脚本禁止调用危险内置函数：{node.func.id}()。")
            if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_ATTR_CALLS:
                raise ValueError(f"场景脚本禁止调用文件/网络/进程接口：.{node.func.attr}()。")
        elif isinstance(node, ast.Attribute):
            if node.attr in FORBIDDEN_ATTR_CALLS:
                raise ValueError(f"场景脚本禁止引用文件/网络/进程接口属性：.{node.attr}。")
            if node.attr.startswith("_"):
                raise ValueError(f"场景脚本禁止访问私有/双下划线反射属性：.{node.attr}。")
        elif isinstance(node, ast.Name):
            if node.id in FORBIDDEN_CALLS:
                raise ValueError(f"场景脚本禁止引用危险内置函数/名称：{node.id}（含赋值别名绕过）。")
            if node.id.startswith("__") and node.id not in ("__name__",):
                raise ValueError(f"场景脚本禁止访问双下划线名称：{node.id}。")


def _peak_rss_mb():
    """Current child process peak RSS in MiB; Linux ru_maxrss is KiB, macOS bytes; Windows via ctypes."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            psapi = ctypes.windll.psapi
            kernel32 = ctypes.windll.kernel32
            if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
                return None
            mb = counters.PeakWorkingSetSize / (1024.0 * 1024.0)
        else:
            import resource
            raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            if sys.platform == "darwin":
                mb = raw / (1024.0 * 1024.0)
            elif sys.platform.startswith("linux"):
                mb = raw / 1024.0
            else:
                mb = raw / 1024.0
        return round(mb, 1) if mb > 0 else None
    except Exception:
        return None


def analyze_artwork(im_rgb, subjects_npz=None):
    """Global tonal balance (15%–48% dark target) + worst-25% local edge contrast critic."""
    from PIL import Image, ImageStat
    _load_numpy()
    gray = np.asarray(im_rgb.convert("L").resize((270, 160), Image.Resampling.BILINEAR), np.float32) / 255.0
    dark_ratio = float((gray < 0.37).mean())
    light_ratio = float((gray > 0.80).mean())
    mid_ratio = 1.0 - dark_ratio - light_ratio

    inv = 1.0 - gray
    left_w = float(inv[:, :135].sum() / max(1e-6, inv.sum()))
    thumb = im_rgb.convert("L").resize((180, 107), Image.Resampling.LANCZOS)
    thumb_std = round(ImageStat.Stat(thumb).stddev[0], 1)

    notes = []
    if dark_ratio < 0.12:
        notes.append(f"暗部块面偏少（{dark_ratio:.0%} < 12%），画面易发飘缺乏视觉压舱石，建议增强主体暗部或接地投影。")
    elif dark_ratio > 0.50:
        notes.append(f"暗部占比偏重（{dark_ratio:.0%} > 50%），手机缩图容易发闷，建议打开暖米纸高光或灯池光区。")
    if light_ratio < 0.16:
        notes.append(f"高光留白偏少（{light_ratio:.0%} < 16%），建议留出干净的暖米纸呼吸区或暖光焦点。")
    if thumb_std < 42:
        notes.append(f"缩图明暗反差偏弱（stddev={thumb_std}），建议用 light_pool / cast_shadow 拉开强明暗层次。")
    if left_w < 0.25 or left_w > 0.75:
        notes.append(f"左右视觉重心明显偏向一侧（左占 {left_w:.0%}），请确认是否为刻意不对称构图。")

    subject_checks = []
    if subjects_npz and Path(subjects_npz).is_file():
        from art.core import blur
        with np.load(subjects_npz) as data:
            items = [(key, data[key].astype(np.float32)) for key in sorted(data.files)]
        for key, m in items:
            role = key.split("__", 1)[1] if "__" in key else key
            area = float((m > 0.5).mean())
            if area < 0.0015:
                continue
            in_m = m > 0.5
            ring = (blur(m, 3.0) > 0.08) & (~in_m)
            if ring.sum() < 8:
                continue
            in_l = float(np.median(gray[in_m]))
            out_l = float(np.median(gray[ring]))
            delta = abs(in_l - out_l)
            in_loc = blur(gray * in_m.astype(np.float32), 4.0) / (blur(in_m.astype(np.float32), 4.0) + 1e-4)
            out_loc = blur(gray * (~in_m).astype(np.float32), 4.0) / (blur((~in_m).astype(np.float32), 4.0) + 1e-4)
            edge_band = (blur(m, 1.5) > 0.20) & (m < 0.85)
            p25_edge = float(np.percentile(np.abs(in_loc[edge_band] - out_loc[edge_band]), 25)) if edge_band.sum() >= 6 else delta
            entry = {
                "role": role,
                "area_pct": round(area * 100, 2),
                "in_luma": round(in_l, 3),
                "bg_luma": round(out_l, 3),
                "delta_luma": round(delta, 3),
                "edge_p25_delta": round(p25_edge, 3),
            }
            subject_checks.append(entry)
            if delta < 0.14 or (role == "person_head" and p25_edge < 0.08):
                notes.append(
                    f"【局部粘连警报】{role} 局部边缘明度差偏低（整体 Δ={delta:.2f}, 最弱25%边={p25_edge:.2f}），"
                    "请用 light_pool / rim_light / separate() 拉开头部或主体与背景的明暗分离。"
                )

    return {
        "dark_ratio": round(dark_ratio, 3),
        "mid_ratio": round(mid_ratio, 3),
        "light_ratio": round(light_ratio, 3),
        "left_weight_ratio": round(left_w, 3),
        "thumbnail_contrast_std": thumb_std,
        "subject_checks": subject_checks,
        "critic_notes": notes,
    }


def _validate_output(path):
    from PIL import Image
    with Image.open(path) as im:
        if im.format != "PNG":
            raise ValueError(f"输出不是 PNG：{im.format}")
        if im.size != ART_SIZE:
            raise ValueError(f"输出图片尺寸异常：{im.size}（须为 2160x1280）")
        rgb = im.convert("RGB")
    extrema = rgb.getextrema()
    if all(lo == hi for lo, hi in extrema):
        raise ValueError("渲染结果为空白纯色图。")
    return rgb


def _run_child(scene_path, out_art, subj_npz):
    _load_numpy()
    src = Path(scene_path).read_text(encoding="utf-8")
    audit_scene_ast(src)
    ns = {"__name__": "__scene__"}
    exec(compile(src, str(scene_path), "exec"), ns)
    if "build" not in ns or not callable(ns["build"]):
        raise ValueError("scene.py 必须定义 `def build(): ...` 并返回 Editorial / Drybrush / Watercolor / Linocut 实例。")
    canvas = ns["build"]()
    if not hasattr(canvas, "save") or not hasattr(canvas, "W"):
        raise ValueError("build() 须返回 Editorial / Drybrush / Watercolor / Linocut 画布对象。")
    if (canvas.W, canvas.H) != ART_SIZE:
        raise ValueError(f"画布尺寸须为 2160x1280，当前为 {canvas.W}x{canvas.H}。")
    out_path = Path(out_art)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im = canvas.save(out_path)
    if Path(out_path).read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("输出不是真实 PNG 文件。")
    _validate_output(out_path)
    subjs = getattr(canvas, "_subjects", [])
    if subjs:
        np.savez_compressed(subj_npz, **{f"{i:02d}__{role}": m for i, (role, m) in enumerate(subjs)})
    print(json.dumps({"child_ok": True, "maxrss_mb": _peak_rss_mb()}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene", required=True)
    ap.add_argument("--out-art", required=True)
    ap.add_argument("--timeout", type=int, default=75)
    ap.add_argument("--_child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--_subj", default=None, help=argparse.SUPPRESS)
    args = ap.parse_args()

    _load_numpy()

    scripts_root = str(Path(__file__).resolve().parent.parent)
    if scripts_root not in sys.path:
        sys.path.insert(0, scripts_root)

    if args._child:
        _run_child(args.scene, args.out_art, args._subj)
        return

    scene_p = Path(args.scene).resolve()
    if not scene_p.is_file():
        raise FileNotFoundError(f"找不到场景脚本：{scene_p}")
    src = scene_p.read_text(encoding="utf-8")
    audit_scene_ast(src)
    out_art = Path(args.out_art).resolve()
    out_art.parent.mkdir(parents=True, exist_ok=True)
    timeout = max(1, min(int(args.timeout), 75))
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix=".art-run-", dir=str(out_art.parent)) as work:
        work_p = Path(work)
        tmp_art = work_p / "art.png"
        subj_npz = work_p / "subjects.npz"
        env = {
            "PYTHONPATH": scripts_root,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
        }
        for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "TEMP", "TMP", "TMPDIR", "HOME"):
            if key in os.environ:
                env[key] = os.environ[key]
        try:
            r = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()), "--_child",
                 "--scene", str(scene_p), "--out-art", str(tmp_art), "--_subj", str(subj_npz)],
                capture_output=True, text=True, timeout=timeout, env=env, cwd=str(work_p),
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"场景渲染超过 {timeout} 秒硬超时，已中止子进程。") from exc
        elapsed = round(time.perf_counter() - t0, 2)
        if r.returncode != 0:
            raise RuntimeError(f"场景渲染失败（{elapsed}s）：\n{r.stderr.strip() or r.stdout.strip()}")
        child_info = {}
        for line in reversed(r.stdout.strip().splitlines()):
            try:
                child_info = json.loads(line)
                break
            except Exception:
                pass
        if not tmp_art.is_file():
            raise ValueError("场景子进程未生成底图 PNG。")
        im = _validate_output(tmp_art)
        metrics = analyze_artwork(im, subj_npz if subj_npz.is_file() else None)
        tmp_dst = out_art.with_name(f".{out_art.name}.tmp")
        shutil.copyfile(tmp_art, tmp_dst)
        os.replace(tmp_dst, out_art)
        res = {
            "ok": True,
            "art": str(out_art),
            "render_sec": elapsed,
            "child_maxrss_mb": child_info.get("maxrss_mb") if child_info.get("maxrss_mb") is not None else None,
            "size": list(im.size),
            "metrics": metrics,
        }
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except NumpyUnavailable as exc:
        print(json.dumps({"ok": False, "error_code": exc.error_code, "error": str(exc)}, ensure_ascii=False))
        sys.exit(1)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
