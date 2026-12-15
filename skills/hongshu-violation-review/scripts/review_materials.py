"""Review material CLI. All times refer to the original media."""
import argparse
import json
import os
import re
import sys
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

CLOCK = r"(?:\d+:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?"
RANGE = re.compile(rf"({CLOCK})\s*-->\s*({CLOCK})(?:\s+.*)?")
TOKEN = rf"(?:\[{CLOCK}\]|\({CLOCK}\)|【{CLOCK}】|{CLOCK})"
LINE = re.compile(
    rf"^\s*(?:[-*]\s+)?(?:(说话人\s*\d+)\s+)?({TOKEN})"
    rf"(?:\s*(?:-->|[-–—~])\s*({TOKEN}))?"
    r"(?:\s*(?:[：|，]|[:,](?!\d))\s*|\s+|(?<=[\])】])|$)(.*)$"
)


def ms(value):
    parts = str(value).replace(",",".").split(":")
    if len(parts)>1 and not re.fullmatch(CLOCK,str(value)):
        raise ValueError("无效时间码")
    value = Decimal(parts[-1])
    if not value.is_finite() or value<0 or (len(parts)>1 and value>=60):
        raise ValueError("无效秒数")
    if len(parts)==3 and int(parts[1])>=60:
        raise ValueError("无效分钟")
    for i,n in enumerate(reversed(parts[:-1]),1):
        value += int(n)*60**i
    return int(value*1000)


def seconds(value):
    try:
        return ms(value.strip())/1000
    except (InvalidOperation, OverflowError, ValueError):
        raise argparse.ArgumentTypeError("请用秒数、分秒或时分秒") from None


def read_cues(path):
    raw = path.read_text(encoding="utf-8-sig").strip()
    cues, pending = [], []

    def add(left,right,text,timing):
        start = ms(left)
        end = ms(right) if right else None
        if end is not None and end<=start:
            raise ValueError("区间倒置或为空")
        if cues and start<cues[-1]["start_ms"]:
            raise ValueError("时间倒退或分段归零，请核对原件")
        if pending and start>pending[0]["start_ms"]:
            for cue in pending:
                cue.update(end_ms=start,estimated_end=True)
            pending.clear()
        cues.append(dict(cue=len(cues)+1,start_ms=start,end_ms=end,timing=timing,
                         end_known=end is not None,estimated_end=False,text=text.strip()))

        if end is None:
            pending.append(cues[-1])

    ext = path.suffix.lower()
    if ext==".vtt":
        if raw.startswith("WEBVTT"):
            first,_,rest = raw.partition("\n")
            raw = rest.lstrip() if "-->" in rest.split("\n\n")[0] else raw
    if ext in (".vtt",".srt"):
        for block in re.split(r"\n(?:[ \t]*\n)+",raw):
            lines = block.strip().splitlines()
            if not lines:
                continue
            if ext==".vtt" and lines[0].startswith(("WEBVTT","NOTE","STYLE","REGION")):
                continue
            if not RANGE.fullmatch(lines[0]) and (lines[0].isdigit() or ext==".vtt"):
                lines.pop(0)
            if not lines:
                continue
            match = RANGE.fullmatch(lines[0].strip())
            if not match or any("-->" in s for s in lines[1:]):
                raise ValueError("字幕块格式错误")
            if len(lines)>1:
                add(*match.groups(),"\n".join(lines[1:]),lines[0])
    elif ext in (".txt",".md"):
        hours = False
        for line in raw.splitlines():
            match = LINE.match(line)
            if match:
                speaker, token, right, text = match.groups()
                left = token.strip("[]()【】")
                if not (hours and left.count(":")==1 and token==left and not speaker):
                    hours |= left.count(":")==2
                    if speaker:
                        text = speaker+" "+text
                    add(left,right and right.strip("[]()【】"),text,
                        line[match.start(2):match.end(3 if right else 2)])
                    continue
            if line.strip() and cues:
                cues[-1]["text"] += "\n"+line.strip()
        if not cues:
            raise ValueError("未识别带时间戳文本")
    else:
        raise ValueError("支持 SRT/VTT/TXT/MD")
    if not cues or any(not c["text"].strip() for c in cues):
        raise ValueError("缺少有效字幕正文")
    return cues


def label(t,mode):
    if t is None:
        return "未知"
    s = (abs(t)+500)//1000
    return (("被掐后" if mode=="cutoff" else "基准后") if t<0 else "")+f"{s//60}分{s%60:02}秒"


def windows(cues,cutoff=None,mode="cutoff"):
    anchor = ms(cutoff) if cutoff is not None and mode!="raw" else None
    if anchor is not None and anchor<=0:
        raise ValueError("基准须为正数")
    rows, annotated = [], []
    result = dict(mode=mode,cutoff_ms=anchor,cutoff_source="provided" if anchor else "unknown",
                  cue_count=len(cues),full_transcript=annotated,windows=rows)
    for c in cues:
        item = dict(c)
        if anchor is not None:
            distances = [anchor-c[k] if c[k] is not None else None for k in ("start_ms","end_ms")]
            item.update(distance_to_cutoff_ms=distances,distance_label="—".join(label(t,mode) for t in distances))
        annotated.append(item)
    if mode!="cutoff" or anchor is None:
        return result
    first = cues[0]["start_ms"]
    last = max(c["end_ms"] or c["start_ms"] for c in cues)
    for layer,near,far,step in (("3.1",0,90,15),("3.2",90,180,30),("3.3",180,300,30),("3.4",300,900,600)):
        for high in range(far,near,-step):
            low = high-step
            left,right = anchor-high*1000,anchor-low*1000
            selected = [c for c in annotated if c["start_ms"]<right and
                        (c["end_ms"]>left if c["end_ms"] is not None else c["start_ms"]>=left)]
            coverage = ("full" if first<=left and right<=last else
                        "partial" if selected or (first<right and left<last) else "uncovered")
            rows.append(dict(layer=layer,distance_seconds=[high,low],coverage=coverage,cues=selected,
                             distance_label="—".join(label(n*1000,mode) for n in (high,low))))
    return result


def config(a):
    path = Path(os.getenv("VR_CONFIG_DIR",Path.home()/".config/hongshu-violation-review"))/"config.json"
    values = {}
    try:
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(old,dict):
            raise ValueError("配置格式无效")
        for k in ("archive_dir","precheck_rules_file"):
            new = getattr(a,k,None)
            if new:
                values[k] = str(new.expanduser().resolve())
            elif isinstance(old.get(k),str):
                values[k] = old[k]
        if a.action=="set":
            if not (a.archive_dir or a.precheck_rules_file):
                raise ValueError("请指定配置项")
            cache = Path.home() / ".cache"
            if any((cache / d).resolve() in path.resolve().parents for d in ("hongshu-shared", "hongshu-work", "reach-tools", "reach-models", "violation-review")):
                raise ValueError("缓存与共享目录禁止写入个人配置")
            path.parent.mkdir(exist_ok=True,parents=True)
            with tempfile.NamedTemporaryFile(dir=path.parent,mode="w",encoding="utf-8",delete=False) as f:
                json.dump(values,f,ensure_ascii=False)
            Path(f.name).replace(path)
        invalid = [k for k,v in values.items() if not (Path(v).is_dir() if k=="archive_dir" else Path(v).is_file())]
        return dict(status="ok",invalid=invalid,**values)
    except (OSError,ValueError) as e:
        return dict(status="degraded",saved=False,reason=str(e),**values)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command",required=True)
    for cmd in ("count","windows","transcribe","extract-frames"):
        p = sub.add_parser(cmd)
        p.add_argument("file",type=Path)
        if cmd=="count":
            p.add_argument("--limit",type=int)
        elif cmd=="windows":
            p.add_argument("--cutoff")
            p.add_argument("--mode",choices=["cutoff","anchor","raw"],default="cutoff")
        else:
            p.add_argument("--out",type=Path,required=(cmd=="transcribe"))
            group = p.add_mutually_exclusive_group()
            group.add_argument("--start",type=seconds)
            p.add_argument("--end",type=seconds)
            if cmd=="transcribe":
                group.add_argument("--tail",type=seconds)
                p.add_argument("--recover",action="store_true")
            else:
                group.add_argument("--at",type=lambda v: [seconds(t) for t in v.split(",")])
                p.add_argument("--count",type=int)
    cfg = sub.add_parser("config").add_subparsers(dest="action",required=True)
    cfg.add_parser("get")
    p = cfg.add_parser("set")
    p.add_argument("--archive-dir",type=Path)
    p.add_argument("--precheck-rules-file",type=Path)
    env = sub.add_parser("env").add_subparsers(dest="action",required=True)
    env.add_parser("status")
    check = env.add_parser("check")
    check.add_argument("--smoke",action="store_true")
    check.add_argument("--asr-proof",type=Path)
    g = env.add_parser("mark-ready").add_mutually_exclusive_group(required=True)
    g.add_argument("--asr-proof",type=Path)
    g.add_argument("--reuse-asr",action="store_true")
    a = parser.parse_args()
    try:
        if a.command=="windows":
            result = windows(read_cues(a.file),a.cutoff,a.mode)
        elif a.command=="count":
            if a.limit is not None and a.limit<=0:
                raise ValueError("上限须为正整数")
            n = len(a.file.read_bytes().decode("utf-8"))
            result = dict(characters=n,limit=a.limit,within_limit=None if a.limit is None else n<=a.limit)
        elif a.command=="config":
            result = config(a)
        else:
            sys.dont_write_bytecode = True
            import asr_env
            result = asr_env.environment(a) if a.command=="env" else asr_env.media(a)
    except (ValueError,RuntimeError,OSError,InvalidOperation,OverflowError) as e:
        parser.exit(2,f"材料或环境错误：{e}\n")
    print(json.dumps(result,ensure_ascii=False))


if __name__=="__main__":
    main()
