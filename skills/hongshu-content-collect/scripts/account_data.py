#!/usr/bin/env python3
"""Local batches, checkpoints, and clean work-list export (Markdown); no browser/network."""
from __future__ import annotations

import argparse
from contextlib import suppress
import datetime as dt
import hashlib
from itertools import groupby
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from media_common import file_lock, _write_atomic, clean_douyin_author, clean_topic_title, read_json as load, same_work, yaml_line

FIELDS = {"title": "title", "likes": "likes_display"}
STANDARD = ("序号", "选题", "点赞数", "链接", "录入状态")
PLATFORMS = {"douyin": "抖音", "bilibili": "B站", "xiaohongshu": "小红书"}


def raw(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def write_file(path: Path, content: bytes, *, replace: bool = False) -> dict:
    _write_atomic(path, content, exclusive=not replace)
    if path.read_bytes() != content:
        raise ValueError("readback mismatch; preserve file")
    return {"path": str(path), "bytes": len(content), "sha256": sha(content)}


def replace_list(path, original, content, backup=None):
    with file_lock(path):
        if backup:
            if backup.parent == path.parent or backup.is_symlink() or (backup.exists() and backup.samefile(path)):
                raise ValueError("请将 --dir 或 --work-dir 指向独立的缓存目录，以便保存原清单备份")
            write_file(backup, original, replace=True)
        if path.read_bytes() != original:
            raise ValueError("清单已被其他窗口修改，停止写入，请重新确认替换")
        return write_file(path, content, replace=True)


def url_check(value: str, platform: str, identifier: str | None = None) -> None:
    part = urlsplit(str(value))
    host = (part.hostname or "").lower()
    domains = {"douyin": ("douyin.com",), "bilibili": ("bilibili.com", "b23.tv"), "xiaohongshu": ("xiaohongshu.com", "xhslink.com", "xhslink.cn")}[platform]
    if part.scheme not in ("http", "https") or not any(host == x or host.endswith("." + x) for x in domains) or host == "creator.douyin.com":
        raise ValueError("normal platform URL required")
    if identifier:
        routes = {"douyin": "/(?:video|note)", "bilibili": "/video",
                  "xiaohongshu": "/(?:explore|discovery/item|user/profile/[0-9a-fA-F]{24})"}
        if not re.fullmatch(f"{routes[platform]}/{re.escape(identifier)}/?", part.path, re.I if platform == "xiaohongshu" else 0):
            raise ValueError("work URL path/ID mismatch")


def date(row: dict, normalized: bool = True) -> str:
    value = str(row.get("published_display") or row.get("date_display") or "").strip()
    kind = row.get("date_kind")
    if not value or kind not in ("published", "edited") or (kind == "published" and re.search("编辑|更新", value)):
        return ""
    if not normalized:
        return value
    match = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?", value)
    with suppress(ValueError):
        return dt.date(*map(int, match.groups())).isoformat() if match else ""
    return ""


def likes(value) -> tuple[float | None, bool]:
    match = re.fullmatch(r"((?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?)\s*([万亿kKwW]?)(\+?)", str(value).strip())
    if not match:
        return (None, False)
    scale = {"": 1, "万": 10000, "亿": 100000000, "k": 1000, "w": 10000}[match[2].lower()]
    return (float(match[1].replace(",", "")) * scale, bool(match[2] or match[3]))


def merge(old: dict, update: dict) -> dict:
    row = {**old, **update}
    if old and old.get("id") == update.get("id"):
        def approved(item):
            return item.get("title_reviewed") is True and valid_title(item.get("title"))
        source = old if "title" not in update or (approved(old) and not approved(update)) else update
        for key in ("title", "title_reviewed", "title_generated"):
            row.pop(key, None)
            if key in source:
                row[key] = source[key]
        prev, current = old.get("url"), row.get("url")
        if (isinstance(prev, str) and isinstance(current, str) and urlsplit(prev).query
                and not urlsplit(current).query and same_work(prev, current)):
            row["url"] = prev
    for key in ("evidence", "notes"):
        incoming = update.get(key, {})
        if key == "notes" and isinstance(incoming, str):
            incoming = {"general": incoming} if incoming.strip() else {}
        row[key] = {**old.get(key, {}), **incoming}
    if update.get("date_display") and not update.get("published_display"):
        row["published_display"] = update["date_display"]
    if has_published_date(old) and not has_published_date(update):
        row["published_display"], row["date_kind"] = old["published_display"], old["date_kind"]
        if old.get("evidence", {}).get("published"):
            row["evidence"]["published"] = old["evidence"]["published"]
    return row


def validate(row: dict, platform: str) -> None:
    pattern = {"douyin": r"\d{15,22}", "bilibili": r"BV[A-Za-z0-9]{10}", "xiaohongshu": r"[0-9a-fA-F]{24}"}[platform]
    if not re.fullmatch(pattern, str(row["id"])):
        raise ValueError("invalid platform work ID")
    url_check(row["url"], platform, str(row["id"]))


def merged_rows(rows, items, platform):
    result = rows.copy()
    for item in items:
        key = str(item["id"])
        result[key] = merge(result.get(key, {}), item)
        validate(result[key], platform)
    return result


def view(directory: Path) -> tuple[dict, dict, list, list]:
    meta, rows, batches, invalid = load(directory / "run.json"), {}, [], []
    for path in sorted((directory / "batches").glob("*.json")):
        try:
            saved = load(path)
            payload = saved["payload"]
            if (saved.get("payload_sha256") and sha(raw(payload)) != saved["payload_sha256"]) or not isinstance(payload["source"], dict):
                raise ValueError("invalid batch")
            rows = merged_rows(rows, payload.get("records", []), meta["platform"])
            batches.append((path, saved))
        except (ValueError, KeyError, TypeError, OSError) as exc:
            invalid.append({"path": str(path), "error": str(exc)})
    return meta, rows, batches, invalid


def stamp(value):
    with suppress(ValueError, OverflowError):
        result = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if result.utcoffset() is not None:
            return result.astimezone(dt.timezone.utc)


def times(batches: list) -> list[dict]:
    result = []
    for path, saved in batches:
        source = saved["payload"]["source"]
        observed, stored = stamp(source.get("observed_at")), stamp(saved.get("saved_at"))
        state = (
            "unknown" if source.get("observed_at") in (None, "", "未知", "unknown")
            else "invalid" if not observed or not stored
            else "after_save" if observed > stored
            else "host_clock_reported" if source.get("observed_at_source") == "host_clock"
            else "unverified"
        )
        result.append({"batch": path.name, "observed_at_raw": source.get("observed_at"), "saved_at": saved.get("saved_at"), "status": state})
    return result


def gaps(row: dict) -> list[str]:
    return [key for key, bad in (("title", not row.get("title")), ("likes", likes(row.get("likes_display"))[0] is None)) if bad]


def has_published_date(row: dict) -> bool:
    return row.get("date_kind") == "published" and bool(date(row))


def likes_key(row):
    value = row.get("likes_display") if isinstance(row, dict) else row
    count = likes(value)[0]
    return (count if count is not None else -1, count is not None and str(value).rstrip().endswith("+"))


def title_issue(title):
    raw_title = str(title or "").strip()
    text = clean_topic_title(raw_title)
    if text in ("", "未知", "待补"):
        return "空题"
    if re.fullmatch(r".+于\d{8}发布的作品", text):
        return "平台占位"
    if len(text) >= 50 and (len(re.findall(r"[。！？!?；;]+", text)) >= 2 or raw_title.count("#") >= 3):
        return "疑似长正文"
    return ""


def valid_title(title):
    return title_issue(title) not in ("空题", "平台占位")


def ordered(rows) -> list[dict]:
    rows = list(rows)
    if not all(map(has_published_date, rows)):
        return rows

    def clock(row):
        match = re.search(r"\b(\d{1,2}:\d{2}(?::\d{2})?)", str(row.get("published_display") or ""))
        return dt.time(*map(int, match[1].split(":"))) if match else None

    result = []
    for _, items in groupby(sorted(rows, key=date, reverse=True), key=date):
        group = list(items)
        try:
            result.extend(sorted(group, key=clock, reverse=True) if all(map(clock, group)) else group)
        except ValueError:
            result.extend(group)
    return result


def choose(meta: dict, rows: dict, explicit: list[str] | None, sort_mode: str = "likes", select_mode: str | None = None) -> list[dict]:
    count = meta.get("count")
    if meta.get("since") or meta.get("until"):
        if not all(map(has_published_date, rows.values())):
            raise ValueError("publication dates required to select time range")
        rows = {k: r for k, r in rows.items() if (not meta.get("since") or date(r) >= meta["since"]) and (not meta.get("until") or date(r) <= meta["until"])}

    def ranked(items, mode):
        if mode == "likes":
            return sorted(items, key=likes_key, reverse=True)
        if mode == "date":
            if not all(map(has_published_date, items)):
                raise ValueError("publication dates unproven: use order")
            return ordered(items)
        return items

    if explicit is not None:
        if select_mode is not None:
            raise ValueError("cannot combine selected_ids with select mode")
        if len(explicit) != len(set(explicit)) or any(x not in rows for x in explicit) or (count and len(explicit) > count):
            raise ValueError("selected_ids duplicate, unknown or over count")
        return ranked([rows[x] for x in explicit], sort_mode)
    items = list(rows.values())
    mode = select_mode or sort_mode
    if mode == "likes" and count and len(items) > count:
        missing = sum(likes_key(r)[0] < 0 for r in items)
        if missing and (select_mode or missing < len(items)):
            raise ValueError("候选缺赞，请核实排名或指定已核 ID")
    chosen = ranked(items, mode)[:count]
    return chosen if mode == sort_mode else ranked(chosen, sort_mode)


def summary(meta: dict, rows: dict, config: dict, sort_mode: str = "likes", select_mode: str | None = None) -> dict:
    selected = choose(meta, rows, config.get("selected_ids"), config.get("sort") or sort_mode, config.get("select") or select_mode)
    if any(not r.get("title_reviewed") for r in selected):
        raise ValueError("逐项核题后再标 title_reviewed=true")
    return {"selected": len(selected), "selected_records": selected, "selected_field_complete": sum(not gaps(r) for r in selected)}


def md_cell(value) -> str:
    return str(value if value is not None and value != "" else "未知").replace("|", "\\|").replace("\n", " ")


def homepage_key(value: str) -> tuple[str, str] | None:
    with suppress(ValueError):
        parts = urlsplit(value)
        if parts.scheme in ("http", "https") and parts.hostname:
            return parts.hostname.removeprefix("www."), parts.path.rstrip("/")


def _first_collected_day(batches: list) -> str:
    days = []
    for _, saved in batches:
        if stored := stamp(saved.get("saved_at")):
            observed = stamp(saved["payload"]["source"].get("observed_at"))
            with suppress(OverflowError):
                days.append(min(observed or stored, stored).astimezone(dt.timezone(dt.timedelta(hours=8))).date())
    return min(days).isoformat() if days else ""


def render_list(result: dict, config: dict, with_date: bool = False, clean_titles: bool = False, *, meta: dict | None = None, batches: list | None = None) -> tuple[bytes, list[dict]]:
    rows = result["selected_records"]
    fields = config.get("works_fields") or [*STANDARD[:2], *(["日期"] if with_date else []), *STANDARD[2:]]
    title_warnings, prepared_rows = [], []
    for i, row in enumerate(rows, 1):
        raw_title = str(row.get("title") or "未知")
        cleaned = clean_topic_title(raw_title)
        display_title = cleaned if (clean_titles and cleaned) else raw_title
        if not clean_titles and cleaned and cleaned != raw_title:
            title_warnings.append({"id": row["id"], "raw": raw_title, "suggested": cleaned})
        source = "〔生成〕" if row.get("title_generated") else ""
        display_date = (date(row, False) or "未知") if row.get("date_kind") == "published" else "未知"
        cells = {
            "序号": str(i), "选题": display_title + source, "录入状态": "",
            "日期": display_date, "发布日期": display_date,
            "点赞数": str(row.get("likes_display") if row.get("likes_display") not in (None, "") else "未知"),
            "链接": f'[链接](<{row["url"]}>)',
        }
        prepared_rows.append({f: str(cells.get(f, row.get(f, "未知"))) for f in fields})

    lines: list[str] = []
    if meta:
        homepage = str(meta.get("homepage") or "")
        key = homepage_key(homepage)
        same_home = [(path, saved) for path, saved in (batches or [])
                     if key and homepage_key(saved["payload"]["source"].get("url") or "") == key]
        names = (str(saved["payload"]["source"].get("account_name") or "").strip() for _path, saved in same_home)
        author = next((name for name in names if name), "") or str(config.get("account_name") or meta.get("account_name") or "").strip()
        if meta["platform"] == "douyin":
            author = clean_douyin_author(author)
        lines.extend([
            "---", yaml_line("作者", author), yaml_line("平台", PLATFORMS[meta["platform"]]),
            yaml_line("采集日期", _first_collected_day(same_home)), yaml_line("原文链接", homepage),
            "---", "",
        ])
        if author:
            lines.extend([f"# {' '.join(author.split())}｜{PLATFORMS[meta['platform']]}作品清单", ""])
    lines.extend(["## 作品清单", "", "|" + "|".join(map(md_cell, fields)) + "|", "|" + "|".join("---" for _ in fields) + "|"])
    lines.extend("|" + "|".join("" if f == "录入状态" else md_cell(item[f]) for f in fields) + "|" for item in prepared_rows)
    return ("\n".join(lines) + "\n\n").encode("utf-8"), title_warnings


def main() -> dict:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "save", "status", "export"))
    parser.add_argument("--dir", required=True)
    for option in ("homepage", "input", "config", "output", "since", "until"):
        parser.add_argument("--" + option)
    parser.add_argument("--count", type=int)
    parser.add_argument("--platform", choices=tuple(PLATFORMS))
    order = ("likes", "date", "order")
    parser.add_argument("--select", choices=order)
    parser.add_argument("--sort", choices=order, default="likes")
    for flag in ("with-date", "clean-titles", "records"):
        parser.add_argument("--" + flag, action="store_true")
    parser.add_argument("--replace", action="store_true", help="替换已获确认的同名清单")
    args = parser.parse_args()
    directory = Path(args.dir).expanduser().resolve()

    if args.count is not None and (args.command not in ("init", "export") or args.count < 1):
        raise ValueError("--count 只用于 init 或 export，须为正整数")
    if args.command == "init":
        if not args.platform:
            raise ValueError("--platform required for init")
        url_check(args.homepage, args.platform)
        for bound in (args.since, args.until):
            if bound:
                dt.date.fromisoformat(bound)
        if args.since and args.until and args.since > args.until:
            raise ValueError("since follows until")
        options = {k: vars(args)[k] for k in ("platform", "homepage", "count", "since", "until")}
        meta = dict(options, task="list", created_at=dt.datetime.now(dt.timezone.utc).isoformat())
        path = directory / "run.json"
        if path.exists():
            current = load(path)
            if any(current.get(k) != v for k, v in options.items()):
                raise ValueError("任务不同，请另建缓存")
            return {"path": str(path), "already_initialized": True}
        return write_file(path, raw(meta))

    meta, rows, batches, invalid = view(directory)
    if args.command == "save":
        payload = load(args.input)
        source, records = payload.get("source", {}), payload.get("records", [])
        if not isinstance(records, list) or not records or not all(source.get(k) for k in ("url", "column", "evidence")) or "observed_at" not in source:
            raise ValueError("source metadata and records required")
        url_check(source["url"], meta["platform"])
        if homepage_key(source["url"]) != homepage_key(meta["homepage"]):
            raise ValueError("批次主页与任务主页不符")
        if any(b["payload"] == payload for _p, b in batches):
            return {"already_saved": True, "durable_unique": len(rows)}
        proposed = merged_rows(rows, records, meta["platform"])
        saved_at = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        saved = {"saved_at": saved_at, "payload_sha256": sha(raw(payload)), "payload": payload}
        path = directory / "batches" / (saved_at + ".json")
        receipt = write_file(path, raw(saved))
        if view(directory)[1] != proposed:
            raise ValueError("merged readback mismatch; preserve files")
        return {**receipt, "added_unique": len(proposed) - len(rows), "durable_unique": len(proposed), "source_times": times([(path, saved)])}

    unresolved = []
    for identifier, row in rows.items():
        missing = gaps(row)
        if missing:
            notes = row.get("notes", {})
            unresolved.append({"id": identifier, "unread": [k for k in missing if not row.get(FIELDS[k]) and not notes.get(k)], "attempted_gaps": {k: notes.get(k) or "已读值不完整／不能解析" for k in missing if row.get(FIELDS[k]) or notes.get(k)}})
    result = dict(durable_unique=len(rows), field_complete=len(rows) - len(unresolved), unresolved=unresolved,
                  invalid_batches=invalid, work_dir=str(directory), source_times=times(batches))

    if args.command == "export":
        if invalid:
            raise ValueError("invalid saved batches: inspect status before producing results")
        if args.count is not None:
            if meta.get("count") and args.count > meta["count"]:
                raise ValueError("导出条数不得超过初始化范围")
            meta["count"] = args.count
        config = load(args.config) if args.config else {}
        result.update(summary(meta, rows, config, sort_mode=args.sort, select_mode=args.select))
        if not args.output:
            raise ValueError("--output explicit destination required")
        content, title_warnings = render_list(result, config, with_date=args.with_date, clean_titles=args.clean_titles, meta=meta, batches=batches)
        path = Path(args.output).resolve()
        with file_lock(path):
            original = path.read_bytes() if path.exists() else None
            if original is None:
                result["report"] = write_file(path, content)
            elif original == content:
                result["report"] = {"path": str(path), "already_saved": True, "sha256": sha(content)}
            elif not args.replace:
                raise ValueError(f"同名清单内容不同，原文件已保留：{path}。确认替换后用 --replace，或指定位置另存。")
            else:
                backup = directory / f"replaced-list{path.suffix}"
                result["report"] = dict(replace_list(path, original, content, backup), backup=str(backup), replaced=True)
        result["title_warnings"] = title_warnings
    else:
        result["requested_count"] = meta.get("count")
        if args.records:
            result["records"] = list(rows.values())
    review = result.get("selected_records", rows.values())
    result["title_review_needed"] = [{"id": row["id"], "reason": issue} for row in review if (issue := title_issue(row.get("title")))]
    if args.command == "export" and not args.records:
        result.pop("selected_records")
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as error:
        raise SystemExit(str(error))
