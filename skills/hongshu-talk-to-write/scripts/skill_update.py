#!/usr/bin/env python3
"""Standalone student updater. Only the verified package manager writes the target."""
from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import json
import os
import re
import ssl
import stat
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from datetime import date, datetime
from pathlib import Path
from urllib.request import HTTPRedirectHandler, HTTPSHandler, build_opener


ROOT = Path(__file__).absolute().parents[1]
SITE = "https://imhongshu.pages.dev/"
TOOLBOX = "hongshu-super-individual-skill-toolbox"
RECEIPT = "洪树Skill工具箱-安装记录.json"
FIELDS = {"version", "release_date", "summary", "zip_url", "zip_bytes", "zip_sha256", "derived_tree_sha256"}
IGNORED = {".DS_Store", "__pycache__", ".pytest_cache", ".lock"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", value):
        raise ValueError("Invalid Skill SemVer")
    return tuple(map(int, value.split(".")))


def metadata(root):
    # Only the single, flat metadata block used by public self-owned Skills.
    parts = (root / "SKILL.md").read_text(encoding="utf-8-sig").split("---\n", 2)
    if len(parts) != 3 or parts[0]:
        raise ValueError("Invalid SKILL.md header")
    head = parts[1]
    sections = re.split(r"(?m)^metadata:[ \t]*$", head)
    if len(sections) != 2:
        raise ValueError("Invalid metadata")
    block = re.split(r"(?m)^\S", sections[1], maxsplit=1)[0]

    def field(text, key, required=False):
        values = re.findall(r"(?m)^" + key + r":[ \t]*(.*)$", text)
        if not values and not required:
            return None
        value, = values
        value = value.strip()
        return value[1:-1] if value[:1] in ('"', "'") and value.endswith(value[0]) else value

    if field(head, "name", True) != root.name:
        raise ValueError("Skill name mismatch")
    v = field(block, "  version", True)
    version(v)
    return v, field(block, "  edition"), field(block, "  release_date")


def protected(root):
    return (".system" in root.parts or ".codex/plugins/" in root.as_posix() or (root / "assets/private").exists()
            or root.parent.name in ("hongshu", "student-overrides") and root.parent.parent.name == "skills"
            or any((p / "hub.json").is_file() and (p / "tools/hub.py").is_file() for p in root.parents))


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def parse(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=reject_number)


def reject_number(_):
    raise ValueError("JSON 数值无效")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def tree_hash(root):
    rows = []
    for path in sorted(root.rglob("*"), key=lambda f: f.relative_to(root).as_posix()):
        rel = path.relative_to(root)
        require(not path.is_symlink(), "目录中有软链")
        if not any(p in IGNORED or p.endswith((".pyc", ".pyo")) for p in rel.parts) and path.is_file():
            rows.append(f"{rel.as_posix()}\t{sha(path.read_bytes())}")
    return sha("\n".join(rows).encode())


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("更新地址不允许跳转")


def transport():
    ctx = ssl.create_default_context()
    if (sys.platform == "darwin" and not {"SSL_CERT_FILE", "SSL_CERT_DIR"}.intersection(os.environ)
            and ctx.cert_store_stats()["x509_ca"] == 0 and os.access("/etc/ssl/cert.pem", os.R_OK)):
        ctx.load_verify_locations(cafile="/etc/ssl/cert.pem")
    opener = build_opener(NoRedirect(), HTTPSHandler(context=ctx))
    opener.addheaders = [("User-Agent", "hongshu-skill-update/1")]
    return opener


def fetch(opener, url, limit, *, index=False):
    with opener.open(url, timeout=5 if index else 30) as response:
        require(response.status == 200 and response.geturl() == url, "下载来源或响应无效")
        if index:
            require(response.headers.get_content_type() == "application/json", "版本清单不是 JSON")
        raw = response.read(limit + 1)
        require(0 < len(raw) <= limit, "下载大小异常")
        return raw


def release(data, name):
    require(isinstance(data, dict) and data.keys() == {"schema_version", "bundle_version", "generated_at", "skills"}
            and type(data["schema_version"]) is int and data["schema_version"] == 1
            and isinstance(data["skills"], dict), "版本协议无效")
    version(data["bundle_version"])
    stamp = data["generated_at"]
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    require(datetime.strptime(stamp, fmt).strftime(fmt) == stamp, "发布时间无效")
    item = data["skills"][name]
    require(isinstance(item, dict) and item.keys() == FIELDS, "版本字段不匹配")
    v = item["version"]
    version(v)
    require(date.fromisoformat(item["release_date"]).isoformat() == item["release_date"]
            and isinstance(item["summary"], str) and item["summary"].strip(), "发布日期或摘要无效")
    require(item["zip_url"] == f"{SITE}downloads/{name}-{v}.zip", "单包来源无效")
    require(type(item["zip_bytes"]) is int and 0 < item["zip_bytes"] <= 100_000_000
            and all(re.fullmatch("[0-9a-f]{64}", item[k]) for k in ("zip_sha256", "derived_tree_sha256")),
            "单包大小或散列无效")
    return item


def managed(root, local):
    target, name = root.parent.resolve(), root.name
    path = target / RECEIPT
    scripts = root / "scripts"
    client = scripts / "skill_update.py"
    if (local[1] not in (None, "student") or root.is_symlink() or scripts.is_symlink() or client.is_symlink()
            or protected(target / name) or not client.is_file() or path.is_symlink() or not path.is_file()
            or not all(os.access(p, os.W_OK) for p in (target, target.parent))):
        return None
    try:
        rec = parse(path.read_bytes())
        rows = rec["skills"]
        names = [r["name"] for r in rows]
        if (type(rec["schema_version"]) is not int or rec["schema_version"] != 1
                or rec["toolbox_id"] != TOOLBOX or not Path(rec["target"]).is_absolute() or Path(rec["target"]).resolve() != target
                or len(set(names)) != len(names) or name not in names):
            return None
        row = rows[names.index(name)]
        if (row.get("package_name", name) == name and row.get("skill_version", local[0]) == local[0]
                and row["tree_sha256"] == tree_hash(root)):
            return row
    except (KeyError, TypeError, ValueError, OSError):
        return None
    return None


def unpack(raw, root, name, entry):
    require(len(raw) == entry["zip_bytes"] and sha(raw) == entry["zip_sha256"], "单包长度或散列不符")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        items = archive.infolist()
        require(len(items) <= 512 and sum(i.file_size for i in items) <= 200_000_000, "解压规模超限")
        seen = set()
        for item in items:
            parts = item.filename.split("/")
            key = unicodedata.normalize("NFC", item.filename).casefold()
            require(parts[0] == name and item.filename == item.orig_filename and key not in seen
                    and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                    and all(p not in ("", ".", "..") and not p.endswith((" ", "."))
                            and not re.search(r'[\\:\x00-\x1f<>|"?*]', p)
                            and not re.fullmatch(r"(?i:con|aux|nul|prn|com[0-9]|lpt[0-9])", p.split(".")[0])
                            for p in parts), "单包目录异常")
            seen.add(key)
        archive.extractall(root)
    bundle = root / name
    doc = parse((bundle / "04-升级与卸载清单.json").read_bytes())
    require(type(doc["schema_version"]) is int and doc["schema_version"] == 1
            and doc["toolbox_id"] == TOOLBOX and doc["receipt_filename"] == RECEIPT
            and doc["version"] == entry["version"] and not doc["skill_variants"]
            and isinstance(doc["skills"], list) and len(doc["skills"]) == 1, "安装清单不匹配")
    row = doc["skills"][0]
    skill = bundle / name
    v, edition, day = metadata(skill)
    require(row["name"] == row["path"] == name and row["tree_sha256"] == entry["derived_tree_sha256"]
            == tree_hash(skill) and v == entry["version"] and edition in (None, "student")
            and day in (None, entry["release_date"]) and not protected(skill)
            and (skill / "scripts/skill_update.py").is_file(), "学员目录、版本或身份不符")
    manager = bundle / "tools/toolbox_manager.py"
    return manager, sha(manager.read_bytes())


def invoke(manager, expected, root, plan=None):
    require(not manager.is_symlink() and sha(manager.read_bytes()) == expected, "安装工具已变化")
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(manager), "upgrade", "--target", str(root.parent),
           "--skill", root.name, "--single-update"]
    if plan is not None:
        cmd.extend(["--expect-plan", plan, "--apply"])
    # Do not kill an active transaction. The manager bounds its own lock wait.
    proc = subprocess.run(cmd, cwd=manager.parent.parent, capture_output=True, timeout=90 if plan is None else None)
    result = parse(proc.stderr if proc.returncode else proc.stdout)
    if proc.returncode:
        return {"status": {"busy": "busy", "plan_changed": "needs_confirmation"}.get(result["status"], "blocked"),
                "reason": result["status"]}
    return result


def run(root, approval=None):
    name = root.name
    require(re.fullmatch("hongshu-[a-z0-9-]+", name), "无法识别技能目录")
    requested = root
    target = root.parent.resolve()
    root = target / name
    local = metadata(root)
    row = None if requested != root and protected(requested) else managed(root, local)
    info = dict(name=name, local_version=local[0])
    try:
        opener = transport()
        entry = release(parse(fetch(opener, SITE + "versions.json", 2_000_000, index=True)), name)
    except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException):
        return dict(info, status="unverified", message="暂时无法安全核实官网版本。", url=SITE + "skills")
    info.update(version=entry["version"], summary=entry["summary"])
    if not row:
        return dict(info, status="read_only" if approval is None else "needs_confirmation",
                    message="无法确认受管学员身份或目录有变动。个人版请交专项处理。")
    if entry["version"] == local[0]:
        if row["tree_sha256"] != entry["derived_tree_sha256"]:
            return dict(info, status="blocked", reason="same_version_conflict")
        return dict(info, status="up_to_date")
    if version(entry["version"]) < version(local[0]):
        return dict(info, status="local_newer")
    stamp = digest([name, str(root), local, row, entry])
    if approval is None:
        return dict(info, status="update_available", target=str(root), approval=stamp)
    if approval != stamp:
        return dict(info, status="needs_confirmation", reason="approval_changed")
    temp = Path(tempfile.gettempdir()).resolve()
    require(temp != root.parent and root.parent not in temp.parents, "请提供安装目录以外的临时空间")
    with tempfile.TemporaryDirectory(prefix="skill-update-", dir=temp) as work:
        raw = fetch(opener, entry["zip_url"], entry["zip_bytes"])
        manager, expected = unpack(raw, Path(work).resolve(), name, entry)
        plan = invoke(manager, expected, root)
        if plan["status"] != "plan-only":
            return {**info, **plan}
        actions = plan["actions"]
        if any(a["status"] in ("same_version_conflict", "protected", "version_unverified", "symlink_blocked")
               for a in actions):
            return dict(info, status="blocked", reason="unsafe_plan")
        if not (len(actions) == 1 and actions[0]["status"] == "update" and actions[0]["name"] == name
                and Path(actions[0]["path"]) == target / name and actions[0]["actual_sha256"] == row["tree_sha256"]
                and actions[0]["skill_version"] == entry["version"]
                and actions[0]["source_sha256"] == entry["derived_tree_sha256"]):
            return dict(info, status="needs_confirmation", actions=[(a["name"], a["status"]) for a in actions])
        if (release(parse(fetch(opener, SITE + "versions.json", 2_000_000, index=True)), name) != entry
                or requested.parent.resolve() != target or metadata(root) != local or managed(root, local) != row):
            return dict(info, status="needs_confirmation", reason="state_changed")
        applied = invoke(manager, expected, root, plan["plan_sha256"])
        if applied["status"] != "applied":
            return {**info, **applied}
        new = metadata(root)
        record = managed(root, new)
        require(record and record["tree_sha256"] == entry["derived_tree_sha256"]
                and record["skill_version"] == new[0] == entry["version"], "安装后回读不一致，请核对安装记录")
        return dict(info, status="updated", previous_version=local[0], local_version=new[0], tree_sha256=record["tree_sha256"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(required=True)
    modes.add_parser("check")
    modes.add_parser("upgrade").add_argument("--approval", required=True)
    args = parser.parse_args()
    try:
        result = run(ROOT, getattr(args, "approval", None))
    except (OSError, http.client.HTTPException, subprocess.TimeoutExpired) as error:
        result = dict(status="unverified", reason=type(error).__name__, message="无法确认结果，请检查网络和本机安装状态。")
    except (ValueError, KeyError, TypeError, AttributeError, RuntimeError, zipfile.BadZipFile) as error:
        result = dict(status="blocked", reason=type(error).__name__, message="完整性或身份核验失败，请保留现有文件。")
    print(json.dumps(result, ensure_ascii=False))
    return int(result["status"] in {"blocked", "busy", "unverified"})


if __name__ == "__main__":
    raise SystemExit(main())
