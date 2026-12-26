"""Review material CLI. All times refer to the original media."""
import argparse
import json
import os
import re
import sys
import tempfile
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

CLOCK = r"(?a:(?:\d+:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?)"
TIME_ERROR = "时间无效或超出范围，请用半角秒数或时间码，例如 18.5、09:30、00:09:30"
ENCODING_ERROR = "文件不是有效的 UTF-8 编码，请先转为 UTF-8 后重试"
RANGE = re.compile(rf"({CLOCK})\s*-->\s*({CLOCK})(?:\s+.*)?")
TOKEN = rf"(?:\[{CLOCK}\]|\({CLOCK}\)|【{CLOCK}】|{CLOCK})"
LINE = re.compile(
    rf"^\s*(?:[-*]\s+)?(?:(说话人\s*\d+)\s+)?({TOKEN})"
    rf"(?:\s*(-->|[-–—~])\s*({TOKEN}))?"
    r"(?:\s*(?:[：|，]|[:,](?!\d))\s*|\s+|(?<=[\])】])|$)(.*)$"
)


def ms(value):
    raw = str(value)
    if not re.fullmatch(rf"{CLOCK}|\d+(?:[.,]\d+)?", raw, re.ASCII):
        raise ValueError(TIME_ERROR)
    parts = raw.replace(",",".").split(":")
    try:
        value = Decimal(parts[-1])
        if (len(parts)>1 and value>=60) or (len(parts)==3 and int(parts[1])>=60):
            raise ValueError(TIME_ERROR)
        for i,n in enumerate(reversed(parts[:-1]),1):
            value += int(n)*60**i
        if value >= Decimal(2**63)/1000:  # 有符号 64 位毫秒
            raise ValueError(TIME_ERROR)
        return int(value*1000)
    except (InvalidOperation, OverflowError, ValueError):
        raise ValueError(TIME_ERROR) from None


def seconds(value):
    try:
        return ms(value.strip())/1000
    except ValueError:
        raise argparse.ArgumentTypeError(TIME_ERROR) from None


def visible_text(text, markup=False):
    """只判断是否有正文，不改写引文。"""
    if markup:
        text = re.sub(r"</?(?:i|b|u|s|font|ruby|rt|c|v|lang|br)(?:\.[^.\s<>/]+)*(?:\s+[^<>]*)?/?>",
                      "", text, flags=re.I)
    else:
        text = re.sub(r"^说话人\s*\d+\s*[:：]?", "", text)
    return any(not c.isspace() and unicodedata.category(c) not in ("Cf","Cc") for c in text)


def read_cues(path):
    raw = path.read_text(encoding="utf-8-sig")
    ext = path.suffix.lower()
    if ext in (".vtt",".srt"):
        raw = raw.strip()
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

    if ext==".vtt" and re.match(r"WEBVTT(?:[ \t\n]|$)",raw):
        header, *rest = re.split(r"\n(?:[ \t]*\n)+",raw,maxsplit=1)
        raw = raw.partition("\n")[2] if "-->" in header else (rest[0] if rest else "")
    if ext in (".vtt",".srt"):
        for block in re.split(r"\n(?:[ \t]*\n)+",raw):
            lines = block.strip().splitlines()
            if not lines:
                continue
            if ext==".vtt" and (re.match(r"NOTE(?:[ \t]|$)",lines[0]) or
                                (lines[0] in ("STYLE","REGION") and "-->" not in block)):
                continue
            if not RANGE.fullmatch(lines[0].strip()) and (lines[0].isdigit() or ext==".vtt"):
                lines.pop(0)
            match = RANGE.fullmatch(lines[0].strip()) if lines else None
            if not match or any("-->" in s if ext==".vtt" else RANGE.fullmatch(s.strip()) for s in lines[1:]):
                raise ValueError("字幕块格式错误")
            text = "\n".join(lines[1:])
            if not visible_text(text, markup=True):
                raise ValueError(f"字幕块缺少正文，请核对原件：{lines[0]}")
            add(*match.groups(),text,lines[0])
    elif ext in (".txt",".md"):
        hours = has_bare_range = False
        for number,line in enumerate(raw.splitlines(),1):
            match = LINE.match(line)
            if match:
                speaker, token, sep, right, text = match.groups()
                left = token.strip("[]()【】")
                raw_timing = line[match.start(2):match.end(4 if right else 2)]
                bare = not speaker and token==left and left.count(":")==1
                bare_range = (bare and sep in ("-","–","—","~") and
                              all(re.fullmatch(r"\d{1,2}:\d{2}", t, re.ASCII) for t in (token,right)))
                if cues and ((hours and bare and not right) or (bare_range and (hours or not has_bare_range))):
                    # 与已建立的时间格式不一致，核实前不推进时间轴。
                    prev = cues[-1]
                    prev.setdefault("ambiguous_lines",[]).append(dict(line=number,timecode=raw_timing))
                    prev["text"] += "\n"+line
                    kind = "可能时间倒退或归零" if ms(left)<prev["start_ms"] else "可能另起一条字幕"
                    print(f"第{number}行 {raw_timing} 暂附第{prev['cue']}句，{kind}，请核实是时间戳还是正文时钟",file=sys.stderr)
                    continue
                if speaker:
                    text = speaker+" "+text
                add(left,right and right.strip("[]()【】"),text,raw_timing)
                hours |= left.count(":")==2
                has_bare_range |= bare_range
                continue
            if line.strip() and cues:
                cues[-1]["text"] += "\n"+line.strip()
        if not cues:
            raise ValueError("未识别带时间戳文本")
    else:
        raise ValueError("支持 SRT/VTT/TXT/MD")
    if not cues or (ext in (".txt",".md") and any(not visible_text(c["text"]) for c in cues)):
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
            selected = [c["cue"] for c in annotated if c["start_ms"]<right and
                        (c["end_ms"]>left if c["end_ms"] is not None else c["start_ms"]>=left)]
            coverage = ("full" if first<=left and right<=last else
                        "partial" if selected or (first<right and left<last) else "uncovered")
            rows.append(dict(layer=layer,distance_seconds=[high,low],coverage=coverage,cues=selected,
                             distance_label="—".join(label(n*1000,mode) for n in (high,low))))
    return result


def config(a):
    path = Path(os.getenv("VR_CONFIG_DIR",Path.home()/".config/hongshu-violation-review"))/"config.json"
    values, submitted, invalid = {}, set(), []
    try:
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(old,dict):
            raise ValueError("配置格式无效")
        roots = {Path.home()/".cache", Path(os.getenv("VR_CACHE_DIR") or "~/.cache").expanduser()}
        forbidden = {(root/d).resolve() for root in roots for d in
                     ("hongshu-shared","hongshu-work","reach-tools","reach-models","violation-review")}

        def protected(p):
            p = p.resolve()
            return p in forbidden or not forbidden.isdisjoint(p.parents)

        for k in ("archive_dir","precheck_rules_file"):
            new = getattr(a,k,None)
            if new is not None:
                submitted.add(k)
                if not str(new).strip():
                    invalid.append(k)
                    raise ValueError("配置路径不能为空")
                values[k] = str(Path(new).expanduser().resolve())
            elif isinstance(old.get(k),str):
                values[k] = old[k]
        for k,v in values.items():
            target = Path(v)
            try:
                ok = (target.is_dir() and os.access(target,os.W_OK|os.X_OK) and not protected(target)
                      if k=="archive_dir" else target.is_file() and os.access(target,os.R_OK))
            except (OSError,ValueError,RuntimeError):
                ok = False
            if not v.strip() or not ok:
                invalid.append(k)
        if a.action=="set":
            if not submitted:
                raise ValueError("请指定配置项")
            if submitted.intersection(invalid):
                raise ValueError("归档须为可写的非缓存目录，预审规则须为可读文件")
            if protected(path):
                raise ValueError("缓存与共享目录禁止写入个人配置")
            path.parent.mkdir(exist_ok=True,parents=True)
            with tempfile.NamedTemporaryFile(dir=path.parent,mode="w",encoding="utf-8",delete=False) as f:
                json.dump(values,f,ensure_ascii=False)
            Path(f.name).replace(path)
        return dict(status="ok",invalid=invalid,**values)
    except UnicodeDecodeError:
        return dict(status="degraded",saved=False,reason=ENCODING_ERROR,invalid=invalid)
    except (OSError,ValueError,RuntimeError) as e:
        return dict(status="degraded",saved=False,reason=str(e),invalid=invalid)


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
    p.add_argument("--archive-dir")
    p.add_argument("--precheck-rules-file")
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
            n = len(a.file.read_bytes().decode("utf-8-sig"))
            result = dict(characters=n,limit=a.limit,within_limit=None if a.limit is None else n<=a.limit)
        elif a.command=="config":
            result = config(a)
        else:
            sys.dont_write_bytecode = True
            import asr_env
            result = asr_env.environment(a) if a.command=="env" else asr_env.media(a)
    except UnicodeDecodeError:
        parser.exit(2,f"材料或环境错误：{ENCODING_ERROR}\n")
    except (ValueError,RuntimeError,OSError,InvalidOperation,OverflowError) as e:
        parser.exit(2,f"材料或环境错误：{e}\n")
    print(json.dumps(result,ensure_ascii=False))


if __name__=="__main__":
    main()
