#!/usr/bin/env python3
"""Prepare Bilibili transcripts (fast subtitle lane or offline ASR) and save quality-gated Markdown."""
from __future__ import annotations

import datetime as dt
import html
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from media_common import (
    activity, check_edit, commit_prepared, retry_in_progress, state_lock,
    acquisition_failure, download_source, media_commands, prepare_result, run_media_cli, run, fetch_side_visual, work_identity,
    USER_AGENT, EnvironmentBlocked, _next_acquisition_route, acquisition,
    clean_topic_title, default_work_root, discard_side,
    executable, finalize_manifest_note, find_existing_work, has_multi_speaker_hint,
    inspect_draft_quality, is_environment_error, media_signature, merge_transcript, probe_media,
    read_json, record_manifest, retarget_prepared, safe_error, prepare_transcript, write_draft, write_json,
)

CUE_TIME_RE = re.compile(r"^(?:(\d{1,2}):)?(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[,.](\d{3})")


def fetch_visual(path, folder, binding, probe, source=None):
    data = read_json(path)
    key, url = canonical(data["url"])
    if key != data["key"] or list(work_identity(url)) != binding["identity"] or not float(data.get("duration") or 0) > 0:
        raise ValueError("须先核对分 P 身份与时长")
    def download(folder, stem):
        row = run([executable("yt-dlp"),"--ignore-config","--no-playlist","--retries","0","--fragment-retries","0","--extractor-retries","0",
                   "-f","bestvideo[height<=720]/bestvideo[width<=720]","-S","res:720,+size","--print","after_move:%(webpage_url)s\t%(filepath)s",
                   "-o",folder/(stem+".%(ext)s"),url]).stdout.strip()
        origin, f = row.split("\t")
        f = Path(f)
        if work_identity(origin) != work_identity(url):
            discard_side(folder, stem, f)
            raise ValueError("旁路流与本篇不符")
        return f, False
    return fetch_side_visual(path, folder, binding, probe, data, download)


def resolve_short_url(url: str) -> str:
    res = subprocess.run(
        [executable("curl"), "--disable", "--location", "--silent", "--show-error", "--max-time", "10", "--user-agent", USER_AGENT, "-o", "/dev/null", "-w", "%{url_effective}", url],
        text=True, capture_output=True, encoding="utf-8", errors="replace",
    )
    resolved = res.stdout.strip()
    if res.returncode == 0 and resolved.startswith(("http://", "https://")):
        return resolved
    raise ValueError("b23.tv 短链解析失败，请提供完整 B 站视频链接")


def canonical(url: str) -> tuple[str, str]:
    parsed = urlsplit(str(url).strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme in ("http", "https") and host in ("b23.tv", "bili2233.cn"):
        url = resolve_short_url(url)
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
    match = re.fullmatch(r"/video/(BV[0-9A-Za-z]{10}|av[0-9]+)/?", parsed.path)
    if parsed.scheme not in ("http", "https") or host not in ("www.bilibili.com", "bilibili.com") or not match:
        raise ValueError("只处理 B 站 /video/BV…、/video/av… 或 b23.tv 视频链接")
    part = int(parse_qs(parsed.query).get("p", ["1"])[-1])
    if part < 1:
        raise ValueError("p 必须大于零")
    iid = match[1]
    return f"{iid}-p{part}", f"https://www.bilibili.com/video/{iid}/?p={part}"


def _parse_subtitle_segments(sub_path: Path) -> list[dict]:
    if sub_path.suffix.lower() == ".json3":
        segments = []
        for ev in read_json(sub_path).get("events", []):
            segs = ev.get("segs")
            if not segs or "tStartMs" not in ev:
                continue
            text = "".join(str(s.get("utf8") or "") for s in segs).replace("\n", " ").strip()
            if text:
                start = round(ev["tStartMs"] / 1000.0, 3)
                end = round(start + max(0.2, float(ev.get("dDurationMs") or 1000) / 1000.0), 3)
                segments.append({"start": start, "end": end, "text": text, "words": [{"start": start, "end": end, "word": text}]})
        return segments

    raw_text = sub_path.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff")
    segments = []
    for block in re.split(r"\r?\n\s*\r?\n", raw_text):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        hit = next(((idx, m) for idx, ln in enumerate(lines) if (m := CUE_TIME_RE.match(ln))), None)
        if hit is None or hit[0] + 1 >= len(lines):
            continue
        cue_idx, g = hit[0], hit[1].groups()
        start = round(int(g[0] or 0) * 3600 + int(g[1]) * 60 + int(g[2]) + int(g[3]) / 1000.0, 3)
        end = round(max(start + 0.2, int(g[4] or 0) * 3600 + int(g[5]) * 60 + int(g[6]) + int(g[7]) / 1000.0), 3)
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>|\{\\[^}]+\}", "", " ".join(lines[cue_idx + 1 :])))).strip()
        if text:
            segments.append({"start": start, "end": end, "text": text, "words": [{"start": start, "end": end, "word": text}]})
    return segments


def try_bilibili_subtitles(url: str, work: Path) -> tuple[Path, dict, dict] | None:
    """Attempt fast subtitle-only fetch (SRT/JSON3/VTT) without counting against media download budget."""
    sub_dir = work / "sub_probe"
    sub_dir.mkdir(parents=True, exist_ok=True)
    info_file = sub_dir / "sub.info.json"

    def _collect_subs() -> list[Path]:
        found = [p for ext in ("*.srt", "*.json3", "*.vtt") for p in sub_dir.glob(ext) if p.is_file()]
        return sorted(found, key=lambda p: (next((i for i, t in enumerate((".zh-cn.", ".zh-hans.", ".zh.", ".ai-zh.")) if t in p.name.lower()), 9), p.name.lower()))

    sub_files = _collect_subs()
    if not sub_files or not info_file.is_file():
        res = subprocess.run(
            [
                executable("yt-dlp"), "--ignore-config", "--no-playlist", "--skip-download",
                "--write-subs", "--write-auto-subs", "--sub-langs", "zh-CN,zh-Hans,zh,ai-zh",
                "--sub-format", "srt/json3/vtt/best", "--write-info-json",
                "--retries", "0", "--extractor-retries", "0", "--socket-timeout", "15",
                "-o", str(sub_dir / "sub"), url,
            ],
            text=True, capture_output=True, encoding="utf-8", errors="replace",
        )
        sub_files = _collect_subs()
        if res.returncode != 0 and is_environment_error(RuntimeError(res.stderr or "")):
            raise EnvironmentBlocked(f"本地工作目录权限或临时文件清理受限，请改用缓存工作目录或申请本机权限后重试：{safe_error(RuntimeError(res.stderr or 'yt-dlp 写临时文件受限'))}")
        if res.returncode != 0 or not sub_files or not info_file.is_file():
            return None
    try:
        info, segments = read_json(info_file), _parse_subtitle_segments(sub_files[0])
    except Exception:
        return None

    return subtitle_draft(work, sub_files[0], segments, info)


def subtitle_draft(work, file, segments, info):
    text = "".join(s["text"] for s in segments).strip()
    if len(re.sub(r"\s+", "", text)) < 20 or not inspect_draft_quality(text)["usable"]:
        return None
    asr = dict(text=text, segments=segments, language="zh", source="bilibili_subtitle", subtitle_file=file.name)
    manifest = work / "manifest.json"
    with state_lock(manifest):
        check_edit(manifest)
        write_json(work / "asr.json", asr)
    return work / "asr.json", asr, info


def _published_date(info: dict) -> str:
    if info.get("timestamp"):
        return dt.datetime.fromtimestamp(info["timestamp"], ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")
    raw = str(info.get("upload_date") or info.get("published") or info.get("date") or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    return raw if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw) else ""


def _work_metadata(key, url, info):
    raw_title = str(info.get("title") or key)
    title = clean_topic_title(raw_title) or raw_title
    return {
        "key": key, "url": url, "title": title, "raw_title": raw_title,
        "author": info.get("uploader") or info.get("author") or "", "published": _published_date(info),
        "likes": info.get("like_count") if info.get("like_count") is not None else info.get("likes", ""),
    }


def prepare_one(
    url: str, work_root: Path, output_root: Path, speakers: bool = False,
    *, media_override: Path | None = None, subtitle_override: Path | None = None, info_override: Path | None = None,
) -> dict:
    started, stage, timings = time.time(), "input", {}
    try:
        if subtitle_override is not None and (speakers or media_override is not None):
            raise ValueError("--subtitle 须单独核验，不与 --speakers 或 --media 同传；验完字幕后用 diarize 补声纹")
        key, url = canonical(url)
        output_root = Path(output_root).expanduser().resolve()
        if existing := find_existing_work(output_root, url):
            return {"status": "existing_needs_format_review", "key": key, "url": url, "output": str(existing), "output_dir": str(output_root)}
        work = work_root / key
        work.mkdir(parents=True, exist_ok=True)
        manifest = work / "manifest.json"
        with activity(manifest, accept_pending=media_override is not None):
            if manifest.exists():
                latest = read_json(manifest)
                if latest.get("key") != key:
                    raise ValueError("分 P 不符")
                if latest.get("status") == "saved" and Path(latest["output_dir"]).resolve() == output_root:
                    if Path(latest.get("output", "")).is_file():
                        return {"status": "saved", "url": url, "output": latest["output"], "reused": True}
                    raise ValueError("已保存的原稿缺失，保留现场")
                if (latest.get("acquisition", {}).get("visual", {}).get("outcome") == "pending"
                        or retry_in_progress(latest)):
                    raise ValueError("旁路或补转尚未结束")
            extra_info = read_json(info_override.expanduser().resolve()) if info_override else None
            if not manifest.exists():
                with state_lock(manifest):
                    write_json(manifest, {"status": "acquiring", "key": key, "url": url, "output_dir": str(output_root),
                                          **({"source_info": extra_info} if extra_info else {})})
            elif subtitle_override is not None and Path(read_json(manifest).get("media") or "").is_file():
                raise ValueError("本篇已有媒体，请用独立过程目录核验 --subtitle，保留原件")
            elif extra_info:
                record_manifest(manifest, read_json(manifest), source_info=extra_info)
            if media_override is not None:
                m_ov = media_override.expanduser().resolve()
                if not m_ov.is_file() or not m_ov.stat().st_size:
                    raise ValueError("传入的 --media 文件不存在或为空")
                cur_m = read_json(manifest)
                cur_attempts = (cur_m.get("acquisition") or {}).get("attempts") or []
                if not cur_attempts:
                    acquisition(manifest, "begin", route="B")
                if not cur_attempts or cur_attempts[-1].get("outcome") == "pending":
                    acquisition(manifest, "finish", outcome="success", media=m_ov, info=extra_info)
                elif not cur_m.get("draft"):
                    record_manifest(manifest, cur_m, media=str(m_ov))

            old = read_json(manifest)
            local_m = Path(old["media"]).resolve() if old.get("media") and Path(old["media"]).is_file() else None
            if media_override is not None:
                local_m = m_ov
            has_local_media = local_m is not None
            replacing_media = bool(local_m and old.get("draft") and old.get("media_sig") != media_signature(local_m))
            if replacing_media and media_override is None and old.get("media_sig"):
                raise ValueError("媒体已变化，请先核实同篇原件")
            supplying_sub_dur = bool(extra_info and extra_info.get("duration") and old.get("subtitle_source") and not old.get("duration"))
            replacing_sub = subtitle_override is not None or supplying_sub_dur
            if Path(old.get("output_dir", "")).resolve() != output_root:
                retarget_prepared(manifest, old, output_root)
            if not replacing_media and not replacing_sub:
                if old.get("status") == "saved" and Path(old.get("output", "")).is_file():
                    return {"status": "saved", "url": url, "output": old["output"], "reused": True}
                if old.get("status") == "prepared" and Path(old.get("draft", "")).is_file() and (not speakers or old.get("diarized")):
                    return prepare_result(old, status="prepared", url=url, manifest=str(manifest), draft=old["draft"], reused=True)
                if old.get("status") == "no_speech":
                    return prepare_result(old)

            sub_info, audio_info = work / "sub_probe/sub.info.json", work / "audio.info.json"
            def cached_info(*paths):
                return next((info for path in paths if path.is_file() and (info := read_json(path))), None)

            sub_hit = None
            if subtitle_override is not None:
                sub_file = subtitle_override.expanduser().resolve()
                info = extra_info or old.get("source_info") or cached_info(sub_info, audio_info) or {"title": old.get("title") or key}
                sub_hit = subtitle_draft(work, sub_file, _parse_subtitle_segments(sub_file), info)
                if not sub_hit:
                    raise ValueError("传入字幕文件有效字数不足或包含异常乱码")
            elif supplying_sub_dur and not speakers and not has_local_media and (work / "asr.json").is_file():
                sub_hit = (work / "asr.json", read_json(work / "asr.json"), extra_info)
            elif not speakers and not has_local_media:
                stage, tick = "subtitle_probe", time.perf_counter()
                sub_hit = try_bilibili_subtitles(url, work)
                if sub_hit is not None:
                    timings["subtitle_probe"] = round(time.perf_counter() - tick, 3)

            if sub_hit is not None:
                asr_path, asr, info = sub_hit
                duration = float(info.get("duration") or 0) or None
                body, speaker_count = merge_transcript(asr, None, duration)
                draft = work / "draft.txt"
                with state_lock(manifest):
                    check_edit(manifest)
                    quality = write_draft(draft, body)
                state = read_json(manifest)
                state.update(_work_metadata(key, url, info), status="prepared" if quality["usable"] else "invalid_draft", draft=str(draft), draft_quality=quality,
                             duration=duration, speaker_count=speaker_count, diarized=speakers, asr=str(asr_path),
                             media="", media_sig="", subtitle_source=asr.get("subtitle_file") or "bilibili_subtitle")
            else:
                stage, tick = "download", time.perf_counter()
                state = read_json(manifest)
                attempts = state.get("acquisition", {}).get("attempts", [])
                if state.get("acquisition", {}).get("blocked"):
                    raise RuntimeError("本条已明确受限，不换路")
                if attempts and attempts[-1]["outcome"] == "pending":
                    return {"status": "acquisition_unknown", "manifest": str(manifest), "url": url}
                if local_m:
                    media = local_m
                    info = state.get("source_info") or cached_info(audio_info, sub_info)
                    if not info:
                        probed = probe_media(media, require_audio=True)
                        info = {
                            "title": state.get("raw_title") or state.get("title") or key,
                            "uploader": state.get("author") or "",
                            "published": state.get("published") or "",
                            "like_count": state.get("likes") if "likes" in state else state.get("like_count"),
                            "duration": state.get("duration") or probed.get("duration"),
                            "description": state.get("description") or "",
                        }
                else:
                    nxt = _next_acquisition_route(attempts, default_first="A")
                    if nxt is None:
                        return {"status": "failed", "manifest": str(manifest), "url": url, "error": "四次预算用尽"}
                    if nxt == "B":
                        return {"status": "needs_media", "route": "B", "manifest": str(manifest), "url": url}
                    acquisition(manifest, "begin", route="A")
                    try:
                        media = download_source(url, work, audio=True, save_info=True)
                        info = read_json(work / "audio.info.json")
                        if extra_info:
                            info = {**info, **{k: v for k, v in extra_info.items() if v not in (None, "")}}
                        acquisition(manifest, "finish", outcome="success", media=media, info=info)
                    except Exception as exc:
                        denied = acquisition_failure(manifest, exc)
                        return {"status": "blocked" if denied else "needs_media", **({} if denied else {"route": "B"}), "manifest": str(manifest), "url": url, "error": safe_error(exc)}
                timings[stage] = round(time.perf_counter() - tick, 3)
                if not media.stat().st_size or info.get("media_incomplete"):
                    raise RuntimeError("媒体为空或已知不完整，保留现场")

                stage = "transcribe"
                existing_asr = Path(state.get("asr") or (work / "asr.json"))
                reuse_sub = existing_asr if (speakers and not replacing_media and state.get("subtitle_source") and existing_asr.is_file()) else None
                exp_dur = float(info.get("duration") or 0) or probe_media(media, require_audio=True).get("duration")
                state = read_json(manifest)
                state["subtitle_source"] = state["subtitle_source"] if reuse_sub else ""
                state.update(_work_metadata(key, url, info), output_dir=str(output_root))
                result = prepare_transcript(manifest, state, media, speakers, exp_dur, replacing_media, timings, reuse=reuse_sub)
                if result is not state:
                    return dict(result, url=url, manifest=str(manifest))
                if state["status"] == "no_speech":
                    commit_prepared(manifest, state)
                    return prepare_result(state, status="no_speech", url=url, manifest=str(manifest), note=state["note"])

            timings["prepare_wall"] = round(time.time() - started, 3)
            hint = has_multi_speaker_hint(str(info.get("title") or key), info.get("description") or "")
            commit_prepared(manifest, state, replacing=replacing_media, speaker_limit=3, multi_speaker_hint=hint,
                            output_dir=str(output_root), started_at_epoch=started, timings=timings)
            return prepare_result(state, status=state["status"], url=url, manifest=str(manifest), draft=state["draft"],
                                  subtitle_source=state["subtitle_source"] or None, multi_speaker_hint=hint,
                                  draft_quality=state["draft_quality"], timings=timings)
    except Exception as exc:
        if is_environment_error(exc):
            raise EnvironmentBlocked(safe_error(exc)) from None
        return {"status": "failed", "url": url, "stage": stage, "error": safe_error(exc), "wall_seconds": round(time.time() - started, 3)}


def prepare(
    urls: list[str], work_root: Path | None, output_root: Path, speakers: bool = False,
    *, media_override: Path | None = None, subtitle_override: Path | None = None, info_override: Path | None = None,
) -> dict:
    started = time.time()
    if output_root is None or not str(output_root).strip():
        raise ValueError("保存到哪个文件夹？")
    resolved_out = output_root.expanduser().resolve()
    resolved_work = work_root.expanduser().resolve() if work_root is not None else default_work_root("bilibili")
    if (media_override or subtitle_override or info_override) and len(urls) != 1:
        raise ValueError("--media / --subtitle / --info-json 仅适用于单条链接直接交接")
    overrides = dict(media_override=media_override, subtitle_override=subtitle_override, info_override=info_override)
    items = [prepare_one(url, resolved_work, resolved_out, speakers=speakers, **overrides) for url in urls]
    existing_count = sum(item["status"] == "existing_needs_format_review" for item in items)
    failed = sum(item["status"] not in ("prepared", "saved", "no_speech", "existing_needs_format_review") for item in items)
    status = "failed" if failed == len(items) else "partial" if failed else ("existing_needs_format_review" if existing_count == len(items) else "prepared")
    return {"status": status, "items": items, "input_count": len(urls), "existing_count": existing_count, "failed_count": failed, "wall_seconds": round(time.time() - started, 3)}


def finalize(manifest: Path, reviewed: Path, tags: list[str] | None = None, output_dir: Path | None = None, title_override: str | None = None, verified_silence: bool = False) -> dict:
    return finalize_manifest_note(manifest, reviewed, platform="B站", output_dir=output_dir, tags=tags, title_override=title_override, verified_silence=verified_silence)


def main() -> int:
    parser, _ = media_commands(__doc__, finalize, prepare, bili=True)
    return run_media_cli(parser, partial_error=True)


if __name__ == "__main__":
    sys.exit(main())
