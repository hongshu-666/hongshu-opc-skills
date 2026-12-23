#!/usr/bin/env python3
"""Check, select, update and mark one explicit Markdown work list."""
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import account_data as ad
from media_common import same_work, work_identity, yaml_line, clean_topic_title

STANDARD = ("序号", "选题", "点赞数", "链接", "录入状态")
URL = re.compile(r"https?://[^\s<>\[\])]+")


def cells(line, raw=False):
    pieces = re.split(r"(?<!\\)\|", line.rstrip("\r\n"))
    start = int(not pieces[0].strip())
    if raw:
        return pieces, start
    end = len(pieces) - int(not pieces[-1].strip())
    return [s.strip() for s in pieces[start:end]]


def table(lines):
    matches = []
    for i in range(len(lines) - 1):
        if "链接" not in lines[i]:
            continue
        labels, sep = cells(lines[i]), cells(lines[i + 1])
        if len(labels) != len(sep) or len(labels) < 2 or not all(re.fullmatch(r":?-{3,}:?", s) for s in sep):
            continue
        if links := {"链接", "原文链接"}.intersection(labels):
            matches.append((i, labels, links))
    if len(matches) != 1:
        raise ValueError("须有且只有一份含链接列的作品表；不猜选多个表")
    i, labels, links = matches[0]
    if len(links) != 1 or len(set(labels)) != len(labels):
        raise ValueError("链接列冲突或列名重复")
    end = i + 2
    while end < len(lines) and "|" in lines[end]:
        end += 1
    return i, end, labels, links.pop()


def note_url(path, text=None):
    if text is None:
        text = Path(path).read_text(encoding="utf-8")
    m = re.fullmatch(r"---\r?\n(.*?)\r?\n---\r?\n(.*)", text, re.S)
    if not m or not m[2].strip():
        raise ValueError("成稿缺少属性或正文，不能标记")
    urls = re.findall(r"^原文链接:[ \t]*(.+)$", m[1], re.M)
    if len(urls) != 1:
        raise ValueError("成稿原文链接缺失或冲突")
    raw = urls[0].strip()
    return json.loads(raw) if raw.startswith('"') else raw.strip("'")


def load_table(path):
    original = path.read_bytes()
    lines = original.decode("utf-8-sig").splitlines(keepends=True)
    first, last, labels, link = table(lines)
    rows = {}
    for i in range(first + 2, last):
        values = cells(lines[i])
        if len(values) != len(labels):
            raise ValueError("表行列数不一致，未修改")
        row = dict(zip(labels, values))
        urls = URL.findall(row[link])
        if len(urls) != 1:
            raise ValueError(f"第 {i+1} 行链接缺失或冲突")
        key = work_identity(urls[0])
        if key in rows:
            raise ValueError(f"第 {i+1} 行作品身份重复")
        rows[key] = row
    return original, lines, first, last, labels, rows


def row_url(row):
    return URL.search(row.get("链接", row.get("原文链接")))[0]


def records(rows):
    for i, (key, row) in enumerate(rows.items(), 1):
        title = row.get("选题", row.get("标题", "")).replace("\\|", "|").removesuffix("〔生成〕").strip()
        yield {"row_index": i, "id": key[1], "title": "" if title == "未知" else title,
               "url": row_url(row),
               "likes_display": row.get("点赞数", "")}


def batches(path):
    directory = path.is_dir()
    if directory and not (path / "batches").is_dir():
        raise ValueError("目录缺少 batches/，请传入具体批次 JSON 或已 save 的缓存目录")
    for file in sorted((path / "batches").glob("*.json")) if directory else [path]:
        item = json.loads(file.read_text(encoding="utf-8-sig"))
        payload = item.get("payload", item)
        if "payload_sha256" in item and item["payload_sha256"] != ad.sha(ad.raw(payload)):
            raise ValueError("批次校验失败")
        yield payload


def short_home_matches(original, input_url, key, rows):
    old = urlsplit(original)
    if old.scheme != "https" or old.username is not None or old.port not in (None, 443) or not old.path.rstrip("/"):
        return False
    dy = old.hostname == "v.douyin.com" and key[0] == "douyin.com" and re.fullmatch(r"/user/[\w.-]+", key[1])
    xhs = (old.hostname.removeprefix("www.") in ("xhslink.com", "xhslink.cn") and key[0] == "xiaohongshu.com"
           and re.fullmatch(r"/user/profile/[a-fA-F0-9]{24}", key[1]))
    if not (dy or xhs):
        return False
    via = urlsplit(input_url)
    if old._replace(path=old.path.rstrip("/")) == via._replace(path=via.path.rstrip("/")):
        return True
    return bool(xhs and rows) and all(
        urlsplit(item["url"]).path.rstrip("/").rsplit("/", 1)[0] == key[1] for item in records(rows))


def has_token(url):
    query = urlsplit(url.replace("&amp;", "&")).query
    return any(v.strip() for v in parse_qs(query).get("xsec_token", []))


def qualifies(rank, minimum, strict):
    return rank > (strict, False) if strict is not None else minimum is None or rank[0] >= minimum


def merge_rows(rows, labels, batches_path, header, allow_missing, watch=None, strict=None):
    home = ad.homepage_key(header.get("原文链接", ""))
    link = "链接" if "链接" in labels else "原文链接"
    if header.get("原文链接") and not home:
        raise ValueError("旧清单主页无效")
    if not home and not allow_missing:
        raise ValueError("缺少清单主页，核实后方可用 --allow-missing-homepage")
    old = {k: row["点赞数"] for k, row in rows.items()}
    platforms = {k[0] for k in rows}
    seen, warnings, incremental = {}, [], False
    for batch in batches(batches_path):
        coverage = batch.get("coverage") or {}
        incremental |= coverage.get("mode") == "incremental" or coverage.get("reason") == "incremental_caught_up"
        source = batch["source"]["url"]
        key = ad.homepage_key(source)
        parsed = urlsplit(source)
        if not key or not key[1] or parsed.username is not None or parsed.port not in (None, 443):
            raise ValueError("批次主页不符")
        if home and home != key:
            if parsed.scheme != "https" or not short_home_matches(header["原文链接"], batch["source"].get("input_url", ""), key, rows):
                raise ValueError("批次主页不符")
            header["原文链接"] = f"https://{parsed.hostname}{key[1]}"
        if not home and not re.fullmatch(r"/(?:user/(?:profile/[a-fA-F0-9]{24}|[\w.-]+)|\d+(?:/upload/video|/video)?)", key[1]):
            raise ValueError("请先确认规范账号主页")
        home = key
        if not header.get("原文链接"):
            header["原文链接"] = source
        for item in batch["records"]:
            url = item["url"]
            identity = work_identity(url)
            platform = identity[0]
            if platform not in ad.PLATFORMS or re.search(r"[\s<>|)]", url) or urlsplit(url).username is not None:
                raise ValueError("作品链接无效")
            ad.url_check(source, platform)
            ad.validate(item, platform)
            route = urlsplit(url).path
            if platform == "xiaohongshu" and route.startswith("/user/profile/") and route.rstrip("/").rsplit("/", 1)[0] != home[1]:
                raise ValueError("作品链接中的账号与主页不符")
            if header.get("平台", ad.PLATFORMS[platform]) != ad.PLATFORMS[platform] or platforms - {platform}:
                raise ValueError("清单平台不符")
            seen[identity] = ad.merge(seen[identity], item) if identity in seen else item
    unreviewed = []
    for identity, item in seen.items():
        row = rows.setdefault(identity, dict.fromkeys(labels, ""))
        url = item["url"]
        if not row[link]:
            row[link] = f"[链接](<{url}>)"
        elif identity[0] == "xiaohongshu" and has_token(url):
            row[link] = URL.sub(lambda _: url, row[link])
        value = item.get("likes_display")
        if ad.likes(value)[0] is not None:
            row["点赞数"] = str(value).strip()
        title = clean_topic_title(item.get("title"))
        if identity not in old or (not ad.valid_title(row["选题"].removesuffix("〔生成〕")) and ad.valid_title(title)):
            if item.get("title_reviewed") is not True:
                unreviewed.append({k: item.get(k) for k in ("id", "title", "url", "likes_display")})
            tag = "〔生成〕" if item.get("title_generated") else ""
            row["选题"] = ad.md_cell(title + tag) if ad.valid_title(title) else "未知"
    if unreviewed:
        return dict(status="needs_title_review", unreviewed_count=len(unreviewed), unreviewed_new=unreviewed), seen
    if not seen:
        raise ValueError("没有可合并的作品")
    if not incremental and len(seen) < len(old) * .9 and len(old) - len(seen) >= 10:
        warnings.append(f"本批仅 {len(seen)} 条，历史 {len(old)} 条，旧作已保留")
    changed = sum(rows[k]["点赞数"] != value for k, value in old.items())
    added_ids = [k[1] for k in seen if k not in old]
    history = len(old.keys() - seen.keys())
    stats = dict(added_ids=added_ids, added_count=len(added_ids), added=len(added_ids), previous_count=len(old),
                 likes_changed_count=changed, likes_updated=changed, refreshed_count=len(seen), total=len(rows),
                 preserved_history_count=history, preserved_history=history, warnings=warnings,
                 preserved_recorded=sum(rows[k].get("录入状态") == "已录入" for k in old))
    if incremental:
        stats["incremental"] = True
    if watch is not None or strict is not None:
        stats.update(crossed=[], crossed_unknown=[])
        for k in seen:
            if k not in old or rows[k].get("录入状态") in ("已录入", "过期"):
                continue
            prior, current = ad.likes_key(old[k]), rows[k]["点赞数"]
            if not qualifies(prior, watch, strict) and qualifies(ad.likes_key(current), watch, strict):
                stats["crossed_unknown" if prior[0] < 0 else "crossed"].append(
                    dict(id=k[1], url=row_url(rows[k]), old=old[k], new=current))
    return stats, seen


def apply_batch(args, lines, first, labels, rows, newline):
    if "选题" not in labels:
        raise ValueError("缺少选题列")
    if "录入状态" not in labels:
        labels.append("录入状态")
    end = 0
    if lines[0].strip() == "---":
        end = next((i for i in range(1, first) if lines[i].strip() == "---"), 0)
        if not end:
            raise ValueError("清单属性缺少结束行")
    header, slots = {}, {}
    for i in range(1, end):
        name, _, value = lines[i].partition(":")
        if name in ("原文链接", "采集日期", "平台"):
            if name in slots:
                raise ValueError("清单属性重复")
            slots[name] = i
            v = value.strip()
            header[name] = json.loads(v) if v.startswith('"') else v.strip("'")
    stats, seen = merge_rows(rows, labels, args.input, header, args.allow_missing_homepage, args.min_likes, args.gt_likes)
    if "status" in stats:
        return stats, [], 0
    keys = list(rows if args.sort == "likes" else seen | rows)
    header["采集日期"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat()
    extra = []
    for name in ("原文链接", "采集日期"):
        field = yaml_line(name, header[name]) + newline
        if name in slots:
            lines[slots[name]] = field
        else:
            extra.append(field)
    if not end:
        extra = ["---" + newline, *extra, "---" + newline, newline]
    lines[end:end] = extra
    return stats, keys, len(extra)


def changes(before, rows):
    previous = load_table(before)[-1]
    result = dict(previous_total=len(previous), added_ids=[k[1] for k in rows if k not in previous],
                  missing_ids=[], status_downgraded=[], xsec_degraded=[], likes_changed=[], status_changes=[], title_changed_ids=[])
    for key, old in previous.items():
        if (new := rows.get(key)) is None:
            result["missing_ids"].append(key[1])
            continue
        for column, field in (("录入状态", "status_changes"), ("点赞数", "likes_changed")):
            a, b = (row.get(column, "") for row in (old, new))
            if a != b:
                result[field].append(dict(id=key[1], old=a, new=b))
                if column == "录入状态" and a == "已录入":
                    result["status_downgraded"].append(key[1])
        if key[0] == "xiaohongshu" and has_token(row_url(old)) and not has_token(row_url(new)):
            result["xsec_degraded"].append(key[1])
        a, b = (row.get("选题", "").removesuffix("〔生成〕") for row in (old, new))
        if a != b and ad.valid_title(a):
            result["title_changed_ids"].append(key[1])
    return result


def process(args):
    path, action = args.path.resolve(), args.action
    original, lines, first, last, labels, rows = load_table(path)
    newline = "\r\n" if lines[first].endswith("\r\n") else "\n"
    keys = list(rows)
    def rank(k):
        return ad.likes_key(rows[k].get("点赞数"))
    if action == "check":
        missing, invalid, sequence = [], [], True
        for i, (k, row) in enumerate(rows.items(), 1):
            sequence &= row.get("序号") == str(i)
            if row.get("点赞数", "") in ("", "未知"):
                missing.append(i)
            elif rank(k)[0] < 0:
                invalid.append(i)
        ordered = keys == sorted(keys, key=rank, reverse=True)
        valid = sequence and not invalid and (ordered or args.sort == "order") and set(STANDARD) <= set(labels)
        diff = changes(args.before, rows) if args.before else {}
        valid &= not any(diff.get(name) for name in ("missing_ids", "status_downgraded", "xsec_degraded"))
        return dict(diff, status="ok" if valid else "issues", total=len(rows), columns=labels, unique=True,
                    numbered=sequence, likes_desc=ordered, missing_likes=missing, invalid_likes=invalid)
    if action == "select":
        include = {s.strip() for group in args.include_status for s in group.split(",")}
        if include and (include & {"", "过期", "已录入"} or (args.min_likes is None and args.gt_likes is None)):
            raise ValueError("纳入未录状态须明确点赞门槛，且不能指定已录入、过期或空状态")
        entries = args.exclude_file.read_text(encoding="utf-8-sig").splitlines() if args.exclude_file else ()
        excluded = {work_identity(url) for line in entries if (url := line.strip()) and not url.startswith("#")}
        selected, skipped = [], 0
        counts = {"视频": 0, "图文": 0, "待页面确认": 0}
        for key, item in zip(rows, records(rows)):
            if (args.unrecorded or include) and rows[key].get("录入状态", "") not in ("", *include):
                continue
            if not qualifies(rank(key), args.min_likes, args.gt_likes):
                continue
            if key in excluded:
                skipped += 1
                continue
            kind = "视频" if key[0] in ("douyin", "bilibili") else "待页面确认"
            if key[0] == "douyin" and unquote(urlsplit(item["url"]).path).startswith("/note/"):
                kind = "图文"
            item["url_type"] = kind
            counts[kind] += 1
            selected.append(item)
            if len(selected) == args.limit:
                break
        result = {"status": "selected", "count": len(selected), "records": selected, "type_counts": counts}
        if args.exclude_file:
            result["excluded_count"] = skipped
        if args.save:
            ad.write_file(args.save, ad.raw(result))
        return result

    result = {"path": str(path)}
    if action in ("init", "mark"):
        had_state = "录入状态" in labels
        if action == "init" or not had_state:
            labels = [s for s in labels if s != "录入状态"] + ["录入状态"]
        if action == "mark":
            if args.manifest:
                data = ad.load(args.manifest)
                if data["status"] != "saved":
                    raise ValueError("仅接受保存回读成功的 saved 状态")
                raw = Path(data["output"]).read_bytes()
                if "output_sha256" in data and ad.sha(raw) != data["output_sha256"]:
                    raise ValueError("成稿已变动，先核对后再标记")
                source = note_url(data["output"], raw.decode("utf-8-sig").replace("\r\n", "\n"))
                if not same_work(source, data["url"]):
                    raise ValueError("manifest与成稿作品身份不一致")
            else:
                source = note_url(args.verified_note)
            target = rows.get(work_identity(source))
            state = target.get("录入状态", "") if target else None
            if not target or state == "过期" or state not in ("", "已录入", args.from_status):
                raise ValueError("未找到目标作品或已有不同状态")
            target["录入状态"] = "已录入"
        result["status"] = "marked" if action == "mark" else "initialized"
    else:
        if not {"点赞数", "序号"}.issubset(labels):
            raise ValueError("缺少点赞数或序号列")
        if action == "update":
            stats, keys, shift = apply_batch(args, lines, first, labels, rows, newline)
            if "status" in stats:
                return stats
            first, last = first + shift, last + shift
            result.update(status="updated", **stats)
        else:
            keys = [k for k in keys if qualifies(rank(k), args.min_likes, None)]
            result.update(status="reordered", count=len(keys))
        if args.sort == "likes":
            keys.sort(key=rank, reverse=True)
        for i, k in enumerate(keys, 1):
            rows[k]["序号"] = str(i)

    def line(values):
        return "|" + "|".join(value.strip() for value in values) + "|" + newline
    if action == "mark" and had_state:
        index = first + 2 + keys.index(work_identity(source))
        parts, start = cells(lines[index], raw=True)
        parts[start + labels.index("录入状态")] = "已录入"
        lines[index] = "|".join(parts) + (newline if lines[index].endswith("\n") else "")
    else:
        lines[first:last] = [line(labels), line(["---"] * len(labels)), *(line(rows[k].get(s, "") for s in labels) for k in keys)]
    content = "".join(lines).encode("utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8")
    if content != original:
        if action in ("update", "reorder"):
            backup = args.work_dir.resolve() / "replaced-list.md"
            if backup.parent == path.parent or backup.is_symlink() or (backup.exists() and backup.samefile(path)):
                raise ValueError("请指定独立过程缓存")
            ad.write_file(backup, original, replace=True)
            result["backup"] = str(backup)
        if path.read_bytes() != original:
            raise RuntimeError("清单已被其他窗口修改，停止写入")
        ad.write_file(path, content, replace=True)
    return {**result, "changed": content != original}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("init", "mark", "update", "select", "check", "reorder"):
        sub = actions.add_parser(name)
        sub.add_argument("path", type=Path)
        if name in ("reorder", "update"):
            sub.add_argument("--work-dir", type=Path, required=True)
        if name in ("update", "check"):
            sub.add_argument("--sort", choices=("likes", "order"), default="likes")
        if name in ("select", "reorder", "update"):
            prefix = "--watch-" if name == "update" else "--"
            threshold = sub.add_mutually_exclusive_group()
            threshold.add_argument(prefix + "min-likes", dest="min_likes", type=int)
            if name != "reorder":
                threshold.add_argument(prefix + "gt-likes", dest="gt_likes", type=int)
        if name == "check":
            sub.add_argument("--before", type=Path)
        if name == "select":
            sub.add_argument("--include-status", action="append", default=[])
            sub.add_argument("--unrecorded", action="store_true")
            sub.add_argument("--limit", type=int)
            sub.add_argument("--exclude-file", type=Path, help="暂缓作品链接，每行一条")
            sub.add_argument("--save", type=Path)
        if name == "update":
            sub.add_argument("--input", type=Path, required=True)
            sub.add_argument("--allow-missing-homepage", action="store_true")
        if name == "mark":
            sub.add_argument("--from-status")
            group = sub.add_mutually_exclusive_group(required=True)
            group.add_argument("--manifest", type=Path)
            group.add_argument("--verified-note", type=Path)
    parser.set_defaults(min_likes=None, gt_likes=None, limit=None, sort="likes")
    args = parser.parse_args()
    if min(args.min_likes or 0, args.gt_likes or 0) < 0 or (args.limit is not None and args.limit < 1):
        parser.error("点赞阈值须非负，条数须为正")
    try:
        result = process(args)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError) as exc:
        result = {"status": "error", "message": str(exc)}
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(int(result["status"] in ("error", "issues", "needs_title_review")))
