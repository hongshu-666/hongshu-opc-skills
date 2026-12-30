"""Sample verified video tracks into full-frame pages and record reviewed evidence."""
import argparse, json, math, os, re, subprocess, tempfile
from pathlib import Path
import media_common as mc

def probe(media):
    def inspect(*args):
        return json.loads(mc.run([mc.executable("ffprobe"), "-v", "error", "-select_streams", "V:0", "-of", "json", *args, media]).stdout)
    fields = "stream=index,width,height,start_time,duration,avg_frame_rate,nb_frames:stream_side_data=rotation:format=start_time,duration"
    meta = inspect("-show_entries", fields)
    if not meta.get("streams"):
        return None
    s = {"nb_frames":None, **meta["streams"][0]}
    def frames(start):
        return inspect("-read_intervals", start, "-show_entries", "frame=best_effort_timestamp_time,duration_time").get("frames", [])
    if not frames("%+#32"):
        raise ValueError("视频轨无法解码")
    s["rotation"] = next((x["rotation"] for x in s.pop("side_data_list", []) if "rotation" in x), 0)
    s["start_time"] = start = float(s.get("start_time", 0))
    s["offset"] = start - float(meta["format"].get("start_time", 0))
    d = float(s.get("duration", 0))
    estimate = d if d > 0 else float(meta["format"].get("duration", 0)) - s["offset"]
    # Decode through EOF. A fixed packet limit can mistake an earlier frame for the last one.
    tail = frames(f"{max(0, start + estimate - 2)}%")
    if not tail:
        raise ValueError("视频末帧无法解码")
    last = max(float(f["best_effort_timestamp_time"]) for f in tail) - start
    if d <= 0:
        d = max(float(f["best_effort_timestamp_time"]) + float(f.get("duration_time", 0)) for f in tail) - start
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

def media_signature_changed(data, visual, media):
    if stream := visual.get("stream"):
        return mc.media_signature(media) != visual["media_sig"] or mc._sha256(media) != visual["files"][stream]
    return mc.media_signature(media) != data.get("media_sig")


def main(args):
    if args.crop:
        x, y, w, h = args.crop
        if args.mode != "detail" or not (0 <= x < x+w <= 1000 and 0 <= y < y+h <= 1000):
            raise ValueError("--crop 仅限 detail，须在千分比画幅内指定正宽高")
    if args.source and not args.fetch:
        raise ValueError("--source 仅配合 --fetch 使用")
    raw = args.manifest.expanduser()
    if raw.is_symlink() or raw.parent.is_symlink():
        raise ValueError("任务文件及直接父目录不能是软链")
    path = raw.resolve()
    work, mode = path.parent, args.mode
    if path.name != "manifest.json" or path.stat().st_nlink != 1:
        raise ValueError("请使用同篇真实 manifest 路径")
    if mode == "review":
        with mc.state_lock(path, allow_render=True):
            return process(args, path, work, mode)
    if mode in ("plan", "probe"):
        return process(args, path, work, mode)
    with mc.activity(path, render=True):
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
    if mode == "plan":
        return dict(status="plan", stale_visual=stale, suggested=mc.visual_plan_hint(data, hits),
                    windows=hits[:3], remaining=hits[3:])
    if stale:
        v = mc.current_visual(data, binding, work)
    if args.crop and not any(p not in v.get("crops", {}) and mc.artifact_hash(work, p, mc.VISUAL_FILE) == v["files"][p]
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
    media = work/v["stream"] if v.get("stream") else Path(data.get("media") or "")
    if v.get("stream") and (media.resolve()!=media or media.parent!=folder or mc.media_signature(media)!=v["media_sig"] or mc._sha256(media)!=v["files"][v["stream"]]):
        raise ValueError("旁路视频已变动")
    track = probe(media) if media.is_file() and (v.get("stream") or data.get("media_sig")) else None
    platform = binding["identity"][0]
    if args.source and platform != "douyin":
        raise ValueError("--source 仅用于抖音")
    if not track:
        budget = data.get("acquisition", {})
        side = budget.get("visual", {})
        supported = platform in ("bilibili","douyin") and not v.get("stream")
        fresh = platform=="douyin" and (not data.get("video_urls") or side.get("outcome")=="failed")
        available = supported and mc.can_fetch_side(budget, fresh)
        needs_source = available and fresh
        if supported and args.fetch and mode!="probe" and (args.source or not needs_source):
            from importlib import import_module
            fetched = import_module(platform + "_collect").fetch_visual(path, folder, binding, probe, args.source)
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
                        track=None, can_fetch=available, needs_source=needs_source, message=message,
                        **({"suggested_source": str(folder/"fresh-media.json")} if needs_source else {}))
    if mode=="probe":
        return dict(stale_visual=stale, status="video", track=track)
    if mode == "tail" and mc.tail_covered(v, mc.track_proof(track, None)):
        unread = sorted(v["pages"].keys() - v["read"].keys())
        return dict(status="pending_review" if unread else "reviewed", pages_ms={}, requested=0, remaining=[], unread=unread)
    n = sum(h["start"] < track["duration"] for h in hits[:n])
    if mode == "cues" and not n:
        return dict(status="choose_window", remaining=hits)
    points, native = targets(args, track, hits[:n])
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
            current = mc.current_visual(latest, binding, work)
            if current.get("stream") != v.get("stream") or media_signature_changed(latest, current, media):
                raise ValueError("视频已变化，停止登记")
            moved = []
            try:
                files = current.setdefault("files", {})
                for rel in pages:
                    dest = work / rel
                    if rel in files or os.path.lexists(dest):
                        raise ValueError("画面文件重名")
                    (Path(tmp) / dest.name).replace(dest)
                    moved.append(dest)
                    files[rel] = mc._sha256(dest)
                if args.crop:
                    current.setdefault("crops", {}).update(dict.fromkeys(pages, args.crop))
                if mode == "tail":
                    current.setdefault("tail_pages", []).extend(pages)
                current.setdefault("pages", {}).update(pages)
                unread = current["pages"].keys() - current.get("read", {}).keys()
                current.update(binding=binding, status="pending_review" if unread else "reviewed", track=track,
                               trigger=mode, timestamp_overlay=overlay, timebase="ms from video start")
                sig = current["media_sig"] if current.get("stream") else latest["media_sig"]
                latest["video_track"] = mc.track_proof(track, sig)
                mc.write_json(path, latest)
            except BaseException:
                for dest in moved:
                    dest.unlink(missing_ok=True)
                raise
    return dict(status="generated", timestamp_overlay=overlay, pages_ms=pages, requested=None if native else len(points), remaining=hits[n:] if mode=="cues" else [])


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode",choices="plan probe overview tail cues window detail review".split())
    cli.add_argument("--manifest",required=True,type=Path)
    cli.add_argument("--source",type=Path)
    cli.add_argument("--fetch",action="store_true")
    for flag,typ,n in [("--at",float,"+"),("--window",float,2),("--read",str,"+"),("--crop",int,4)]:
        cli.add_argument(flag,type=typ,nargs=n)
    try:
        print(json.dumps(main(cli.parse_args()),ensure_ascii=False))
    except Exception as exc:
        print(json.dumps(dict(status="failed",message=mc.safe_error(exc)),ensure_ascii=False))
        raise SystemExit(1)
