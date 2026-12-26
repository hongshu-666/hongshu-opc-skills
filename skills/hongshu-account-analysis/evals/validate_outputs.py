#!/usr/bin/env python3
"""Recalculate topic statistics from complete source and classification CSVs.

Usage: python validate_outputs.py --source titles.csv --classification classification.csv
Source columns: id,title,likes. Classification columns: id,theme.
Python 3.9+. Match unique nonblank IDs verbatim. Keep every source row and use only ASCII digits for likes.
This validates supplied rows and arithmetic, not source authenticity or themes.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path
from statistics import median


def _has_visible_text(text: str) -> bool:
    return any(not ch.isspace() and unicodedata.category(ch)[0] not in ("C", "Z") for ch in text)


def read_rows(path: Path, fields: list[str], table: str):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        # Python 3.9 CSV rejects NUL. Strict UTF-8 cannot contain a lone surrogate.
        reader = csv.reader((s.replace("\0", "\udc00") for s in stream), strict=True)
        seen = {}
        while True:
            line = reader.line_num + 1
            where = f"{table} {path.name!r} 第{line}行"
            try:
                cells = next(reader, None)
            except csv.Error as exc:
                raise ValueError(f"{where}：CSV 格式错误，{exc}") from exc
            if cells is None:
                if not seen:
                    raise ValueError(f"{where}：空表，缺少数据")
                return
            row = [s.replace("\udc00", "\0") for s in cells]
            if line == 1:
                if row != fields:
                    raise ValueError(f"{where}：表头应为 {fields!r}，实际为 {row!r}")
                continue
            if len(row) != len(fields):
                raise ValueError(f"{where}：应有 {len(fields)} 列，实际为 {row!r}")
            item_id = row[0]
            if item_id in seen:
                raise ValueError(f"{where}：作品 ID {item_id!r} 重复，首次在第{seen[item_id]}行")
            seen[item_id] = line
            yield where, row


def check_topic_statistics(source: Path, classification: Path) -> dict:
    pending = {}
    for where, (item_id, title, raw_likes) in read_rows(source, ["id", "title", "likes"], "作品清单"):
        if not _has_visible_text(item_id):
            raise ValueError(f"{where}：作品 ID {item_id!r} 为空或不可见")
        if not _has_visible_text(title):
            raise ValueError(f"{where}：作品 ID {item_id!r} 的标题 {title!r} 为空或不可见")
        if not re.fullmatch(r"[0-9]+", raw_likes):
            raise ValueError(f"{where}：作品 ID {item_id!r} 的点赞数 {raw_likes!r} 只能含数字 0–9")
        try:
            pending[item_id] = where, int(raw_likes)
        except ValueError as exc:
            raise ValueError(f"{where}：作品 ID {item_id!r} 的点赞数 {raw_likes!r} 超出转换限制") from exc

    total = len(pending)
    groups = {}
    for where, (item_id, theme) in read_rows(classification, ["id", "theme"], "分类表"):
        if item_id not in pending:
            raise ValueError(f"{where}：未知作品 ID {item_id!r}")
        if not _has_visible_text(theme):
            raise ValueError(f"{where}：作品 ID {item_id!r} 的主题 {theme!r} 为空或不可见")
        _, value = pending.pop(item_id)
        groups.setdefault(theme.strip(), []).append(value)
    if pending:
        item_id = next(iter(pending))
        raise ValueError(f"分类表 {classification.name!r} 缺少作品 ID {item_id!r}，见{pending[item_id][0]}")
    return {name: {"count": len(values), "percent": round(len(values) / total * 100, 2), "median_likes": median(values)} for name, values in groups.items()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--classification", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = check_topic_statistics(args.source, args.classification)
    except (ValueError, csv.Error, OSError) as exc:
        print(" ".join(str(exc).splitlines()), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
