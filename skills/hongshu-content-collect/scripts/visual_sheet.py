"""Sample verified video tracks into full-frame pages and record reviewed evidence."""
import argparse, json, math, os, re, subprocess, tempfile
from pathlib import Path
import media_common as mc

def probe(media, *, held_pts=None):
    def inspect(*args):
        result = mc.run([mc.executable("ffprobe"), "-v", "error", "-select_streams", "V:0", "-of", "json", *args, media])
        if result.stderr.strip():
            raise ValueError("视频轨解码报错，请核对原件")
        return json.loads(result.stdout)
    fields = "stream=codec_name,index,width,height,start_time,duration,avg_frame_rate,nb_frames:stream_side_data=rotation:format=start_time,duration"
    meta = inspect("-show_entries", fields)
    if not meta.get("streams"):
        return None
    s = {"nb_frames":None, **meta["streams"][0]}
    hevc = s.pop("codec_name", "") == "hevc"
    def frames(start):
        fields = "frame=best_effort_timestamp_time,duration_time,pict_type,pkt_dts_time"
        return inspect("-read_intervals", start, "-show_entries", fields).get("frames", [])
    if not frames("%+#32"):
        raise ValueError("视频轨无法解码")
    s["rotation"] = next((x["rotation"] for x in s.pop("side_data_list", []) if "rotation" in x), 0)
    s["start_time"] = start = float(s.get("start_time", 0))
    s["offset"] = start - float(meta["format"].get("start_time", 0))
    d = float(s.get("duration", 0))
    container = float(meta["format"].get("duration", 0)) - s["offset"]
    # Seeking by audio length can land past video EOF. Only fall back when duration is missing.
    tail = frames(f"{max(0, start + (d if d > 0 else container) - 2)}%")
    if not tail and d <= 0:
        tail = frames("%")
    if not tail:
        raise ValueError("视频末帧无法解码")
    times = [float(f["best_effort_timestamp_time"]) - start for f in tail]
    last = max(times)
    # An HEVC decoder can flush a final DTS-less B frame at the preceding I frame's PTS.
    if (hevc and 0 < last - times[-1] <= .1 and tail[-1].get("pict_type") == "B"
            and "pkt_dts_time" not in tail[-1]
            and any(t == times[-1] and f.get("pict_type") == "I" for t, f in zip(times[-5:-1], tail[-5:-1]))):
        times.pop()
        tail.pop()
    if any(not a <= b for a, b in zip(times, times[1:])):
        raise ValueError("视频末段时间轴倒退")
    if last >= d:
        spans = [float(f.get("duration_time") or 0) for f in tail]
        end = max(a+b for a,b in zip(times, spans))
        if not 0 < spans[-1] < math.inf or not math.isfinite(end):
            raise ValueError("末帧缺少有效时长")
        if d > 0:
            step = sorted(spans)[len(spans)//2]
            if (len(times) < 2 or not 0 < step < math.inf or times[0] > d
                    or any(not 0 < b-a <= max(.1, 3*step, span + min(.1, step))
                           for a,b,span in zip(times, times[1:], spans))
                    or end-d > min(.5, max(.25, 6*step)) or not end-container <= min(.4, max(.15, 4*step))):
                raise ValueError("视频末段不连续或与容器时长不符")
            # Sampling inside a held VFR frame jumps to its successor. Include the held frame itself.
            if held_pts is not None:
                held_pts.extend(max(0, a-.0005) for a,b in zip(times, times[1:]) if a >= end-2 and b-a > .1)
        d = end
    if not 0 <= last < d < math.inf:
        raise ValueError("视频轨时长或末帧时间无效")
    return dict(s, duration=d, last_frame_ms=math.floor(last * 1000 + .5))

def targets(args, t, hits):
    d, mode = t["duration"], args.mode
    if mode == "detail":
        pts = args.at or []
        if not 1 <= len(pts) <= 12 or not all(0 <= p < d for p in pts):
            raise ValueError("用 --at 指定轨内 1–12 个秒数")
        return sorted(set(pts)), False
    if mode == "overview":
        n = 24 if d <= 12 else 21 if d <= 180 else 30
        rate, divisor = map(float,t.get("avg_frame_rate","0/1").split("/"))
        if d <= 30 and (0 < int(t.get("nb_frames") or 999) <= 30 or (divisor and 0 < d*rate/divisor <= 30)):
            return [0], True
        return sorted({d*i/n for i in range(n-1)} | {max(0,d-.15)}), False
    if mode == "tail":
        # Clamp unreachable targets to the start of the last frame's rounded millisecond.
        last = (t.get("last_frame_ms", d * 1000) - .5) / 1000
        return sorted({max(0, min(last, d-x)) for x in (10, 7, 4, 2.0, 1.6, 1.25, .9, .55, .2)}), False
    windows = [args.window] if mode == "window" else [(max(0,h["start"]), min(d,h["end"])) for h in hits]
    if not windows or any(not w or not 0 <= w[0] < w[1] <= d or w[1]-w[0] > 60 for w in windows):
        raise ValueError("请选择轨内至多 60 秒的 --window 起秒 止秒")
    return sorted({a+i*.5 for a,b in windows for i in range(math.ceil((b-a)*2))}), False

def render(media, track, pts, native, detail, folder, tmp, overlay, crop=None):
    axes = ("height", "width") if track["rotation"] % 180 else ("width", "height")
    width, height = (track[k] for k in axes)
    wide = width > height
    scale = "" if detail else f"scale={640 if wide else 360}:-2:flags=lanczos,setsar=1,"
    if crop:
        x, y, w, h = (p * n // 2000 * 2 for p, n in zip(crop, (width, height, width, height)))
        if min(w, h) < 16:
            raise ValueError("裁剪框宽高均须至少 16 像素")
        scale = f"crop={w}:{h}:{x}:{y},"
        if min(w, h) < 1000:
            edge = min(2400, 2 * max(w, h))
            scale += f"scale={edge if w >= h else -2}:{edge if h > w else -2}:flags=lanczos,"
    stamp = r"pad=iw:ih+32:0:0,drawtext=text='%{pts\:hms}':fontsize=20:fontcolor=yellow:x=8:y=h-26," if overlay else ""
    groups, times = [], {}
    for p in pts:
        if not groups or p - groups[-1][-1] > 10 or len(groups[-1]) >= 120:
            groups.append([])
        groups[-1].append(p)
    for g in groups:
        expr = "+".join(["isnan(prev_selected_t)"]+[f"gte(t,{p})*lt(prev_selected_t,{p})" for p in g[1:]])
        select = "" if native else f"select='{expr}',"
        vf = f"setpts=PTS-({track['start_time']})/TB,{select}{scale}settb=1/1000,{stamp}showinfo"
        cmd = [mc.executable("ffmpeg"), "-nostdin", "-hide_banner", "-threads","4","-ss",str(max(0,g[0]+track["offset"])),
               "-copyts","-t",str(track["duration"] if native else g[-1]-g[0]+1),"-i",media,"-map","0:V:0","-vf",vf,
               "-fps_mode","passthrough","-q:v","2","-y",tmp/"raw%d.jpg"]
        result = mc.run(cmd)
        for num, ms in re.findall(r" n:\s*(\d+) pts:\s*(-?\d+)", result.stderr):
            if 0 <= int(ms) < track["duration"]*1000 and ms not in times:
                times[ms] = tmp/f"f{len(times)+1}.jpg"
                (tmp/f"raw{int(num)+1}.jpg").replace(times[ms])
    if not times:
        raise ValueError("指定位置无可用帧，请前移取样")
    step, cols = (1 if detail else 12), (3 if wide or len(times)<=6 else 4)
    if not detail:
        layout = f"{cols}x{math.ceil(min(12,len(times))/cols)}"
        mc.run([mc.executable("ffmpeg"),"-nostdin","-v","error","-i",tmp/"f%d.jpg","-vf",f"tile={layout}:padding=2","-q:v","2",tmp/"page%d.jpg"])
    prefix, pages, ms = os.urandom(6).hex(), {}, list(map(int,times))
    for i in range(0,len(ms),step):
        out = tmp/f"{prefix}-{i//step+1}.jpg"
        (tmp/f"{'f' if detail else 'page'}{i//step+1}.jpg").replace(out)
        pages["visual/"+out.name] = ms[i:i+step]
    return pages

def recheck_track(data, work):
    proof = data.get("recheck") or {}
    row = proof.get("video") or proof.get("media") or {}
    rel = row.get("path", "")
    if (proof.get("status") != "verified" or proof.get("original_sig") != (data.get("media_sig") or "")
            or proof.get("identity") != list(mc.manifest_identity(data)) or "video" not in row.get("streams", [])
            or not row.get("sha256") or row["sha256"] != proof.get("files", {}).get(rel)
            or mc.artifact_hash(work, rel, r"recheck/(video|media)\.(mp4|webm|mkv)") != row["sha256"]
            or mc.media_signature(work / rel) != row.get("media_sig")):
        raise ValueError("复验视频缺失、已变化或归属不符")
    return work / rel


def scenes(data, v, work, requested, *, cached=True):
    def hint(status, picks=()):
        return dict(scene_scan=status, scene_candidates=list(picks[:5]))
    try:
        if not requested and float(data.get("duration") or 0) > 180:
            return hint("skipped_long")
        media, sig = mc.visual_media(data, v, work)
        if not sig or not mc.regular(media):
            return hint("skipped_no_video")
        cache = data.get("scene_hint") or {}
        if cached and not requested and sig and cache.get("signature") == sig:
            return hint(cache["scene_scan"], cache["scene_candidates"])
        track = probe(media)
        if not track:
            return hint("skipped_no_video")
        if not requested and track["duration"] > 180:
            return hint("skipped_long")
        result = mc.run([mc.executable("ffmpeg"), "-nostdin", "-hide_banner", "-i", media, "-an",
                         "-vf", "fps=1,scale=160:-2,select='gt(scene,0.35)',showinfo", "-f", "null", "-"])
        picks, last = [], -math.inf
        for token in re.findall(r"\bpts_time:\s*([\d.]+)", result.stderr):
            t = float(token)
            if t - last > 3:
                picks.append(t)
            last = t
        return hint("ok", picks)
    except Exception:
        return hint("failed")  # Advisory only. Never replace required visual review.


def main(args):
    if args.scan_scenes and args.mode != "plan":
        raise ValueError("--scan-scenes 仅用于 plan")
    if args.recheck and (args.fetch or args.mode not in ("probe", "overview", "tail", "window", "detail")):
        raise ValueError("复验仅支持独立探测和本地抽帧")
    if args.crop:
        x, y, w, h = args.crop
        if args.mode != "detail" or not (0 <= x < x+w <= 1000 and 0 <= y < y+h <= 1000):
            raise ValueError("--crop 仅限 detail，须在千分比画幅内指定正宽高")
    if args.source and not args.fetch:
        raise ValueError("--source 仅配合 --fetch 使用")
    path = mc.task_path(args.manifest)
    work, mode = path.parent, args.mode
    if mode in ("plan", "probe"):
        return process(args, path, work, mode)
    with mc.state_lock(path, allow_render=True) if mode == "review" else mc.activity(path, render=True):
        return process(args, path, work, mode)


def process(args, path, work, mode):
    data, folder = mc.read_json(path), work/"visual"
    if (data.get("status") not in ("no_speech","prepared","saved") or data.get("content_type","视频") != "视频"
            or Path(data.get("work_dir") or work).resolve() != work or folder.is_symlink() or folder.resolve() != folder):
        raise ValueError("任务状态或画面目录不符")
    if any(data.get(k) and Path(data[k]).resolve().parent != work for k in ("asr","draft")):
        raise ValueError("时间轴与底稿须来自同篇工作目录")
    v = data.get("visual") or {}
    binding = mc.visual_binding(data)
    hits = mc.visual_cues(data) if mode in ("plan", "cues") else []
    old = v.get("binding") or {}
    stale = bool(v) and old != binding
    if stale and mode == "review":
        raise ValueError("画面凭证已失效，请在本篇重新抽帧")
    if hits and not stale:
        pending = mc.missing_cues(v, hits)
        if pending:
            hits = pending + [h for h in hits if not h["strong"]]
    if mode == "plan":
        return dict(status="plan", stale_visual=stale, suggested=mc.visual_plan_hint(data, hits),
                    windows=hits[:3], remaining=hits[3:],
                    **scenes(data, {} if stale else v, work, args.scan_scenes))
    if args.recheck:
        media = recheck_track(data, work)
        folder, v = work / "recheck/visual", data["recheck"]
        if folder.is_symlink() or folder.resolve() != folder:
            raise ValueError("复验画面目录异常")
    elif stale:
        v = mc.current_visual(data, binding, work)
    if args.crop and not any(p not in v.get("crops", {}) and mc.artifact_hash(work, p, mc.RECHECK_FILE if args.recheck else mc.VISUAL_FILE) == v["files"][p]
                             for p in v.get("pages", {}) if p.endswith(".jpg") and v.get("files", {}).get(p)):
        raise ValueError("请先抽取并查看本篇全画幅页，再局部放大")
    if mode == "review":
        read = dict(v.get("read", {}))
        for rel in args.read or []:
            rel = rel.replace("\\", "/")
            f = work/rel
            if not re.fullmatch(r"visual/[0-9a-f]{12}-\d+\.jpg",rel) or rel not in v.get("pages",{}) or f.resolve()!=f or mc._sha256(f)!=v["files"][rel]:
                raise ValueError("核查图片未登记或已变动")
            read[rel] = v["files"][rel]
        if not args.read:
            raise ValueError("请核对当前任务并用 --read 列出已核图片相对路径")
        v.update(read=read, status="reviewed" if read.keys()==v["pages"].keys() else "pending_review")
        mc.write_json(path,data)
        return dict(status=v["status"], unread=sorted(v["pages"].keys()-read.keys()))
    n = sum(h["strong"] for h in hits[:3]) if mode=="cues" else 0
    if mode=="cues" and (not n or any(h["end"]-h["start"]>60 for h in hits[:n])):
        return dict(status="choose_window",remaining=hits)
    eligibility = {}
    if not args.recheck and mode == "probe":
        eligibility["can_recheck"] = False
        if data.get("status") == "saved":
            try:
                _, local, need, _, _ = mc.media_facts(path, data)
                eligibility.update(can_recheck=True, recheck_need=need, reused=local)
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                eligibility["recheck_error"] = mc.brief_error(exc)
    if not args.recheck:
        media, _ = mc.visual_media(data, v, work)
        if (data.get("media") or v.get("stream")) and not media.is_file():
            historical = data.get("status") == "saved" and (mc.video_track(data) or mc.cleaned_original(data, work))
            return dict(status="cleaned_media" if historical else "missing_media", can_fetch=False, track=None,
                        message="复验用 recheck-media，旧任务须提供回收回执" if historical else "异常缺失，先核对原件与清理记录",
                        **eligibility)
    held_pts = []
    def inspect_track(path):
        return probe(path, held_pts=held_pts) if mode == "tail" else probe(path)
    track = inspect_track(media) if media.is_file() and (args.recheck or v.get("stream") or data.get("media_sig")) else None
    if args.recheck or v.get("stream"):
        mc.check_side_track(track, data, True if args.recheck else None)
    platform = binding["identity"][0]
    if args.source and platform != "douyin":
        raise ValueError("--source 仅用于抖音")
    if not track:
        budget = data.get("acquisition", {})
        side = budget.get("visual", {})
        supported = platform in ("bilibili","douyin") and not v.get("stream")
        fresh = False
        if platform == "douyin":
            from douyin_collect import video_candidates
            fresh = side.get("outcome") == "failed" or not video_candidates({"videoUrls": data.get("video_urls")}, binding["identity"][1])
        available = (supported and not mc.in_progress(data) and mc.can_fetch_side(budget, fresh)
                     and 0 < float(data.get("duration") or 0) < math.inf
                     and (platform != "douyin" or mc.original_available(data)))
        needs_source = available and fresh
        if available and args.fetch and mode!="probe" and (args.source or not needs_source):
            from importlib import import_module
            fetched = import_module(platform + "_collect").fetch_visual(path, folder, binding, inspect_track, args.source)
            needs_source = available and not fetched
            if fetched:
                media, track = fetched
                data = mc.read_json(path)
                v = data["visual"]
        if not track:
            message = "抽帧时加 --fetch" if available else "本篇无法补取，请保留现场"
            if needs_source:
                message = "请用 browser_collect.js media 取本篇最新凭证存至 visual/fresh-media.json，再用 --fetch --source <凭证>"
            return dict(stale_visual=stale, status="no_video" if media.is_file() or data.get("subtitle_source") else "missing_media",
                        track=None, can_fetch=available, needs_source=needs_source, message=message, **eligibility,
                        **({"suggested_source": str(folder/"fresh-media.json")} if needs_source else {}))
    if mode=="probe":
        return dict(stale_visual=stale, status="video", track=track, **eligibility)
    if not args.recheck and mode == "tail" and mc.tail_covered(v, mc.track_proof(track, None)):
        unread = sorted(v["pages"].keys() - v["read"].keys())
        return dict(status="pending_review" if unread else "reviewed", pages_ms={}, requested=0, remaining=[], unread=unread)
    n = sum(h["start"] < track["duration"] for h in hits[:n])
    if mode == "cues" and not n:
        return dict(status="choose_window", remaining=hits)
    points, native = targets(args, track, hits[:n])
    if held_pts:
        points = sorted(set(points).union(held_pts))
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        overlay = True
        try:
            pages = render(media,track,points,native,mode=="detail",folder,Path(tmp),True,args.crop)
        except subprocess.CalledProcessError as exc:
            if not re.search("drawtext|font",exc.stderr,re.I):
                raise
            overlay = False
            pages = render(media,track,points,native,mode=="detail",folder,Path(tmp),False,args.crop)
        with mc.state_lock(path, allow_render=True):
            latest = mc.read_json(path)
            if (latest.get("status") not in ("no_speech", "prepared", "saved")
                    or latest.get("content_type", "视频") != "视频" or mc.visual_binding(latest) != binding
                    or path.is_symlink() or path.stat().st_nlink != 1
                    or Path(latest.get("work_dir") or work).resolve() != work
                    or folder.is_symlink() or folder.resolve() != folder):
                raise ValueError("任务已变化，停止登记")
            if args.recheck:
                rel = media.relative_to(work).as_posix()
                if recheck_track(latest, work) != media or latest["recheck"]["files"].get(rel) != v["files"].get(rel):
                    raise ValueError("复验轨已变化")
                current = latest["recheck"]
                pages = {"recheck/" + k: times for k, times in pages.items()}
            else:
                current = mc.current_visual(latest, binding, work)
            if not args.recheck and (current.get("stream") != v.get("stream") or not media.is_file() or mc.visual_media(latest, current, work)[0] != media):
                raise ValueError("视频已变化，停止登记")
            with mc.staged_links(folder) as link:
                files = current.setdefault("files", {})
                for rel in pages:
                    dest = work / rel
                    if rel in files or os.path.lexists(dest):
                        raise ValueError("画面文件重名")
                    link(Path(tmp) / dest.name, dest)
                    files[rel] = mc._sha256(dest)
                if args.crop:
                    current.setdefault("crops", {}).update(dict.fromkeys(pages, args.crop))
                if mode in ("overview", "tail"):
                    current.setdefault(mode + "_pages", []).extend(pages)
                current.setdefault("pages", {}).update(pages)
                if args.recheck:
                    latest.setdefault("cleanup_artifacts", {}).update(files)
                else:
                    unread = current["pages"].keys() - current.get("read", {}).keys()
                    current.update(binding=binding, status="pending_review" if unread else "reviewed", track=track,
                                   trigger=mode, timestamp_overlay=overlay, timebase="ms from video start")
                    sig = current["media_sig"] if current.get("stream") else latest["media_sig"]
                    latest["video_track"] = mc.track_proof(track, sig)
                    if current.get("stream") and (side := latest.get("acquisition", {}).get("visual", {})).get("outcome") == "local_check":
                        side["outcome"] = "success"
                mc.write_json(path, latest)
    return dict(status="generated", timestamp_overlay=overlay, pages_ms=pages, requested=None if native else len(points), remaining=hits[n:] if mode=="cues" else [])


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode",choices="plan probe overview tail cues window detail review".split())
    cli.add_argument("--manifest",required=True,type=Path)
    cli.add_argument("--source",type=Path)
    for flag in ("--scan-scenes", "--recheck", "--fetch"):
        cli.add_argument(flag, action="store_true")
    for flag,typ,n in [("--at",float,"+"),("--window",float,2),("--read",str,"+"),("--crop",int,4)]:
        cli.add_argument(flag,type=typ,nargs=n)
    try:
        print(json.dumps(main(cli.parse_args()),ensure_ascii=False))
    except Exception as exc:
        print(json.dumps(dict(status="failed",message=mc.safe_error(exc)),ensure_ascii=False))
        raise SystemExit(1)
