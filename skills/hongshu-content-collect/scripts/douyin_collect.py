#!/usr/bin/env python3
"""Prepare Douyin media/image-text drafts and save quality-gated Markdown notes."""
from __future__ import annotations

import base64
import hashlib
from contextlib import suppress
import json
import math
from pathlib import Path
import re
import sys
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from media_common import (
    activity, check_edit, commit_prepared, state_lock,
    _env_first, fetch_side_visual, side_count, media_commands, prepare_result, run_media_cli, inherit_wav,
    _write_atomic, _replace, artifact_hash, FRESH_FILE, B_PAYLOAD,
    acquisition, cancel_pending_acquisition, checked_draft, clean_douyin_author, clean_topic_title, diarize_existing,
    DirectMediaForbidden, EnvironmentBlocked, explicit_media_changed, fetch_verified_media, finalize_manifest_note, find_existing_work, has_multi_speaker_hint,
    inspect_draft_quality, is_environment_error, media_signature, merge_transcript, normalize_published_date,
    image_count, prepare_images, reassess_repetition, probe_media, read_json, record_manifest, retarget_prepared, run_asr, safe_error,
    prepare_transcript, work_dir_with_fallback, work_identity, write_draft, write_json,
)

ID_RE = re.compile(r"(?:video|note)/(\d+)|\b(\d{15,22})\b")


def item_id(value: str | dict[str, Any]) -> str:
    if isinstance(value, dict) and value.get("id"):
        return str(value["id"])
    match = ID_RE.search(str(value))
    if not match:
        raise RuntimeError(f"无法识别作品 ID: {value}")
    return match.group(1) or match.group(2)


def canonical_url(info: dict[str, Any], iid: str) -> str:
    raw = str(info.get("webpage_url") or info.get("url") or "")
    kind = "note" if f"/note/{iid}" in raw else "video"
    return f"https://www.douyin.com/{kind}/{iid}"


def _full_cdn(url: str, iid: str) -> bool:
    try:
        parsed = urlsplit(url)
        standard_port = parsed.port in (None, 443)
    except ValueError:
        return False
    hostname = parsed.hostname or ""
    query = parse_qs(parsed.query, keep_blank_values=True)
    work_ids = query.get("__vid", [])
    signed_path = hostname.endswith(".douyinvod.com") and re.match(r"^/[0-9a-fA-F]{32}/[0-9a-fA-F]{8}/", parsed.path)
    return (
        parsed.scheme == "https" and parsed.username is None and standard_port
        and bool(re.search(r"(?:^|\.)douyinvod\.com$", hostname))
        and ("/video/tos/" in parsed.path or bool(signed_path and work_ids))
        and all(v == iid for v in work_ids)
        and not any(k.lower() in ("bytestr", "range") for k in query)
    )


def video_candidates(info, iid, player=None):
    urls = list(info.get("videoUrls") or [])
    player = player or _select_video(info, iid)
    if player:
        urls.extend(_source_urls(player))
    return [u for u in dict.fromkeys(urls) if _full_cdn(u, iid) and "/media-audio" not in urlsplit(u).path]


def register_consumed(path, data, source, digest, pattern):
    work, raw_f = path.resolve().parent, source.expanduser()
    f = None if raw_f.is_symlink() or raw_f.parent.is_symlink() else raw_f.resolve()
    rel = f.relative_to(work).as_posix() if f and f.is_relative_to(work) else ""
    with state_lock(path, allow_render=True):
        latest = read_json(path)
        if (digest and latest.get("id") == data.get("id") and latest.get("url") == data.get("url")
                and artifact_hash(work, rel, pattern) == digest):
            latest.setdefault("cleanup_artifacts", {})[rel] = digest
            write_json(path, latest)


def fetch_visual(path, folder, binding, probe, source):
    data = read_json(path)
    iid, duration = binding["identity"][1], float(data.get("duration") or 0)
    if not 0 < duration < math.inf:
        raise ValueError("任务、画面身份或时长不符")
    if source:
        src = json.loads(raw := source.expanduser().read_bytes())
        missing_duration = src.get("duration") is None
        if work_identity(src["url"]) != ("douyin", iid) or (not missing_duration and
                not abs(float(src["duration"]) - duration) <= 0.6):
            raise ValueError("抖音新凭证作品或时长不符")
        urls = video_candidates(src, iid)
    else:
        missing_duration = data.get("expected_duration") is None
        urls = video_candidates({"videoUrls": data.get("video_urls")}, iid)
    if not urls:
        return None
    if not Path(data.get("media") or "").is_file() or not data.get("media_sig"):
        raise ValueError("原音轨文件或签名缺失，停止补取")

    def download(folder, stem):
        attr = {u for u in urls if not missing_duration and "__vid" in parse_qs(urlsplit(u).query)}
        dest = folder / (stem + ".mp4")
        result = fetch_verified_media(urls, "douyin", dest, expected_duration=duration, attributed_urls=attr)
        return dest, result["url_used"] not in attr
    fetched = fetch_side_visual(path, folder, binding, probe, data, download, refresh=bool(source))
    if source and fetched:
        register_consumed(path, data, source, hashlib.sha256(raw).hexdigest(), FRESH_FILE)
    return fetched


def import_media(payload_path: Path, output: Path) -> dict[str, Any]:
    data = json.loads(raw := payload_path.expanduser().read_bytes())
    digest = hashlib.sha256(raw).hexdigest()
    del raw
    output = output.expanduser().resolve()
    mfile = output.parent / "manifest.json"
    with activity(mfile, accept_pending=True):
        return _import_media(data, digest, output, mfile, payload_path)


def _import_media(data, digest, output, mfile, payload_path):
    mdata = read_json(mfile) if mfile.is_file() else {}
    budget = mdata.get("acquisition") or {}
    attempts = budget.get("attempts") or []
    pending = attempts and attempts[-1].get("outcome") == "pending"
    if (mdata.get("status") == "saved" or mdata.get("media_sig") or budget.get("visual", {}).get("outcome") == "pending"
            or any(r.get("status") == "started" for r in mdata.get("excerpt_retries", []))):
        raise ValueError("已有受保护或在途媒体，停止导入")
    if any(a.get("plain_403") and a.get("plain_403_verified") is not True for a in attempts[-2:]):
        raise RuntimeError("旧版 403 未核实响应正文，暂停导入")
    dynamic = any(key in data for key in ("work_id", "page_url", "final_url", "player_duration"))
    if dynamic and (not pending or attempts[-1].get("route") != "B" or budget.get("blocked")
                    or not mdata.get("import_target") or Path(mdata["import_target"]).resolve() != output):
        raise RuntimeError("动态媒体凭证须对应当前待完成的 B 路线和指定导入目标")
    expected = mdata.get("expected_duration") or mdata.get("duration")
    attr_list = mdata.get("attributed_urls")
    used_url = str(data.get("url") or "")
    strict_dur = bool(attr_list is not None and (used_url not in attr_list if used_url else not attr_list))
    part = output.with_suffix(output.suffix + ".part")
    wrote_part = False
    try:
        if data.get("status") != 200 or not data.get("base64"):
            raise RuntimeError(f"浏览器导出载荷不可用: {data.get('status')}")
        body = base64.b64decode(data["base64"], validate=True)
        expected_bytes = data.get("bytes")
        if dynamic and (type(expected_bytes) is not int or expected_bytes != len(body)):
            raise RuntimeError("浏览器导出字节数不完整")
        if not body or (expected_bytes and len(body) != int(expected_bytes)):
            raise RuntimeError("浏览器导出字节数不完整")
        duration = float(expected) if expected else None
        if dynamic:
            iid = str(mdata.get("id") or "")
            page = urlsplit(str(data.get("page_url") or ""))
            canon = urlsplit(canonical_url(mdata, iid))
            if (work_identity(mdata["url"]) != ("douyin", iid) or data.get("work_id") != iid
                    or (page.scheme, page.netloc, page.path.rstrip("/")) != (canon.scheme, canon.netloc, canon.path)
                    or not _full_cdn(used_url, iid) or not _full_cdn(str(data.get("final_url") or ""), iid)):
                raise RuntimeError("浏览器动态媒体凭证与当前作品不一致")
            live = data.get("player_duration")
            if type(live) not in (int, float) or not math.isfinite(live) or live <= 0:
                raise RuntimeError("同篇播放器未提供可核实时长")
            if duration is not None and (not math.isfinite(duration) or abs(live - duration) > 0.6):
                raise RuntimeError("当前播放器时长与已有可信时长不符")
        output.parent.mkdir(parents=True, exist_ok=True)
        wrote_part = True
        part.write_bytes(body)
        probed = probe_media(part, require_audio=True, expected_duration=live if dynamic else duration,
                             strict_duration=dynamic or strict_dur)
        if dynamic and (not probed["duration"] or not math.isfinite(probed["duration"]) or probed["duration"] <= 0
                        or (duration is not None and abs(probed["duration"] - duration) > 0.6)):
            raise RuntimeError("动态媒体文件时长缺失或与已有可信时长不符")
        with state_lock(mfile):
            if (read_json(mfile) if mfile.is_file() else {}) != mdata:
                raise ValueError("导入状态已变动")
            _replace(part, output)
    except Exception as exc:
        if wrote_part:
            with suppress(OSError):
                part.unlink(missing_ok=True)
        if pending and read_json(mfile) == mdata:
            if isinstance(exc, OSError) or is_environment_error(exc):
                cancel_pending_acquisition(mfile)
            else:
                acquisition(mfile, "finish", outcome="failed", detail=safe_error(exc))
        raise
    if pending:
        saved = acquisition(mfile, "finish", outcome="success", media=output)
        if dynamic:
            register_consumed(mfile, saved, payload_path, digest, B_PAYLOAD)
    return {"status": "imported", "media": str(output), "bytes": len(body), "duration": probed["duration"], "streams": probed["streams"]}


def _video_inputs(info: dict) -> list[dict]:
    return [v for v in (info.get("videos") or []) if isinstance(v, dict)
            and (str(v.get("src", "")).startswith(("https://", "blob:")) or v.get("sources"))]


def _source_urls(video: dict) -> list[str]:
    return [str(url or "") for url in [video.get("src"), *(video.get("sources") or [])]]


def _select_video(info: dict[str, Any], iid: str) -> dict[str, Any] | None:
    matched = []
    for v in _video_inputs(info):
        vids = {v_id for u in _source_urls(v) if u for v_id in parse_qs(urlsplit(u).query).get("__vid", [])}
        if not vids or iid in vids:
            matched.append((iid in vids, bool(v.get("active")), isinstance(v.get("duration"), (int, float)) and v["duration"] > 0, v))
    if not matched:
        return None
    priority = max(item[:3] for item in matched)
    best = [video for *flags, video in matched if tuple(flags) == priority]
    if len(best) == 1:
        return best[0]
    raise RuntimeError("检测到多个活跃或已加载播放器且无法唯一锁定当前作品，请只传入当前主播放器")


def _candidate_urls(info: dict[str, Any], active_video: dict[str, Any] | None = None, iid: str | None = None, *, out_attributed: set[str] | None = None) -> list[str]:
    work_iid = iid or str(info.get("id") or (item_id(info["url"]) if info.get("url") else ""))
    loaded_videos = _video_inputs(info)
    if active_video is None and loaded_videos and work_iid:
        active_video = _select_video(info, work_iid)
    sources = _source_urls(active_video) if isinstance(active_video, dict) else []
    raw = [url.strip() for url in sources[1:] + sources[:1] if url.strip().startswith(("https://", "http://"))]
    active_urls = set(raw)
    def video_ids(urls):
        return {vid for url in urls for vid in parse_qs(urlsplit(url).query).get("video_id", []) if vid}
    active_vids = video_ids(active_urls)
    other_vids = video_ids(u for v in loaded_videos if v is not active_video for u in _source_urls(v)) - active_vids
    for key in ("audio_url", "audioUrls", "play_url", "play_urls", "source_urls", "sourceUrls", "media_url", "media_urls"):
        val = info.get(key)
        raw.extend([val] if isinstance(val, str) else (val if isinstance(val, list) else []))
    foreign_seen = any(
        work_iid and (vids := parse_qs(urlsplit(u).query).get("__vid", [])) and work_iid not in vids
        for v in loaded_videos for u in _source_urls(v)
    )
    seen: dict[str, None] = {}
    attr_set: set[str] = set()
    for item in raw:
        u = str(item or "").strip()
        if not u.startswith(("https://", "http://")) or u in seen or "/media-video" in urlsplit(u).path:
            continue
        q = parse_qs(urlsplit(u).query)
        vids, uvids = q.get("__vid", []), q.get("video_id", [])
        if (work_iid and vids and work_iid not in vids) or (active_vids and uvids and not (set(uvids) & active_vids)) or (other_vids and uvids and bool(set(uvids) & other_vids)):
            foreign_seen = True
            continue
        seen[u] = None
        if u in active_urls or (bool(work_iid) and work_iid in vids) or (bool(active_vids) and bool(set(uvids) & active_vids)):
            attr_set.add(u)
    unattr_audio_paths = {urlsplit(u).path for u in seen if u not in attr_set and "media-audio-und-mp4a" in u}
    allow_unattr = len(loaded_videos) <= 1 and not foreign_seen and len(unattr_audio_paths) <= 1
    filtered = [u for u in seen if u in attr_set or allow_unattr]
    if out_attributed is not None:
        out_attributed.update(attr_set)

    def priority(u):
        parsed = urlsplit(u)
        partial = any(key.lower() in ("bytestr", "range") for key in parse_qs(parsed.query, keep_blank_values=True))
        group = 2 if partial else int(u not in attr_set)
        cdn = group == 0 and _full_cdn(u, work_iid)
        kind = 0 if "media-audio-und-mp4a" in u else 1 if cdn else 2 if "/aweme/v1/play/" in parsed.path else 3
        return group, kind

    return sorted(filtered, key=priority)


def media_script(source: Path, output: Path) -> dict[str, Any]:
    page = read_json(source)
    iid = item_id(page["url"])
    video = _select_video(page, iid)
    if video is None:
        raise RuntimeError("未检测到本作品有效播放器")
    urls = _candidate_urls(page, active_video=video, iid=iid)
    if not urls:
        raise RuntimeError("未确认可核实的 https 音视频地址，请从 <video><source> 或 performance 资源提取")
    if work_identity(page["url"]) != ("douyin", iid):
        raise RuntimeError("浏览器导出需要当前抖音作品链接")
    script = r"""async () => {
  const workId = %s, expectedPage = %s;
  const samePage = () => location.origin + location.pathname.replace(/\/$/, '') === expectedPage;
  const parse = value => { try { return new URL(value); } catch { return null; } };
  const foreign = u => u.searchParams.getAll('__vid').some(id => id !== workId);
  const cdn = u => u && u.protocol === 'https:' && !u.username && !u.password && !u.port &&
    /(?:^|\.)douyinvod\.com$/.test(u.hostname) && !foreign(u) &&
    (u.pathname.includes('/video/tos/') || (u.hostname.endsWith('.douyinvod.com')
      && /^\/[0-9a-f]{32}\/[0-9a-f]{8}\//i.test(u.pathname) && u.searchParams.has('__vid'))) &&
    ![...u.searchParams.keys()].some(k => /^(bytestr|range)$/i.test(k));
  const ad = '[data-e2e^="ad-"], [data-e2e^="video-ad"], [data-e2e="advertisement"], [data-ad-id], .xgplayer-ad, [class*="ad-container"], [class*="ad-player"]';
  for (let attempt = 0; attempt < 6; attempt++) {
    if (!samePage()) return {status: 'page_mismatch'};
    const scope = document.querySelector('.video-detail-container.video_' + workId)
      || document.querySelector('[data-e2e="video-detail"]')?.querySelector('[data-e2e="player-container"], .video-detail-container');
    const players = [...(scope?.querySelectorAll('video') || [])].filter(v => !v.closest(ad)).map(v => ({
      duration: v.duration, height: v.getBoundingClientRect().height,
      urls: [v.currentSrc, ...[...v.querySelectorAll('source[src]')].map(s => s.src)].map(parse).filter(Boolean),
    })).filter(p => !p.urls.some(foreign) && (p.urls.some(u => cdn(u) || u.hostname === 'www.douyin.com' &&
      u.pathname === '/aweme/v1/play/') || (Number.isFinite(p.duration) && p.duration > 0 && p.height >= 80)));
    const player = players.length === 1 ? players[0] : null;
    const url = player?.urls.find(cdn);
    if (url && Number.isFinite(player.duration) && player.duration > 0) {
      try {
        const r = await fetch(url.href, {credentials: 'omit', signal: AbortSignal.timeout(120000)});
        if (r.status !== 200 || r.headers.has('content-range') || !cdn(parse(r.url))) return {status: 'invalid_media_response'};
        const a = new Uint8Array(await r.arrayBuffer()), parts = [];
        if (!samePage()) return {status: 'page_mismatch'};
        for (let i = 0; i < a.length; i += 32768)
          parts.push(String.fromCharCode(...a.subarray(i, i + 32768)));
        return {status: 200, work_id: workId, page_url: location.href, url: url.href, final_url: r.url,
          player_duration: player.duration, bytes: a.byteLength, base64: btoa(parts.join(''))};
      } catch {
        return {status: 'fetch_failed'};
      }
    }
    if (attempt < 5) await new Promise(resolve => setTimeout(resolve, 500));
  }
  return {status: 'player_pending'};
} """ % (json.dumps(iid), json.dumps(canonical_url(page, iid)))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(script, encoding="utf-8")
    return {"script": str(output), "media_kind": "audio" if any("media-audio" in u for u in urls) else "video", "duration": video.get("duration"), "candidate_count": len(urls)}


def _resolve_work_dir(iid: str, target_out: Path, work_dir: Path | None, info: dict[str, Any]) -> Path:
    if raw_wd := work_dir or info.get("work_dir"):
        base_wd = Path(raw_wd).expanduser().resolve()
        work = base_wd if base_wd.name == iid else (base_wd / iid)
        work.mkdir(parents=True, exist_ok=True)
        return work
    legacy = target_out / ".douyin-reach" / iid
    if (legacy / "manifest.json").is_file():
        return legacy
    raw_cache = _env_first("HONGSHU_DOUYIN_CACHE", "REACH_DOUYIN_CACHE")
    cache = Path(raw_cache or "~/.cache/hongshu-work/hongshu-content-collect/douyin").expanduser() / iid
    return work_dir_with_fallback(cache, Path("hongshu-work/hongshu-content-collect/douyin") / iid, resolve_first=True)



def prepare_one(source: Path, output_dir: Path | None = None, speakers: bool = False, work_dir: Path | None = None) -> dict[str, Any]:
    started, started_epoch = time.perf_counter(), time.time()
    info = read_json(source)
    if not isinstance(info, dict) or (not info.get("id") and not info.get("url")):
        raise RuntimeError("source 必须为包含 id 或 url 的 JSON 对象")
    iid = item_id(info if info.get("id") else info["url"])
    canon_url = canonical_url(info, iid)
    target_out = output_dir or (Path(info["output_dir"]) if info.get("output_dir") else None)
    if target_out is None:
        raise RuntimeError("保存到哪个文件夹？请提供 --output-dir 或 source.output_dir")
    target_out = Path(target_out).expanduser().resolve()
    if not info.get("replace_existing") and (existing := find_existing_work(target_out, canon_url)):
        return {"status": "existing_needs_format_review", "id": iid, "url": canon_url, "output": str(existing), "output_dir": str(target_out)}

    raw_media = str(info.get("media") or "").strip()
    explicit_media: Path | None = None
    if raw_media:
        explicit_media = Path(raw_media).expanduser()
        if not explicit_media.is_absolute():
            raise RuntimeError("source.media 必须为本地绝对路径")
        explicit_media = explicit_media.resolve()

    work = _resolve_work_dir(iid, target_out, work_dir, info)
    manifest = work / "manifest.json"
    with activity(manifest):
        return _prepare(info, iid, canon_url, target_out, explicit_media, work, manifest, speakers, started, started_epoch)


def _prepare(info, iid, canon_url, target_out, explicit_media, work, manifest, speakers, started, started_epoch):
    prior: dict[str, Any] = {}
    image_urls = info.get("image_urls") or []
    image_texts = info.get("image_texts") or []
    replacing_media = False
    if manifest.exists():
        prior = read_json(manifest)
        if (prior.get("id") and str(prior["id"]) != iid) or (prior.get("work_dir") and Path(prior["work_dir"]).resolve() != work.resolve()):
            raise RuntimeError("现有结果与本次作品不匹配")
        replacing_media = explicit_media is not None and explicit_media_changed(explicit_media, prior)
        previous_quality = prior.get("draft_quality") or {}
        # Rebuild image drafts from current page order, including old description-only caches.
        check_images = image_texts or image_count(info) or image_count(prior)
        if not replacing_media and not check_images and prior.get("status") == "invalid_draft":
            if prior.get("content_type", "视频") != "视频" or info.get("content_type", "视频") != "视频":
                return prior
            return prepare_result(reassess_repetition(manifest, prior, target_out, process_root=str(target_out)))
        draft = checked_draft(prior) if not replacing_media and not check_images and prior.get("status") in ("prepared", "saved") else None
        if prior.get("id") and (prior.get("process_root") != str(target_out) or prior.get("output_dir") != str(target_out)):
            retarget_prepared(manifest, prior, target_out, process_root=True)
        if not replacing_media:
            if not check_images and prior.get("status") == "prepared" and draft is not None:
                duration = None if prior.get("content_type") in ("图文", "纯文字") else prior.get("duration")
                quality = inspect_draft_quality(draft, duration)
                inherit_wav(work, prior, quality)
                if "draft_sha256" in previous_quality:
                    quality["draft_sha256"] = previous_quality["draft_sha256"]
                if not quality["usable"]:
                    return record_manifest(manifest, prior, status="invalid_draft", draft_quality=quality)
                if quality != prior.get("draft_quality"):
                    record_manifest(manifest, prior, draft_quality=quality)
                if speakers and not prior.get("diarized"):
                    diar_res = diarize_existing(manifest)
                    return prepare_result(read_json(manifest)) if diar_res.get("status") == "diarized" else diar_res
                return prepare_result(prior)
            same_out = bool(prior.get("output")) and Path(prior["output"]).parent.resolve() == target_out
            if prior.get("status") in ("invalid_draft", "no_speech") or prior.get("recovery_used") or (prior.get("status") == "saved" and same_out and Path(prior["output"]).is_file()):
                return prepare_result(prior)

    raw_title = str(info.get("item_title") or info.get("title") or "")
    title = clean_topic_title(raw_title) or raw_title.strip()
    description = str(info.get("description") or info.get("text") or "")
    names = (clean_douyin_author(info.get(k)) for k in ("channel", "uploader", "artist", "author"))
    author = next((name for name in names if name), "")
    pub_val, _, _ = normalize_published_date(info.get("timestamp") if info.get("timestamp") not in (None, "") else (info.get("upload_date") or info.get("published")))
    expected = image_count(info) or image_count(prior)
    content_type = info.get("content_type") or ("图文" if (expected or image_texts) and not info.get("media") else "视频")
    if content_type not in ("视频", "图文", "纯文字"):
        raise RuntimeError("content_type 只能为视频、图文或纯文字")

    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        **prior, **({"acquisition": info["acquisition"]} if "acquisition" in info and "acquisition" not in prior else {}),
        "status": "acquiring", "id": iid, "url": canon_url, "title": title,
        "title_evidence": info.get("title_evidence") or raw_title, "title_generated": bool(info.get("title_generated", False)),
        "description": description, "author": author, "published": pub_val,
        "content_type": "视频" if content_type == "视频" else "图文", "like_count": info.get("like_count"),
        "multi_speaker_hint": has_multi_speaker_hint(raw_title, description),
        "work_dir": str(work), "process_root": str(target_out), "output_dir": str(target_out), "started_at_epoch": started_epoch, "manifest": str(manifest),
        **({"tags": info["tags"]} if info.get("tags") else {}),
    }

    for key in ("error", "route", "media_script", "import_target"):
        result.pop(key, None)
    if content_type in ("图文", "纯文字"):
        if prior.get("status") == "needs_image_ocr":
            result.pop("warnings", None)
        if content_type == "纯文字":
            image_texts, expected = [], 0
        prepare_images(manifest, result, description, image_texts, expected, started)
        return dict(result, image_urls=image_urls, timings=timings) if result["status"] == "needs_image_ocr" else result

    active_video = _select_video(info, iid)
    raw_dur = info.get("duration") if isinstance(info.get("duration"), (int, float)) and info["duration"] > 0 else (
        active_video.get("duration") if active_video and isinstance(active_video.get("duration"), (int, float)) and active_video["duration"] > 0 else None
    )
    expected_dur = float(raw_dur) if raw_dur is not None else None
    if info.get("url") and (active_video or info.get("videoUrls")) and work_identity(info["url"]) != ("douyin", iid):
        raise ValueError("视频候选与作品不符")
    result.update(video_urls=video_candidates(info, iid, active_video), expected_duration=expected_dur)
    attr_urls: set[str] = set()
    candidates = _candidate_urls(info, active_video=active_video, iid=iid, out_attributed=attr_urls)
    if explicit_media is not None:
        media = explicit_media
        if replacing_media and (not media.is_file() or not media.stat().st_size):
            raise RuntimeError("替换媒体文件不存在或为空，保留原转写资料")
    elif prior.get("media") and Path(prior["media"]).is_file():
        media = Path(prior["media"]).resolve()
        if prior.get("media_sig") and media_signature(media) != prior["media_sig"]:
            raise ValueError("缓存媒体已变动，请核对原件或显式指定替换媒体")
    elif candidates:
        media = (work / ("media.m4a" if any("media-audio" in u for u in candidates) else "media.mp4")).resolve()
    else:
        raise RuntimeError("视频 source 需提供已下载的本地 media，或从 <video><source>／performance 提取的 audioUrls／source_urls")
    if info.get("media_incomplete"):
        raise RuntimeError("已知媒体不完整；不作为完整录入")
    budget = result.get("acquisition", {})
    if budget.get("blocked"):
        return commit_prepared(manifest, result, status="blocked", error="平台已明确限制访问，停止获取")

    media_kind = info.get("media_kind")
    if not media.is_file() or not media.stat().st_size:
        if not candidates:
            raise RuntimeError("没有已下载的非空媒体")
        attempts = budget.get("attempts", [])
        last = attempts[-1] if attempts else {}
        if last.get("outcome") == "pending" or budget.get("visual", {}).get("outcome") == "pending":
            raise RuntimeError("上次获取结果未知，先核实该次，不重复获取")
        dl_stage = time.perf_counter()
        dl = None
        try:
            if not (last.get("route") == "A" and last.get("outcome") == "failed"):
                commit_prepared(manifest, result)
                try:
                    dl = fetch_verified_media(candidates, "douyin", media, state_path=manifest, route="A",
                                              require_audio=True, expected_duration=expected_dur, attributed_urls=attr_urls)
                except DirectMediaForbidden:
                    budget = result["acquisition"] = read_json(manifest)["acquisition"]
                    attempts = budget["attempts"]
                    last = attempts[-1]
                    if last["outcome"] != "failed":
                        raise
                    last["plain_403_verified"] = True
            if dl is None:
                if last.get("plain_403_verified") is not True or len(attempts) + side_count(budget.get("visual")) >= 4:
                    raise RuntimeError("上次获取未满足切换条件或预算已尽，保留缺口")
                obs = work / "observation.json"
                script = work / "media.js"
                if not active_video:
                    raise RuntimeError("缺少同篇播放器凭证，保留缺口")
                script_urls = [u for u in candidates if u in attr_urls] if attr_urls else candidates
                write_json(obs, {"url": result["url"], "videos": [active_video], "audioUrls": script_urls})
                media_script(obs, script)
                timings["prepare_total"] = round(time.perf_counter() - started, 3)
                return commit_prepared(manifest, result, status="needs_media", route="B", error=last["detail"],
                                       candidate_urls=candidates, attributed_urls=sorted(attr_urls), expected_duration=expected_dur,
                                       import_target=str(media), media_script=str(script), timings=timings)
        except Exception as exc:
            if last.get("plain_403_verified") is not True:
                result["acquisition"] = read_json(manifest).get("acquisition", {})
            if result["acquisition"].get("blocked"):
                return commit_prepared(manifest, result, status="blocked", error="平台已明确限制访问，停止获取")
            local = isinstance(exc, OSError) or is_environment_error(exc)
            commit_prepared(manifest, result, status="environment_blocked" if local else "failed", error=safe_error(exc))
            if local:
                raise EnvironmentBlocked(safe_error(exc)) from None
            raise
        result["acquisition"] = read_json(manifest).get("acquisition", {})
        timings["download"] = round(time.perf_counter() - dl_stage, 3)
        probed = dl
    else:
        strict_local = bool(expected_dur and not attr_urls and candidates and explicit_media is None)
        probed = probe_media(media, require_audio=True, expected_duration=expected_dur, strict_duration=strict_local)
    media_kind = media_kind or ("video" if "video" in probed.get("streams", []) else "audio")
    if media_kind not in ("audio", "video"):
        raise RuntimeError("source.media_kind 必须为 audio 或 video")

    use_speakers = bool(speakers or info.get("speakers"))
    result.update(media_kind=media_kind, media=str(media), media_sig=media_signature(media), duration=probed.get("duration") or expected_dur)
    if not replacing_media:
        commit_prepared(manifest, result)
    try:
        tx = prepare_transcript(manifest, result, media, use_speakers, result["duration"], replacing_media, timings, start=started)
    except Exception as exc:
        if not replacing_media:
            status = "environment_blocked" if is_environment_error(exc) else "failed"
            commit_prepared(manifest, result, status=status, error=safe_error(exc))
        raise

    if tx is not result:
        return {**prior, **tx}
    commit_prepared(manifest, result, replacing=replacing_media)
    return prepare_result(result)


def recover(manifest: Path) -> dict[str, Any]:
    started = time.perf_counter()
    with activity(manifest):
        with state_lock(manifest):
            check_edit(manifest)
            original_manifest = manifest.read_bytes()
        return _recover(manifest, original_manifest, started)


def _recover(manifest, original_manifest, started):
    data = json.loads(original_manifest)
    work, media = Path(data["work_dir"]), Path(data["media"])
    asr = work / "asr.json"
    if work.resolve() != manifest.parent.resolve() or not media.is_file() or not asr.is_file():
        raise RuntimeError("请先将完整过程目录还原原位；恢复所需媒体或原始结果缺失")
    if data.get("recovery_used"):
        raise RuntimeError("本篇整篇恢复已用过一次，停止，不换模型或重新下载")

    def result_stamp():
        stamps = {}
        for p in (asr, asr.with_suffix(".json.partial")):
            with suppress(FileNotFoundError):
                s = p.stat()
                stamps[p] = s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns
        return stamps

    original_asr = asr.read_bytes()
    sig = media_signature(media)
    _write_atomic(work / "asr-invalid.json", original_asr)
    before = result_stamp()
    data.update(status="failed", recovery_used=True)
    with state_lock(manifest):
        check_edit(manifest, media, sig)
        write_json(manifest, data)
    try:
        asr_path, _ = run_asr(media, work, recovery=True)
    except Exception as exc:
        detail = str(getattr(exc, "stderr", "") or exc)
        startup_error = re.search(
            r"No Metal device|MPS.*not available|No module named|DLL load failed|cannot open shared object"
            r"|(?:sandbox|exec|spawn|dlopen)[^\n]*(?:Operation not permitted|Permission denied)", detail, re.I,
        )
        if is_environment_error(exc) and (startup_error or isinstance(exc, PermissionError)):
            with suppress(OSError):  # Keep the reservation if the old files cannot be confirmed or restored.
                if result_stamp() == before and asr.read_bytes() == original_asr:
                    with state_lock(manifest):
                        if read_json(manifest) == data:
                            _write_atomic(manifest, original_manifest)
        raise
    rows = read_json(work / "speakers.json") if (work / "speakers.json").is_file() else None
    body, spk = merge_transcript(read_json(asr_path), rows, data.get("duration"))
    draft = work / "draft.txt"
    with state_lock(manifest):
        data = check_edit(manifest, media, sig)
        quality = write_draft(draft, body, data.get("duration"))
        inherit_wav(work, data, quality)
        data.update(draft=str(draft), draft_quality=quality, speaker_count=spk, status="prepared" if quality["usable"] else "invalid_draft")
        data.setdefault("timings", {})["recovery"] = round(time.perf_counter() - started, 3)
        return commit_prepared(manifest, data)


def finalize(manifest_path: Path, reviewed_path: Path, output_dir: Path | None = None, title_override: str | None = None, published_override: str | None = None, tags_override: list[str] | None = None, verified_silence: bool = False) -> dict[str, Any]:
    return finalize_manifest_note(
        manifest_path, reviewed_path, platform="抖音", output_dir=output_dir, tags=tags_override,
        title_override=title_override, published_override=published_override, verified_silence=verified_silence,
    )


def main() -> int:
    parser, sub = media_commands(__doc__, finalize, prepare_one, douyin=True)
    for name, key, handler in (("import-media", "payload", import_media), ("media-script", "source", media_script)):
        command = sub.add_parser(name)
        command.add_argument("--" + key, type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
        command.set_defaults(run_action=lambda a, fn=handler, attr=key: fn(getattr(a, attr), a.output))
    recovery = sub.add_parser("recover")
    recovery.add_argument("--manifest", type=Path, required=True)
    recovery.set_defaults(run_action=lambda a: recover(a.manifest))
    return run_media_cli(parser)


if __name__ == "__main__":
    sys.exit(main())
