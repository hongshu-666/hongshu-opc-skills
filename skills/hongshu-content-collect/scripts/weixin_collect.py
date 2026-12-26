#!/usr/bin/env python3
"""Prepare, save and verify faithful WeChat article batches."""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import shutil
import subprocess
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
from zoneinfo import ZoneInfo

from extract_weixin import CLEANING_VERSION, body_metrics, canonical_body, extract
from media_common import _write_atomic, executable as _find_executable, note_url, read_json as load_json, same_work, work_identity

USER_AGENT = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/138.0.0.0 Safari/537.36'


def emit(stage, **fields):
    print(json.dumps({'stage': stage, **fields}, ensure_ascii=False), flush=True)


def write_json(path, data):
    _write_atomic(Path(path), json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def gather_urls(values, url_file):
    if url_file:
        values = values + url_file.read_text(encoding='utf-8-sig').splitlines()
    urls = [s.strip() for s in values if s.strip() and not s.strip().startswith('#')]
    if not urls or any(not re.match(r'^https?://mp\.weixin\.qq\.com/', u) for u in urls):
        raise ValueError('supply mp.weixin.qq.com article URLs')
    return urls


def find_existing_note(vault, urls):
    for path in sorted(vault.rglob('*.md')):
        link = note_url(path, lookup=True)
        if link and any(same_work(link, u) for u in urls):
            return str(path.resolve())
    return ''


def fetch_html(url, output, timeout):
    result = subprocess.run([
        _find_executable('curl'), '--location', '--compressed', '--fail-with-body', '--silent', '--show-error',
        '--max-time', str(timeout), '--user-agent', USER_AGENT,
        '--referer', 'https://mp.weixin.qq.com/', '--output', str(output), url,
    ], text=True, capture_output=True)
    output.with_name('fetch.log').write_text(
        f'EXIT: {result.returncode}\n{result.stdout}{result.stderr}', encoding='utf-8')
    kind = ''
    if result.returncode in {5, 6, 7, 28} or re.search(
        r'could not resolve host|failed to connect|operation timed out|network is unreachable',
        result.stderr, re.I,
    ):
        kind = 'network_unavailable'
    elif result.returncode:
        kind = 'http_fetch_failed'
    elif not output.is_file() or not output.stat().st_size:
        kind = 'empty_response'
    if kind and output.exists():
        output.replace(output.with_name('rejected.html'))
    return kind, result.stderr.strip()


def _weixin_url_mismatch(input_url: str, page_url: str) -> bool:
    if not input_url or not page_url:
        return False
    u1, u2 = urlsplit(input_url.strip()), urlsplit(page_url.strip())
    if u2.hostname and not u2.hostname.lower().endswith('weixin.qq.com'):
        return True
    m1 = re.fullmatch(r'/s/([A-Za-z0-9_-]+)', u1.path.rstrip('/'))
    m2 = re.fullmatch(r'/s/([A-Za-z0-9_-]+)', u2.path.rstrip('/'))
    if m1 and m2:
        return m1.group(1) != m2.group(1)
    q1, q2 = parse_qs(u1.query), parse_qs(u2.query)
    shared = [k for k in ('__biz', 'mid', 'sn', 'idx') if k in q1 and k in q2]
    return any(q1[k] != q2[k] for k in shared)


def prepare_one(index, url, work, vault, args):
    item = {'index': f'{index:02d}', 'input_url': url}
    existing = find_existing_note(vault, [url])
    if existing:
        return dict(item, status='existing', existing_path=existing)
    folder = work / f'item-{index:02d}'
    folder.mkdir(parents=True, exist_ok=True)
    html = folder / 'article.html'
    item.update(item_dir=str(folder), body_path=str(folder / 'body.md'))
    explicit_src = (
        args.html.expanduser().resolve() if getattr(args, 'html', None)
        else ((args.html_dir / folder.name / 'article.html').resolve() if args.html_dir and (args.html_dir / folder.name / 'article.html').is_file() else None)
    )
    if explicit_src is not None:
        if not explicit_src.is_file() or not explicit_src.stat().st_size:
            raise FileNotFoundError(f'explicit HTML missing or empty: {explicit_src}')
        if explicit_src != html.resolve():
            shutil.copy2(explicit_src, html)
    rejected = folder / 'rejected.html'
    if html.exists():
        data = extract(html.read_text(encoding='utf-8', errors='replace'))
        mismatch = _weixin_url_mismatch(url, data.get('canonical_url', ''))
        if mismatch or not data['is_article']:
            html.replace(rejected)
            if explicit_src is not None:
                if mismatch:
                    return dict(item, status='needs_chrome', canonical_url=data.get('canonical_url', ''),
                                error='传入 HTML 的页面文章链接与目标链接不匹配，请确认保存的是同一篇文章',
                                risk_flags=['html_url_mismatch'])
                return dict(item, status='needs_chrome', blocked_markers=data.get('blocked_markers', []),
                            error='页面受阻或正文不完整，请重新取得同篇完整 HTML',
                            risk_flags=data['reasons'])
    if not html.exists():
        kind, error = fetch_html(url, html, args.timeout)
        if kind:
            return dict(item, status='needs_chrome', fetch_error_kind=kind,
                        fetch_error=error, risk_flags=['fetch_failed', kind])
        data = extract(html.read_text(encoding='utf-8', errors='replace'))
        if _weixin_url_mismatch(url, data.get('canonical_url', '')):
            html.replace(rejected)
            return dict(item, status='needs_chrome', canonical_url=data.get('canonical_url', ''),
                        error='抓取结果链接与目标文章不匹配', risk_flags=['html_url_mismatch'])
    valid = data.pop('is_article')
    flags = data.pop('reasons')
    (folder / 'body.md').write_text(data.pop('body') + '\n', encoding='utf-8')
    if not valid:
        html.replace(rejected)
    else:
        flags += [f'missing_{key}' for key in ('account', 'author', 'published_at') if not data[key]]
    canonical = data['canonical_url'] or url
    existing = find_existing_note(vault, [canonical]) if valid and canonical != url else ''
    data.update(source_title=data.pop('title'), canonical_url=canonical)
    return dict(item, **data, status='existing' if existing else 'ready' if valid else 'needs_chrome',
                existing_path=existing, risk_flags=flags)


def prepare_command(args):
    urls = gather_urls(args.urls, args.url_file)
    if getattr(args, 'html', None) and len(urls) != 1:
        raise ValueError('--html only applies to a single URL; use --html-dir or item-XX/article.html for batches')
    directory = args.output_dir.resolve()
    work = args.work_dir.resolve() if args.work_dir else Path(tempfile.mkdtemp(prefix='weixin-mp-collect.'))
    work.mkdir(parents=True, exist_ok=True)
    manifest_path = work / 'manifest.json'
    if manifest_path.exists():
        old = load_json(manifest_path)
        vault = Path(old['vault_root'])
        if (old['input_urls'] != urls or args.vault_root and args.vault_root.resolve() != vault
                or Path(old.get('output_dir', directory)) != directory):
            raise ValueError('workdir belongs to different URLs, directory or search scope')
    else:
        vault = (args.vault_root or directory).resolve()
    manifest = {'schema_version': 3, 'vault_root': str(vault), 'output_dir': str(directory),
                'input_urls': urls, 'items': []}
    write_json(manifest_path, manifest)
    emit('prepare', status='started', workdir=str(work), total=len(urls))
    first = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(args.workers, len(urls)))) as pool:
        futures = []
        for i, url in enumerate(urls, 1):
            if url in first:
                manifest['items'].append(dict(index=f'{i:02d}', input_url=url, status='duplicate', duplicate_of=first[url]))
            else:
                first[url] = f'{i:02d}'
                futures.append(pool.submit(prepare_one, i, url, work, vault, args))
        for future in concurrent.futures.as_completed(futures):
            manifest['items'].append(future.result())
    manifest['items'].sort(key=lambda item: int(item['index']))
    canonical = {}
    for item in manifest['items']:
        if item['status'] in ('ready', 'existing'):
            link = item.get('canonical_url') or item['input_url']
            try:
                key = work_identity(link)
            except ValueError:
                key = link
            original = canonical.setdefault(key, item['index'])
            first[item['input_url']] = original
            if original != item['index']:
                item.update(status='duplicate', duplicate_of=original)
        elif item['status'] == 'duplicate':
            item['duplicate_of'] = first[item['input_url']]
    manifest['status'] = 'prepared'
    write_json(manifest_path, manifest)
    blocked = sum(item['status'] == 'needs_chrome' for item in manifest['items'])
    emit('prepare', status='partial' if blocked else 'complete', blocked=blocked,
         duplicates=sum(i['status'] == 'duplicate' for i in manifest['items']), manifest=str(manifest_path))
    return 2 if blocked else 0


def note_text(item, decision):
    if item.get('content_container_closed') is False or (item.get('status') == 'ready' and not item.get('content_container_closed')):
        raise ValueError('正文容器未闭合，请重新取得同篇完整 HTML 并 prepare')
    body = canonical_body(Path(item['body_path']).read_text(encoding='utf-8'))
    if body_metrics(body)['sha256'] != item['body_sha256']:
        raise ValueError(f"item-{item['index']}: prepared body changed")
    tags = decision.get('tags', [])
    if not isinstance(tags, list) or not 1 <= len(tags) <= 2 or not all(
        isinstance(t, str) and t.strip() for t in tags
    ):
        raise ValueError('tags must contain 1-2 nonempty strings')
    header = ['---', f"发布日期: {item.get('published_at', '')}",
              '平台: 微信公众号',
              f"原文链接: {json.dumps(item.get('canonical_url') or item['input_url'], ensure_ascii=False)}",
              f"作者: {json.dumps(item.get('account', ''), ensure_ascii=False)}",
              '点赞数:', '内容类型: 图文', '标签:',
              *(f'  - {json.dumps(t.strip(), ensure_ascii=False)}' for t in tags), '---']
    return '\n'.join(header) + '\n\n' + body + '\n'


def validate_saved(item, expected):
    saved = Path(item['output_path']).read_text(encoding='utf-8')
    if saved != expected:
        raise ValueError(f"item-{item['index']}: saved note differs from prepared text/fields")
    item['validation'] = {'status': 'passed',
                          'body_sha256': body_metrics(saved.split('---', 2)[2])['sha256']}


def finish_command(args):
    manifest_path = args.manifest.resolve()
    manifest = load_json(manifest_path)
    vault = Path(manifest['vault_root'])
    if args.vault_root and args.vault_root.resolve() != vault:
        raise ValueError('finish Vault differs from prepared Vault')
    directory = Path(manifest['output_dir'])
    intake_date = datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d')
    decisions = {str(d['index']).zfill(2): d for d in load_json(args.decisions)['items']}
    plans, reserved = [], set()
    duplicates = {i['index']: i['duplicate_of'] for i in manifest['items'] if i['status'] == 'duplicate'}

    def reserve(path):
        name = unicodedata.normalize('NFC', path.name).casefold()
        if name in reserved:
            return False
        reserved.add(name)
        return True

    # Reserve confirmed names, then unfinished writes, then fresh plans (regardless of input order).
    pending = []
    for item in manifest['items']:
        status = item['status']
        if status == 'existing':
            existing = Path(item['existing_path'])
            if not existing.is_file():
                raise FileNotFoundError(existing)
            if existing.parent == directory:
                reserve(existing)
        elif status == 'written' and item.get('validation', {}).get('status') != 'pending':
            validate_saved(item, note_text(item, item))
            reserve(Path(item['output_path']))
        elif status in ('ready', 'written'):
            if item.get('cleaning_version') != CLEANING_VERSION:
                html = Path(item['body_path']).with_name('article.html')
                old = extract(html.read_text(encoding='utf-8', errors='replace')) if html.is_file() else {}
                if (not old.get('is_article') or old['body_sha256'] != item['body_sha256']
                        or _weixin_url_mismatch(item['input_url'], old['canonical_url'])):
                    item.update(status='needs_chrome', risk_flags=['recheck_html'])
                    continue
                item.update(cleaning_version=CLEANING_VERSION, content_container_closed=True)
            pending.append(item)
    for item in sorted(pending, key=lambda i: (not i.get('output_path'), i['status'] != 'written')):
        written = item['status'] == 'written'
        decision = item if written or item.get('output_path') and item.get('tags') else decisions[item['index']]
        item['intake_date'] = item.get('intake_date') or intake_date
        expected = note_text(item, decision)
        if item.get('output_path'):
            path = Path(item['output_path'])
            if path.parent != directory or path.suffix != '.md' or path.is_symlink():
                raise ValueError('登记的输出路径不属于本次交付目录')
            if reserve(path):
                create = not written and not path.exists()
                if not create:
                    validate_saved(item, expected)
                plans.append((item, path, decision, expected, create))
                continue
            # Older manifests may claim a name already owned by a confirmed article.
            if not written:
                raise ValueError('已登记的输出路径冲突，请核对原件')
        filename_date = item.get('published_at') or item['intake_date']
        name = f"{filename_date[2:].replace('-', '.')}-{item['source_title']}"
        name = name.translate(str.maketrans(':*?"<>|\\/', '：＊？＂＜＞｜＼／'))
        name = re.sub(r'[\x00-\x1f]', '_', name).rstrip(' .') + '.md'
        base = path = directory / name
        suffix = 2
        while not reserve(path):
            path = base.with_name(f'{base.stem}-{suffix}.md')
            suffix += 1
        create = not path.exists()
        if not create:
            # A prior exclusive write may have finished just before interruption.
            if path.is_symlink() or not path.is_file():
                raise FileExistsError(path)
            validate_saved(dict(item, output_path=str(path)), expected)
        item.update(status='ready', output_path=str(path), tags=decision['tags'])
        plans.append((item, path, decision, expected, create))
    if plans:
        write_json(manifest_path, manifest)  # Persist every name before the first exclusive create.
    written = 0
    for item, path, decision, expected, create in plans:
        if create:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('x', encoding='utf-8') as output:
                output.write(expected)
            written += 1
        item.update(status='written', output_path=str(path), output_stem=path.stem,
                    tags=decision['tags'], validation={'status': 'pending'})
        write_json(manifest_path, manifest)
        validate_saved(item, expected)
        write_json(manifest_path, manifest)
    paths = [Path(i['existing_path'] if i['status'] == 'existing' else i['output_path'])
             for i in manifest['items'] if i['status'] in {'existing', 'written'}]
    destinations = sorted({str(path.parent) for path in paths})
    feedback = args.feedback_out or manifest_path.parent / 'feedback.md'
    links = [f'[{path.stem}]({quote(str(path), safe="/" )})' for path in paths]
    links.extend(f'第 {i} 项与第 {first} 项重复' for i, first in duplicates.items())
    warnings = [f"《{i['source_title']}》未取得原始发布日期，文件名使用录入日期 "
                f"{i['intake_date']}（Asia/Shanghai）；发布日期属性留空。"
                for i in manifest['items'] if i['status'] == 'written' and not i.get('published_at')]
    feedback.write_text('文件位置：\n' + '\n'.join(f'- `{p}`' for p in destinations)
                        + '\n\n' + '\n\n'.join(links + warnings) + '\n', encoding='utf-8')
    blocked = len(manifest['items']) - len(paths) - len(duplicates)
    manifest.update(status='partial' if blocked else 'complete', feedback=str(feedback), destinations=destinations)
    write_json(manifest_path, manifest)
    emit('finish', status=manifest['status'], blocked=blocked, written=written, existing=len(paths)-written, duplicates=duplicates,
         manifest=str(manifest_path), feedback=str(feedback))
    return 2 if blocked else 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    prepare = sub.add_parser('prepare')
    prepare.add_argument('urls', nargs='*')
    prepare.add_argument('--url-file', type=Path)
    prepare.add_argument('--work-dir', type=Path)
    prepare.add_argument('--html', type=Path)
    prepare.add_argument('--html-dir', type=Path)
    prepare.add_argument('--output-dir', type=Path, required=True)
    prepare.add_argument('--vault-root', type=Path)
    prepare.add_argument('--workers', type=int, default=8)
    prepare.add_argument('--timeout', type=int, default=60)
    prepare.set_defaults(func=prepare_command)
    finish = sub.add_parser('finish')
    finish.add_argument('--manifest', type=Path, required=True)
    finish.add_argument('--decisions', type=Path, required=True)
    finish.add_argument('--vault-root', type=Path)
    finish.add_argument('--feedback-out', type=Path)
    finish.set_defaults(func=finish_command)
    return parser


def main():
    args = build_parser().parse_args()
    try:
        return args.func(args)
    except Exception as error:
        emit(args.command, status='failed', error=str(error))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
