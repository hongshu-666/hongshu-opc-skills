#!/usr/bin/env python3
"""Prepare Xiaohongshu video/image-text drafts and save quality-gated Markdown notes."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from media_common import (
    media_commands, prepare_result, run_media_cli, source_prepare_args,
    EnvironmentBlocked, NoSpeechDetected, _next_acquisition_route, acquisition, acquisition_denied, cancel_pending_acquisition,
    _sha256, checked_draft, clean_topic_title, default_work_root, image_count, image_text_count, reassess_repetition,
    executable, fetch_verified_media, finalize_manifest_note, find_existing_work, has_multi_speaker_hint,
    explicit_media_changed, image_draft_body, is_environment_error, media_signature, probe_media, read_json, run,
    record_manifest, retarget_prepared, safe_error, transcribe_and_merge, write_draft, write_json,
)

ID_RE = re.compile(r"/(?:explore|discovery/item|user/profile/[0-9a-f]{24})/([0-9a-f]{24})(?:[/?#]|$)", re.I)


def note_id(url: str) -> str:
    match = ID_RE.search(str(url))
    if not match:
        raise ValueError("source.url 必须是已解析的笔记链接")
    return match.group(1)


def replacement(data: dict, existing: Path | None) -> Path | None:
    target = Path(data["replace"]).resolve() if data.get("replace") else None
    if target and (existing is None or target != existing.resolve() or target.parent != Path(data["output_dir"]).resolve()):
        raise ValueError("replace 必须是输出目录内同一原文链接的现有笔记")
    return target


def _resolve_work_dir(source_path: Path, output_dir: Path, iid: str, work_dir: Path | None, data: dict) -> Path:
    raw = work_dir or (Path(data["work_dir"]) if data.get("work_dir") else None)
    if raw is not None:
        cand = Path(raw).expanduser().resolve()
        if cand != output_dir:
            cand.mkdir(parents=True, exist_ok=True)
            return cand
    if source_path.parent != output_dir:
        return source_path.parent
    return default_work_root("xiaohongshu", iid)


def prepare(source_path: Path, speakers: bool = False, work_dir: Path | None = None, output_dir: Path | None = None) -> dict:
    started = time.perf_counter()
    source_path = source_path.resolve()
    data = read_json(source_path)
    data["id"] = note_id(data["url"])
    data.setdefault("started_at_epoch", time.time())
    direct_input = output_dir is not None
    target = output_dir or data.get("output_dir")
    if not target:
        raise ValueError("保存到哪个文件夹？")
    output_dir = Path(target).expanduser().resolve()
    data["output_dir"] = str(output_dir)
    if direct_input:
        base = work_dir.expanduser().resolve() if work_dir else default_work_root("xiaohongshu")
        work = base if base.name == data["id"] else base / data["id"]
        if work == output_dir:
            raise ValueError("交付目录须与过程目录分开")
        work.mkdir(parents=True, exist_ok=True)
        state = work / "acquisition.json"
        if state.resolve() == source_path:
            raise ValueError("浏览器凭证须与获取状态文件分开")
        persisted = state if state.is_file() else work / "manifest.json"
        prior = read_json(persisted) if persisted.is_file() else {}
        if prior and prior.get("id") != data["id"]:
            raise ValueError("获取状态与笔记 ID 不符")
        data["acquisition"] = prior.get("acquisition", data.get("acquisition", {}))
        if not data.get("media") and prior.get("media") and Path(prior["media"]).is_file():
            data["media"] = prior["media"]
        data.setdefault("content_type", "视频" if data.get("stream_urls") or data.get("media") else "图文")
        source_path = state
    else:
        work = _resolve_work_dir(source_path, output_dir, data["id"], work_dir, data)
    def _fail(msg): return {"status": "failed", "source": str(source_path), "error": msg}
    raw_pub_disp = str(data.get("published_display") or data.get("published") or "").strip()
    date_rank = lambda d: (2 if d.get("date_kind") == "published" else 1) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d.get("published") or "").strip()) else 0
    if raw_pub_disp:
        data.setdefault("published_display", raw_pub_disp)
        if date_rank(data) < 2 and (data.get("date_kind") == "edited" or raw_pub_disp.startswith("编辑于")):
            data["date_kind"] = "edited"
    existing = find_existing_work(output_dir, data["url"])
    replace = replacement(data, existing)
    if existing and not replace:
        return {"status": "existing_needs_format_review", "output": str(existing), "id": data["id"]}

    manifest = work / "manifest.json"
    explicit_media = Path(data["media"]).expanduser().resolve() if data.get("media") else None
    replacing_media = False
    expected = image_count(data) if data["content_type"] == "图文" else 0
    resuming = manifest.exists()
    previous = read_json(manifest) if resuming else {}
    proof = {"replace_sha256": previous.get("replace_sha256") or previous.get("output_sha256") or _sha256(replace)} if replace else {}
    if resuming:
        if note_id(previous.get("url", "")) != data["id"]:
            raise ValueError("现有状态与作品不匹配")
        replacing_media = explicit_media is not None and explicit_media_changed(explicit_media, previous)
        if data["content_type"] == "图文":
            expected = expected or image_count(previous)
        if not replacing_media and not expected:
            if previous.get("status") == "invalid_draft" and data["content_type"] == previous.get("content_type") == "视频":
                result = reassess_repetition(manifest, previous, output_dir)
                return prepare_result(result, status=result["status"], manifest=str(manifest), draft=result.get("draft"),
                                      draft_quality=result.get("draft_quality"), reused=True)
            if previous.get("status") in ("prepared", "saved"):
                checked_draft(previous)
        moved = Path(previous.get("output_dir", "")).resolve() != output_dir
        if not expected and moved and not replacing_media:
            retarget_prepared(manifest, previous, output_dir)
        if not replacing_media:
            if not moved and previous.get("status") == "saved" and Path(previous.get("output", "")).is_file():
                return {"status": "existing_needs_format_review", "output": previous["output"]}
            if not expected and previous.get("status") == "prepared" and Path(previous.get("draft", "")).is_file():
                updates = {k: data[k] for k in ("published", "date_kind", "published_display") if data.get(k) not in (None, "")} if date_rank(data) > date_rank(previous) else {}
                if replace and not previous.get("replace_sha256"):
                    updates.update(replace=str(replace), **proof)
                if updates:
                    record_manifest(manifest, previous, **updates)
                return prepare_result(previous, status="prepared", manifest=str(manifest), draft=previous["draft"], reused=True)
            if previous.get("status") == "no_speech":
                return prepare_result(previous)

    raw_title = str(data.get("raw_title") or data.get("title") or "")
    chosen_title = str(data.get("title") or raw_title)
    clean_title = clean_topic_title(chosen_title) or chosen_title.strip() or data["id"]
    hint = has_multi_speaker_hint(raw_title, chosen_title, data.get("text") or "")
    data.update(title=clean_title, multi_speaker_hint=hint, **proof)
    use_speakers = bool(speakers or data.get("speakers"))
    timings = {}

    if direct_input and data["content_type"] == "视频":
        write_json(source_path, data)
    if data["content_type"] == "视频":
        if data.get("acquisition", {}).get("blocked") or data.get("media_incomplete"):
            raise RuntimeError("来源已受限或媒体已知不完整，停止该条")
        stage = time.perf_counter()
        raw_exp = data.get("duration") if isinstance(data.get("duration"), (int, float)) and data["duration"] > 0 else None
        media: Path | None = None
        if data.get("media"):
            media = Path(data["media"]).expanduser().resolve()
            if not media.is_file() or not media.stat().st_size:
                raise ValueError("media 文件不存在或为空")
            probe_media(media, require_audio=True, expected_duration=float(raw_exp) if raw_exp else None)
        else:
            attempts = data.get("acquisition", {}).get("attempts", [])
            if attempts and attempts[-1]["outcome"] == "pending":
                return {"status": "acquisition_unknown", "source": str(source_path)}
            if len(attempts) >= 4:
                return _fail("四次预算用尽")
            raw_streams = data.get("stream_urls") or data.get("streamUrls") or ([data["video_url"]] if data.get("video_url") else [])
            if raw_streams and (not attempts or _next_acquisition_route(attempts) == "B"):
                try:
                    dl = fetch_verified_media(
                        raw_streams, "xiaohongshu", work / "media.mp4", state_path=source_path,
                        route="B", require_audio=True, expected_duration=float(raw_exp) if raw_exp else None,
                    )
                    data = read_json(source_path)
                    media = Path(dl["media"]).resolve()
                except Exception as exc:
                    if is_environment_error(exc):
                        raise
                    data = read_json(source_path)
                    attempts = data.get("acquisition", {}).get("attempts", [])
            if media is None:
                nxt = _next_acquisition_route(attempts, default_first="A")
                if nxt is None:
                    return _fail("四次预算用尽")
                if nxt == "B":
                    return {"status": "needs_media", "route": "B", "source": str(source_path)}
                data = acquisition(source_path, "begin", route="A")
                try:
                    res = run([
                        executable("yt-dlp"), "--ignore-config", "--retries", "0", "--extractor-retries", "0",
                        "--fragment-retries", "0", "--socket-timeout", "20", "--no-playlist",
                        "--print", "after_move:filepath", "-P", str(work), "-o", "source.%(ext)s", data["url"],
                    ])
                    if acquisition_denied(res.stderr, unauthenticated_cli=True):
                        raise RuntimeError(res.stderr)
                    lines = [ln for ln in res.stdout.strip().splitlines() if ln.strip()]
                    if not lines:
                        raise RuntimeError(res.stderr or "yt-dlp 未产出媒体文件")
                    media = Path(lines[-1]).resolve()
                    data = acquisition(source_path, "finish", outcome="success", media=media)
                except Exception as exc:
                    if is_environment_error(exc):
                        cancel_pending_acquisition(source_path)
                        raise EnvironmentBlocked(f"本地工作目录权限或临时文件清理受限，请改用缓存工作目录或申请本机权限后重试：{safe_error(exc)}") from None
                    denied = acquisition_denied(exc, unauthenticated_cli=True)
                    acquisition(source_path, "finish", outcome="denied" if denied else "failed", detail=safe_error(exc))
                    return {"status": "blocked" if denied else "needs_media", "route": None if denied else "B", "source": str(source_path), "error": safe_error(exc), "download_seconds": round(time.perf_counter() - stage, 3)}
        data.update(id=note_id(data["url"]), title=clean_title, multi_speaker_hint=hint, output_dir=str(output_dir), **proof)
        data.setdefault("started_at_epoch", time.time())
        timings["download"] = round(time.perf_counter() - stage, 3)

        try:
            tx = transcribe_and_merge(media, work, speakers=use_speakers, expected_duration=float(raw_exp) if raw_exp else None, replacing=replacing_media)
        except NoSpeechDetected as exc:
            timings["prepare_total"] = round(time.perf_counter() - started, 3)
            record_manifest(manifest, data, status="no_speech", media=str(media), media_sig=media_signature(media),
                            note=str(exc), timings=timings)
            return prepare_result(data, status="no_speech", manifest=str(manifest), id=data["id"], note=str(exc))
        timings.update(tx["timings"], prepare_total=round(time.perf_counter() - started, 3))
        if tx["replaced_invalid"]:
            return {"status": "invalid_draft", "manifest": str(manifest), "attempted_media": str(media), "invalid_draft": tx["invalid_draft"], "draft_quality": tx["draft_quality"], "timings": timings}
        if replacing_media:
            for k in ("verified_silence", "verified_silence_sig"):
                data.pop(k, None)
            if manifest.exists():
                preserved = read_json(manifest)
                for k in ("recovery_used", "excerpt_retries", "acquisition"):
                    if k in preserved and k not in data:
                        data[k] = preserved[k]
        draft, quality = Path(tx["draft"]), tx["draft_quality"]
        data.update(media=str(media), media_sig=media_signature(media), duration=tx["duration"], asr=tx["asr"], speaker_count=tx["speaker_count"], diarized=use_speakers)
    elif data["content_type"] in ("图文", "纯文字"):
        image_texts = data.get("image_texts", []) if data["content_type"] == "图文" else []
        if expected:
            data["expected_image_count"] = expected
        if image_text_count(image_texts) < 0 or (expected and len(image_texts) != expected):
            warning = f'请按图序补齐 image_texts 字符串列表（预期 {expected} 张，无字图用 "" 占位），重跑 prepare'
            record_manifest(manifest, data, status="needs_image_ocr", warnings=[warning])
            return {"status": data["status"], "manifest": str(manifest), "message": warning, "image_urls": data.get("image_urls", [])}
        body = image_draft_body(data.get("text") or "", image_texts, heading=bool(image_texts))
        if not body:
            raise ValueError("没有取得正文")
        draft = work / "draft.txt"
        quality = write_draft(draft, body)
        timings["prepare_total"] = round(time.perf_counter() - started, 3)
    else:
        raise ValueError("content_type 只能为视频、图文或纯文字")

    data.update(status="prepared" if quality["usable"] else "invalid_draft", draft=str(draft), draft_quality=quality, work_dir=str(work), timings=timings)
    write_json(manifest, data)
    ref_text = str(data.get("text") or "").strip()
    return prepare_result(data, status=data["status"], manifest=str(manifest), draft=str(draft),
                          multi_speaker_hint=data["multi_speaker_hint"], draft_quality=quality,
                          warnings=[], timings=data["timings"], **({"reference_text": ref_text[:500]} if ref_text else {}))


def finalize(manifest: Path, reviewed: Path, tags: list[str] | None = None, output_dir: Path | None = None, title_override: str | None = None, verified_silence: bool = False) -> dict:
    data = read_json(manifest)
    target = output_dir if output_dir is not None else data.get("output_dir")
    if not target or not str(target).strip():
        raise ValueError("保存到哪个文件夹？")
    target_dir = Path(target).expanduser().resolve()
    replace = None
    if data.get("replace"):
        replace = replacement({**data, "output_dir": str(target_dir)}, find_existing_work(target_dir, data["url"]))
    return finalize_manifest_note(manifest, reviewed, platform="小红书", output_dir=target_dir, tags=tags, title_override=title_override, verified_silence=verified_silence, replace_path=replace)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    media_commands(sub, lambda a: finalize(a.manifest, a.reviewed, a.tags, a.output_dir, a.title, a.verified_silence), downloader=True)
    prep = sub.add_parser("prepare")
    source_prepare_args(prep)
    prep.set_defaults(run_action=lambda a: prepare(a.source, speakers=a.speakers, work_dir=a.work_dir, output_dir=a.output_dir))
    return run_media_cli(parser, compact_errors=True)


if __name__ == "__main__":
    sys.exit(main())
