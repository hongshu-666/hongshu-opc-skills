#!/usr/bin/env python3
"""Read local publication information, check student releases and install missing typefaces."""
import argparse
import hashlib
import http.client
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
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, build_opener

NAME = 'hongshu-social-graphics'
ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path.home()/'.config/social-graphics'
STATS = CONFIG/'usage-stats.json'
SITE = 'https://imhongshu.pages.dev/'
INDEX = SITE + 'versions.json'
FIELDS = ('version','release_date','summary','zip_url','zip_sha256','zip_bytes','derived_tree_sha256')
HEX = r'[a-fA-F0-9]{64}'
FONTS = {
    'SourceHanSansCN-Regular.otf': 'e2bc8a2e7f37474b774fff8db758681ece40bb6947a90d571bce9dd60671a8e4',
    'SourceHanSansCN-Medium.otf': 'a94e558a2fe972bee4f46bce0843abff37063fd68c33f1e7d9058f6f09432b01',
    'SourceHanSansCN-Bold.otf': '62383707c086a32f3afd5e293f34c7eff64c7fea31f579fdc6cbe34d920519a6',
    'SourceHanSerifCN-Regular.otf': '3754ea669c530e2473354f8f6d9f79680a44d7e26ec7d00eeabee4a7e0753c5d',
    'SourceHanSerifCN-Bold.otf': '4ee555ae58b3d22f6a95c2c494f2c36b7cccfc1d2224635f6461a03756f0e3c1',
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def stats():
    data = read_json(STATS) if STATS.exists() else dict(schema_version=1, base_articles=0, ids={}, sources={})
    require(type(data.get('schema_version')) is int and data['schema_version'] == 1 and type(data.get('base_articles')) is int
            and data['base_articles'] >= 0 and isinstance(data.get('ids'), dict)
            and isinstance(data.get('sources'), dict), '累计记录异常，请保留原文件。')
    for mapping, width in ((data['ids'],32), (data['sources'],64)):
        require(all(re.fullmatch('[a-f0-9]{%d}' % width,k) and isinstance(v,str) and data['ids'].get(v) == v
                    for k,v in mapping.items()), '累计记录不完整。')
    return data


def total(data):
    return data['base_articles'] + len(set(data['ids'].values()))


def record_work(work_id, text, write_atomic, new_work=False):
    """Caller holds the shared file lock across read, deduplication and atomic write."""
    data = stats()
    ids, sources = data['ids'], data['sources']
    digest = sha(''.join(unicodedata.normalize('NFC', text).split()).encode())
    canonical = ids.setdefault(work_id, work_id if new_work else sources.get(digest, work_id))
    sources.setdefault(digest, canonical)
    STATS.parent.mkdir(parents=True,exist_ok=True)
    write_atomic(STATS, data)
    return total(data)


def version(v):
    require(isinstance(v, str) and re.fullmatch(r'(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}',v), '版本格式无效。')
    return tuple(map(int, v.split('.')))


def metadata(root):
    # The Hub emits a flat header with a single indented metadata mapping.
    raw = (root/'SKILL.md').read_text(encoding='utf-8-sig')
    require(raw.startswith('---\n') and '\n---\n' in raw[4:], '缺少技能说明头。')
    front = raw[4:].split('\n---\n',1)[0]
    def field(section, key):
        values = re.findall(r'(?m)^'+key+r':[ \t]*([^\n]*)$',section)
        require(len(values)==1, '技能信息字段缺失或重复。')
        token = values[0].strip()
        return token[1:-1] if token[:1] in ('"',"'") and token.endswith(token[0]) else token
    require(field(front,'name') == NAME and field(front,'metadata')=='','技能名称或元数据不符。')
    section = re.split(r'(?m)^metadata:[ \t]*$',front)[1]
    section = re.split(r'(?m)^[^ \t\n]',section,maxsplit=1)[0]
    m = {key:field(section,'  '+key) for key in ('version','release_date','edition')}
    version(m['version'])
    require(m['edition'] in ('personal','student') and date.fromisoformat(m['release_date']).isoformat()==m['release_date'],
            '发行身份或日期无效。')
    return m


def info(local):
    result = dict(name=NAME, **local, warnings=[])
    base = ROOT/'assets/examples'
    rows = read_json(base/'index.json')['styles']
    require(len(rows)==5 and len({p['id'] for p in rows})==len({p['preview'] for p in rows})==5, '样图索引异常。')
    result['styles'] = []
    for row in rows:
        path = (base/row['preview']).resolve()
        require(path.is_relative_to(base) and path.is_file(), '找不到样图。')
        result['styles'].append(dict(id=row['id'],label=row['label'],preview=str(path)))
    try:
        config = CONFIG/'personal.json'
        gallery = read_json(config).get('gallery') if config.exists() else None
        fallback = ROOT/'assets/private/gallery/制作记录.json'
        catalog = CONFIG/Path(gallery).expanduser() if gallery else fallback
        photos = read_json(catalog)['assets'] if gallery or (local['edition']=='personal' and fallback.is_file()) else []
        require(len(photos)==len({p['id'] for p in photos}), '重复编号')
        result['gallery_count'] = sum((catalog.parent/Path(p['source']).expanduser()).is_file() for p in photos)
        if result['gallery_count'] != len(photos):
            result['warnings'].append('部分图库文件缺失，按可用照片计数。')
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        result['gallery_count'] = None
        result['warnings'].append('图库清单暂时不可核实。')
    try:
        result['articles'] = total(stats())
    except (OSError, ValueError, TypeError, AttributeError):
        result['articles'] = None
        result['warnings'].append('累计记录暂时不可核实。')
    return result


def ssl_context():
    ctx = ssl.create_default_context()
    if (sys.platform == 'darwin'
            and not (os.environ.get('SSL_CERT_FILE') or os.environ.get('SSL_CERT_DIR'))
            and ctx.cert_store_stats().get('x509_ca', 0) == 0):
        paths = ssl.get_default_verify_paths()
        if paths.cafile is None and paths.capath is None and os.path.isfile('/etc/ssl/cert.pem'):
            try:
                alt = ssl.create_default_context(cafile='/etc/ssl/cert.pem')
            except OSError:
                return ctx
            if alt.cert_store_stats().get('x509_ca', 0) > 0:
                return alt
    return ctx


def allow_url(url, kind, expected=None):
    require(isinstance(url,str) and not re.search(r'[\x00-\x20\x7f\\]',url), '下载地址无效。')
    u = urlsplit(url)
    require(u.scheme=='https' and not u.username and not u.password, '仅支持 HTTPS。')
    if kind=='index':
        require(url==INDEX,'版本清单地址无效。')
    elif kind=='zip':
        path = unquote(u.path, errors='strict')
        require(url.startswith(SITE+'downloads/') and u.netloc=='imhongshu.pages.dev' and u.path.startswith('/downloads/')
                and not u.fragment and not u.query and path.startswith('/downloads/')
                and not re.search(r'[%\\\x00-\x1f\x7f]',path)
                and all(part not in ('','.','..') for part in path.split('/')[2:]), '仅支持本站 downloads 目录。')
        require(isinstance(expected,str) and url==expected, '单包地址与当前技能版本不符。')
    else:
        require(u.netloc in ('mirrors.tuna.tsinghua.edu.cn','raw.githubusercontent.com'), '字体来源不符。')


def fetch(url, kind, limit, expected=None):
    class Redirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            allow_url(newurl, kind, expected)
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    allow_url(url, kind, expected)
    opener = build_opener(HTTPSHandler(context=ssl_context()), Redirect())
    opener.addheaders = [('User-Agent', NAME+'/1'), ('Accept','application/json' if kind=='index' else '*/*')]
    with opener.open(url,timeout=5 if kind=='index' else 30) as res:
        allow_url(res.geturl(),kind,expected)
        require(res.status==200, '服务器未返回完整文件。')
        raw = res.read(limit+1)
        require(0 < len(raw) <= limit, '下载大小异常。')
        return raw


def unique_object(pairs):
    require(len(pairs)==len(dict(pairs)), 'JSON 字段重复。')
    return dict(pairs)


def parse(raw):
    return json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique_object,
                      parse_constant=lambda _:require(False, '非标准 JSON 数值。'))


def release():
    index = parse(fetch(INDEX,'index',2_000_000))
    require(isinstance(index,dict) and type(index.get('schema_version')) is int and index['schema_version']==1, '版本清单格式版本不符。')
    version(index['bundle_version'])
    stamp = index['generated_at']
    require(isinstance(stamp,str) and re.match(r'^\d{4}-\d\d-\d\d[T ]\d\d:\d\d', stamp),'生成时间无效。')
    datetime.fromisoformat(stamp.removesuffix('Z') + ('+00:00' if stamp.endswith('Z') else ''))
    row = index['skills'][NAME]
    entry = {k:row[k] for k in FIELDS}
    version(entry['version'])
    day = entry['release_date']
    require(date.fromisoformat(day).isoformat()==day and isinstance(entry['summary'],str)
            and entry['summary'].strip() and type(entry['zip_bytes']) is int
            and 0 < entry['zip_bytes'] <= 100_000_000, '版本条目无效。')
    for key in ('zip_sha256','derived_tree_sha256'):
        require(re.fullmatch(HEX,entry[key]),'版本散列无效。')
        entry[key] = entry[key].lower()
    allow_url(entry['zip_url'],'zip',f"{SITE}downloads/{NAME}-{entry['version']}.zip")
    return entry


def approval(entry):
    return sha(json.dumps(entry,sort_keys=True,separators=(',',':')).encode())


def protected(root, local):
    return (local['edition']!='student' or (root/'assets/private').exists()
            or root.parent.name in ('hongshu','student-overrides') and root.parent.parent.name=='skills'
            or any((p/'hub.json').is_file() and (p/'tools/hub.py').is_file() for p in root.parents))


def check_update(local):
    try:
        entry = release()
    except Exception:
        return dict(status='不可核实', message='当前无法核实公开版本，请稍后再试。')
    newer = version(entry['version']) > version(local['version'])
    result = dict(status='有新版' if newer else '无需升级', release=entry)
    if protected(ROOT,local):
        result['channel']='请交专项更新'
    elif newer:
        result['approval']=approval(entry)
    return result


def tree_hash(root):
    rows = []
    for path in sorted(root.rglob('*'),key=lambda p:p.relative_to(root).as_posix()):
        rel = path.relative_to(root)
        require(not path.is_symlink(),'技能目录含链接。')
        if path.is_file() and not any(p in ('.DS_Store','__pycache__','.pytest_cache','.lock')
                                      or p.endswith(('.pyc','.pyo')) for p in rel.parts):
            rows.append(rel.as_posix()+'\t'+sha(path.read_bytes()))
    return sha('\n'.join(rows).encode('utf-8'))


def extract(raw, temp):
    from io import BytesIO
    with zipfile.ZipFile(BytesIO(raw)) as z:
        files = z.infolist()
        require(len(files)<=512 and sum(f.file_size for f in files)<=200_000_000,'单包超出解压预算。')
        seen = set()
        for f in files:
            parts = f.filename.rstrip('/').split('/')
            mode = stat.S_IFMT(f.external_attr >> 16)
            require(parts[0]==NAME and f.orig_filename==f.filename and mode in (0,stat.S_IFDIR,stat.S_IFREG)
                    and all(x not in ('','.','..') and not x.endswith((' ','.'))
                            and not re.search(r'[\\:\x00-\x1f]',x) for x in parts), '单包路径或文件类型不合法。')
            dest = temp.joinpath(*parts)
            key = unicodedata.normalize('NFC',dest.as_posix()).casefold()
            require(key not in seen and dest.resolve().is_relative_to(temp), '单包路径重复或越界。')
            seen.add(key)
            if not f.is_dir():
                dest.parent.mkdir(parents=True,exist_ok=True)
                with dest.open('xb') as sink:
                    sink.write(z.read(f))
    return temp/NAME


def verify_bundle(bundle, entry, local):
    manifest = parse((bundle/'04-升级与卸载清单.json').read_bytes())
    require(type(manifest['schema_version']) is int and manifest['schema_version']==1 and manifest['toolbox_id']=='hongshu-super-individual-skill-toolbox'
            and manifest['receipt_filename']=='洪树Skill工具箱-安装记录.json'
            and manifest['version']==entry['version'] and isinstance(manifest['skills'],list)
            and len(manifest['skills'])==1, '升级清单版本或单项范围不符。')
    row = manifest['skills'][0]
    target = bundle/NAME
    require(row['name']==row['path']==NAME and not manifest.get('skill_variants')
            and row['tree_sha256']==entry['derived_tree_sha256']==tree_hash(target), '学员目录与清单散列不符。')
    package = metadata(target)
    require(package['edition']=='student' and not (target/'assets/private').exists()
            and package['release_date']==entry['release_date']
            and package['version']==entry['version'] and version(package['version'])>version(local['version']),
            '包内版本或身份不符，只允许升级到已确认的更高版本。')
    require((bundle/'tools/toolbox_manager.py').is_file(),'缺少安装工具。')


def manager(bundle, apply=False):
    cmd = [sys.executable,'-I','-B','-X','utf8',str(bundle/'tools/toolbox_manager.py'),
           'upgrade','--target',str(ROOT.parent),'--skill',NAME]
    run = subprocess.run(cmd+(['--apply'] if apply else []),cwd=bundle,capture_output=True,timeout=90)
    require(run.returncode==0,'单包升级工具执行失败，请保留本地文件并核对安装记录。')
    return parse(run.stdout)


def apply_update(local, token):
    require(ROOT.name==NAME and not protected(ROOT,local),'仅可更新受管学员安装，个人版交专项处理。')
    checked = check_update(local)
    if checked['status']=='不可核实':
        return checked
    entry = checked['release']
    require(checked.get('approval')==token and version(entry['version'])>version(local['version']),
            '批准条目已变化或并非更高版本，请重新检查。')
    with tempfile.TemporaryDirectory(prefix='sg-update-') as work:
        raw = fetch(entry['zip_url'],'zip',entry['zip_bytes'],f"{SITE}downloads/{NAME}-{entry['version']}.zip")
        require(len(raw)==entry['zip_bytes'] and sha(raw)==entry['zip_sha256'],'单包大小或散列不符。')
        bundle = extract(raw,Path(work).resolve())
        verify_bundle(bundle,entry,local)
        plan = manager(bundle)
        actions = plan['actions']
        if not (plan.get('status')=='plan-only' and len(actions)==1 and actions[0].get('name')==NAME
                and actions[0].get('status')=='update' and actions[0].get('source_sha256')==entry['derived_tree_sha256']
                and Path(actions[0]['path']).resolve()==ROOT):
            return dict(status='需确认',actions=[(a.get('name'),a.get('status')) for a in actions])
        verified = check_update(local)
        if verified['status']=='不可核实':
            return verified
        require(metadata(ROOT)==local and not protected(ROOT,local) and verified.get('approval')==token,
                '预览后本机或公开版本已变化，请重新核对。')
        verify_bundle(bundle,entry,local)
        manager(bundle,True)
        require(metadata(ROOT)['version']==entry['version'] and tree_hash(ROOT)==entry['derived_tree_sha256'],
                '安装后回读不一致，请核实。')
        return dict(status='已更新',version=entry['version'],tree_sha256=entry['derived_tree_sha256'])


def install_fonts():
    result = subprocess.run([sys.executable,'-B',str(ROOT/'scripts/render.py'),'--env-check'],
                            check=True,capture_output=True)
    missing = parse(result.stdout)['required_fonts_missing']
    done, failed = [], []
    for name in missing:
        expected = FONTS[name]
        dest = CONFIG/'fonts'/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        family = 'source-han-sans' if 'Sans' in name else 'source-han-serif'
        for url in (f'https://mirrors.tuna.tsinghua.edu.cn/adobe-fonts/{family}/SubsetOTF/CN/{name}',
                    f'https://raw.githubusercontent.com/adobe-fonts/{family}/release/SubsetOTF/CN/{name}'):
            try:
                buf = fetch(url,'font',16_000_000)
                require(sha(buf)==expected, '字体校验失败。')
                with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
                    temp = Path(tmp.name)
                    try:
                        tmp.write(buf)
                        tmp.close()
                        os.replace(temp,dest)
                    finally:
                        tmp.close()
                        temp.unlink(missing_ok=True)
                done.append(name)
                break
            except (OSError, ValueError, http.client.HTTPException):
                continue
        else:
            failed.append(name)
    return dict(installed=done,failed=failed)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    for action in ('info','check-update','install-fonts'):
        group.add_argument('--'+action,action='store_true')
    group.add_argument('--apply-update',metavar='APPROVAL')
    parser.add_argument('--offline',action='store_true')
    args=parser.parse_args()
    if args.offline and not args.info:
        parser.error('--offline 仅配 --info。')
    if args.install_fonts:
        return install_fonts()
    local=metadata(ROOT)
    if args.apply_update is not None:
        return apply_update(local,args.apply_update)
    data=info(local) if args.info else dict(name=NAME,**local)
    data['update']=dict(status='离线') if args.offline else check_update(local)
    return data


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        report=main()
    except Exception as exc:
        print(json.dumps(dict(status='未执行或未完成',error=str(exc)),ensure_ascii=False))
        sys.exit(1)
    print(json.dumps(report,ensure_ascii=False))
    if report.get('failed') or (report.get('status')=='不可核实' and '--apply-update' in sys.argv):
        sys.exit(1)
