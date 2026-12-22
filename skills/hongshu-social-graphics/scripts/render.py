#!/usr/bin/env python3
"""Render social graphics."""
import argparse
from copy import copy
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
import math
import os
import random
import re
import shutil
import sys
import tempfile
import unicodedata
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps, features
    PIL_OK = True
    RAQM = features.check('raqm')
except ImportError:
    Image = ImageChops = ImageDraw = ImageFilter = ImageFont = ImageOps = features = None
    PIL_OK = False
    RAQM = False

W, H = 2160, 2880
ROOT = Path(__file__).resolve().parent.parent
USER_FONTS = Path('~/.config/social-graphics/fonts').expanduser()
CLOSING, OPENING = '，。；：！？、）】》”’〉〕］｝,.!?;:%', '（【《“‘〈〔［｛('
WIN_FONTS = Path(os.environ.get('WINDIR', 'C:/Windows'))/'Fonts'
LINUX_FONT_DIRS = ('/usr/share/fonts', '/usr/local/share/fonts', '~/.local/share/fonts', '~/.fonts')


def find_font(candidates, globs=()):
    for item in candidates:
        p, idx = item if isinstance(item, tuple) else (item, 0)
        if p and Path(p).is_file():
            return str(p), idx
    for root, pattern, idx in globs:
        base = Path(root).expanduser()
        if base.is_dir():
            hit = next(iter(sorted(base.rglob(pattern))), None)
            if hit and hit.is_file():
                return str(hit), idx
    return None, 0


def discover_fonts(win_fonts=WIN_FONTS, linux_dirs=LINUX_FONT_DIRS, mac_root=Path('/System/Library'),
                   user_fonts=USER_FONTS):
    mac_pf = find_font([(mac_root/'Fonts/PingFang.ttc', 0)], [(mac_root/'AssetsV2', 'PingFang.ttc', 0)])[0]
    supp = mac_root/'Fonts/Supplemental'
    songti = supp/'Songti.ttc'
    specs = (
        ('sans_reg', [(mac_pf, 3), (user_fonts/'SourceHanSansCN-Regular.otf', 0), (user_fonts/'SourceHanSansSC-Regular.otf', 0),
                      (win_fonts/'msyh.ttc', 0), (win_fonts/'msyh.ttf', 0), (win_fonts/'simhei.ttf', 0)],
         (('NotoSansCJK-Regular.ttc', 2), ('NotoSansCJKsc-Regular.otf', 0), ('SourceHanSansSC-Regular*.otf', 0),
          ('SourceHanSansCN-Regular*.otf', 0), ('wqy-microhei.ttc', 0), ('wqy-zenhei.ttc', 0))),
        ('sans_med', [(mac_pf, 7), (user_fonts/'SourceHanSansCN-Medium.otf', 0), (user_fonts/'SourceHanSansSC-Medium.otf', 0),
                      (win_fonts/'msyh.ttc', 0), (win_fonts/'msyh.ttf', 0)], ()),
        ('sans_bold', [(mac_pf, 11), (user_fonts/'SourceHanSansCN-Bold.otf', 0), (user_fonts/'SourceHanSansSC-Bold.otf', 0),
                       (user_fonts/'SourceHanSansSC-Heavy.otf', 0), (win_fonts/'msyhbd.ttc', 0), (win_fonts/'msyhbd.ttf', 0),
                       (win_fonts/'simhei.ttf', 0)],
         (('NotoSansCJK-Bold.ttc', 2), ('NotoSansCJKsc-Bold.otf', 0), ('SourceHanSansSC-Heavy*.otf', 0),
          ('SourceHanSansSC-Bold*.otf', 0), ('SourceHanSansCN-Bold*.otf', 0), ('wqy-microhei.ttc', 0), ('wqy-zenhei.ttc', 0))),
        ('serif_reg', [(songti, 6), (user_fonts/'SourceHanSerifCN-Regular.otf', 0), (user_fonts/'SourceHanSerifSC-Regular.otf', 0),
                       (win_fonts/'simsun.ttc', 0), (win_fonts/'simsun.ttf', 0)],
         (('NotoSerifCJK-Regular.ttc', 2), ('NotoSerifCJKsc-Regular.otf', 0),
          ('SourceHanSerifSC-Regular*.otf', 0), ('SourceHanSerifCN-Regular*.otf', 0))),
        ('serif_bold', [(songti, 1), (user_fonts/'SourceHanSerifCN-Bold.otf', 0), (user_fonts/'SourceHanSerifSC-Bold.otf', 0),
                        (win_fonts/'stzhongs.ttf', 0)],
         (('NotoSerifCJK-Bold.ttc', 2), ('NotoSerifCJKsc-Bold.otf', 0),
          ('SourceHanSerifSC-Bold*.otf', 0), ('SourceHanSerifCN-Bold*.otf', 0))),
        ('italic_num', [(supp/'Times New Roman Italic.ttf', 0), (win_fonts/'timesi.ttf', 0), (win_fonts/'georgiai.ttf', 0)],
         (('LiberationSerif-Italic.ttf', 0), ('DejaVuSerif-Italic.ttf', 0), ('FreeSerifItalic.ttf', 0))),
        ('num_bold', [(mac_root/'Fonts/Avenir Next.ttc', 2), (mac_pf, 11), (win_fonts/'segoeuib.ttf', 0), (win_fonts/'arialbd.ttf', 0)], ()),
        ('latin_reg', [(supp/'Georgia.ttf', 0), (supp/'Times New Roman.ttf', 0), (supp/'Baskerville.ttc', 0),
                       (win_fonts/'georgia.ttf', 0), (win_fonts/'times.ttf', 0)],
         (('LiberationSerif-Regular.ttf', 0), ('DejaVuSerif.ttf', 0), ('FreeSerif.ttf', 0))),
    )
    out = {k: find_font(cands, [(d, pat, idx) for d in linux_dirs for pat, idx in globs]) for k, cands, globs in specs}
    if not out['sans_med'][0]:
        out['sans_med'] = out['sans_reg']
    if not out['serif_bold'][0] and out['serif_reg'][0]:
        out['serif_bold'] = out['sans_bold'] if out['sans_bold'][0] else out['serif_reg']
    out['serif_black'] = (str(songti), 0) if out['serif_reg'][0] == str(songti) else out['serif_bold']
    if not out['num_bold'][0]:
        out['num_bold'] = out['sans_bold']
    if not out['latin_reg'][0]:
        out['latin_reg'] = out['serif_reg']
    return out


SYS_FONTS = discover_fonts()

VALID_MODES = ('朋友圈', '字幕', '备忘录', '长文', '刊物')
FOLIO_COVER_STYLES = ('folio',)

MEMO_CHROME = dict(
    bar_h=320, bar_cy=164, cap_r=96, bar_margin=104, right_pill_w=456,
    icon_col='#1C1C1E', pill_edge='#E8E8ED',
    date_size=56, date_color='#9A9AA0', date_baseline=372,
    quote_bar_w=10, quote_bar_gap=32, quote_bar_col='#C7C7CC',
    sel_pad_outer=15, handle_stem_w=4, handle_ball_r=9,
    footer_text_y=2744, footer_size=40, page_num_size=36, footer_color='#AEAEB2',
    end_limit_y=2220, end_gap=128,
)

JOURNAL_STYLE = dict(
    header='#8C3B2B', header_ink='#FAF4EC', paper='#F6EFE7', ink='#1C1917',
    muted='#7C746B', accent='#8C3B2B', underline='#8C3B2B',
    dash='#524741', page_num='#9C9289', kicker='#7D3729',
    cover_bar_h=112, inner_bar_h=190, illo_top=1600,
    bi_margin_x=108, bi_gutter=76, bi_en_ratio=0.54,
    bi_cn_size=66, bi_cn_step=112, bi_en_size=53, bi_en_step=88,
    bi_group_gap=96, bi_top=420, bi_bottom=2660,
)
PROFILES = {
    '备忘录': dict(x=208, right=1952, size=78, heading_size=88, step=132,
                heading_step=124, gap=172, before=180, after=86, top=368, bottom=2510,
                title_size=232, title_top=490, title_ratio=1.28, title_after=148,
                paper='#FFFFFF', ink='#232326', title_ink='#111113',
                muted='#8E8E93', accent='#DFAC06', mark_fill='#FBF0CC',
                rule='#EBEBF0', follow=1),
    '刊物': dict(x=180, right=1980, size=70, heading_size=74, step=122,
                 heading_step=126, gap=78, before=110, after=76, top=410,
                 bottom=2620, ink=JOURNAL_STYLE['ink'], follow=2),
}
_JOURNAL_PAPER_CACHE = {}
_PAGE_LIMIT_WARN = '共 {n} 页，已超过小红书单篇 18 张上限，发布小红书建议精简或拆分。'
ARTICLE_LAYOUT_VERSION = 5
PAGINATION_REVISION = 3
ARTICLE_STYLE = dict(
    paper='#FAF7F2', ink='#1D1C1A', muted='#71675C', rule='#D8D0C5', accent='#C85A32',
    sand='#EFE4D4',
    x=166, right=1994, margin=166,
    header_baseline=176, header_size=40, rule_y=252, rule_width=2, rule_bottom=254,
    top=362, bottom=2720, bottom_margin=160,
    body_size=80, body_step=136, para_gap=68,
    heading_size=128, heading_step=176, heading_before=84, heading_after=54,
    dialogue_size=88, dialogue_step=142, narration_size=72, narration_step=111,
    narration_speech_gap=21, item_gap=57, dialogue_group_gap=68,
    dialogue_indent=68, dialogue_rule_x=166, dialogue_rule_width=8,
    dialogue_rule_radius=4, dialogue_rule_color='#BD8E71',
    figure_gap=100,
    mark_radius=7, mark_pad_x=7, mark_pad_top=3, mark_pad_bottom=4,
    page_warn_ratio=0.25,
)
ARTICLE_COVER = dict(
    max_size=256, size_floor=32, line_gap_ratio=0.26,
    accent_height=13, accent_width=144, accent_to_title=66,
    visual_bias_px=24, min_title_photo_gap=100,
    photo_box=(166, 1240, 1994, 2714),
    subtitle_size=54, subtitle_gap=40, subtitle_color='#71675C',
)


def canonical_mode(raw):
    text = str(raw).strip()
    if text == '图解':
        raise ValueError('「图解」版式已于 0.21.0 停用，请改选朋友圈、字幕、备忘录、长文或刊物。')
    if text not in VALID_MODES:
        raise ValueError('mode须为朋友圈/字幕/备忘录/长文/刊物；旧「图解」已停用。')
    return text


def author_meta(spec):
    author = str(spec.get('footer') or '').strip()
    if not author:
        raise ValueError('缺少署名footer，请在spec或~/.config/social-graphics/personal.json中配置。')
    name = author.lstrip('@').strip() or author
    return author, name, str(spec.get('channel_label') or f'{name} · 图文笔记').strip()


@contextmanager
def _supersample(im, x, y, w, h, scale=4):
    hi = Image.new('RGBA', (w*scale, h*scale), (0, 0, 0, 0))
    yield ImageDraw.Draw(hi)
    sm = hi.resize((w, h), Image.Resampling.LANCZOS)
    im.paste(sm, (x, y), sm)


def _check_single_para(text, message, strip_check=False):
    if not isinstance(text, str) or not (text.strip() if strip_check else text) or '\n' in text or '\r' in text:
        raise ValueError(message)


def _check_source_match(parts, sep, expected, message):
    if not parts or sep.join(parts) != expected:
        raise ValueError(message)


def _bi_geometry():
    j = JOURNAL_STYLE
    usable = W-j['bi_margin_x']*2-j['bi_gutter']
    en_w = round(usable*j['bi_en_ratio'])
    return j['bi_margin_x'], j['bi_margin_x']+en_w+j['bi_gutter'], en_w, usable-en_w


def _warn_page_limit(warnings, total):
    if total > 18:
        warnings.append(_PAGE_LIMIT_WARN.format(n=total))


def load_image(path, crop=None):
    if Path(path).suffix.lower() in ('.heic', '.heif'):
        try:
            from pillow_heif import register_heif_opener
        except ImportError as exc:
            raise ValueError('检测到HEIC照片，请安装照片读取插件（pillow-heif）后重试。') from exc
        register_heif_opener()
    with Image.open(path) as source:
        im = ImageOps.exif_transpose(source).convert('RGB')
    if crop:
        l, t, r, b = crop
        if not (0 <= l < r <= im.width and 0 <= t < b <= im.height):
            raise ValueError(f'裁框超出原图: {crop}, image={im.size}')
        im = im.crop(tuple(crop))
    return im


def fit_image(path, size, crop=None):
    return ImageOps.fit(load_image(path, crop), size, method=Image.Resampling.LANCZOS)


def semantic_lines(lines, message):
    if not 1 <= len(lines) <= 2 or any(not t or '\n' in t for t in lines):
        raise ValueError(message)


class TextWidthError(ValueError):
    def __init__(self, message, token=None):
        super().__init__(message)
        self.token = token


def wrapped_rows(text, limit, measure, strict=False, pattern=None):
    pattern = pattern or (r'\s*[A-Za-z0-9][A-Za-z0-9%/_.+\-]*\s*|.' if strict else r'[A-Za-z0-9][A-Za-z0-9%/_.+\-]*|.')
    rows, row = [], []
    for m in re.finditer(pattern, text):
        unit = (m.group(), m.start(), m.end())
        if row and measure(row[0][1], unit[2]) > limit:
            moved, reason = [], 'width'
            if unit[0].lstrip()[:1] in CLOSING and unit[0].lstrip():
                reason = 'kinsoku'
                moved.insert(0, row.pop())
                while strict and row and moved[0][0].lstrip()[:1] and moved[0][0].lstrip()[:1] in CLOSING:
                    moved.insert(0, row.pop())
            while row and row[-1][0].rstrip()[-1:] and row[-1][0].rstrip()[-1:] in OPENING:
                reason = 'kinsoku'
                moved.insert(0, row.pop())
            if not row:
                raise TextWidthError('版心容不下完整词组或标点禁则。' if strict else '字幕词组超宽，请调整断行。')
            rows.append((row[0][1], row[-1][2], reason))
            row = moved
        row.append(unit)
        if strict and measure(row[0][1], row[-1][2]) > limit:
            token = unit[0].strip() if measure(unit[1], unit[2]) > limit else None
            raise TextWidthError('单字或数值词组超过版心。', token)
    if row:
        rows.append((row[0][1], row[-1][2], 'paragraph_end'))
    return rows


def balanced_heading_rows(text, limit, measure):
    rows = wrapped_rows(text, limit, measure, strict=True)
    if len(rows) <= 1:
        return rows
    if '：' in text:
        pos = text.index('：') + 1
        if 0 < pos < len(text) and measure(0, pos) <= limit and measure(pos, len(text)) <= limit:
            return [(0, pos, 'heading_colon'), (pos, len(text), 'paragraph_end')]
    if len(rows) == 2 and (rows[-1][1] - rows[-1][0]) >= 6:
        return rows
    cands = [m.end() for m in re.finditer(r'[，、：]', text) if 3 <= m.end() <= len(text) - 4]
    for pos in sorted(cands, key=lambda k: abs(k - len(text) / 2)):
        if measure(0, pos) <= limit and measure(pos, len(text)) <= limit:
            return [(0, pos, 'heading_pause'), (pos, len(text), 'paragraph_end')]
    return rows


def explicit_rows(text, points, message):
    if (any(type(k) is not int or not 0 < k < len(text) for k in points)
            or points != sorted(set(points))):
        raise ValueError(message)
    bounds = [0]+points+[len(text)]
    return [(a, z, 'authorized_semantic_break' if z < len(text) else 'paragraph_end')
            for a, z in zip(bounds, bounds[1:])]


def _canvas(value):
    if (not isinstance(value, (tuple, list)) or len(value) != 2
            or any(type(v) is not int or v <= 0 for v in value) or value[0]*4 != value[1]*3):
        raise ValueError('画布须为正整数 3:4。')
    return tuple(value)


def _subtitle_input(spec, base, old):
    if old is not None:
        if old.get('mode') != '字幕':
            raise ValueError('字幕改版须提供原字幕记录。')
        if spec.get('source_text',old.get('source_text')) != old.get('source_text'):
            raise ValueError('改正文请用完整的新字幕输入，移除 reuse_record。')
        for k in ('source_text', 'image_text', 'paragraph_separator', 'publish_copy', 'publish_title', 'theme', 'title'):
            if k in old:
                spec.setdefault(k, old[k])
    if 'pages' not in spec and spec.get('face_keepout') and 'canvas' not in spec and old is None:
        raise ValueError('旧单页保护框须注明原 canvas 或传 reuse_record。')
    pixels = {tuple(row['pixels']) for row in (old or {}).get('result', {}).get('pages', [])}
    if len(pixels) > 1:
        raise ValueError('原字幕尺寸不统一。')
    prior = next(iter(pixels), (old or {}).get('canvas'))
    spec['canvas'] = list(_canvas(spec.get('canvas', prior or (W,H))))
    fields = ('background','gallery_request','user_selected_photo','background_crop','face_keepout','line_breaks')
    if 'pages' not in spec:
        if old and ('pages' in old or 'page_specs' in old):
            raise ValueError('连续字幕改版请提供完整 pages。')
        if old and 'gallery_request' not in spec and 'background' not in spec:
            for k in ('background_crop','face_keepout'):
                if k in old:
                    spec.setdefault(k,old[k])
        if old and 'line_breaks' in old and spec.get('image_text',spec['source_text'])==old.get('image_text',old['source_text']):
            spec.setdefault('line_breaks',old['line_breaks'])
        if old and 'gallery_request' not in spec and 'background' not in spec:
            for k in ('gallery_request','background','user_selected_photo'):
                if k in old:
                    spec[k] = old[k]
        parts = [spec]
    else:
        parts = spec['pages']
        if not isinstance(parts, list) or not parts or set(fields).intersection(spec):
            raise ValueError('连续字幕须提供非空 pages，图片与断行字段仅放页内。')
        for idx, p in enumerate(parts, 1):
            if not isinstance(p, dict) or set(p)-set(fields)-{'text','continue_previous'}:
                raise ValueError(f'字幕第{idx}页字段不合法。')
            if not isinstance(p.get('text'), str) or not p['text'].strip():
                raise ValueError(f'字幕第{idx}页正文为空。')
            if type(p.get('continue_previous',False)) is not bool or (idx == 1 and p.get('continue_previous')):
                raise ValueError('continue_previous 仅用于续接上一页。')
            if ('background' in p) == ('gallery_request' in p) or ('gallery_request' in p and p.get('user_selected_photo')):
                raise ValueError('每页仅选 background 或 gallery_request 之一。')
            if 'background' in p:
                p['background'] = resolved(base, p['background'])
                p['user_selected_photo'] = True
    for p in parts:
        if 'face_keepout' not in p:
            continue
        if old and not prior:
            raise ValueError('原字幕缺画布尺寸，请显式提供换算后的新输入。')
        w,h = _canvas(prior or spec['canvas'])
        boxes = p['face_keepout']
        if not isinstance(boxes,list):
            raise ValueError('face_keepout 须为矩形数组。')
        for j, box in enumerate(boxes):
            if (not isinstance(box,list) or len(box)!=4 or any(type(x) is not int for x in box)
                    or not (0 <= box[0] < box[2] <= w and 0 <= box[1] < box[3] <= h)):
                raise ValueError('face_keepout 超出原画布或非整数半开框。')
            width = spec['canvas'][0]
            boxes[j] = [(v*width+(w-1 if k>=2 else 0))//w for k,v in enumerate(box)]
    spec.pop('reuse_record',None)


def render_moments(spec):
    canvas = _canvas(spec.get('canvas', [W,H]))
    px = lambda v: round(canvas[0]*v/W)
    im = fit_image(spec['background'], canvas, spec.get('background_crop'))
    crop = load_image(spec['screenshot'], spec['crop'])
    cfg = spec.get('placement', {})
    if not isinstance(cfg,dict) or set(cfg)-{'x','y','width'}:
        raise ValueError('placement 仅支持 x、y、width。')
    x, width = cfg.get('x', px(176)), cfg.get('width', px(1760))
    if any(type(v) is not int for v in cfg.values()) or not 0 < width <= canvas[0]:
        raise ValueError('贴片位置须为整数，宽度须在画布内。')
    height = round(crop.height*width/crop.width)
    if width <= px(48) or height <= px(48):
        raise ValueError('贴片过小，请检查裁框或宽度。')
    if height > canvas[1]:
        raise ValueError(f'截图高度超出画布 {height-canvas[1]}px，请调整取景或改用连续字幕。')
    tile = crop.resize((width,height), Image.Resampling.LANCZOS)
    ink = tile.convert('L').point(lambda n: 255 if n < 235 else 0).getbbox()
    if not ink:
        raise ValueError('截图裁框为空白。')
    pad = max(0,px(18)-(height-ink[3]))
    tile = ImageOps.expand(tile,(0,0,0,pad),'white')
    height += pad
    radius, blur, dy = px(24), px(28), px(12)
    m = 3*blur+dy+2
    mask = Image.new('L', (4*width,4*height))
    ImageDraw.Draw(mask).rounded_rectangle((0,0,mask.width-1,mask.height-1),4*radius,fill=255)
    mask = mask.resize(tile.size, Image.Resampling.BOX)
    clipped = ImageChops.multiply(ImageOps.invert(mask),tile.convert('L').point(lambda v:255 if v<200 else 0))
    if clipped.getbbox():
        raise ValueError('微圆角会裁到截图内容，请在原截图四角多留白。')
    shadow = Image.new('L',(width+2*m,height+2*m))
    shadow.paste(mask,(m,m+dy))
    shadow = shadow.filter(ImageFilter.GaussianBlur(blur)).point(lambda v:round(v*46/255))
    l,t,r,b = shadow.getbbox()
    y = cfg.get('y', max(m-t,min(px(430), canvas[1]-px(199)-height)))
    bounds = (x+l-m,y+t-m,x+r-m,y+b-m)
    overflow = max(-bounds[0],-bounds[1],bounds[2]-canvas[0],bounds[3]-canvas[1])
    if overflow>0:
        raise ValueError(f'贴片或阴影越界 {overflow}px，请调整 placement。')
    im.paste('black',(x-m,y-m,x-m+shadow.width,y-m+shadow.height),shadow)
    im.paste(tile,(x,y),mask)
    core = (radius,0,width-radius,height)
    if ImageChops.difference(im.crop((x+radius,y,x+width-radius,y+height)),tile.crop(core)).getbbox():
        raise ValueError('截图贴片像素校验失败。')
    return im, dict(kind='content', placement=[x,y,width,height], shadow_bounds=bounds,
                    bottom_added_px=pad, screenshot_pixels_checked=True, text_check='visual')


def _short_pages(spec, mode):
    if mode == '朋友圈':
        if not str(spec.get('source_text') or '').strip() or not spec.get('crop'):
            raise ValueError('朋友圈请提供原文和截图裁框。')
        if 'pages' in spec:
            raise ValueError('朋友圈为单张，分节请用字幕。')
        yield render_moments(spec)
        return
    rendered = render_subtitle(spec)
    yield from (rendered if "pages" in spec else [rendered])


def render_subtitle(spec):
    pages = _subtitle_pages(spec)
    return pages if 'pages' in spec else next(pages)


def _subtitle_pages(spec):
    target = spec.get('image_text',spec['source_text'])
    parts = spec.get('pages') or [dict(spec,text=target)]
    sep = spec.get('paragraph_separator','\n\n')
    if not isinstance(sep,str) or not sep or not spec['source_text'].strip() or not target.strip():
        raise ValueError('字幕缺原文或分段符。')
    actual = ''.join(('' if not j or p.get('continue_previous') else sep)+p['text']
                     for j,p in enumerate(parts))
    if actual != target:
        raise ValueError('连续字幕与上图原文不一致，请核对缺字、重复、顺序和分段符。')
    for j,p in enumerate(parts,1):
        try:
            image, detail = _subtitle_page({**spec, **p, 'image_text':p['text']})
        except ValueError as e:
            raise ValueError(f'字幕第{j}页：{e}') from e
        detail.update(image_coverage_exact=True,source_coverage_exact=actual==spec['source_text'],
                      text_coverage_exact=actual==spec['source_text'])
        for k in ('gallery_id','gallery_request','background','background_crop','face_keepout'):
            if k in p:
                detail[k] = p[k]
        yield image, detail


def _subtitle_page(spec):
    canvas = _canvas(spec.get('canvas', [W, H]))
    px = lambda n: round(n*canvas[0]/1086)
    p = {k: px(v) for k, v in dict(size=33, step=52, gap=12, top=216,
         left=78, pad=10, bar_height=40, baseline=32).items()}
    p['right'] = canvas[0]-p['left']
    face = FontBook(spec, '字幕')(p['size'], 'regular')
    text = spec.get('image_text', spec['source_text'])
    if not spec['source_text'] or not text:
        raise ValueError('字幕缺完整原文或上图文案。')
    paragraphs = text.split(spec.get('paragraph_separator', '\n\n'))
    breaks = spec.get('line_breaks', [[] for _ in paragraphs])
    if len(breaks) != len(paragraphs) or any(not t or '\n' in t or '\r' in t for t in paragraphs):
        raise ValueError('字幕段落须非空无硬换行；line_breaks须逐段对应。')
    width = p['right']-p['left']-2*p['pad']
    im = fit_image(spec['background'], canvas, spec.get('background_crop'))
    mask = Image.new('L', canvas)
    draw, md = ImageDraw.Draw(im), ImageDraw.Draw(mask)
    planned = []
    for paragraph, points in zip(paragraphs, breaks):
        rows = (explicit_rows(paragraph, points, 'line_breaks须为段内递增字符偏移。') if points
                else wrapped_rows(paragraph, width, lambda a, z: face.getlength(paragraph[a:z])))
        planned.append([paragraph[a:z] for a, z, _ in rows])
    _check_source_match([''.join(lines) for lines in planned],spec.get('paragraph_separator','\n\n'),
                        text,'字幕行覆盖不完整。')
    extent = sum(len(v)*p['step']+p['gap'] for v in planned)-p['gap']-p['step']+p['bar_height']
    y, actual = min(p['top'], canvas[1]-px(40)-extent), []
    if y < px(100):
        raise ValueError('文案超高请按段分页，单段续页用 continue_previous: true。')
    p['top'] = y
    for bi, lines in enumerate(planned):
        for line in lines:
            w = math.ceil(face.getlength(line))
            if w > width:
                raise ValueError('字幕文字缺失或超宽，请调整断行。')
            bar = [p['left'], y, p['left']+w+2*p['pad'], y+p['bar_height']]
            x, base = p['left']+p['pad'], y+p['baseline']
            ink = draw.textbbox((x, base), line, font=face, anchor='ls')
            if not (bar[0] <= ink[0] <= ink[2] <= bar[2] and bar[1] <= ink[1] <= ink[3] <= bar[3]):
                raise ValueError('字幕字形超出白条。')
            rect = (bar[0], bar[1], bar[2]-1, bar[3]-1)
            draw.rectangle(rect, fill='white')
            md.rectangle(rect, fill=255)
            draw.text((x, base), line, font=face, fill='black', anchor='ls')
            actual.append(dict(text=line, paragraph=bi, strip=bar, baseline=base, ink_bounds=list(ink)))
            y += p['step']
        y += p['gap']
    if any(mask.crop(box).getbbox() for box in spec.get('face_keepout', [])):
        raise ValueError('字幕白底条进入脸部保护区。')
    return im, dict(kind='content', rows=actual, parameters=p,
                    font_file=str(face.path), font_weight=400,
                    text_coverage_exact=text==spec['source_text'], photo_outside_strips_unchanged=True)


def script_fragments(text):
    return list(re.finditer(r'[A-Za-z0-9][A-Za-z0-9%/_.+\-]*|[^A-Za-z0-9]+', text))


def visual_offset(font, text, lang):
    if not text or not text[0].isascii() or not text[0].isalnum():
        return 0
    sample = ''.join(c for c in text if c.isascii() and c.isalnum())
    if not sample:
        return 0
    cjk = font.getbbox('国', anchor='ls', **lang)
    latin = font.getbbox(sample, anchor='ls', **lang)
    return round((cjk[1]+cjk[3]-latin[1]-latin[3])/2)


def mixed_width(font, text, lang):
    return sum(font.getlength(m.group(), **lang) for m in script_fragments(text))


def draw_mixed(draw, x, baseline, text, font, fill, lang):
    for match in script_fragments(text):
        fragment = match.group()
        draw.text((x, baseline+visual_offset(font, fragment, lang)), fragment,
                  font=font, fill=fill, anchor='ls', **lang)
        x += font.getlength(fragment, **lang)


def ink_bounds(text, face, lang):
    left, top, right, bottom = face.getbbox(text, anchor='ls', **lang)
    # The font box includes advance space, notably before fullwidth opening punctuation.
    pad = face.size
    x, baseline = pad-left, pad-top
    width = max(right, math.ceil(mixed_width(face, text, lang)))-left+2*pad
    mask = Image.new('L', (width, bottom-top+2*pad))
    draw_mixed(ImageDraw.Draw(mask), x, baseline, text, face, 255, lang)
    box = mask.getbbox()
    if not box:
        raise ValueError('封面标题或副题须含可见文字。')
    return box[0]-x, box[1]-baseline, box[2]-x, box[3]-baseline


def cover_warnings(mode, size, widths):
    warnings = []
    if size < 180:
        warnings.append(f'{mode}封面字号偏小（{size}px），建议按语义调整断行。')
    if len(widths) == 2 and max(widths) > min(widths)*(1.60 if mode == '刊物' else 1.45):
        warnings.append(f'{mode}封面两行视觉宽度失衡，建议按语义调整断行。')
    return warnings


def _tracked_tokens(text, face, spacing, gap_k=0.42, dot_k=0.14, min_d=5):
    size = face.size
    dot_gap, dot_d = round(size*gap_k), max(min_d, round(size*dot_k))
    tokens = []
    for part in re.split(r'(\s*·\s*)', text):
        if not part:
            continue
        if '·' in part:
            tokens.append(('dot', '', 0))
        else:
            for idx, c in enumerate(part):
                tokens.append(('char', c, spacing if idx < len(part)-1 else 0))
    total = sum(dot_gap*2+dot_d if k == 'dot' else face.getlength(c)+sp for k, c, sp in tokens)
    return tokens, dot_gap, dot_d, total


def draw_tracked(draw, face, text, x, y, spacing, fill, right=False):
    tokens, dot_gap, dot_d, total_w = _tracked_tokens(text, face, spacing, gap_k=0.55, dot_k=0.13, min_d=4)
    if right:
        x -= total_w
    s_box = face.getbbox('国', anchor='lt')
    cy = y+(s_box[1]+s_box[3])/2
    for kind, c, sp in tokens:
        if kind == 'dot':
            x += dot_gap
            r = dot_d/2
            draw.ellipse((x, cy-r, x+dot_d, cy+r), fill=fill)
            x += dot_d+dot_gap
        else:
            draw.text((x, y), c, font=face, fill=fill, anchor='lt')
            x += face.getlength(c)+sp


def _draw_page_footer(draw, face, name, physical, total, lx, rx, fy, rule, muted):
    draw.line((lx, fy, rx, fy), fill=rule, width=2)
    draw_tracked(draw, face, name, lx, fy+42, 7, muted)
    draw_tracked(draw, face, f'{physical:02d} / {total:02d}', rx, fy+42, 5, muted, right=True)


def journal_paper(size=(W, H), base_hex=None, seed=202605):
    base_hex = (base_hex or JOURNAL_STYLE['paper']).upper()
    key = (size[0], size[1], base_hex, seed)
    if key in _JOURNAL_PAPER_CACHE:
        return _JOURNAL_PAPER_CACHE[key].copy()
    w, h = size
    rng = random.Random(seed)
    lw, lh = max(32, w//24), max(32, h//24)
    low = Image.frombytes('L', (lw, lh), rng.randbytes(lw*lh)).filter(
        ImageFilter.GaussianBlur(radius=1.6)).resize((w, h), Image.Resampling.BICUBIC)
    mw, mh = max(64, w//4), max(64, h//4)
    mid = Image.frombytes('L', (mw, mh), rng.randbytes(mw*mh)).filter(ImageFilter.GaussianBlur(radius=0.85))
    relief = ImageChops.add(mid, ImageChops.invert(ImageChops.offset(mid, 1, 1)), scale=2, offset=0).resize(
        (w, h), Image.Resampling.BILINEAR)
    fw, fh = max(128, w//2), max(128, h//2)
    fine = Image.frombytes('L', (fw, fh), rng.randbytes(fw*fh)).resize((w, h), Image.Resampling.BILINEAR)
    fibers = Image.new('L', (mw, mh), 128)
    fd = ImageDraw.Draw(fibers)
    for _ in range(460):
        fx, fy = rng.randint(0, mw-1), rng.randint(0, mh-1)
        ang, flen = rng.uniform(0, math.tau), rng.uniform(4.0, 14.0)
        fd.line((fx, fy, fx+math.cos(ang)*flen, fy+math.sin(ang)*flen), fill=rng.choice((98, 108, 148, 158)), width=1)
    fibers = fibers.filter(ImageFilter.GaussianBlur(radius=0.55)).resize((w, h), Image.Resampling.BILINEAR)
    combined = Image.blend(Image.blend(Image.blend(relief, fine, 0.28), low, 0.24), fibers, 0.16)
    hx = base_hex.lstrip('#')
    r0, g0, b0 = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
    strength = 0.24
    lut = lambda c, k: [max(0, min(255, round(c+(v-128)*strength*k))) for v in range(256)]
    im = Image.merge('RGB', (combined.point(lut(r0, 0.96)), combined.point(lut(g0, 1.00)), combined.point(lut(b0, 1.08))))
    _JOURNAL_PAPER_CACHE[key] = im
    return im.copy()


def draw_journal_folio(im, top=None):
    """Draw the warm-paper lifted-corner folio bottom half on `im`.

    Reuses the journal_paper base already on `im`; only a local peel bounding
    box (~1050x870) is drawn at 2x, keeping memory low and never offsetting
    across image borders.
    """
    top = JOURNAL_STYLE['illo_top'] if top is None else top
    bh_ = H - top
    paper, ink, terra = (246, 239, 231), (42, 17, 13), (140, 59, 43)
    warm_red, copper = (168, 74, 50), (184, 115, 51)
    mix = lambda a, b, t: tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))
    x0, y0, S = 1110, 410, 2
    bw, bh = W - x0, bh_ - y0
    bw2, bh2 = bw * S, bh * S

    def loc(p):
        return ((p[0] - x0) * S, (p[1] - y0) * S)

    def grad(stops, pa, pb):
        lw, lh = 48, 40
        g = Image.new('RGB', (lw, lh))
        px = g.load()
        dx, dy = pb[0] - pa[0], pb[1] - pa[1]
        inv = 1.0 / max(1e-6, dx * dx + dy * dy)
        for yy in range(lh):
            gy = (yy + 0.5) / lh * bh2
            for xx in range(lw):
                gx = (xx + 0.5) / lw * bw2
                t = min(1.0, max(0.0, ((gx - pa[0]) * dx + (gy - pa[1]) * dy) * inv))
                for (t0, c0), (t1, c1) in zip(stops[:-1], stops[1:]):
                    if t <= t1:
                        px[xx, yy] = mix(c0, c1, (t - t0) / max(1e-6, t1 - t0))
                        break
                else:
                    px[xx, yy] = stops[-1][1]
        return g.resize((bw2, bh2), Image.Resampling.BICUBIC)

    # RGB filled with local paper tone (alpha 0) avoids dark fringes on resize.
    layer = im.crop((x0, top + y0, x0 + bw, top + y0 + bh)).resize(
        (bw2, bh2), Image.Resampling.BICUBIC).convert('RGBA')
    layer.putalpha(0)

    def mask(fn):
        m = Image.new('L', (bw2, bh2), 0)
        fn(ImageDraw.Draw(m))
        return m

    def comp(m, color=None, grad_img=None, alpha=255):
        if alpha < 255:
            m = m.point(lambda v: int(v * alpha / 255))
        if grad_img is not None:
            lay = grad_img.convert('RGBA')
            lay.putalpha(m)
        else:
            lay = Image.new('RGBA', layer.size, tuple(color) + (0,))
            lay.putalpha(m)
        layer.alpha_composite(lay)

    def bez(p0, p1, p2, n=32):
        out = []
        for i in range(n + 1):
            t, u = i / n, 1 - i / n
            out.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                        u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))
        return out

    P1, P2, corner = (W * 0.580, bh_), (W, bh_ * 0.445), (W, bh_)
    M = ((P1[0] + P2[0]) / 2, (P1[1] + P2[1]) / 2)
    dx, dy = P2[0] - P1[0], P2[1] - P1[1]
    tp = ((corner[0] - P1[0]) * dx + (corner[1] - P1[1]) * dy) / (dx * dx + dy * dy)
    proj = (P1[0] + tp * dx, P1[1] + tp * dy)
    cref = (2 * proj[0] - corner[0], 2 * proj[1] - corner[1])
    tip = (M[0] + (cref[0] - M[0]) * 0.78, M[1] + (cref[1] - M[1]) * 0.78)
    p1, p2, pc, ptip = loc(P1), loc(P2), loc(corner), loc(tip)
    ca = (p1[0] + (ptip[0] - p1[0]) * 0.56 + (p2[0] - p1[0]) * 0.08,
          p1[1] + (ptip[1] - p1[1]) * 0.56 + (p2[1] - p1[1]) * 0.08)
    cb = (p2[0] + (ptip[0] - p2[0]) * 0.56 + (p1[0] - p2[0]) * 0.08,
          p2[1] + (ptip[1] - p2[1]) * 0.56 + (p1[1] - p2[1]) * 0.08)
    edge_a = bez(p1, ca, ptip)
    flap_pts = edge_a + bez(ptip, cb, p2) + [p1]

    copper_mask = mask(lambda d: d.polygon([p1, pc, p2], fill=255))
    comp(copper_mask, grad_img=grad([(0.0, mix(copper, paper, 0.42)), (0.36, mix(copper, paper, 0.18)),
                                     (0.72, mix(copper, warm_red, 0.16)), (1.0, mix(copper, terra, 0.34))], p1, p2))
    blur = lambda m, r: m.filter(ImageFilter.GaussianBlur(radius=r))
    for a, b in ((p1, pc), (pc, p2)):
        em = mask(lambda d, a=a, b=b: d.line((a, b), fill=255, width=10 * S))
        comp(ImageChops.multiply(blur(em, 7 * S), copper_mask),
             color=mix(ink, terra, 0.4), alpha=105)
    flap_mask = mask(lambda d: d.polygon(flap_pts, fill=255))
    sh_col = mix(ink, terra, 0.3)
    for ox, oy, brad, alpha in ((20 * S, 24 * S, 26 * S, 145), (8 * S, 10 * S, 10 * S, 90)):
        sm = Image.new('L', flap_mask.size, 0)
        sm.paste(flap_mask, (ox, oy))
        comp(blur(sm, brad), color=sh_col, alpha=alpha)
    comp(flap_mask, grad_img=grad([(0.0, mix(paper, copper, 0.22)), (0.48, mix(paper, copper, 0.30)),
                                   (0.80, mix(paper, warm_red, 0.16)), (1.0, mix(copper, paper, 0.22))], p1, p2))
    comp(blur(mask(lambda d: d.line((p1, p2), fill=255, width=int(3.2 * S))), 0.8 * S), color=ink, alpha=165)
    curl = mask(lambda d: d.line(edge_a, fill=255, width=int(2.6 * S), joint='curve'))
    comp(blur(curl, 0.5 * S), color=(250, 243, 234), alpha=190)
    fedge = mask(lambda d: d.line(flap_pts + [flap_pts[0]], fill=255, width=int(1.8 * S), joint='curve'))
    comp(blur(fedge, 0.5 * S), color=ink, alpha=105)
    lip = mask(lambda d: d.line((p1[0] + 3 * S, p1[1] - 2 * S, p2[0] - 2 * S, p2[1] + 3 * S),
                                fill=255, width=int(1.4 * S)))
    comp(blur(lip, 0.4 * S), color=mix(paper, copper, 0.35), alpha=90)

    small = layer.resize((bw, bh), Image.Resampling.LANCZOS)
    alpha = small.getchannel('A').point(lambda v: int(v * 0.94))
    im.paste(small.convert('RGB'), (x0, top + y0), alpha)

    # quiet blind hinge crease on the warm paper cover (left)
    hx, sw = int(round(W * 0.175)), 48
    strip2 = Image.new('RGBA', (sw * 2, bh_ * S), (0, 0, 0, 0))
    cx = sw
    dm = Image.new('L', strip2.size, 0)
    ImageDraw.Draw(dm).line((cx, 0, cx, bh_ * S), fill=255, width=4 * S)
    dm = blur(dm, 1.4 * S)
    lm = Image.new('L', strip2.size, 0)
    ImageDraw.Draw(lm).line((cx + 4 * S, 0, cx + 4 * S, bh_ * S), fill=255, width=int(1.8 * S))
    lm = blur(lm, 0.6 * S)
    dark = Image.new('RGBA', strip2.size, sh_col + (0,))
    dark.putalpha(dm.point(lambda v: int(v * 58 / 255)))
    light = Image.new('RGBA', strip2.size, (250, 244, 236, 0))
    light.putalpha(lm.point(lambda v: int(v * 120 / 255)))
    strip2.alpha_composite(dark)
    strip2.alpha_composite(light)
    strip = strip2.resize((sw, bh_), Image.Resampling.LANCZOS)
    im.paste(strip.convert('RGB'), (hx - sw // 2, top), strip.getchannel('A'))


def _draw_journal_tracked(draw, cx, cy, text, face, spacing, fill, align='center'):
    tokens, dot_gap, dot_d, total = _tracked_tokens(text, face, spacing)
    ref = face.getbbox('国', anchor='ls')
    mid_rel = (ref[1]+ref[3])/2.0

    def render_tokens(target, x0, py, col):
        for kind, c, sp in tokens:
            if kind == 'dot':
                x0 += dot_gap
                r = dot_d/2.0
                target.ellipse((x0, py+mid_rel-r, x0+dot_d, py+mid_rel+r), fill=col)
                x0 += dot_d+dot_gap
            else:
                target.text((x0, py), c, font=face, fill=col, anchor='ls')
                x0 += face.getlength(c)+sp

    if align == 'center':
        pad = max(24, face.size)
        mask = Image.new('L', (math.ceil(total)+pad*2, face.size*3), 0)
        render_tokens(ImageDraw.Draw(mask), float(pad), pad+face.size, 255)
        box = mask.getbbox()
        if not box:
            return
        cur_x, py = pad+cx-(box[0]+box[2])/2.0, pad+face.size+cy-(box[1]+box[3])/2.0
    else:
        cur_x, py = float(cx if align == 'left' else cx-total), round(cy-mid_rel)
    render_tokens(draw, cur_x, py, fill)


def _draw_dashed_rule(draw, x0, x1, y, fill, dash=18, gap=10, width=3):
    x = x0
    while x < x1:
        draw.line((x, y, min(x+dash, x1), y), fill=fill, width=width)
        x += dash+gap


def _draw_dotted_arrow(draw, x0, x1, y, fill, step=13, dot_r=2.5, arrow_len=22, half_h=11):
    x = float(x0)
    while x <= x1-arrow_len+4:
        draw.ellipse((x-dot_r, y-dot_r, x+dot_r, y+dot_r), fill=fill)
        x += step
    draw.polygon([(x1, y), (x1-arrow_len, y-half_h), (x1-arrow_len+6, y), (x1-arrow_len, y+half_h)], fill=fill)


def _wrap_latin_left(text, limit, face, page_num=None):
    lines, cur = [], ''
    for word in text.split():
        if face.getlength(word) > limit:
            where = f'刊物双语第{page_num}页' if page_num else '刊物双语'
            raise ValueError(f'{where}英文词组「{word}」超出版心，请调整表述。')
        cand = f'{cur} {word}'.strip()
        if cur and face.getlength(cand) > limit:
            lines.append(cur)
            cur = word
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines


def real_chars(text):
    return ''.join(c for c in text if not c.isspace() and not unicodedata.category(c).startswith('P'))


def rebalance_tail(rows, text, width, measure, marks):
    if len(rows) < 2:
        return
    a, cut, _ = rows[-2]
    end = rows[-1][1]
    if len(real_chars(text[cut:end])) != 1:
        return
    # Use the same indivisible Latin/number units as strict natural wrapping.
    units = list(re.finditer(r'\s*[A-Za-z0-9][A-Za-z0-9%/_.+\-]*\s*|.', text[a:cut]))
    new = a + units[-1].start()
    left, right = text[a:new].rstrip(), text[new:end].lstrip()
    if (len(real_chars(left)) >= 2 and len(real_chars(right)) >= 2
            and left[-1] not in OPENING and right[0] not in CLOSING
            and measure(a, new) <= width and measure(new, end) <= width
            and not any(lo < new < hi and
                        (len(real_chars(text[max(a, lo):new])) <= 1 or
                         len(real_chars(text[new:hi])) <= 1)
                        for lo, hi in marks)):
        rows[-2:] = [(a, new, 'width'), (new, end, 'paragraph_end')]


def spans(text, phrases):
    found = []
    for phrase in phrases:
        if not phrase or phrase not in text:
            raise ValueError(f'强调短语不存在: {phrase!r}')
        found.extend(m.span() for m in re.finditer(re.escape(phrase), text))
    merged = []
    for a, b in sorted(set(found)):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


ARTICLE_FONT_ROLES = ('article_semibold', 'article_medium', 'article_regular', 'article_serif_bold')
_ARTICLE_UNIT_WORDS = '分钟|个小时|小时|个月|个人|元|块|倍|天|周|年|人|位|名|次|篇|条|单|个|件|张|页|步|秒|分|时|粉丝'
ARTICLE_TOKEN_PATTERN = (
    r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:(?:[百千万亿])(?:多)?|多)?'
    r'(?:[ \t]*(?:' + _ARTICLE_UNIT_WORDS + r'|%|％))?'
    r'|[A-Za-z0-9][A-Za-z0-9%/_.+\-]*|.'
)


def _is_han(ch):
    return bool(ch) and ('\u3400' <= ch <= '\u4dbf' or '\u4e00' <= ch <= '\u9fff' or '\uf900' <= ch <= '\ufaff')


def discover_article_fonts(platform_name=None, user_fonts=USER_FONTS, win_fonts=WIN_FONTS,
                           linux_dirs=LINUX_FONT_DIRS, mac_root=Path('/System/Library')):
    """Resolve the three long-article roles without touching the shared font table."""
    plat = platform_name or sys.platform
    kind = 'win32' if str(plat).startswith('win') else 'darwin' if str(plat) == 'darwin' or str(plat).startswith('mac') else 'linux'
    roles = {}

    def put(role, choice, degraded=False, note=''):
        path, index = choice if choice else (None, 0)
        roles[role] = {'file': str(path) if path else None, 'index': int(index or 0),
                       'degraded': bool(degraded), 'note': note}

    if kind == 'darwin':
        mac_pf = find_font([(mac_root/'Fonts/PingFang.ttc', 0)], [(mac_root/'AssetsV2', 'PingFang.ttc', 0)])[0]
        songti = mac_root/'Fonts/Supplemental/Songti.ttc'
        put('article_medium', find_font([(mac_pf, 7), (user_fonts/'SourceHanSansCN-Medium.otf', 0),
                                         (user_fonts/'SourceHanSansSC-Medium.otf', 0)]))
        put('article_regular', find_font([(mac_pf, 3), (user_fonts/'SourceHanSansCN-Regular.otf', 0),
                                          (user_fonts/'SourceHanSansSC-Regular.otf', 0)]))
        put('article_serif_bold', find_font([(songti, 1), (user_fonts/'SourceHanSerifCN-Bold.otf', 0),
                                             (user_fonts/'SourceHanSerifSC-Bold.otf', 0)]))
        return roles

    if kind == 'win32':
        def is_source_han(choice, family):
            name = Path(choice[0]).name.lower() if choice and choice[0] else ''
            return any(token in name for token in (f'sourcehansans{family}-medium', f'sourcehansans{family}-regular',
                                                   f'sourcehansans{family}-bold', f'sourcehanserif{family}-bold'))
        medium = find_font([(user_fonts/'SourceHanSansCN-Medium.otf', 0), (user_fonts/'SourceHanSansSC-Medium.otf', 0),
                            (win_fonts/'SourceHanSansCN-Medium.otf', 0), (win_fonts/'SourceHanSansSC-Medium.otf', 0),
                            (win_fonts/'msyh.ttc', 0), (win_fonts/'msyh.ttf', 0), (win_fonts/'simhei.ttf', 0)])
        if medium[0] and not is_source_han(medium, 'cn'):
            chosen_name = Path(medium[0]).name.lower()
            failed_name = 'Microsoft YaHei' if chosen_name.startswith('msyh') else 'SimHei'
            put('article_medium', medium, degraded=True,
                note=f'Windows 缺少思源黑 Medium，长文封面与暖沙重点已降级 {failed_name} 常规字重；未描边模拟 Medium，标题/重点会偏轻。安装 SourceHanSansCN-Medium.otf（或 SourceHanSansSC-Medium.otf）后恢复。')
        else:
            put('article_medium', medium)
        regular = find_font([(user_fonts/'SourceHanSansCN-Regular.otf', 0), (user_fonts/'SourceHanSansSC-Regular.otf', 0),
                             (win_fonts/'SourceHanSansCN-Regular.otf', 0), (win_fonts/'SourceHanSansSC-Regular.otf', 0),
                             (win_fonts/'msyh.ttc', 0), (win_fonts/'msyh.ttf', 0), (win_fonts/'simhei.ttf', 0)])
        put('article_regular', regular)
        serif = find_font([(user_fonts/'SourceHanSerifCN-Bold.otf', 0), (user_fonts/'SourceHanSerifSC-Bold.otf', 0),
                           (win_fonts/'SourceHanSerifCN-Bold.otf', 0), (win_fonts/'SourceHanSerifSC-Bold.otf', 0),
                           (win_fonts/'stzhongs.ttf', 0), (win_fonts/'simsun.ttc', 0)])
        if serif[0] and not is_source_han(serif, 'cn'):
            put('article_serif_bold', serif, degraded=True,
                note=f'Windows 缺少思源宋 Bold，长文原文独立标题与对话原话已降级 {Path(serif[0]).name}（非粗体）；请安装 SourceHanSerifCN-Bold.otf 后恢复。')
        else:
            put('article_serif_bold', serif)
        return roles

    def linux_globs(pairs):
        return [(d, pat, idx) for d in linux_dirs for pat, idx in pairs]

    noto_med = [('NotoSansCJK-Medium.ttc', 2), ('NotoSansCJKsc-Medium.otf', 0), ('NotoSansCJK-Medium.otf', 0),
                ('NotoSansSC-Medium.otf', 0), ('SourceHanSansSC-Medium*.otf', 0), ('SourceHanSansCN-Medium*.otf', 0)]
    noto_reg = [('NotoSansCJK-Regular.ttc', 2), ('NotoSansCJKsc-Regular.otf', 0), ('NotoSansCJK-Regular.otf', 0),
                ('NotoSansSC-Regular.otf', 0), ('SourceHanSansSC-Regular*.otf', 0), ('SourceHanSansCN-Regular*.otf', 0)]
    noto_serif = [('NotoSerifCJK-Bold.ttc', 2), ('NotoSerifCJKsc-Bold.otf', 0), ('NotoSerifCJK-Bold.otf', 0),
                  ('SourceHanSerifSC-Bold*.otf', 0), ('SourceHanSerifCN-Bold*.otf', 0)]
    noto_serif_reg = [('NotoSerifCJK-Regular.ttc', 2), ('NotoSerifCJKsc-Regular.otf', 0),
                      ('NotoSerifCJK-Regular.otf', 0)]
    medium = find_font([(user_fonts/'SourceHanSansCN-Medium.otf', 0), (user_fonts/'SourceHanSansSC-Medium.otf', 0)],
                       linux_globs(noto_med))
    if not medium[0]:
        fallback = find_font([(user_fonts/'SourceHanSansCN-Regular.otf', 0), (user_fonts/'SourceHanSansSC-Regular.otf', 0)],
                             linux_globs(noto_reg))
        put('article_medium', fallback, degraded=True,
            note='Linux 缺少 Noto Sans CJK SC Medium（或思源黑 Medium），长文封面与暖沙重点已降级常规字重；请安装 NotoSansCJK-Medium.ttc 或 SourceHanSansCN-Medium.otf。')
    else:
        put('article_medium', medium)
    regular = find_font([(user_fonts/'SourceHanSansCN-Regular.otf', 0), (user_fonts/'SourceHanSansSC-Regular.otf', 0)],
                        linux_globs(noto_reg))
    put('article_regular', regular)
    serif = find_font([(user_fonts/'SourceHanSerifCN-Bold.otf', 0), (user_fonts/'SourceHanSerifSC-Bold.otf', 0)],
                      linux_globs(noto_serif))
    if not serif[0]:
        fallback = find_font([(user_fonts/'SourceHanSerifCN-Regular.otf', 0), (user_fonts/'SourceHanSerifSC-Regular.otf', 0)],
                             linux_globs(noto_serif_reg))
        put('article_serif_bold', fallback, degraded=True,
            note='Linux 缺少 Noto Serif CJK SC Bold（或思源宋 Bold），长文原文独立标题与对话原话已降级常规字重；请安装 NotoSerifCJK-Bold.ttc 或 SourceHanSerifCN-Bold.otf。')
    else:
        put('article_serif_bold', serif)
    return roles


ARTICLE_FONTS = discover_article_fonts()


ARTICLE_FIELDS = {'text', 'heading', 'dialogue', 'figure', 'marks'}


def _figure_module():
    # Resolve the packaged sibling even when render.py is loaded by file path.
    ref = importlib.util.spec_from_file_location('article_figure', ROOT/'scripts/article_figure.py')
    mod = importlib.util.module_from_spec(ref)
    previous = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        ref.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = previous
    return mod


def _resolve_article_marks(text, raw_marks, warnings, where):
    if raw_marks is None:
        return [], []
    if not isinstance(raw_marks, list):
        raise ValueError(f'{where}.marks 须为数组。')
    ranges, details = [], []
    for idx, entry in enumerate(raw_marks):
        occurrence, style = None, 'sand'
        if isinstance(entry, str):
            phrase = entry
        elif isinstance(entry, dict):
            extra = set(entry) - {'text', 'occurrence', 'style'}
            if extra:
                raise ValueError(f'{where}.marks[{idx}] 仅允许 text、occurrence、style 字段。')
            style = entry.get('style', 'sand')
            if style not in ('sand', 'bold'):
                raise ValueError(f'{where}.marks[{idx}].style 只接受 sand 或 bold。')
            phrase = entry.get('text')
            occurrence = entry.get('occurrence')
            if occurrence is not None and (type(occurrence) is not int or occurrence < 1):
                raise ValueError(f'{where}.marks[{idx}].occurrence 须为正整数（第几次出现）。')
        else:
            raise ValueError(f'{where}.marks[{idx}] 须为重点文字或 {{"text": "...", "occurrence": k}} 对象。')
        if not isinstance(phrase, str) or not phrase.strip():
            raise ValueError(f'{where}.marks[{idx}] 重点文字须非空。')
        positions = [m.start() for m in re.finditer(re.escape(phrase), text)]
        if not positions:
            raise ValueError(f'{where} 重点短语不存在于本段原文：{phrase!r}。')
        if occurrence is not None:
            if occurrence > len(positions):
                raise ValueError(f'{where}.marks[{idx}].occurrence={occurrence} 超出本段出现次数（共 {len(positions)} 次）：{phrase!r}。')
            chosen, chosen_occ, duplicate = positions[occurrence - 1], occurrence, False
        else:
            chosen, chosen_occ, duplicate = positions[0], 1, len(positions) > 1
            if duplicate and warnings is not None:
                warnings.append(f'{where} 重点短语「{phrase}」在本段出现 {len(positions)} 次，已只标第 1 处；请补充更具体的上下文，或用 {{"text": "{phrase}", "occurrence": k}} 指定出现序号。')
        ranges.append((chosen, chosen + len(phrase), style))
        details.append({'style': style, 'text': phrase, 'occurrence': chosen_occ, 'occurrences_in_block': len(positions),
                        'start': chosen, 'end': chosen + len(phrase), 'duplicate_plain': duplicate})
    merged = []
    for a, z, style in sorted(ranges):
        if merged and a < merged[-1][1] and merged[-1][2] != style:
            raise ValueError(f'{where}.marks 暖沙与无底色加粗不可重叠。')
        if merged and a <= merged[-1][1] and merged[-1][2] == style:
            merged[-1] = (merged[-1][0], max(z, merged[-1][1]), style)
        else:
            merged.append((a, z, style))
    return merged, details


_TITLE_SEPARATORS = '，,：:；;、'


def _title_separator(title, pos):
    if pos >= len(title) or title[pos] not in _TITLE_SEPARATORS:
        return False
    left, right = title[:pos].rstrip(), title[pos+1:].lstrip()
    if title[pos] in ':：' and (right.startswith('//') or
            (left[-1:].isdigit() and right[:1].isdigit())):
        return False
    return not (title[pos] == ',' and left[-1:].isdigit() and re.match(r'\d{3}(?!\d)', right))


def _article_title_reconstructs(lines, title):
    if not isinstance(lines, list) or not 1 <= len(lines) <= 3:
        return False
    pos = 0
    for idx, line in enumerate(lines):
        if not isinstance(line, str) or not line or line != line.strip() or '\n' in line or '\r' in line:
            return False
        if not title.startswith(line, pos):
            return False
        pos += len(line)
        if idx < len(lines) - 1:
            while pos < len(title) and title[pos] == ' ':
                pos += 1
            if not isinstance(lines[idx+1], str):
                return False
            if _title_separator(title, pos) and not lines[idx+1].startswith(title[pos]):
                pos += 1
                while pos < len(title) and title[pos] == ' ':
                    pos += 1
    return pos == len(title)


def _article_block_snapshot(blocks):
    out = []
    for bi, block in enumerate(blocks):
        if not isinstance(block, dict):
            out.append(block)
            continue
        item = {'text': block.get('text')}
        if block.get('heading') is True:
            item['heading'] = True
        if block.get('dialogue') is not None:
            item['dialogue'] = [{'narration': it.get('narration', ''), 'speech': it.get('speech')}
                                if isinstance(it, dict) else it for it in block.get('dialogue', [])]
        if block.get('marks'):
            item['marks'] = block['marks']
        if block.keys() - ARTICLE_FIELDS:
            raise ValueError(f'blocks[{bi}] 有无效字段，不能复用。')
        if 'figure' in block:
            item['figure'] = _figure_module().normalize(block['figure'], bi)
        out.append(item)
    return out


class FontBook:
    def __init__(self, spec, mode='长文'):
        self.spec, self.mode, self.font_cache = spec, mode, {}
        self.article_font_info, self._article_audit_cache = {}, None
        self.engine = ImageFont.Layout.RAQM if RAQM else ImageFont.Layout.BASIC
        self.lang = {'language': 'zh-Hans'} if RAQM else {}

    def _article_font(self, role):
        if role not in self.article_font_info:
            cfg = self.spec.get('fonts') if isinstance(self.spec.get('fonts'), dict) else {}
            aliases = {
                'article_semibold': ('article_semibold',),
                'article_medium': ('article_medium', 'sans_medium', 'sans'),
                'article_regular': ('article_regular', 'sans', 'regular'),
                'article_serif_bold': ('article_serif_bold', 'bold'),
            }
            chosen = next((key for key in aliases[role] if cfg.get(key)), None)
            if chosen:
                idx = cfg.get(chosen + '_index')
                info = {'file': str(cfg[chosen]), 'index': int(idx) if idx is not None else 0,
                        'degraded': False, 'note': '', 'custom': True}
            else:
                if role == 'article_semibold':
                    path, index = SYS_FONTS['sans_bold']
                    if not path:
                        return dict(self._article_font('article_medium'), degraded=True,
                                    note='长文缺少黑体粗字重，无底色加粗改用中黑。')
                    return {'file': path, 'index': index, 'custom': False, 'degraded': False, 'note': ''}
                meta = ARTICLE_FONTS.get(role) or {}
                info = {'file': meta.get('file'), 'index': int(meta.get('index') or 0),
                        'degraded': bool(meta.get('degraded')), 'note': meta.get('note', ''), 'custom': False}
            self.article_font_info[role] = info
        return self.article_font_info[role]

    def article_audit(self):
        if self._article_audit_cache is None:
            out = {}
            for role in ARTICLE_FONT_ROLES:
                info = self._article_font(role)
                if not info.get('file'):
                    raise ValueError(f'缺少长文所需中文字体（{role}），请按 references/environment.md 安装，或在 personal.json 的 fonts 中配置。')
                try:
                    face = ImageFont.truetype(info['file'], 40, index=info['index'], layout_engine=self.engine)
                except OSError as exc:
                    raise ValueError(f'长文字体加载失败（{role}）: {info["file"]}') from exc
                names = list(face.getname()) + ['', '']
                out[role] = dict(info, family=names[0], style=names[1])
            self._article_audit_cache = out
        return self._article_audit_cache

    def __call__(self, size, role='regular'):
        key = (size, role)
        if key in self.font_cache:
            return self.font_cache[key]
        if role in ARTICLE_FONT_ROLES:
            info = self._article_font(role)
            path, idx = info.get('file'), info.get('index', 0)
            if not path:
                raise ValueError(f'缺少长文所需中文字体（fonts.{role}），请按 references/environment.md 安装，或在 personal.json 的 fonts 中配置。')
            try:
                self.font_cache[key] = ImageFont.truetype(str(path), size, index=idx, layout_engine=self.engine)
            except OSError as exc:
                raise ValueError(f'长文字体加载失败（fonts.{role}）: {path}') from exc
            return self.font_cache[key]
        if key not in self.font_cache:
            cfg = self.spec.get('fonts', {})

            def pick(*pairs):
                for p, i in pairs:
                    if p:
                        return p, i
                return None, None

            def custom(k, allow_songti=True):
                p = cfg.get(k)
                if not p or (not allow_songti and 'songti' in Path(str(p)).name.lower()):
                    return None, None
                return p, cfg.get(k + '_index')

            if role == 'num_bold':
                path, idx = pick(custom('num_bold'), SYS_FONTS['num_bold'], custom('bold', False), custom('heavy', False))
            elif self.mode in ('字幕', '备忘录'):
                if role in ('bold', 'heavy'):
                    path, idx = pick(custom(role, False), custom('bold', False), custom('heavy', False), SYS_FONTS['sans_bold'])
                elif role in ('medium', 'sans_medium'):
                    path, idx = pick(custom(role, False), SYS_FONTS['sans_med'], custom('sans', False), custom('regular', False))
                else:
                    path, idx = pick(custom(role, False), SYS_FONTS['sans_reg'], custom('sans', False), custom('regular', False))
            elif role in ('sans', 'sans_medium'):
                sys_key = 'sans_med' if role == 'sans_medium' else 'sans_reg'
                path, idx = pick(custom(role), SYS_FONTS[sys_key], custom('sans'), custom('regular'))
            elif role == 'number':
                path, idx = pick(custom('number'), SYS_FONTS['italic_num'], custom('bold'), SYS_FONTS['serif_bold'], SYS_FONTS['sans_bold'])
            elif role == 'latin':
                path, idx = pick(custom('latin'), SYS_FONTS['latin_reg'], custom('regular'), SYS_FONTS['serif_reg'])
            else:
                ttc_bold = (cfg['regular'], cfg.get(role + '_index')) if role in ('bold', 'black') and str(cfg.get('regular', '')).lower().endswith('.ttc') else (None, None)
                sys_key = {'regular': 'serif_reg', 'bold': 'serif_bold', 'black': 'serif_black'}.get(role, 'serif_reg')
                path, idx = pick(custom(role), custom('bold') if role == 'black' else (None, None), ttc_bold, SYS_FONTS[sys_key])
            if not path:
                raise ValueError(f'缺少可用中文字体（fonts.{role}），请安装系统字体或在~/.config/social-graphics/personal.json的fonts中配置字体路径。')
            if idx is None:
                default_index = {'regular': 6, 'bold': 1, 'black': 0}.get(role, 0) if str(path).lower().endswith('.ttc') else 0
                idx = cfg.get(role+'_index', default_index)
            try:
                self.font_cache[key] = ImageFont.truetype(str(path), size, index=idx, layout_engine=self.engine)
            except OSError as exc:
                if role + '_index' not in cfg and idx:
                    try:
                        self.font_cache[key] = ImageFont.truetype(str(path), size, index=0, layout_engine=self.engine)
                        return self.font_cache[key]
                    except OSError:
                        pass
                raise ValueError(f'真实字体加载失败fonts.{role}: {path}') from exc
        return self.font_cache[key]


class TextLayout:
    def __init__(self, spec, mode):
        self.spec, self.mode = spec, mode
        self.font = FontBook(spec, self.mode)
        self.lang = self.font.lang
        self.title_record = {}
        if mode == '长文':
            self.p = dict(ARTICLE_STYLE)
            self.revision = spec.get('_pagination_revision', PAGINATION_REVISION)
            if self.revision < 3:
                self.p['figure_gap'] = 120
            self._init_article_layout()
            return
        self.p, self.blocks = dict(PROFILES[self.mode]), spec.get('blocks', [])
        self.bilingual, self.pairs, self.pair_marks = False, [], []
        self.tail_warnings = []
        self.metric_cache, self.width_cache = {}, {}
        self.separator = spec.get('paragraph_separator', '\n\n')
        if self.mode == '刊物':
            if 'palette' in spec:
                raise ValueError('刊物版式固定使用复古赭陶品牌色，不支持切换其他色系。')
            bilingual = spec.get('bilingual', False)
            if type(bilingual) is not bool:
                raise ValueError('bilingual须为布尔值true或false。')
            self.bilingual = bilingual
        if self.bilingual:
            self.pairs = spec.get('pairs', [])
            if not isinstance(self.pairs, list):
                raise ValueError('pairs须为双语段组列表。')
            for pair in self.pairs:
                if not isinstance(pair, dict):
                    raise ValueError('pairs每项须为包含en与zh的对象。')
                for k in ('en', 'zh'):
                    _check_single_para(pair.get(k), f'pairs每项须提供非空、无硬换行的{k}段落。', strip_check=True)
            _check_source_match([p['zh'] for p in self.pairs], self.separator, spec.get('source_text', ''),
                                'pairs的zh按paragraph_separator连接须逐字等于source_text。')
            self.pair_marks = [spans(p['zh'], p.get('marks', [])) for p in self.pairs]
            self.bold, self.marks = [], []
        else:
            for block in self.blocks:
                _check_single_para(block['text'], 'block须为非空、无硬换行的原文段落。')
            _check_source_match([b['text'] for b in self.blocks], self.separator, spec.get('source_text', ''),
                                'blocks按paragraph_separator连接须逐字等于source_text。')
            self.bold = [spans(b['text'], b.get('bold', [])) for b in self.blocks]
            self.marks = [spans(b['text'], b.get('marks', [])) if not b.get('heading') else []
                          for b in self.blocks]
        raw_date = spec.get('memo_date')
        if raw_date is None:
            self.memo_date = datetime.now(timezone(timedelta(hours=8))).strftime('%Y年%m月%d日 %H:%M')
        elif isinstance(raw_date, str):
            self.memo_date = raw_date
        else:
            raise ValueError('memo_date须为文字；空字符串关闭时间。')

    def runs(self, bi, start, end):
        block, p = self.blocks[bi], self.p
        if block.get('heading'):
            styled = [(start, end, 'bold', p['heading_size'])]
        else:
            cuts = sorted({start, end} | {k for span in self.bold[bi] for k in span if start < k < end})
            styled = [(a, b, 'bold' if any(x <= a < y for x, y in self.bold[bi]) else 'regular', p['size'])
                      for a, b in zip(cuts, cuts[1:])]
        return [(a+m.start(), a+m.end(), role, size) for a, b, role, size in styled
                for m in script_fragments(block['text'][a:b])]

    def width(self, bi, start, end):
        key = (bi, start, end)
        if key not in self.width_cache:
            text = self.blocks[bi]['text']
            self.width_cache[key] = sum(self.font(n, role).getlength(text[a:b], **self.lang)
                                       for a, b, role, n in self.runs(bi, start, end))
        return self.width_cache[key]

    def block_x(self, bi):
        if self.mode == '备忘录' and self.blocks[bi].get('heading'):
            return self.p['x'] + MEMO_CHROME['quote_bar_w'] + MEMO_CHROME['quote_bar_gap']
        return self.p['x']

    def natural_lines(self, bi, start=0):
        text = self.blocks[bi]['text']
        width = self.p['right']-self.block_x(bi)
        measure = lambda a, z: self.width(bi, a, z)
        breaks = self.blocks[bi].get('line_breaks', [])
        if breaks:
            if not self.spec.get('user_requested_line_breaks'):
                raise ValueError('正文按版心自然换行；仅用户指定分行可覆盖。')
            rows = explicit_rows(text, breaks, 'Invalid line breaks')
            if any(measure(a, z) > width for a, z, _ in rows):
                raise ValueError('Line exceeds text area')
        elif self.mode == '备忘录' and self.blocks[bi].get('heading'):
            rows = balanced_heading_rows(text, width, measure)
        else:
            rows = [(a+start, z+start, why) for a,z,why in wrapped_rows(
                text[start:], width, lambda a,z: measure(a+start, z+start), strict=True)]
            if not self.blocks[bi].get('heading'):
                rebalance_tail(rows, text, width, measure, self.marks[bi])
        return [dict(block=bi, offset=a, end=z,
                     para_start=(a == 0), para_end=(idx == len(rows)-1),
                     heading=bool(self.blocks[bi].get('heading')), break_reason=reason)
                for idx, (a, z, reason) in enumerate(rows)]

    def row_layer(self, row):
        bi, start, end = row['block'], row['offset'], row['end']
        text, x = self.blocks[bi]['text'], self.block_x(bi)
        layer = Image.new('RGBA', (W, 420))
        draw, base = ImageDraw.Draw(layer), 220
        runs = []
        for lo, hi, role, size in self.runs(bi, start, end):
            face = self.font(size, role)
            runs.append((lo, hi, x, face))
            x += face.getlength(text[lo:hi], **self.lang)

        def position(offset):
            for r_lo, r_hi, origin, face in runs:
                if r_hi >= offset:
                    return origin+face.getlength(text[r_lo:offset], **self.lang)
            return x

        def ink_edge(offset, right_side=False):
            for r_lo, r_hi, origin, face in runs:
                if (r_lo < offset <= r_hi) if right_side else (r_lo <= offset < r_hi):
                    if right_side:
                        return origin+face.getbbox(text[r_lo:offset], anchor='ls', **self.lang)[2]
                    prefix = origin+face.getlength(text[r_lo:offset], **self.lang)
                    return prefix+face.getbbox(text[offset], anchor='ls', **self.lang)[0]
            return position(offset)

        marks = self.marks[bi] if self.mode == '刊物' else []
        rectangles = []
        glyph = self.font(self.p['size']).getbbox('国', anchor='ls', **self.lang)
        for lo, hi, origin, face in runs:
            fragment = text[lo:hi]
            fill = self.p['title_ink'] if (self.mode == '备忘录' and row['heading']) else self.p['ink']
            draw.text((origin, base+visual_offset(face, fragment, self.lang)), fragment,
                      font=face, fill=fill, anchor='ls', **self.lang)
        if self.mode == '刊物':
            uy = base+glyph[3]+15
            for lo, hi in marks:
                lo, hi = max(start, lo), min(end, hi)
                if lo < hi:
                    rx0 = round(ink_edge(lo))+1
                    rx1 = round(ink_edge(hi, True))-1
                    if rx1 > rx0:
                        draw.line((rx0, uy, rx1, uy), fill=JOURNAL_STYLE['underline'], width=4)
                        rectangles.append((rx0, uy-2, rx1, uy+2))
        bbox = layer.getbbox()
        if bbox is None:
            bbox = (self.p['x'], base+glyph[1], self.p['x']+1, base+glyph[3])
        return layer, [bbox[0], bbox[1]-base, bbox[2], bbox[3]-1-base], rectangles

    def metric(self, row):
        key = (row['block'], row['offset'], row['end'])
        if key not in self.metric_cache:
            self.metric_cache[key] = self.row_layer(row)[1]
        return self.metric_cache[key]

    def place(self, rows, top):
        p, placed = self.p, []
        if self.mode == '备忘录':
            body_g = self.font(p['size']).getbbox('国', anchor='ls', **self.lang)
            head_g = self.font(p['heading_size'], 'bold').getbbox('国', anchor='ls', **self.lang)
            for i, row in enumerate(rows):
                g = head_g if row['heading'] else body_g
                if i == 0:
                    base = top - g[1]
                else:
                    prev = rows[i-1]
                    if prev['block'] == row['block']:
                        base += p['heading_step'] if row['heading'] else p['step']
                    elif prev['heading']:
                        base += p['after'] - g[1] + head_g[3]
                    elif row['heading']:
                        base += p['before'] - g[1] + body_g[3]
                    else:
                        base += p['gap'] - g[1] + body_g[3]
                placed.append(dict(row, baseline=base,
                                   ink_bounds=[self.block_x(row['block']), base+g[1], p['right'], base+g[3]]))
            return dict(rows=placed, bottom=placed[-1]['ink_bounds'][3])
        base = top-self.metric(rows[0])[1]
        for i, row in enumerate(rows):
            box = self.metric(row)
            if i:
                prev = rows[i-1]
                if prev['block'] == row['block']:
                    base += p['heading_step'] if row['heading'] else p['step']
                else:
                    gap = p['after'] if prev['heading'] else p['before'] if row['heading'] else p['gap']
                    base += self.metric(prev)[3]+gap+1-box[1]
            placed.append(dict(row, baseline=base,
                               ink_bounds=[box[0], base+box[1], box[2], base+box[3]]))
        return dict(rows=placed, bottom=placed[-1]['ink_bounds'][3])

    def legal_end(self, rows, i, j):
        chosen = rows[i:j]
        if chosen[-1]['heading']:
            return False
        last_heading = next((k for k in range(len(chosen)-1, -1, -1) if chosen[k]['heading']), None)
        if last_heading is not None and sum(not r['heading'] for r in chosen[last_heading+1:]) < self.p['follow']:
            return False
        return True

    def _splits_mark(self, row, end=None):
        bi = row['block']
        marks = self.article_mark_ranges[bi] if self.mode == '长文' else self.marks[bi]
        pos = row['end'] if end is None else end
        return any(a < pos < z for a, z, *_ in marks)

    def _row_cut_ok(self, rows, i, j):
        last = rows[j-1]
        if not self.legal_end(rows, i, j) or self._splits_mark(last):
            return False
        if j == len(rows) or last['para_end']:
            return True
        nxt = rows[j]
        short = nxt['para_end'] and nxt['end']-nxt['offset'] <= (4 if self.mode == '备忘录' else 6)
        orphan = self.mode == '刊物' and last['para_start'] and j-i >= 4
        return not (short or orphan)

    def fit(self, rows, i, top):
        bottom, legal = self.p['bottom'], {}
        for j in range(i+1, len(rows)+1):
            page = self.place(rows[i:j], top)
            if page['bottom'] > bottom:
                break
            if self._row_cut_ok(rows, i, j):
                legal[j] = page
        if not legal:
            raise ValueError('阅读区容不下完整重点、标题及后文或合法续行。')
        k = max(legal)
        # Aesthetic retreat has its own budget after mandatory protections.
        if (k < len(rows) and k-1 in legal and
                bottom-legal[k-1]['bottom'] <= min(180, .10*(bottom-top))):
            def pause(r):
                return r['para_end'] or self.blocks[r['block']]['text'][r['end']-1] in '。！？…”》）】.!?；，：、,;:'
            if not pause(rows[k-1]) and pause(rows[k-2]):
                k -= 1
        return dict(legal[k], top=top, kind='body', stop=k)

    def bilingual_pages(self):
        if not self.pairs:
            raise ValueError('刊物双语模式缺少正文pairs。')
        j = JOURNAL_STYLE
        _, _, en_w, cn_w = _bi_geometry()
        cn_font = self.font(j['bi_cn_size'], 'regular')
        en_font = self.font(j['bi_en_size'], 'latin')
        top, bottom, gap = j['bi_top'], j['bi_bottom'], j['bi_group_gap']
        pages, cur_items, cur_y, physical = [dict(kind='cover', rows=[])], [], top, 2
        for pi, pair in enumerate(self.pairs):
            en_lines = _wrap_latin_left(pair['en'], en_w, en_font, page_num=physical)
            cn_rows = [(a, z) for a, z, _ in wrapped_rows(
                pair['zh'], cn_w, lambda a, z: mixed_width(cn_font, pair['zh'][a:z], self.lang), strict=True)]
            en_h = (len(en_lines)-1)*j['bi_en_step']+j['bi_en_size']
            cn_h = (len(cn_rows)-1)*j['bi_cn_step']+j['bi_cn_size']
            block_h = max(en_h, cn_h)
            if top+block_h > bottom:
                target_page = physical+1 if cur_items else physical
                raise ValueError(f'刊物双语第{target_page}页单组段落过高，超出单页版心，请按语义拆分为两组。')
            if cur_items and cur_y+block_h > bottom:
                pages.append(dict(kind='bilingual_body', items=cur_items, bottom=cur_y-gap, rows=[]))
                cur_items, cur_y, physical = [], top, physical+1
            cur_items.append(dict(pair=pi, y=cur_y, en_lines=en_lines, cn_rows=cn_rows, height=block_h))
            cur_y += block_h+gap
        if cur_items:
            pages.append(dict(kind='bilingual_body', items=cur_items, bottom=cur_y-gap, rows=[]))
        return pages

    def _journal_tail(self, pages):
        if len(pages)<2 or len(pages[-1]['rows'])>2:
            return
        rows = pages[-2]['rows']+pages[-1]['rows']
        top, bottom = self.p['top'], self.p['bottom']
        def fit(part):
            if not self.legal_end(part,0,len(part)):
                return
            layout = self.place(part,top)
            if layout['bottom'] <= bottom:
                return dict(layout,kind='body',top=top)
        joined = fit(rows)
        if joined:
            pages[-2:] = [joined]
            return
        def valid_cut(a,b):
            return a['para_end'] or not (a['para_start'] or (b['para_end'] and b['end']-b['offset']<=6)
                    or any(x<a['end']<z for x,z in self.marks[a['block']]))
        if len(pages)>=3:
            prev = pages[-3]['rows']
            for j in range(1,min(3,len(rows)-3)+1):
                left = fit(prev+rows[:j])
                if not left:
                    continue
                right = fit(rows[j:])
                if right and valid_cut(rows[j-1],rows[j]):
                    pages[-3:] = [left,right]
                    return
        for j in range(len(rows)-3,0,-1):
            if not valid_cut(rows[j-1],rows[j]):
                continue
            left, right = fit(rows[:j]), fit(rows[j:])
            if left and right and bottom-left['bottom'] <= min(360,(bottom-top)*.35):
                pages[-2:] = [left,right]
                return
        self.tail_warnings.append('刊物末页仅一两行，已保留原文及重点。')

    def pages(self, cover_only=False):
        if self.mode == '长文':
            return self._article_pages(cover_only)
        if self.mode == '刊物' and cover_only:
            return [dict(kind='cover', rows=[])]
        if self.mode == '刊物' and self.bilingual:
            return self.bilingual_pages()
        rows = [r for bi in range(len(self.blocks)) for r in self.natural_lines(bi)]
        if not rows:
            raise ValueError('缺少正文blocks。')
        pages = [dict(kind='cover', rows=[])] if self.mode == '刊物' else []
        first_top = self.p['top']
        if self.mode == '备忘录':
            probe = Image.new('RGB', (W, H), self.p['paper'])
            self.titles(probe)
            first_top = self.title_record['body_top']
        self.tail_warnings = []
        body = self._flow_rows(rows, first_top)
        return pages + self._align_page_ends(body)

    def _flow_rows(self, rows, top):
        pages, i = [], 0
        while i < len(rows):
            page = self.fit(rows, i, self.p['top'] if pages else top)
            pages.append(page)
            i = page.pop('stop')
        if self.mode == '刊物':
            self._journal_tail(pages)
        return pages

    def _page_end_cut(self, row):
        bi, a, end = row['block'], row['offset'], row['end']
        block = self.blocks[bi]
        text = block['text']
        if (block.get('line_breaks') or block.get('heading') or block.get('dialogue')
                or end == len(text) or text[end-1] in CLOSING):
            return
        for cut in range(end-1, max(a, end-4), -1):
            if (text[cut-1] not in '。！？；，' or text[cut].isspace()
                    or text[cut] in CLOSING or self._splits_mark(row, cut)):
                continue
            if self.mode == '长文':
                glyphs, pos = [], a
                for glyph in row['glyphs']:
                    pos += len(glyph[0])
                    glyphs.append(glyph)
                    if pos >= cut:
                        break
                if pos != cut:
                    continue
                w = glyphs[-1][2] + glyphs[-1][3]
                short = dict(row, end=cut, text=text[a:cut], glyphs=glyphs)
            else:
                w = self.width(bi, a, cut)
                short = dict(row, end=cut, break_reason='page_punctuation')
            if w >= .88 * (self.p['right'] - self.p['x']):
                return short

    def _article_suffix(self, row, start):
        # Freeze every preceding row. Only the remaining text of this block needs new wraps.
        bi, idx = row['block'], row['uid']
        units = self._article_units
        end = idx+1
        while end < len(units) and units[end].get('para') == bi:
            end += 1
        suffix = [dict(row, offset=a, end=z, text=self.blocks[bi]['text'][a:z], glyphs=g)
                  for a,z,g in self._article_body_wrap(bi, row['end'])]
        self._article_units = units[:idx] + [row] + [
            dict(u, uid=j) for j,u in enumerate(suffix+units[end:], idx+1)]
        self._article_prepare_constraints()
        if not self._article_page_end_ok(start, idx+1, len(self._article_units)):
            return None
        top = self.p['top']
        part = self._article_stack(self._article_units[start:idx+1], top)
        return [dict(part, top=top, kind='body')] + self._article_refine(self._article_paginate(idx+1))

    def _align_page_ends(self, body):
        article = self.mode == '长文'
        key = 'items' if article else 'rows'

        def count(p):
            return sum(r.get('type', 'row') == 'row' for r in p[key])

        for i, page in enumerate(body):
            if i+1 == len(body):
                break
            rows = page[key]
            short = self._page_end_cut(rows[-1])
            if short is None:
                continue
            trial = copy(self)
            try:
                if article:
                    candidate = trial._article_suffix(short, rows[0]['uid'])
                else:
                    bi, top = short['block'], page['top']
                    rest = trial.natural_lines(bi, short['end'])
                    rest.extend(r for p in body[i+1:] for r in p[key] if r['block'] != bi)
                    trial.tail_warnings = []
                    part = trial.place(rows[:-1]+[short], top)
                    candidate = [dict(part, kind='body', top=top)] + trial._flow_rows(rest, self.p['top'])
            except ValueError:
                # The optional cut must never weaken a protection or prevent normal layout.
                continue
            if not candidate or len(candidate) > len(body)-i or candidate[0]['bottom'] > self.p['bottom']:
                continue
            if count(candidate[-1]) < min(3, count(body[-1])):
                continue
            body[i:] = candidate
            if article:
                self._article_units = trial._article_units
                self._article_prepare_constraints()
            else:
                self.tail_warnings = trial.tail_warnings
        return body

    def page_break_report(self, plans, details, warnings):
        body = [p for p in plans if p['kind'] != 'cover']
        article = self.mode == '长文'
        def content(page):
            if article:
                return ''.join(u.get('text','') for u in page['items'])
            if self.bilingual:
                return ''.join(self.pairs[u['pair']]['zh'] for u in page['items'])
            return ''.join(self.blocks[r['block']]['text'][r['offset']:r['end']] for r in page['rows'])

        for i, (page, nxt) in enumerate(zip(body, body[1:])):
            detail = details[i]
            detail['seam'] = content(page)[-8:] + ' ｜ ' + content(nxt)[:8]
            physical = legal = 0
            fits = False
            if not article and self.bilingual:
                # The next indivisible pair has already failed the measured height test.
                reason = '双语整组保护'
            else:
                key = 'items' if article else 'rows'
                cur = page[key]
                rows = cur + nxt[key]
                for j in range(len(cur)+1, len(rows)+1):
                    if article:
                        part = self._article_stack(rows[:j], page['top'])
                    else:
                        part = self.place(rows[:j], page['top'])
                    if part['bottom'] > self.p['bottom']:
                        break
                    fits = True
                    if article:
                        physical += rows[j-1].get('style') not in (None, 'heading')
                        ok = self._article_page_end_ok(cur[0]['uid'],rows[j-1]['uid']+1,len(self._article_units))
                    else:
                        physical += not rows[j-1]['heading']
                        ok = self._row_cut_ok(rows, 0, j)
                    if i+2 == len(body) and self.mode != '备忘录' and 0 < len(rows)-j < 3:
                        ok = False
                    if ok:
                        legal = physical
                reason = '可回收留白' if legal else '硬保护' if fits else '正常排满'
            detail.update(legal_extra_rows=legal, space_reason=reason)
            if legal >= 2:
                warnings.append(f"第{detail['page']}页还能合法容纳 {legal} 行正文，请复核翻页接缝。")

    def toolbar(self, im, show_date=False):
        c, S = MEMO_CHROME, 4
        bar_h, cy, r = c['bar_h'], c['bar_cy'], c['cap_r']
        lcx = c['bar_margin'] + r
        rx1 = W - c['bar_margin']
        rx0 = rx1 - c['right_pill_w']
        layer = Image.new('RGBA', (W, bar_h), (0, 0, 0, 0))
        sh = Image.new('RGBA', (W, bar_h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        sd.ellipse((lcx-r, cy-r+10, lcx+r, cy+r+10), fill=(0, 0, 0, 20))
        sd.rounded_rectangle((rx0, cy-r+10, rx1, cy+r+10), radius=r, fill=(0, 0, 0, 20))
        layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)))

        hi = Image.new('RGBA', (W*S, bar_h*S), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hi)
        hd.ellipse(((lcx-r)*S, (cy-r)*S, (lcx+r)*S, (cy+r)*S),
                   fill=(255, 255, 255, 250), outline=c['pill_edge'], width=2*S)
        hd.rounded_rectangle((rx0*S, (cy-r)*S, rx1*S, (cy+r)*S), radius=r*S,
                             fill=(255, 255, 255, 250), outline=c['pill_edge'], width=2*S)
        col = c['icon_col']

        def stroke(points, w):
            hd.line(points, fill=col, width=w, joint='curve')
            for px, py in points:
                hd.ellipse((px-w//2, py-w//2, px+w//2, py+w//2), fill=col)

        stroke([((lcx+17)*S, (cy-39)*S), ((lcx-22)*S, cy*S), ((lcx+17)*S, (cy+39)*S)], 11*S)
        scx, sw = (rx0+124)*S, 9*S
        box_top, box_bot = (cy-14)*S, (cy+48)*S
        hd.rounded_rectangle((scx-38*S, box_top, scx+38*S, box_bot), radius=15*S, outline=col, width=sw)
        hd.rectangle((scx-16*S, box_top-4*S, scx+16*S, box_top+14*S), fill=(255, 255, 255, 255))
        tip = (cy-48)*S
        stroke([(scx, (cy+16)*S), (scx, tip)], sw)
        stroke([(scx-22*S, tip+22*S), (scx, tip), (scx+22*S, tip+22*S)], sw)
        mcx, dr = (rx1-124)*S, round(7.5*S)
        for dx in (-34, 0, 34):
            hd.ellipse((mcx+dx*S-dr, cy*S-dr, mcx+dx*S+dr, cy*S+dr), fill=col)
        layer.alpha_composite(hi.resize((W, bar_h), Image.Resampling.LANCZOS))
        im.paste(layer, (0, 0), layer)
        if show_date and self.memo_date:
            d = ImageDraw.Draw(im)
            tf = self.font(c['date_size'], 'regular')
            tw = mixed_width(tf, self.memo_date, self.lang)
            draw_mixed(d, round((W-tw)/2), c['date_baseline'], self.memo_date, tf, c['date_color'], self.lang)

    def frame(self, im, physical, total, body_page=None, body_bottom=None):
        d, p = ImageDraw.Draw(im), self.p
        author, _name, _label = author_meta(self.spec)
        c = MEMO_CHROME
        if physical == total and body_bottom is not None and body_bottom < c['end_limit_y']:
            sy = body_bottom+c['end_gap']
            d.rounded_rectangle((p['x'], sy, p['x']+56, sy+5), radius=3, fill=p['accent'])
            draw_tracked(d, self.font(36, 'medium'), 'END', p['x'], sy+28, 6, c['footer_color'])
        d.text((p['x'], c['footer_text_y']), author, font=self.font(c['footer_size'], 'medium'),
               fill=c['footer_color'], anchor='lt', **self.lang)
        draw_tracked(d, self.font(c['page_num_size'], 'regular'), f'{body_page:02d} / {total:02d}',
                     p['right'], c['footer_text_y']+4, 5, c['footer_color'], right=True)

    def titles(self, im):
        lines, p = self.spec['title_lines'], self.p
        semantic_lines(lines, 'title_lines须为按语义准备的1至2行非空标题。')
        d = ImageDraw.Draw(im)
        if self.mode == '备忘录':
            for size in range(p['title_size'], 0, -2):
                face = self.font(size, 'bold')
                if max(mixed_width(face, t, self.lang) for t in lines) <= p['right']-p['x']:
                    break
            else:
                raise ValueError('标题超出版心。')
            step = round(size * p['title_ratio'])
            base = p['title_top']-face.getbbox(lines[0], anchor='ls', **self.lang)[1]
            bottom = base
            for i, text in enumerate(lines):
                b = base+i*step
                draw_mixed(d, p['x'], b, text, face, p['title_ink'], self.lang)
                bottom = b+face.getbbox(text, anchor='ls', **self.lang)[3]
            self.title_record = dict(size=size, top=p['title_top'], step=step, body_top=bottom+p['title_after'],
                                     body_gap=p['title_after'], date=self.memo_date)
            return

    def _init_article_layout(self):
        spec = self.spec
        for key in ('cover_title_sizes', 'cover_title_offset_y'):
            if key in spec:
                raise ValueError(f'长文已取消 {key}；请用 title_lines 控制 1–3 行语义断行，并移除旧字段。')
        if 'pages' in spec:
            raise ValueError('长文不再使用图解式 pages；请改用唯一主线 source_text + blocks（见 references/memo-and-article.md）。')
        if 'article_layout_version' in spec:
            raise ValueError('article_layout_version 为渲染器写入制作记录的内部字段，不可在 spec.json 中输入。')
        self.separator = spec.get('paragraph_separator', '\n\n')
        if not isinstance(self.separator, str) or not self.separator:
            raise ValueError('paragraph_separator 须为非空文字。')
        source = spec.get('source_text')
        if not isinstance(source, str) or not source.strip():
            raise ValueError('长文须提供非空 source_text。')
        blocks = spec.get('blocks')
        if not isinstance(blocks, list) or not blocks:
            raise ValueError('长文须提供非空 blocks 数组；仅使用 source_text + blocks 主线。')
        title = spec.get('title')
        if not isinstance(title, str) or not title.strip():
            raise ValueError('长文须提供非空 title。')
        self.article_warnings = []
        self._cover_info = None
        self._article_cover_warned = False
        self._article_full_plans = None
        self._article_page_warnings_done = False
        self._optical_cache, self._article_row_meta_cache = {}, {}
        self._article_ink_cache = {}
        self.article_blocks, self.article_mark_ranges, self.article_mark_details = [], [], []
        self.article_figures = {}
        self.article_label = str(spec.get('channel_label') or author_meta(spec)[2]).strip()
        self.article_fonts = self.font.article_audit()
        for role, info in self.article_fonts.items():
            if info.get('degraded') and info.get('note'):
                self.article_warnings.append(info['note'])
        dgroup, prev_dialogue = 0, False
        for bi, block in enumerate(blocks):
            if not isinstance(block, dict):
                raise ValueError(f'blocks[{bi}] 须为对象。')
            extra = set(block) - ARTICLE_FIELDS
            if 'section_title' in extra:
                raise ValueError(f'blocks[{bi}] 不允许 section_title。仅原文独立短标题可设 heading: true。')
            if extra:
                hint = '；已取消 number，请保持普通正文或用 marks/对话；原文独立短标题才用 heading' if 'number' in extra else ''
                raise ValueError(f'blocks[{bi}] 含不支持的字段：{"、".join(sorted(map(str, extra)))}{hint}。')
            text = block.get('text')
            _check_single_para(text, f'blocks[{bi}].text 须为非空、无硬换行的原文段落。', strip_check=True)
            heading = block.get('heading', False)
            if type(heading) is not bool:
                raise ValueError(f'blocks[{bi}].heading 须为 true/false。')
            if heading:
                if any(ch in text for ch in '。！？!?；;'):
                    raise ValueError(f'blocks[{bi}].heading 仅用于原文明确存在的独立短标题（沿用原字、单行）；含句末标点、问句或结论的整段不得整体放大，请删除 heading 并保持普通正文（可用 marks 摘取关键句）。')
                target_w = self.p['right'] - self.p['x']
                photo = self._article_optical_layout(text, 'article_serif_bold', self.p['heading_size'])
                if max(photo['advance'], photo['ink_width']) > target_w:
                    raise ValueError(f'blocks[{bi}].heading 仅可用于本身适合单行呈现的原文独立标题；该块在标题字号下超过一行，禁止把普通段、步骤解释、问句或结论整体放大，请删除 heading 并保持普通正文。')
            item = {'text': text}
            if heading:
                item['heading'] = True
            dialogue = block.get('dialogue')
            if dialogue is not None:
                if heading:
                    raise ValueError(f'blocks[{bi}] 不能同时设置 heading: true 与 dialogue。')
                if not isinstance(dialogue, list) or not dialogue:
                    raise ValueError(f'blocks[{bi}].dialogue 须为非空数组。')
                joined, items = '', []
                for ii, it in enumerate(dialogue):
                    if not isinstance(it, dict):
                        raise ValueError(f'blocks[{bi}].dialogue[{ii}] 须为含 narration/speech 的对象。')
                    extra = set(it) - {'narration', 'speech'}
                    if extra:
                        raise ValueError(f'blocks[{bi}].dialogue[{ii}] 仅允许 narration 与 speech。')
                    speech = it.get('speech')
                    narration = it.get('narration', '')
                    if not isinstance(speech, str) or not speech.strip():
                        raise ValueError(f'blocks[{bi}].dialogue[{ii}].speech 须为非空文字。')
                    if not isinstance(narration, str):
                        raise ValueError(f'blocks[{bi}].dialogue[{ii}].narration 须为文字（可为空串）。')
                    if any(ch in narration + speech for ch in '\n\r'):
                        raise ValueError(f'blocks[{bi}].dialogue[{ii}] 不允许硬换行。')
                    joined += narration + speech
                    items.append({'narration': narration, 'speech': speech})
                if joined != text:
                    raise ValueError(f'blocks[{bi}].dialogue 逐项 narration+speech 拼接须逐字等于 block.text。')
                item['dialogue'] = items
                if not prev_dialogue:
                    dgroup += 1
                item['dialogue_group'] = dgroup
                prev_dialogue = True
            else:
                prev_dialogue = False
            raw_marks = block.get('marks')
            if raw_marks and (heading or dialogue is not None):
                raise ValueError(f'blocks[{bi}] 的 heading 或 dialogue 不支持 marks；重点仅用于普通正文段。')
            ranges, details = _resolve_article_marks(text, raw_marks, self.article_warnings, f'blocks[{bi}]')
            self.article_mark_ranges.append(ranges)
            self.article_mark_details.append(details)
            if 'figure' in block:
                limit = 3 if self.revision >= 3 else 2
                if len(self.article_figures) >= limit:
                    raise ValueError(f'blocks[{bi}].figure 超出全篇 {limit} 张上限。')
                if heading or dialogue is not None or bi + 1 >= len(blocks):
                    raise ValueError(f'blocks[{bi}].figure 须挂在两个普通段之间。')
                if self.revision < 3 and bi - 1 in self.article_figures:
                    raise ValueError('历史版两图之间须有未挂图段落。')
                brush = _figure_module()
                item['figure'] = brush.normalize(block['figure'], bi)
                self.article_figures[bi] = brush.paint(item['figure'], bi, self.font, self.lang,
                                                       mixed_width, ink_bounds, draw_mixed)
            self.article_blocks.append(item)
        _check_source_match([b['text'] for b in self.article_blocks], self.separator, source,
                            '长文 blocks 按 paragraph_separator 拼接须逐字等于 source_text（不可删改、增补、重排或遗漏）；请检查 source_text 与 blocks。')
        dialogue_speech, dialogue_blocks = {}, {}
        for bi, block in enumerate(self.article_blocks):
            if not block.get('dialogue'):
                continue
            gid = block['dialogue_group']
            dialogue_speech[gid] = dialogue_speech.get(gid, 0) + sum(
                1 for it in block['dialogue'] if it['speech'].strip())
            dialogue_blocks.setdefault(gid, []).append(bi)
        for gid, count in dialogue_speech.items():
            if count < 2:
                where = '、'.join(f'blocks[{bi}]' for bi in dialogue_blocks[gid])
                raise ValueError(
                    f'{where} 的相邻对话组仅 {count} 条非空原话：单句假设引语、自问自答或故事中的单句引语不单独设 dialogue，'
                    '请回归普通正文（必要时用 marks 标重点）；多轮原话须同段或相邻段合计 ≥2 项，'
                    '禁止把同一句话人为拆成两项凑数。')
        self.blocks = self.article_blocks
        for bi in self.article_figures:
            nxt = self.article_blocks[bi+1]
            if nxt.get('heading') or 'dialogue' in nxt:
                raise ValueError(f'blocks[{bi}].figure 后须接普通正文。')
        self._article_build_units()
        self.article_cover_layout()

    # ---------- Long-article optical (mixed Chinese/Latin) layout ----------

    def _article_optical_layout(self, text, role, size):
        key = (text, role, size)
        if key in self._optical_cache:
            return self._optical_cache[key]
        face = self.font(size, role)
        atoms = [(m.group(), m.start(), m.end()) for m in re.finditer(r'[A-Za-z0-9][A-Za-z0-9%/_.+\-]*|.', text)]
        has_han = any(_is_han(ch) for ch in text)
        items, cursor = [], 0.0
        if not has_han:
            adv = face.getlength(text, **self.lang)
            items = [{'text': text, 'x': 0.0, 'dy': 0, 'face': face, 'advance': adv}]
            cursor = adv
        else:
            for idx, (tok, _s, _e) in enumerate(atoms):
                is_latin = bool(re.match(r'^[A-Za-z0-9]', tok))
                if idx:
                    prev_tok = atoms[idx - 1][0]
                    if (is_latin and _is_han(prev_tok[-1])) or (_is_han(tok[0]) and re.match(r'^[A-Za-z0-9]', prev_tok)):
                        cursor += round(size * 0.07)
                dy = 0
                if is_latin:
                    left = next((atoms[j][0] for j in range(idx - 1, -1, -1) if _is_han(atoms[j][0])), '')
                    right = next((atoms[j][0] for j in range(idx + 1, len(atoms)) if _is_han(atoms[j][0])), '')
                    if left or right:
                        neighbor = self._article_optical_layout((left or '') + (right or ''), role, size)
                        latin = self._article_optical_layout(tok, role, size)
                        han_mid = (neighbor['ink_box'][1] + neighbor['ink_box'][3]) / 2.0
                        lat_mid = (latin['ink_box'][1] + latin['ink_box'][3]) / 2.0
                        dy = int(round(han_mid - lat_mid))
                adv = face.getlength(tok, **self.lang)
                items.append({'text': tok, 'x': cursor, 'dy': dy, 'face': face, 'advance': adv})
                cursor += adv
        pad, baseline = 2 * size, 2 * size
        width, height = max(1, int(math.ceil(cursor)) + 2 * pad), 3 * size
        mask = Image.new('L', (width, height), 0)
        md = ImageDraw.Draw(mask)
        for it in items:
            md.text((pad + it['x'], baseline + it['dy']), it['text'], font=it['face'], fill=255, anchor='ls', **self.lang)
        box = mask.getbbox()
        if box is None:
            raise ValueError(f'长文标题须含可见文字：{text!r}')
        ink = (box[0] - pad, box[1] - baseline, box[2] - pad, box[3] - baseline)
        out = {'text': text, 'role': role, 'size': size, 'items': items, 'advance': cursor,
               'ink_box': ink, 'ink_width': ink[2] - ink[0]}
        self._optical_cache[key] = out
        return out

    def _article_optical_draw(self, draw, layout, x_origin, baseline, fill):
        for it in layout['items']:
            draw.text((x_origin + it['x'], baseline + it['dy']), it['text'], font=it['face'], fill=fill, anchor='ls', **self.lang)

    # ---------- Long-article cover (Plan B: medium sans, title on top) ----------

    def _article_title_fit(self, lines, sub_layout):
        """Fit a size and vertically centre the accent+title group between header rule and photo."""
        cfg, p = ARTICLE_COVER, self.p
        l, t, r, _b = cfg['photo_box']
        width, rule_bottom = r - l, ARTICLE_STYLE['rule_bottom']
        region_h = t - rule_bottom
        for size in range(cfg['max_size'], cfg['size_floor'] - 1, -2):
            layouts = [self._article_optical_layout(line, 'article_medium', size) for line in lines]
            if any(lo['ink_width'] > width for lo in layouts):
                continue
            line_gap = round(size * cfg['line_gap_ratio'])
            cursor = (cfg['accent_height'] - 1) + cfg['accent_to_title']
            rows_rel = []
            for line, lo in zip(lines, layouts):
                baseline = cursor - lo['ink_box'][1]
                rows_rel.append({'text': line, 'layout': lo, 'baseline_rel': baseline, 'x_origin': l - lo['ink_box'][0],
                                 'ink_rel': [l, cursor, l + lo['ink_width'], baseline + lo['ink_box'][3]]})
                cursor = rows_rel[-1]['ink_rel'][3] + line_gap
            title_bottom = rows_rel[-1]['ink_rel'][3]
            sub_rel, content_bottom = None, title_bottom
            if sub_layout is not None:
                sub_top = title_bottom + cfg['subtitle_gap']
                sub_base = sub_top - sub_layout['ink_box'][1]
                sub_rel = {'text': self.article_subtitle, 'layout': sub_layout, 'baseline_rel': sub_base,
                           'x_origin': l - sub_layout['ink_box'][0],
                           'ink_rel': [l, sub_top, l + sub_layout['ink_width'], sub_base + sub_layout['ink_box'][3]]}
                content_bottom = sub_rel['ink_rel'][3]
            free = region_h - content_bottom
            top_pad = (free - cfg['visual_bias_px']) // 2
            bottom_pad = free - top_pad
            if top_pad < 0 or bottom_pad < cfg['min_title_photo_gap']:
                continue
            group_top = rule_bottom + top_pad
            accent_box = [l, group_top, l + cfg['accent_width'], group_top + cfg['accent_height'] - 1]
            rows = []
            for rr in rows_rel:
                baseline, ib = group_top + rr['baseline_rel'], rr['ink_rel']
                rows.append({'text': rr['text'], 'layout': rr['layout'], 'baseline': baseline,
                             'x_origin': rr['x_origin'],
                             'ink_bbox': [ib[0], group_top + ib[1], ib[2], group_top + ib[3]]})
            sub_row = None
            if sub_rel:
                baseline, ib = group_top + sub_rel['baseline_rel'], sub_rel['ink_rel']
                sub_row = {'text': sub_rel['text'], 'layout': sub_rel['layout'], 'baseline': baseline,
                           'x_origin': sub_rel['x_origin'],
                           'ink_bbox': [ib[0], group_top + ib[1], ib[2], group_top + ib[3]]}
            return {'rows': rows, 'sub_row': sub_row, 'size': size, 'gap': bottom_pad,
                    'group_top': group_top, 'group_height_px': content_bottom, 'group_top_space_px': top_pad,
                    'group_bottom_space_px': bottom_pad, 'free_px': free, 'accent_box': accent_box,
                    'visual_bias_px': bottom_pad - top_pad,
                    'first_line_ink_top': rows[0]['ink_bbox'][1], 'content_bottom': group_top + content_bottom}
        return None

    def _article_title_candidates(self, title):
        punct = [i for i, ch in enumerate(title[:-1]) if _title_separator(title, i)
                 or ch in '。！？!?' or (ch == '.' and not title[i+1].isdigit())]
        raw = []
        for k, first in enumerate(punct):
            for cuts in [(first,)] + [(first, q) for q in punct[k+1:]]:
                parts, start = [], 0
                for pos in cuts:
                    parts.append(title[start:pos + (title[pos] not in _TITLE_SEPARATORS)].strip())
                    start = pos + 1
                parts.append(title[start:].strip())
                if all(parts) and _article_title_reconstructs(parts, title):
                    raw.append(parts)
        out, seen = [], set()
        for cand in raw:
            key = tuple(cand)
            if key not in seen:
                seen.add(key)
                out.append(cand)
        if len(out) > 12:
            def balance(cand):
                lens = [len(real_chars(x)) for x in cand]
                return (max(lens) - min(lens), sum(lens))
            out = sorted(out, key=balance)[:12]
        return out

    def article_cover_layout(self):
        if self._cover_info is not None:
            return self._cover_info
        cfg, spec = ARTICLE_COVER, self.spec
        title = spec.get('title')
        if not isinstance(title, str) or not title.strip():
            raise ValueError('长文须提供非空 title。')
        title = title.strip()
        sub = spec.get('cover_subtitle', '')
        if sub is None:
            sub = ''
        if not isinstance(sub, str):
            raise ValueError('cover_subtitle 须为文字；空字符串/省略即关闭。')
        if '\n' in sub or '\r' in sub:
            raise ValueError('cover_subtitle 须为单行文字；请精简或删除。')
        sub = sub.strip()
        self.article_subtitle = sub
        l, t, r, _b = cfg['photo_box']
        width = r - l
        sub_layout = self._article_optical_layout(sub, 'article_regular', cfg['subtitle_size']) if sub else None
        if sub_layout is not None and sub_layout['ink_width'] > width:
            raise ValueError('长文封面副题超出版心；请精简或删除 cover_subtitle。')
        auto = 'title_lines' not in spec
        if not auto:
            lines = spec['title_lines']
            if not _article_title_reconstructs(lines, title):
                raise ValueError('长文 title_lines 须为 1–3 行语义断行，并逐字还原 title：仅换行处可省分隔标点（，,：:；;、）及空格，保留时间、比例和语气标点。')
            fit = self._article_title_fit(lines, sub_layout)
            if fit is None:
                raise ValueError(f'长文封面标题在 {cfg["max_size"]}px 至 {cfg["size_floor"]}px 内仍超出版心或无法在照片上方保留 100px 净距；请精简标题或调整 title_lines。')
        else:
            single = self._article_title_fit([title], sub_layout)
            if single is None:
                raise ValueError(f'长文封面标题过长，在 {cfg["max_size"]}px 至 {cfg["size_floor"]}px 内仍放不下；请提供 title_lines 语义断行或精简标题。')
            lines, fit = [title], single
            if single['size'] < 185:
                best, best_lines = None, None
                for cand in self._article_title_candidates(title):
                    candidate_fit = self._article_title_fit(cand, sub_layout)
                    if candidate_fit is None:
                        continue
                    if best is None or (candidate_fit['size'], -len(cand)) > (best['size'], -len(best_lines)):
                        best, best_lines = candidate_fit, cand
                if best is not None and best['size'] > single['size']:
                    lines, fit = best_lines, best
        rows, sub_row, size = fit['rows'], fit['sub_row'], fit['size']
        if size < 185 and not self._article_cover_warned:
            if auto:
                msg = (f'长文封面未提供 title_lines，自动按单行/天然标点断行后字号为 {size}px（<185px）；'
                       '请用 title_lines 提供 1–3 行语义断行（不得改字），当前不硬拦截。')
            else:
                msg = f'长文封面标题字号偏小（{size}px < 185px），建议调整 title_lines 的语义断行；当前不硬拦截。'
            self.article_warnings.append(msg)
            self._article_cover_warned = True
        info = {
            'title': title, 'title_lines': list(lines), 'title_auto': auto, 'title_size': size,
            'line_widths': [row['ink_bbox'][2] - row['ink_bbox'][0] for row in rows],
            'advance_widths': [round(row['layout']['advance'], 2) for row in rows],
            'first_line_ink_top': fit['first_line_ink_top'], 'title_top': fit['first_line_ink_top'],
            'accent_box': list(fit['accent_box']), 'accent_to_title_px': cfg['accent_to_title'],
            'group_top_space_px': fit['group_top_space_px'], 'group_bottom_space_px': fit['group_bottom_space_px'],
            'title_photo_gap_px': fit['gap'], 'visual_bias_px': fit['visual_bias_px'],
            'group_top_px': fit['group_top'], 'group_height_px': fit['group_height_px'],
            'free_space_px': fit['free_px'],
            'photo_box': [l, t, r, _b], 'title_bottom': rows[-1]['ink_bbox'][3],
            'min_title_photo_gap': cfg['min_title_photo_gap'],
            'spare_over_min_gap_px': max(0, fit['gap'] - cfg['min_title_photo_gap']),
            'subtitle': sub, 'subtitle_row': sub_row, 'rows': rows, 'font_role': 'article_medium',
            'line_gap_px': round(size * cfg['line_gap_ratio']),
            'header_rule_bottom': ARTICLE_STYLE['rule_bottom'], 'article_layout_version': ARTICLE_LAYOUT_VERSION,
        }
        self.title_record = {'size': size, 'sizes': [size] * len(lines), 'lines': list(lines), 'auto': auto,
                             'photo_box': [l, t, r, _b], 'title_top': fit['first_line_ink_top'],
                             'group_top_space_px': fit['group_top_space_px'],
                             'group_bottom_space_px': fit['group_bottom_space_px'],
                             'title_bottom': rows[-1]['ink_bbox'][3], 'subtitle': sub,
                             'article_layout_version': ARTICLE_LAYOUT_VERSION}
        self._cover_info = info
        return info

    def draw_article_cover(self, im, total):
        info = self.article_cover_layout()
        draw, p = ImageDraw.Draw(im), self.p
        draw.rounded_rectangle(tuple(info['accent_box']), radius=4, fill=p['accent'])
        for row in info['rows']:
            self._article_optical_draw(draw, row['layout'], row['x_origin'], row['baseline'], p['ink'])
        if info['subtitle_row']:
            row = info['subtitle_row']
            self._article_optical_draw(draw, row['layout'], row['x_origin'], row['baseline'], ARTICLE_COVER['subtitle_color'])
        cover = self.spec.get('cover')
        if not isinstance(cover, str) or not Path(cover).is_file():
            raise ValueError('长文封面照片缺失：请提供 cover（图库或本次指定照片），或先按路由生成 1 张 AI 封面图；不会调用刊物代码作画引擎。')
        l, t, r, b = info['photo_box']
        photo = load_image(cover, self.spec.get('cover_crop'))
        im.paste(ImageOps.fit(photo, (r - l, b - t), method=Image.Resampling.LANCZOS), (l, t))
        return info['line_widths']

    def _article_draw_header(self, draw, physical, total):
        p = self.p
        face = self.font(p['header_size'], 'article_regular')
        label, page = self.article_label, f'{physical:02d} / {total:02d}'
        lw, pw = mixed_width(face, label, self.lang), mixed_width(face, page, self.lang)
        if lw + pw + 60 > p['right'] - p['x']:
            raise ValueError('长文页眉栏目名过长，无法与页码同处一行；请缩短 channel_label。')
        draw_mixed(draw, p['x'], p['header_baseline'], label, face, p['muted'], self.lang)
        draw_mixed(draw, p['right'] - pw, p['header_baseline'], page, face, p['muted'], self.lang)
        draw.line((p['x'], p['rule_y'], p['right'], p['rule_y']), fill=p['rule'], width=p['rule_width'])

    # ---------- Long-article inner-page flow layout ----------

    def _article_wrap_dialogue(self, text, style):
        p = self.p
        role, size = ('article_serif_bold', p['dialogue_size']) if style == 'speech' else ('article_regular', p['narration_size'])
        if not text:
            return []
        usable = p['right'] - p['x'] - p['dialogue_indent']
        return wrapped_rows(text, usable, lambda a, z: mixed_width(self.font(size, role), text[a:z], self.lang),
                            strict=True, pattern=ARTICLE_TOKEN_PATTERN)

    def _article_body_wrap(self, bi, start=0):
        """One advance plan for wrapping, drawing and the edges of sand marks."""
        text = self.article_blocks[bi]['text'][start:]
        size, limit = self.p['body_size'], self.p['right'] - self.p['x']
        roles = ['article_regular'] * len(text)
        for a, z, style in self.article_mark_ranges[bi]:
            a, z = max(0, a-start), max(0, z-start)
            roles[a:z] = ['article_semibold' if style == 'bold' else 'article_medium'] * (z - a)

        # Keep Latin runs intact. The wrap tokens (including number + unit) remain indivisible.
        punctuation = '，。！？；：、）》】'
        atoms, edges = [], {0: 0}
        for token in re.finditer(ARTICLE_TOKEN_PATTERN, text):
            a, z = token.span()
            while a < z:
                b = a + 1
                if text[a].isascii() and text[a].isalnum():
                    while b < z and text[b].isascii() and not text[b].isspace() and roles[b] == roles[a]:
                        b += 1
                frag, role = text[a:b], roles[a]
                advance = self.font(size, role).getlength(frag, **self.lang)
                prev, cur = text[a-1:a], text[a]
                gap = 0
                if (_is_han(prev) and cur.isascii() and cur.isalnum()
                        or _is_han(cur) and prev.isascii() and prev.isalnum()):
                    gap = round(size * .07)
                if prev and prev in punctuation and cur in CLOSING + OPENING:
                    left = self._article_ink_metrics(cur, role, size)[0]
                    gap = -max(0, min(size * .45, atoms[-1][4] + left - size * .14))
                spare = 0
                if frag in punctuation:
                    spare = max(0, advance - self._article_ink_metrics(frag, role, size)[2])
                atoms.append((frag, role, advance, gap, spare))
                a = b
            edges[z] = len(atoms)

        def fit(factor):
            starts, ends = [], [0]
            for j, (frag, _, width, gap, spare) in enumerate(atoms):
                if j and factor and _is_han(atoms[j-1][0][-1]) and _is_han(frag[0]):
                    gap -= factor * size * .02
                starts.append(ends[-1] + gap)
                # Use only empty side bearings. Never double-compress an adjacent pair.
                reserve = 0 if j == len(atoms)-1 else size * .22
                trim = 0 if j+1 < len(atoms) and atoms[j+1][3] < 0 else max(0, spare - reserve)
                ends.append(starts[-1] + width - factor * trim)
            rows = wrapped_rows(text, limit, lambda a, z: ends[edges[z]] - starts[edges[a]],
                                strict=True, pattern=ARTICLE_TOKEN_PATTERN)
            return rows, starts, ends

        rows, starts, ends = fit(0)
        tail = text[rows[-1][0]:].strip().strip(CLOSING)
        if len(rows) > 1 and len(tail) in (1, 2):
            # A new mixed-script gap may turn a one-character tail into two. Only try the lightest fit there.
            for factor in ((.25, .5, .75, 1) if len(tail) == 1 else (.25,)):
                trial, xs, xe = fit(factor)
                if (len(trial) < len(rows) and all(t[1] >= r[1] for t, r in zip(trial, rows))
                        and len(text[trial[-1][0]:].strip().strip(CLOSING)) > 1):
                    rows, starts, ends = trial, xs, xe
                    break
            else:
                if len(tail) == 1 and not start:
                    self.article_warnings.append(f'blocks[{bi}] 段尾单字无法微收，保留自然折行。')
        for a, z, _ in rows:
            lo, hi = edges[a], edges[z]
            yield a+start, z+start, [(atoms[j][0], atoms[j][1], starts[j] - starts[lo],
                          (starts[j+1] if j+1 < hi else ends[hi]) - starts[j]) for j in range(lo, hi)]

    def _article_build_units(self):
        units = []

        def row(style, text, block, offset, end, **kw):
            item = {'type': 'row', 'uid': len(units), 'style': style, 'text': text, 'block': block,
                    'offset': offset, 'end': end, 'source': True}
            item.update(kw)
            units.append(item)

        for bi, block in enumerate(self.article_blocks):
            text = block['text']
            if block.get('heading'):
                row('heading', text, bi, 0, len(text), run=bi)
            elif block.get('dialogue') is not None:
                gid, pos = block['dialogue_group'], 0
                for ii, it in enumerate(block['dialogue']):
                    item_key, start_idx = f'{bi}:{ii}', len(units)
                    narr, speech = it['narration'], it['speech']
                    if narr:
                        for a, z, _reason in self._article_wrap_dialogue(narr, 'narr'):
                            row('narr', narr[a:z], bi, pos + a, pos + z,
                                item=item_key, group=gid)
                    pos += len(narr)
                    for a, z, _reason in self._article_wrap_dialogue(speech, 'speech'):
                        row('speech', speech[a:z], bi, pos + a, pos + z,
                            item=item_key, group=gid)
                    pos += len(speech)
                    end_idx = len(units)
                    if end_idx <= start_idx:
                        raise ValueError(f'blocks[{bi}].dialogue[{ii}] 未生成可见行。')
                    units[start_idx]['item_first'] = True
                    units[end_idx - 1]['item_last'] = True
            else:
                for a, z, glyphs in self._article_body_wrap(bi):
                    row('body', text[a:z], bi, a, z, para=bi, glyphs=glyphs)
                if bi in self.article_figures:
                    units.append({'type': 'figure', 'uid': len(units), 'block': bi})
        self._article_units = units
        self._article_prepare_constraints()

    def _article_prepare_constraints(self):
        units, blocks, p = self._article_units, self.article_blocks, self.p
        self._article_heading_info, self._figure_spans, self.article_dialogue = {}, {}, {}
        covered = {bi: [] for bi in range(len(blocks))}
        for u in units:
            if u['type'] == 'row' and u.get('source'):
                covered[u['block']].append(u)
        for bi, block in enumerate(blocks):
            rows = covered[bi]
            if ''.join(u['text'] for u in rows) != block['text']:
                raise ValueError(f'长文分页渲染计划未完整覆盖 blocks[{bi}] 原文（有遗漏、重复或乱序），已停止排版。')
            if not rows or rows[0]['offset'] != 0 or rows[-1]['end'] != len(block['text']) or any(
                    a['end'] != b['offset'] for a, b in zip(rows, rows[1:])):
                raise ValueError(f'长文分页渲染计划 blocks[{bi}] 字符范围不连续，已停止排版。')
        rendered = sum(len(u['text']) for u in units if u['type'] == 'row' and u.get('source'))
        block_chars = sum(len(b['text']) for b in blocks)
        if rendered != block_chars:
            raise ValueError('长文分页渲染计划字符总数与 blocks 原文不一致，已停止排版。')
        self._article_coverage = {'source_chars': len(self.spec['source_text']), 'block_chars': block_chars,
                                  'rendered_chars': rendered, 'blocks': len(blocks), 'exact': True,
                                  'separator_count': max(0, len(blocks) - 1)}
        self._article_body_prefix = [0] * (len(units) + 1)
        for i, u in enumerate(units):
            self._article_body_prefix[i + 1] = self._article_body_prefix[i] + (
                1 if u['type'] == 'row' and u['style'] != 'heading' else 0)
        i = 0
        while i < len(units):
            u = units[i]
            if u['type'] == 'row' and u['style'] == 'heading':
                run_end = i + 1
                while run_end < len(units) and units[run_end]['type'] == 'row' and units[run_end]['style'] == 'heading':
                    run_end += 1
                section_end = run_end
                while section_end < len(units) and not (units[section_end]['type'] == 'row' and units[section_end]['style'] == 'heading'):
                    section_end += 1
                body_rows = sum(1 for x in units[run_end:section_end] if x['type'] == 'row' and x['style'] != 'heading')
                if body_rows == 0:
                    raise ValueError(f'原文独立标题后缺少正文，不能孤悬页底：blocks[{u["block"]}] 的标题。')
                for k in range(i, run_end):
                    self._article_heading_info[k] = {'section_end': section_end, 'run_end': run_end, 'body_rows': body_rows}
                i = run_end
            else:
                i += 1
        for u in units:
            if u['type'] == 'row' and u.get('group') is not None:
                gid = u['group']
                g = self.article_dialogue.setdefault(gid, {'start': u['uid'], 'end': u['uid'], 'items': {}, 'blocks': set()})
                g['end'] = u['uid']
                g['blocks'].add(u['block'])
                entry = g['items'].setdefault(u['item'], [u['uid'], u['uid']])
                entry[1] = u['uid']
        for gid, g in self.article_dialogue.items():
            g['atomic'] = self._article_stack(units[g['start']:g['end'] + 1], p['top'])['bottom'] <= p['bottom']
            g['item_atomic'] = {}
            for item_key, (a, z) in g['items'].items():
                fits = self._article_stack(units[a:z + 1], p['top'])['bottom'] <= p['bottom']
                g['item_atomic'][item_key] = fits
            g['item_count'] = len(g['items'])
            g['blocks'] = sorted(g['blocks'])
            g['speech_count'] = sum(
                1 for bi in g['blocks'] for item in self.article_blocks[bi]['dialogue'] if item['speech'].strip())
        # Protect just the adjacent two lines on each side, not entire long paragraphs.
        for idx, u in enumerate(units):
            if u['type'] == 'figure':
                first = idx-2 if idx >= 2 and units[idx-2]['block'] == u['block'] else idx-1
                last = idx+2 if idx+2 < len(units) and units[idx+2]['block'] == u['block']+1 else idx+1
                if self.revision >= 3 and self._figure_spans:
                    prev = next(reversed(self._figure_spans))
                    count = sum(v.get('style') == 'body' for v in units[prev+1:idx])
                    if count < 5:
                        raise ValueError(f"blocks[{u['block']}].figure 与前图只隔 {count} 行，至少需要 5 行普通正文。")
                self._figure_spans[idx] = (first, last)

    def _figure_break_error(self, start, end):
        seen = False
        for idx, (first, last) in self._figure_spans.items():
            if first < end <= last or (start <= idx < end and (seen or start > first)):
                return f"blocks[{self._article_units[idx]['block']}].figure 无法与上下文同页，请换位置或删图。"
            seen |= start <= idx < end

    def _article_row_layer(self, unit, base=220):
        text, style, p = unit['text'], unit['style'], self.p
        layer = Image.new('RGBA', (W, 420), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        x = p['x'] + (p['dialogue_indent'] if style in ('narr', 'speech') else 0)
        highlight_x = []
        if style == 'body':
            for j, (frag, role, dx, width) in enumerate(unit['glyphs']):
                face = self.font(p['body_size'], role)
                draw.text((x + dx, base + visual_offset(face, frag, self.lang)), frag, font=face,
                          fill=p['ink'], anchor='ls', **self.lang)
                if role == 'article_medium':
                    if j and unit['glyphs'][j-1][1] == role:
                        highlight_x[-1] = (highlight_x[-1][0], x + dx + width)
                    else:
                        highlight_x.append((x + dx, x + dx + width))
        else:
            role, size = (('article_serif_bold', p['dialogue_size']) if style == 'speech'
                          else ('article_regular', p['narration_size']))
            draw_mixed(draw, x, base, text, self.font(size, role),
                       p['ink'] if style == 'speech' else p['muted'], self.lang)
        box = layer.getbbox()
        if box is None:
            raise ValueError(f'长文正文行无可见字面：{text!r}')
        ink_rel = [box[0], box[1] - base, box[2], box[3] - base]
        rects_rel = []
        if highlight_x:
            y0, y1 = ink_rel[1] - p['mark_pad_top'], ink_rel[3] + p['mark_pad_bottom']
            for a, z in highlight_x:
                rects_rel.append([int(round(a)) - p['mark_pad_x'], y0, int(round(z)) + p['mark_pad_x'], y1])
        xs = [ink_rel[0]] + [r[0] for r in rects_rel]
        ys = [ink_rel[1]] + [r[1] for r in rects_rel]
        xe = [ink_rel[2]] + [r[2] for r in rects_rel]
        ye = [ink_rel[3]] + [r[3] for r in rects_rel]
        return layer, {'ink_rel': ink_rel, 'decor_rel': [min(xs), min(ys), max(xe), max(ye)],
                       'rects_rel': rects_rel, 'style': style}

    def _article_row_meta(self, unit):
        if unit['style'] == 'heading':
            p = self.p
            layout = self._article_optical_layout(unit['text'], 'article_serif_bold', p['heading_size'])
            x_origin = p['x'] - layout['ink_box'][0]
            ink = [p['x'], layout['ink_box'][1], p['x'] + layout['ink_width'], layout['ink_box'][3]]
            return {'ink_rel': ink, 'decor_rel': ink, 'rects_rel': [], 'style': 'heading',
                    'optical': layout, 'x_origin': x_origin}
        # A punctuation trial can reuse a UID with a different range or tracking.
        key = (unit['style'], unit['block'], unit['offset'], unit['end'], tuple(unit.get('glyphs', ())))
        if key not in self._article_row_meta_cache:
            self._article_row_meta_cache[key] = self._article_row_layer(unit)[1]
        return self._article_row_meta_cache[key]

    def _article_step(self, unit):
        return {'heading': self.p['heading_step'], 'body': self.p['body_step'],
                'narr': self.p['narration_step'], 'speech': self.p['dialogue_step']}.get(unit['style'], self.p['body_step'])

    def _article_gap(self, prev, cur):
        p, pk, ck = self.p, prev['style'], cur['style']
        if ck == 'heading':
            if pk == 'heading':
                return 0 if cur.get('run') == prev.get('run') else 30
            return p['heading_before']
        if pk == 'heading':
            return p['heading_after']
        if pk == 'narr':
            if ck == 'narr' and cur.get('item') == prev.get('item'):
                return 0
            if ck == 'speech' and cur.get('item') == prev.get('item'):
                return p['narration_speech_gap']
            return p['item_gap']
        if pk == 'speech':
            if cur.get('item') == prev.get('item'):
                return 0
            if ck in ('narr', 'speech'):
                return p['item_gap']
            return p['dialogue_group_gap']
        if pk == 'body':
            if ck == 'body':
                return 0 if cur.get('para') == prev.get('para') else p['para_gap']
            return p['dialogue_group_gap']
        return p['para_gap']

    def _article_ink_metrics(self, text, role, size):
        key = (text, role, size)
        if key not in self._article_ink_cache:
            self._article_ink_cache[key] = ink_bounds(text, self.font(size, role), self.lang)
        return self._article_ink_cache[key]

    def _article_stack(self, units, top):
        p, placed = self.p, []
        prev = prev_baseline = bottom = None
        for u in units:
            if u['type'] == 'row':
                meta = self._article_row_meta(u)
                if prev is None:
                    baseline = top - meta['ink_rel'][1]
                elif prev['type'] == 'figure':
                    baseline = bottom + p['figure_gap'] - meta['decor_rel'][1]
                else:
                    baseline = prev_baseline + self._article_step(prev) + self._article_gap(prev, u)
                ink = [meta['ink_rel'][0], baseline + meta['ink_rel'][1], meta['ink_rel'][2], baseline + meta['ink_rel'][3]]
                decor = [meta['decor_rel'][0], baseline + meta['decor_rel'][1], meta['decor_rel'][2], baseline + meta['decor_rel'][3]]
                rects = [[r[0], baseline + r[1], r[2], baseline + r[3]] for r in meta['rects_rel']]
                item = dict(u)
                item.update({'placement': 'row', 'baseline': baseline, 'ink_bbox': ink, 'decor_bbox': decor, 'rects': rects})
                if u['style'] == 'heading':
                    item['optical'], item['x_origin'] = meta['optical'], meta['x_origin']
                placed.append(item)
                prev, prev_baseline = item, baseline
                bottom = max(bottom if bottom is not None else decor[3], decor[3])
            else:
                image, _ = self.article_figures[u['block']]
                y = top if prev is None else prev['decor_bbox'][3] + p['figure_gap']
                bottom = y + image.height
                prev = dict(u, top=y, bottom=bottom)
                placed.append(prev)
        return {'items': placed, 'bottom': bottom if bottom is not None else top}

    def _article_dialogue_page_end_ok(self, start, end, n):
        """Enforce group atomicity, item-preferred splits and no narration-only page tails."""
        units = self._article_units
        for g in self.article_dialogue.values():
            if end <= g['start'] or start > g['end']:
                continue
            if g['atomic']:
                if start > g['start'] or end < g['end'] + 1:
                    return False
            elif end < g['end'] + 1:
                prev, nxt = units[end - 1], units[end]
                if prev['type'] != 'row' or nxt['type'] != 'row':
                    return False
                if prev.get('item') != nxt.get('item'):
                    if not (prev.get('item_last') and nxt.get('item_first')):
                        return False
                else:
                    item = prev.get('item')
                    if g['item_atomic'].get(item, True):
                        return False
                    if sum(1 for x in units[start:end] if x['type'] == 'row' and x.get('item') == item and x['style'] == 'speech') < 1:
                        return False
        return True

    def _article_page_end_ok(self, start, end, n):
        units = self._article_units
        if end <= start or self._figure_break_error(start, end):
            return False
        if end < n:
            if self.revision >= 3 and self._splits_mark(units[end-1]):
                return False
            # 整行分页点微调（不改自然行内折行、不搬字）：末页不只剩一行文本；自然段不把唯一短尾行留到下一页顶部。
            if n - end == 1 and end - start >= 2 and units[end]['type'] == 'row':
                return False
            if (units[end - 1]['type'] == 'row' and units[end - 1]['style'] == 'body'
                    and units[end]['type'] == 'row' and units[end]['style'] == 'body'
                    and units[end - 1].get('para') is not None and units[end - 1].get('para') == units[end].get('para')):
                nxt = units[end + 1] if end + 1 < n else None
                if nxt is None or nxt.get('type') != 'row' or nxt.get('style') != 'body' or nxt.get('para') != units[end].get('para'):
                    return False
        for h, info in self._article_heading_info.items():
            if start <= h < end and end < info['section_end']:
                cnt = self._article_body_prefix[end] - self._article_body_prefix[h + 1]
                if cnt < min(2, info['body_rows']):
                    return False
        if not self._article_dialogue_page_end_ok(start, end, n):
            return False
        return True

    def _article_paginate(self, start=0):
        units, p, n = self._article_units, self.p, len(self._article_units)
        plans = []
        while start < n:
            top = p['top']
            max_end = start
            for end in range(start + 1, n + 1):
                stack = self._article_stack(units[start:end], top)
                if stack['bottom'] > p['bottom']:
                    break
                max_end = end
            if max_end == start:
                raise ValueError(f'长文第{len(plans) + 2}页起始内容过高：单行文字或单个示意图超出页面可用高度。')
            if self.revision >= 3 and sum(start <= a and b < max_end for a, b in self._figure_spans.values()) > 1:
                raise ValueError('两张示意图连同上下文落在同一页，每页至多 1 图，请换位置或删图。')
            chosen = next((end for end in range(max_end, start, -1) if self._article_page_end_ok(start, end, n)), None)
            if chosen is None:
                chosen = max_end
                error = self._figure_break_error(start, chosen)
                if error:
                    raise ValueError(error)
                if not self._article_dialogue_page_end_ok(start, chosen, n):
                    raise ValueError(
                        '长文分页无法在保留对话规则的前提下断页：不允许旁白独留页底、原话全部掉到下一页，'
                        '也不允许拆开完整对话项；请精简过长的旁白或原话，或将该段回归普通正文。')
                if self.revision >= 3:
                    raise ValueError('长文无法同时保留完整重点、标题和正文续行，请核对过长重点与段组。')
            stack = self._article_stack(units[start:chosen], top)
            plans.append({'kind': 'body', 'items': stack['items'], 'bottom': stack['bottom'], 'top': top})
            start = chosen
        return plans

    def _article_refine(self, plans):
        if len(plans)<2 or self.revision == 1:
            return plans
        units, p = self._article_units, self.p
        n = len(units)
        # Keep existing wraps. Each candidate is a boundary between two whole rows.
        def rank(j):
            if j == n:
                return 0
            a,b = units[j-1:j+1]
            if a['type'] != 'row' or b['type'] != 'row':
                return -1
            if a['block'] != b['block']:
                return 3
            if any(m['start']<a['end']<m['end'] for m in self.article_mark_details[a['block']]):
                return -1
            tail = a['text'].rstrip('”’」』）》】"\' ')
            if tail.endswith(('。','！','？','…','!','?')) or re.search(r'[\u3400-\u9fff]\.$',tail):
                return 2
            return int(tail.endswith(('，','：','；','、',',',':',';')))

        # Retain the best prefix for each reachable cut, so an early move cannot add a page.
        baseline = plans[0]['items'][0]['uid']
        states = {baseline: ((0,0,0,0),[])}
        for page in plans:
            baseline += len(page['items'])
            last = baseline == n
            options = [baseline]
            if not last:
                options = (range(max(1, baseline-1), baseline+1) if self.revision >= 3
                           else range(max(1,baseline-2),min(n,baseline+3)))
            following = {}
            for j in options:
                score = rank(j)
                if j != baseline and score <= max(0,rank(baseline)):
                    continue
                for i,(weight,prev) in states.items():
                    if not self._article_page_end_ok(i,j,n):
                        continue
                    part = self._article_stack(units[i:j],p['top'])
                    if part['bottom'] > p['bottom']:
                        continue
                    if not last:
                        gap = p['bottom'] - part['bottom']
                        if self.revision >= 3:
                            if j < baseline and gap > .12 * (p['bottom']-p['top']):
                                continue
                        elif gap > max(p['bottom']-page['bottom'], p['page_warn_ratio']*(p['bottom']-p['top'])):
                            continue
                    if last and sum(t['type']=='row' for t in part['items']) < min(
                            3,sum(t['type']=='row' for t in page['items'])):
                        continue
                    cost = (weight[0]+(score==3), weight[1]+(score==2),
                            weight[2]+(score==1), weight[3]-abs(j-baseline))
                    if j not in following or cost > following[j][0]:
                        following[j] = (cost,prev+[dict(part,kind='body',top=p['top'])])
            states = following
        return states[n][1] if n in states else plans

    def _article_mark_report(self, plans):
        out = []
        for bi, details in enumerate(self.article_mark_details):
            for di, det in enumerate(details):
                pages = set()
                for physical, plan in enumerate(plans, 1):
                    if plan['kind'] != 'body':
                        continue
                    for it in plan['items']:
                        if (it['type'] == 'row' and it['style'] == 'body' and it['block'] == bi
                                and det['start'] < it['end'] and det['end'] > it['offset']):
                            pages.add(physical)
                out.append({**det, 'block': bi, 'pages': sorted(pages),
                            'cross_page': len(pages) > 1})
        return out

    def _article_collect_page_warnings(self, plans):
        if self._article_page_warnings_done:
            return
        self._article_page_warnings_done = True
        p = self.p
        available = p['bottom'] - p['top']
        if len(plans) > 1 and sum(u['type']=='row' for u in plans[-1]['items']) <= 2:
            self.article_warnings.append('长文末页仅一两行，请核对收尾节奏。')
        for idx, plan in enumerate(plans[:-1]):
            gap = p['bottom'] - plan['bottom']
            if gap > p['page_warn_ratio'] * available:
                self.article_warnings.append(
                    f'长文第{idx + 2}页底部剩余空间约 {round(gap / available * 100)}%（{gap}px，超过25%），请检查是否头紧脚空；'
                    '若为对话/示意图/原文独立标题整组保留，可保留现状。')
        for entry in self._article_mark_report([{'kind': 'cover'}] + plans):
            if entry['cross_page']:
                pages = '、'.join(str(x) for x in entry['pages'])
                self.article_warnings.append(f'长文重点「{entry["text"]}」跨页（第{pages}页）；如需同页可调整短语或位置。')

    def _article_pages(self, cover_only=False):
        if cover_only:
            if '_prior_figures' in self.spec:
                full = self._article_pages()
                if (self.spec['_prior_figures'] != self._figure_report(full)
                        or len(full) != 1+len(self.spec['reuse_body'])):
                    raise ValueError('长文记录的图形、页数与排版不一致，请移除复用字段重新排版。')
            return [{'kind': 'cover', 'rows': []}]
        if self._article_full_plans is None:
            body = self._article_refine(self._article_paginate())
            if self.revision >= 3:
                body = self._align_page_ends(body)
            self._article_full_plans = [{'kind': 'cover', 'rows': []}] + body
            self._article_collect_page_warnings(body)
        return list(self._article_full_plans)

    def _figure_report(self, plans):
        report = []
        for n, page in enumerate(plans[1:], 2):
            rows = page['items']
            for j, item in enumerate(rows):
                if item['type'] != 'figure':
                    continue
                image, labels = self.article_figures[item['block']]
                x, y = (W-image.width)//2, item['top']
                report.append(dict(block=item['block'], physical_page=n,
                    bbox_px=[x, y, x+image.width, item['bottom']],
                    label_boxes_px=[[x+l, y+t, x+r, y+b] for l,t,r,b in labels],
                    gap_before_px=y-rows[j-1]['decor_bbox'][3],
                    gap_after_px=rows[j+1]['decor_bbox'][1]-item['bottom'],
                    previous_body_free_px=self.p['bottom']-plans[n-2]['bottom'] if n>2 else None))
        return report


    def _article_dialogue_rule_spans(self, plan):
        p, out = self.p, {}
        for it in plan.get('items', []):
            if it.get('type') != 'row' or it.get('group') is None:
                continue
            gid, box = it['group'], it['ink_bbox']
            x0 = p['dialogue_rule_x']
            entry = out.setdefault(gid, {'group': gid, 'x0_px': x0,
                                         'x1_px': x0 + p['dialogue_rule_width'] - 1,
                                         'top_px': box[1], 'bottom_px': box[3]})
            entry['top_px'] = min(entry['top_px'], box[1])
            entry['bottom_px'] = max(entry['bottom_px'], box[3])
        return out

    def _article_dialogue_report(self, plans):
        out = []
        for gid, g in sorted(self.article_dialogue.items()):
            pages = sorted({physical for physical, plan in enumerate(plans, 1) if plan['kind'] == 'body'
                            for it in plan['items'] if it['type'] == 'row' and it.get('group') == gid})
            spans = {}
            for physical, plan in enumerate(plans, 1):
                if plan['kind'] != 'body':
                    continue
                for rule in self._article_dialogue_rule_spans(plan).values():
                    if rule['group'] == gid:
                        spans[str(physical)] = [rule['top_px'], rule['bottom_px']]
            out.append({'group': gid, 'blocks': g['blocks'], 'items': g['item_count'], 'pages': pages,
                        'cross_page': len(pages) > 1, 'atomic': g['atomic'],
                        'degraded': (not g['atomic']) and len(pages) > 1,
                        'item_atomic': dict(g['item_atomic']), 'speech_count': g['speech_count'],
                        'text_x_px': self.p['x'] + self.p['dialogue_indent'],
                        'usable_width_px': self.p['right'] - self.p['x'] - self.p['dialogue_indent'],
                        'dialogue_size_px': self.p['dialogue_size'], 'dialogue_step_px': self.p['dialogue_step'],
                        'narration_size_px': self.p['narration_size'], 'narration_step_px': self.p['narration_step'],
                        'page_rule_spans_px': spans})
        return out

    def article_check_report(self, plans, total_pages, reuse):
        p = self.p
        cover = self.article_cover_layout()
        info = {
            'mode': '长文', 'total_pages': total_pages, 'article_layout_version': ARTICLE_LAYOUT_VERSION,
            'pagination_revision': self.revision,
            'cover': {k: cover[k] for k in (
                'title', 'title_lines', 'title_auto', 'title_size', 'line_widths', 'advance_widths',
                'first_line_ink_top', 'accent_box', 'accent_to_title_px', 'photo_box', 'title_photo_gap_px',
                'group_top_space_px', 'group_bottom_space_px', 'visual_bias_px', 'group_top_px', 'group_height_px',
                'free_space_px', 'min_title_photo_gap', 'spare_over_min_gap_px', 'subtitle', 'line_gap_px', 'title_top',
                'header_rule_bottom', 'font_role', 'article_layout_version')},
            'fonts': {
                'roles': {'bold': 'article_semibold', 'cover_title': 'article_medium', 'highlight': 'article_medium', 'body': 'article_regular',
                          'narration': 'article_regular', 'heading': 'article_serif_bold',
                          'dialogue_speech': 'article_serif_bold'},
                'resolved': {role: {k: val for k, val in data.items() if k in (
                    'file', 'index', 'family', 'style', 'degraded', 'note', 'custom')}
                    for role, data in self.article_fonts.items()},
            },
            'coverage': dict(self._article_coverage),
            'dialogue_style': {
                'speech_size_px': p['dialogue_size'], 'speech_step_px': p['dialogue_step'],
                'narration_size_px': p['narration_size'], 'narration_step_px': p['narration_step'],
                'narration_speech_gap_px': p['narration_speech_gap'], 'item_gap_px': p['item_gap'],
                'text_x_px': p['x'] + p['dialogue_indent'],
                'usable_width_px': p['right'] - p['x'] - p['dialogue_indent'],
                'rule_x_px': [p['dialogue_rule_x'], p['dialogue_rule_x'] + p['dialogue_rule_width'] - 1],
                'rule_width_px': p['dialogue_rule_width'], 'rule_color': p['dialogue_rule_color'],
                'min_speech_count_per_group': 2,
            },
        }
        page_details, mark_entries, dialogue_entries = [], [], []
        if reuse:
            info['reuse_body'] = {'reused_pages': len(reuse), 'validated': True,
                                  'note': '按当前长文规则核验原记录版本、同目录 PNG、SHA-256、原文/blocks/有效字段与字体后复用内页。'}
        else:
            base = {}
            pos = 0
            mark_entries = self._article_mark_report(plans)
            for bi, b in enumerate(self.article_blocks):
                base[bi] = pos
                pos += len(b['text']) + len(self.separator)
            for physical, plan in enumerate(plans, 1):
                if plan['kind'] != 'body':
                    continue
                text_rows = [it for it in plan['items'] if it['type'] == 'row']
                source_rows = [it for it in text_rows if it.get('source')]
                if not source_rows:
                    raise ValueError(f'长文第{physical}页缺少原文行，无法完成全字符核验。')
                first, last = source_rows[0], source_rows[-1]
                first_ink = min(it['ink_bbox'][1] for it in text_rows)
                last_ink = max(it['ink_bbox'][3] for it in text_rows)
                marks_here = sum(physical in entry['pages'] for entry in mark_entries)
                page_details.append({
                    'page': physical, 'lines': len(text_rows),
                    'body_lines': sum(1 for it in text_rows if it['style'] != 'heading'),
                    'heading_lines': sum(1 for it in text_rows if it['style'] == 'heading'),
                    'figure_count': sum(it['type'] == 'figure' for it in plan['items']),
                    'source_range': {'first_block': first['block'], 'first_offset': first['offset'],
                                     'last_block': last['block'], 'last_offset': last['end'],
                                     'first_global': base[first['block']] + first['offset'],
                                     'last_global': base[last['block']] + last['end'],
                                     'chars': base[last['block']] + last['end'] - base[first['block']] - first['offset']},
                    'ink_top_px': first_ink, 'ink_bottom_px': last_ink, 'decor_bottom_px': plan['bottom'],
                    'top_gap_px': first_ink - p['rule_bottom'],
                    'bottom_gap_px': p['bottom'] - plan['bottom'],
                    'ink_bottom_gap_px': p['bottom'] - last_ink,
                    'marks_count': marks_here,
                    'dialogue_rules': list(self._article_dialogue_rule_spans(plan).values()),
                })
            dialogue_entries = self._article_dialogue_report(plans)
        info['pages'] = page_details
        info['marks'] = mark_entries
        info['dialogues'] = dialogue_entries
        info['figures'] = self._figure_report(self.pages() if reuse else plans)
        return info

    def _article_page_image(self, plan, physical, total, body_page=None):
        p = self.p
        im = Image.new('RGB', (W, H), p['paper'])
        draw = ImageDraw.Draw(im)
        self._article_draw_header(draw, physical, total)
        if plan['kind'] == 'cover':
            self.draw_article_cover(im, total)
            info = self.article_cover_layout()
            return im, {'kind': 'cover', 'physical_page': 1, 'title_size': info['title_size'],
                        'title_lines': info['title_lines'], 'photo_box': info['photo_box'],
                        'article_layout_version': ARTICLE_LAYOUT_VERSION}
        for it in plan['items']:
            if it['type'] == 'figure':
                image, _ = self.article_figures[it['block']]
                im.paste(image, ((W-image.width)//2, it['top']))
            elif it['style'] == 'heading':
                self._article_optical_draw(draw, it['optical'], it['x_origin'], it['baseline'], p['ink'])
            else:
                for rect in it.get('rects', []):
                    draw.rounded_rectangle(tuple(rect), radius=p['mark_radius'], fill=p['sand'])
                layer, _meta = self._article_row_layer(it)
                im.paste(layer, (0, it['baseline'] - 220), layer)
        for rule in self._article_dialogue_rule_spans(plan).values():
            draw.rounded_rectangle((rule['x0_px'], rule['top_px'], rule['x1_px'], rule['bottom_px']),
                                   radius=p['dialogue_rule_radius'], fill=p['dialogue_rule_color'])
        return im, {'kind': 'body', 'physical_page': physical, 'body_page': body_page,
                    'body_bottom': plan['bottom'], 'body_limit': p['bottom'],
                    'article_layout_version': ARTICLE_LAYOUT_VERSION}

    def draw_memo_selection(self, im, rows):
        c, p = MEMO_CHROME, self.p
        ranges = {}
        for r in rows:
            if r['heading'] or not self.marks[r['block']]:
                continue
            bi = r['block']
            ranges[bi] = (min(ranges.get(bi, (10**9, 0))[0], r['offset']),
                          max(ranges.get(bi, (10**9, 0))[1], r['end']))
        selected = next(((bi, a, z) for bi, (lo, hi) in ranges.items()
                         for a, z in self.marks[bi] if lo <= a and z <= hi), None)
        if selected is None:
            selected = next(((r['block'], a, z) for r in rows if not r['heading']
                             for a, z in self.marks[r['block']]
                             if a < r['end'] and z > r['offset']), None)
        if not selected:
            return None
        sel_bi, m0, m1 = selected
        sel_rows = [(r, max(r['offset'], m0), min(r['end'], m1)) for r in rows
                    if r['block'] == sel_bi and max(r['offset'], m0) < min(r['end'], m1)]
        if not sel_rows:
            return None
        glyph = self.font(p['size']).getbbox('国', anchor='ls', **self.lang)
        pad_outer = c['sel_pad_outer']
        pad_inner = round((p['step'] - (glyph[3] - glyph[1])) / 2) + 2
        d, rects = ImageDraw.Draw(im), []
        for idx, (r, lo, hi) in enumerate(sel_rows):
            base = r['baseline']
            top_y = rects[-1][3] if idx > 0 else base + glyph[1] - pad_outer
            bot_y = base + glyph[3] + (pad_outer if idx == len(sel_rows) - 1 else pad_inner)
            x0 = round(p['x'] + self.width(sel_bi, r['offset'], lo)) if idx == 0 else p['x']
            if idx == len(sel_rows) - 1:
                x1 = round(p['x'] + self.width(sel_bi, r['offset'], hi))
            else:
                x1 = max(round(p['x'] + self.width(sel_bi, r['offset'], r['end'])), p['right'] - 8)
            rects.append((x0, top_y, x1, bot_y))
            d.rectangle((x0, top_y, x1, bot_y), fill=p['mark_fill'])
        return rects[0], rects[-1]

    def draw_memo_handles(self, im, bounds):
        if not bounds:
            return
        first_r, last_r = bounds
        c, pad, S = MEMO_CHROME, 40, 4
        min_x, max_x = max(0, min(first_r[0], last_r[2]) - pad), min(W, max(first_r[0], last_r[2]) + pad)
        min_y, max_y = max(0, first_r[1] - pad), min(H, last_r[3] + pad)
        with _supersample(im, min_x, min_y, max_x - min_x, max_y - min_y, S) as hd:
            col, sw, br = self.p['accent'], c['handle_stem_w'] * S, c['handle_ball_r'] * S
            sx, sy0, sy1 = (first_r[0] - min_x) * S, (first_r[1] - min_y) * S, (first_r[3] - min_y) * S
            hd.line((sx, sy0 - 2 * S, sx, sy1), fill=col, width=sw)
            hd.ellipse((sx - br, sy0 - br * 2 + 2 * S, sx + br, sy0 + 2 * S), fill=col)
            ex, ey0, ey1 = (last_r[2] - min_x) * S, (last_r[1] - min_y) * S, (last_r[3] - min_y) * S
            hd.line((ex, ey0, ex, ey1 + 2 * S), fill=col, width=sw)
            hd.ellipse((ex - br, ey1 - 2 * S, ex + br, ey1 + br * 2 - 2 * S), fill=col)

    def journal_cover_layout(self):
        spec, j = self.spec, JOURNAL_STYLE
        lines = spec['title_lines']
        semantic_lines(lines, '刊物封面title_lines须为按语义准备的1至2行非空标题。')
        for k in ('cover_kicker', 'cover_lead', 'cover_lead_en'):
            if k in spec and not isinstance(spec[k], str):
                raise ValueError(f'{k}须为文字；空字符串关闭。')
        kicker = spec.get('cover_kicker', '').strip()
        lead = spec.get('cover_lead', '').strip()
        lead_en = spec.get('cover_lead_en', '').strip() if self.bilingual else ''
        bar_h, illo_top = j['cover_bar_h'], j['illo_top']
        title_top = bar_h+(194 if kicker else 98)

        lead_margin_x = 124
        lead_w = W-lead_margin_x*2
        lead_info = None
        if self.bilingual and (lead or lead_en):
            en_f, cn_f = self.font(44, 'latin'), self.font(48, 'regular')
            col_gap = 64
            en_w = round((lead_w-col_gap)*j['bi_en_ratio'])
            cn_w = lead_w-col_gap-en_w
            en_lines = _wrap_latin_left(lead_en, en_w, en_f) if lead_en else []
            cn_rows = [(a, z) for a, z, _ in wrapped_rows(
                lead, cn_w, lambda a, z: mixed_width(cn_f, lead[a:z], self.lang), strict=True)] if lead else []
            lead_h = max(len(en_lines)*68 if en_lines else 0, len(cn_rows)*74 if cn_rows else 0)
            arrow_y = illo_top-lead_h-118
            lead_info = dict(bilingual=True, arrow_y=arrow_y, margin_x=lead_margin_x,
                             en_w=en_w, col_gap=col_gap, en_lines=en_lines, cn_rows=cn_rows,
                             lead=lead, en_f=en_f, cn_f=cn_f)
        elif lead:
            lead_f = self.font(62, 'regular')
            cn_rows = [(a, z) for a, z, _ in wrapped_rows(
                lead, lead_w, lambda a, z: mixed_width(lead_f, lead[a:z], self.lang), strict=True)]
            lead_h = (len(cn_rows)-1)*94+62
            arrow_y = illo_top-lead_h-134
            lead_info = dict(bilingual=False, arrow_y=arrow_y, margin_x=lead_margin_x,
                             cn_rows=cn_rows, lead=lead, cn_f=lead_f)
        else:
            arrow_y = illo_top-40

        title_bot = arrow_y-52
        title_max_w = W-216
        avail_h = title_bot-title_top
        target = 276 if len(lines) == 1 else (260 if not kicker else 248)
        for size in range(target, 90, -2):
            face = self.font(size, 'black')
            boxes = [ink_bounds(t, face, self.lang) for t in lines]
            widths = [b[2]-b[0] for b in boxes]
            line_gap = round(size*0.42)
            total_h = sum(b[3]-b[1] for b in boxes)+line_gap*(len(lines)-1)
            if max(widths) <= title_max_w and total_h <= avail_h:
                break
        else:
            raise ValueError('刊物封面标题超出阅读区，请调整断行。')

        cur_top = title_top+(avail_h-total_h)/2.0-8
        title_rows = []
        for text, (ll, tt, rr, bb) in zip(lines, boxes):
            title_rows.append((text, (W-(rr-ll))/2.0-ll, cur_top-tt, face))
            cur_top += (bb-tt)+line_gap

        self.title_record = dict(size=size, sizes=[size]*len(lines), kicker=kicker, lead=lead,
                                 bilingual=self.bilingual, photo_box=[0, illo_top, W, H])
        self.journal_warnings = self.tail_warnings + cover_warnings('刊物', size, widths)
        if len(lines) == 1 and (len(real_chars(lines[0])) >= 9 or size < 220):
            self.journal_warnings.append(f'刊物封面单行标题偏长（{size}px），建议按语义拆为两行以改善上下留白。')
        if lead_info and len(lead_info['cn_rows']) >= 2:
            a, z = lead_info['cn_rows'][-1]
            if len(real_chars(lead[a:z])) <= 3:
                self.journal_warnings.append(f'刊物封面导语末行过短：「{lead[a:z]}」。')
        return widths, title_rows, kicker, lead_info

    def _fit_journal_tracked(self, text, role, size, min_size, spacing, sp_step, max_w):
        face = self.font(size, role)
        while _tracked_tokens(text, face, spacing)[3] > max_w and size > min_size:
            size -= 2
            spacing = max(2.0, spacing-sp_step)
            face = self.font(size, role)
        return face, spacing

    def draw_journal_cover(self, im):
        spec, j = self.spec, JOURNAL_STYLE
        widths, title_rows, kicker, lead_info = self.journal_cover_layout()
        d = ImageDraw.Draw(im)
        bar_h, illo_top = j['cover_bar_h'], j['illo_top']
        author, _, label = author_meta(spec)
        d.rectangle((0, 0, W, bar_h), fill=j['header'])
        _draw_journal_tracked(d, 116, bar_h/2.0, label, self.font(46, 'bold'), 5.0, j['header_ink'], align='left')
        rf = self.font(44, 'regular')
        rb = rf.getbbox(author, anchor='ls', **self.lang)
        d.text((W-116-rf.getlength(author, **self.lang), round(bar_h/2.0-(rb[1]+rb[3])/2.0)),
               author, font=rf, fill=j['header_ink'], anchor='ls', **self.lang)

        if kicker:
            k_latin = not any(ord(c) >= 0x2E80 for c in kicker)
            role, k_size, k_sp = ('latin', 52, 4.0) if k_latin else ('regular', 58, 11.0)
            kf, k_sp = self._fit_journal_tracked(kicker, role, k_size, 34, k_sp, 0.5, W-240)
            _draw_journal_tracked(d, W/2.0, bar_h+114, kicker, kf, k_sp, j['kicker'], align='center')

        for text, x, base, face in title_rows:
            draw_mixed(d, x, base, text, face, j['ink'], self.lang)

        if lead_info:
            mx = lead_info['margin_x']
            _draw_dotted_arrow(d, mx, W-mx, lead_info['arrow_y'], j['ink'])
            if lead_info['bilingual']:
                ly = lead_info['arrow_y']+84
                for line in lead_info['en_lines']:
                    d.text((mx, ly), line, font=lead_info['en_f'], fill=j['ink'], anchor='ls')
                    ly += 68
                cy = lead_info['arrow_y']+84
                cn_x = mx+lead_info['en_w']+lead_info['col_gap']
                for a, z in lead_info['cn_rows']:
                    draw_mixed(d, cn_x, cy, lead_info['lead'][a:z], lead_info['cn_f'], j['ink'], self.lang)
                    cy += 74
            else:
                ly = lead_info['arrow_y']+104
                for a, z in lead_info['cn_rows']:
                    draw_mixed(d, mx, ly, lead_info['lead'][a:z], lead_info['cn_f'], j['ink'], self.lang)
                    ly += 94

        if spec.get('_confirmed_base'):
            base = Image.open(spec['_confirmed_base']).convert('RGB')
            if base.size != (W, H-illo_top):
                raise ValueError(f'确认底图尺寸异常：{base.size}（须为 2160×1280）。')
            im.paste(base, (0, illo_top))
        elif spec.get('cover_style') == 'folio':
            draw_journal_folio(im, illo_top)
        else:
            im.paste(fit_image(spec['cover'], (W, H-illo_top), spec.get('cover_crop')), (0, illo_top))
        return widths

    def draw_journal_inner_chrome(self, im, physical, total, body_bottom=None):
        spec, j = self.spec, JOURNAL_STYLE
        d = ImageDraw.Draw(im)
        bar_h = j['inner_bar_h']
        d.rectangle((0, 0, W, bar_h), fill=j['header'])
        fallback = spec.get('header_title') or spec.get('title') or ''.join(spec.get('title_lines', []))
        htitle = str((spec.get('header_title_en') or fallback) if self.bilingual else fallback).strip()
        if htitle:
            h_latin = not any(ord(c) >= 0x2E80 for c in htitle)
            role, h_sp = ('latin', 5.0) if h_latin else ('bold', 8.0)
            hf, h_sp = self._fit_journal_tracked(htitle, role, 68, 44, h_sp, 0.4, W-220)
            _draw_journal_tracked(d, W/2.0, bar_h/2.0, htitle, hf, h_sp, j['header_ink'], align='center')

        author, _, _ = author_meta(spec)
        af = self.font(42, 'regular')
        ar = W-(j['bi_margin_x'] if self.bilingual else self.p['x'])
        d.text((ar-af.getlength(author, **self.lang), bar_h+72), author, font=af, fill=j['muted'], anchor='ls', **self.lang)
        _draw_dashed_rule(d, 0, W, bar_h+98, j['dash'])

        _draw_journal_tracked(d, W/2.0, H-96, f'{physical:02d} / {total:02d}', self.font(36, 'latin'), 3.0, j['page_num'], align='center')

    def draw_bilingual_body(self, im, plan):
        j, d = JOURNAL_STYLE, ImageDraw.Draw(im)
        en_x, cn_x, _, _ = _bi_geometry()
        en_f, cn_f = self.font(j['bi_en_size'], 'latin'), self.font(j['bi_cn_size'], 'regular')
        glyph = cn_f.getbbox('国', anchor='ls', **self.lang)
        for item in plan['items']:
            pi = item['pair']
            zh = self.pairs[pi]['zh']
            marks = self.pair_marks[pi]
            ey = item['y']
            for line in item['en_lines']:
                d.text((en_x, ey), line, font=en_f, fill=j['ink'], anchor='ls')
                ey += j['bi_en_step']
            cy = item['y']
            for a, z in item['cn_rows']:
                line_text = zh[a:z]
                draw_mixed(d, cn_x, cy, line_text, cn_f, j['ink'], self.lang)
                if marks:
                    uy = cy+glyph[3]+14
                    for m0, m1 in marks:
                        lo, hi = max(a, m0), min(z, m1)
                        if lo < hi:
                            sx = cn_x+mixed_width(cn_f, zh[a:lo], self.lang)+1
                            sub = zh[a:hi]
                            ex = cn_x+mixed_width(cn_f, sub, self.lang)
                            if sub[-1] in CLOSING:
                                adv = cn_f.getlength(sub[-1], **self.lang)
                                rb = cn_f.getbbox(sub[-1], anchor='ls', **self.lang)[2]
                                ex -= max(0.0, adv-rb-2.0)
                            if ex > sx:
                                d.line((round(sx), uy, round(ex)-1, uy), fill=j['underline'], width=4)
                cy += j['bi_cn_step']

    def page_image(self, plan, physical, total, body_page=None):
        if self.mode == '长文':
            return self._article_page_image(plan, physical, total, body_page)
        cover, p = plan['kind'] == 'cover', self.p
        if self.mode == '刊物':
            im = journal_paper()
            if cover:
                self.cover_widths = self.draw_journal_cover(im)
                record = dict(kind='cover', physical_page=1, title_size=self.title_record['size'],
                              photo_box=self.title_record['photo_box'])
                if self.spec.get('cover_style') == 'folio':
                    record['cover_style'] = 'folio'
                elif self.spec.get('_confirmed_base'):
                    record['photo_source'] = self.spec.get('cover') or 'confirmed_cover'
                    if self.spec.get('cover_style'):
                        record['cover_style'] = self.spec['cover_style']
                    if self.spec.get('_cover_recovered_from'):
                        record['cover_recovered_from'] = self.spec['_cover_recovered_from']
                else:
                    record['photo_source'] = self.spec['cover']
                return im, record
            if plan['kind'] == 'bilingual_body':
                self.draw_bilingual_body(im, plan)
                self.draw_journal_inner_chrome(im, physical, total, plan.get('bottom'))
                return im, dict(kind='body', physical_page=physical, body_page=body_page,
                                body_bottom=plan.get('bottom'), body_limit=JOURNAL_STYLE['bi_bottom'],
                                bilingual=True)
            for row in plan['rows']:
                layer, _, _ = self.row_layer(row)
                im.paste(layer, (0, row['baseline'] - 220), layer)
            self.draw_journal_inner_chrome(im, physical, total, plan.get('bottom'))
            return im, dict(kind=plan['kind'], physical_page=physical, body_page=body_page,
                            body_bottom=plan.get('bottom'), body_limit=p['bottom'])
        im = Image.new('RGB', (W, H), p['paper'])
        if body_page == 1:
            self.toolbar(im, show_date=True)
            self.titles(im)
        d = ImageDraw.Draw(im)
        h_groups = {}
        for r in plan['rows']:
            if r['heading']:
                h_groups.setdefault(r['block'], []).append(r)
        for hr in h_groups.values():
            d.rounded_rectangle((p['x'], hr[0]['ink_bounds'][1] - 3,
                                 p['x'] + MEMO_CHROME['quote_bar_w'], hr[-1]['ink_bounds'][3] + 5),
                                radius=5, fill=MEMO_CHROME['quote_bar_col'])
        memo_handles = self.draw_memo_selection(im, plan['rows'])
        for row in plan['rows']:
            layer, _, _ = self.row_layer(row)
            im.paste(layer, (0, row['baseline'] - 220), layer)
        if memo_handles:
            self.draw_memo_handles(im, memo_handles)
        self.frame(im, physical, total, body_page, plan.get('bottom'))
        return im, dict(kind=plan['kind'], physical_page=physical, body_page=body_page,
                        body_bottom=plan.get('bottom'), body_limit=p['bottom'])

def resolved(base, name):
    return str((base/Path(name).expanduser()).resolve())


def font_paths(fonts, base):
    return {k: v if k.endswith('_index') else resolved(base, v) for k, v in fonts.items()}


def load_personal(spec, base):
    config = Path(resolved(base, spec.get('personal_config', '~/.config/social-graphics/personal.json')))
    return config, (json.loads(config.read_text(encoding='utf-8-sig')) if config.is_file() else {})


def apply_personal(spec, mode, config, personal):
    p_fonts = personal.get('fonts')
    if isinstance(p_fonts, dict) and p_fonts:
        merged = font_paths(p_fonts, config.parent)
        if 'fonts' in spec:
            merged.update(spec['fonts'])
        spec['fonts'] = merged
    if not spec.get('footer') and personal.get('footer'):
        spec['footer'] = personal['footer']
    if mode in ('备忘录', '长文', '刊物'):
        author, _, default_label = author_meta(spec)
        spec['footer'] = author
        if mode in ('长文', '刊物') and not spec.get('channel_label'):
            spec['channel_label'] = str(personal.get('channel_label') or default_label).strip()


def _read_preview_lock(lock_path):
    if not lock_path or not lock_path.is_file():
        return None
    try:
        data = json.loads(lock_path.read_text(encoding='utf-8-sig'))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write_preview_lock(lock_path, payload):
    if not lock_path:
        return
    _write_json_atomic(lock_path,payload)


def _catalog(spec, base, config, personal):
    bundled = next((ROOT/'assets').glob('*/gallery/制作记录.json'), None)
    name = spec.get('gallery', personal.get('gallery', bundled))
    if not name:
        raise ValueError('请配置图库或指定照片。')
    path = Path(resolved(base if 'gallery' in spec else config.parent, name))
    assets = json.loads(path.read_text(encoding='utf-8-sig'))['assets']
    if not assets or any(a['id'] in (None,'') for a in assets) or len({a['id'] for a in assets}) != len(assets):
        raise ValueError('图库为空或编号重复。')
    return path, assets


def _state(path):
    data = json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else []
    if isinstance(data, list) and all(isinstance(r, str) for r in data):
        return dict(schema_version=2, legacy_requests=data, cursor=len(data), uses=[])
    if (not isinstance(data, dict) or data.get('schema_version') != 2
            or not isinstance(data.get('uses'),list) or not isinstance(data.get('legacy_requests'),list)
            or type(data.get('cursor')) is not int or data['cursor'] < 0):
        raise ValueError('图库状态版本异常。')
    return data


@contextmanager
def _gallery_lock(state):
    if state is None:
        yield
        return
    state.parent.mkdir(parents=True, exist_ok=True)
    with state.with_suffix('.lock').open('a+', encoding='utf-8') as lock:
        if os.name == 'nt':
            import msvcrt
            if not lock.tell():
                lock.write('0')
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _pick(assets, data, request, excluded, locked):
    by_id = {a['id']: a for a in assets}
    uses, legacy = data['uses'], data['legacy_requests']
    prior = next((u for u in uses if u['request'] == request), None)
    if prior or locked:
        identity = (prior or locked).get('id')
        if identity not in by_id or (locked and identity != locked['id']):
            raise ValueError('预览或历史照片与图库不一致，请核实编号并重新预览。')
        return by_id[identity]
    if request in legacy:
        return assets[legacy.index(request) % len(assets)]
    last = by_id.get(uses[-1]['id'], {}) if uses else {}
    start = assets.index(last)+1 if last else data['cursor'] % len(assets)
    ordered = assets[start:]+assets[:start]
    pool = [a for a in ordered if a['id'] not in excluded] or ordered
    if last:
        pool.sort(key=lambda a: a['id'] == last['id'])
    if last.get('scene'):
        pool.sort(key=lambda a: a.get('scene') == last['scene'])
    attempt = int(request.rsplit(':', 1)[1])
    return pool[(attempt-1) % len(pool)]


@contextmanager
def select_photo(spec, mode, file, config, personal, output=None, preview=False):
    key = 'background' if mode in ('朋友圈', '字幕') else 'cover'
    pages = spec.get('pages', [spec]) if mode == '字幕' else [spec]
    use_gallery = mode != '备忘录' and not (mode == '刊物' and (
        spec.get('cover_origin') in ('ai_image', 'code_art', 'user_photo', 'folio')
        or spec.get('_confirmed_base') or spec.get('_restored_cover') or spec.get('cover_style')))
    pending = []
    for p in pages:
        p.pop('gallery_id', None)
        if use_gallery and not (p.get('user_selected_photo') is True and key in p):
            req = p.get('gallery_request')
            if not isinstance(req, str) or not re.fullmatch(r'.+:[1-9][0-9]*', req) or req in pending:
                raise ValueError('每页须提供独立 gallery_request（目录#p01:1），指定照片请传图片及 user_selected_photo。')
            pending.append(req)
    if not pending:
        yield
        return
    base = file.parent
    catalog, assets = _catalog(spec, base, config, personal)
    state = Path(resolved(base, spec.get('gallery_state', config.parent/'gallery-state.json')))
    if 'gallery_state' in spec:
        spec['gallery_state'] = str(state)
    elif 'personal_config' in spec and not Path(spec['personal_config']).expanduser().is_absolute():
        spec['personal_config'] = str(config)
    lock_path = file.with_name(f'.{file.stem}.preview-lock.json')
    raw = _read_preview_lock(lock_path)
    if raw is None and lock_path.exists() and not preview:
        raise ValueError('选图预览锁损坏，请重新预览。')
    raw = raw or {}
    locks = raw.get('photos', {})
    if raw.get('gallery_request'):
        locks[raw['gallery_request']] = dict(id=raw['gallery_id'], crop=raw.get('crop'))
    snapshots = {}
    excluded = set(spec.get('exclude_gallery_ids', []))
    with _gallery_lock(state if output else None):
        data = _state(state)
        # When one page changes, reserve the photos already approved for the other pages.
        reserved = {u['request']:u['id'] for u in data['uses'] if u['request'] in pending}
        if raw.get('catalog') == str(catalog) and raw.get('key') == key:
            reserved.update({req:lock['id'] for req,lock in locks.items() if req in pending})
        for page in pages:
            if page.get('user_selected_photo') is True and key in page:
                continue
            req = page['gallery_request']
            locked = locks.get(req) if raw.get('catalog') == str(catalog) and raw.get('key') == key else None
            busy = excluded | {v for k,v in reserved.items() if k!=req}
            photo = _pick(assets, data, req, busy, locked)
            ident = photo['id']
            selected = resolved(catalog.parent, photo['source'])
            digest = _sha256_file(selected)
            if locked and locked.get('sha256', digest) != digest and not preview:
                raise ValueError('图库照片已变，请重新预览。')
            if key in page and page[key] != selected:
                page.pop(key+'_crop', None)
            if locked and locked.get('crop') is not None:
                page.setdefault(key+'_crop', locked['crop'])
            page[key], page['gallery_id'] = selected, ident
            snapshots[req] = dict(id=ident, crop=page.get(key+'_crop'), sha256=digest)
            excluded.add(ident)
            if not any(u['request'] == req for u in data['uses']):
                data['uses'].append(dict(request=req, id=ident, state='exported',
                                         record=str(output/'制作记录.json') if output else None))
                if req not in data['legacy_requests']:
                    data['cursor'] += 1
        yield
        if output:
            _write_json_atomic(state, data)
        elif preview:
            _write_preview_lock(lock_path, dict(catalog=str(catalog), key=key, photos=snapshots))


def gallery_sheet(spec_file, target):
    base = spec_file.resolve().parent if spec_file else Path.cwd()
    spec = json.loads(spec_file.read_text(encoding='utf-8-sig')) if spec_file else {}
    catalog, assets = _catalog(spec, base, *load_personal(spec, base))
    cols = min(4, len(assets))
    sheet = Image.new('RGB', (cols*380, math.ceil(len(assets)/cols)*340), '#FAF7F2')
    draw = ImageDraw.Draw(sheet)
    face = FontBook({}, '字幕')(22, 'regular')
    for j, a in enumerate(assets):
        photo = load_image(resolved(catalog.parent, a['source']))
        photo.thumbnail((360, 280), Image.Resampling.LANCZOS)
        x, y = (j%cols)*380+190, (j//cols)*340
        sheet.paste(photo, (x-photo.width//2, y+150-photo.height//2))
        label = '  '.join(str(a[k]) for k in ('id', 'scene', 'mood') if a.get(k) is not None)
        while face.getlength(label) > 350:
            label = label[:-2]+'…'
        draw.text((x, y+312), label, font=face, fill='#292623', anchor='mm')
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as f:
        sheet.save(f, format='PNG')
    return dict(sheet=str(target), count=len(assets))


COVER_ORIGINS = ('ai_image', 'code_art', 'user_photo', 'gallery', 'folio')
COVER_ART_STYLES = ('editorial', 'drybrush', 'watercolor', 'linocut')
AI_GENERATION_STATUSES = ('success', 'unavailable', 'failed', 'unsuitable')


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _rgb_sha256(im, box=None):
    rgb = im.convert('RGB')
    if box is not None:
        l, t, r, b = box
        if not (0 <= l < r <= rgb.width and 0 <= t < b <= rgb.height):
            raise ValueError(f'底图裁框越界：{box}')
        rgb = rgb.crop((l, t, r, b))
    return hashlib.sha256(rgb.tobytes()).hexdigest()


def _cover_cache_paths(spec_file):
    spec_file = Path(spec_file).resolve()
    return (spec_file.parent / f'.{spec_file.stem}.cover-base.png',
            spec_file.parent / f'.{spec_file.stem}.cover-lock.json')


def _write_json_atomic(path, data):
    _replace_bytes(path,(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode())


def _source_cover_sha256(spec):
    src = spec.get('cover')
    if src and Path(src).is_file():
        return _sha256_file(Path(src))
    # A --preview re-confirm may reuse a confirmed cache after its source image was removed;
    # keep the previously locked source hash so a re-saved lock does not lose it.
    return spec.get('_preserved_source_cover_sha256') or None


def _cleanup_cover_cache(spec_file):
    base_path, lock_path = _cover_cache_paths(spec_file)
    for p in (base_path, lock_path,
              base_path.with_name(base_path.name + '.tmp'),
              lock_path.with_name(lock_path.name + '.tmp')):
        try:
            p.unlink()
        except FileNotFoundError:
            pass


def _cover_lock_meta(spec):
    crop = spec.get('cover_crop')
    if isinstance(crop, tuple):
        crop = list(crop)
    return {
        'cover_origin': spec.get('cover_origin'),
        'cover_art_style': spec.get('cover_art_style'),
        'ai_generation_status': spec.get('ai_generation_status'),
        'cover_crop': crop,
        'source_cover': str(Path(spec['cover']).resolve()) if spec.get('cover') else None,
    }


def _save_cover_cache(spec_file, spec, base_im, extra=None):
    base_path, lock_path = _cover_cache_paths(spec_file)
    base = base_im.convert('RGB')
    if base.size != (W, H - JOURNAL_STYLE['illo_top']):
        raise ValueError(f'确认底图尺寸异常：{base.size}（须为 2160×1280）。')
    temp = base_path.with_name(base_path.name + '.tmp')
    base.save(temp, format='PNG')
    temp.replace(base_path)
    meta = _cover_lock_meta(spec)
    lock = {
        'schema_version': 1,
        'locked': True,
        'cover_origin': meta['cover_origin'],
        'cover_art_style': meta['cover_art_style'],
        'ai_generation_status': meta['ai_generation_status'],
        'cover_rgb_sha256': hashlib.sha256(base.tobytes()).hexdigest(),
        'cover_size': [base.width, base.height],
        'base_size': [base.width, base.height],
        'full_cover_size': [W, H],
        'cover_crop': meta['cover_crop'],
        'source_cover': meta['source_cover'],
        'source_cover_sha256': _source_cover_sha256(spec),
        'cache_file': base_path.name,
        'cache_file_sha256': _sha256_file(base_path),
    }
    if extra:
        lock.update(extra)
    _write_json_atomic(lock_path, lock)
    return base_path, lock


def _preview_lock_mismatches(lock, spec):
    meta = _cover_lock_meta(spec)
    return [k for k in ('cover_origin', 'cover_art_style', 'cover_crop', 'source_cover')
            if lock.get(k) != meta[k]]


def _resolve_preview_cover_cache(spec_file, spec, *, strict=False):
    """Resolve a confirmed preview base for ``spec``.

    ``strict`` is used by formal exports: when a valid preview lock exists but the current
    cover source/origin/style/crop no longer matches the last preview, refuse instead of
    silently exporting an unconfirmed image. In --preview mode a stale lock is simply ignored.
    """
    base_path, lock_path = _cover_cache_paths(spec_file)
    if not lock_path.is_file():
        return None
    try:
        lock = json.loads(lock_path.read_text(encoding='utf-8-sig'))
    except Exception as exc:
        raise ValueError('封面确认缓存锁定信息损坏，请重新 --preview。') from exc
    if not isinstance(lock, dict) or not lock.get('locked'):
        return None
    if _preview_lock_mismatches(lock, spec):
        if strict:
            raise ValueError('封面来源/底图/裁切已相对上次预览发生变化，请重新 --preview 确认。')
        return None  # stale lock for another cover source/crop; do not reuse
    if spec.get('cover_origin') not in ('ai_image', 'code_art', 'user_photo'):
        return None
    missing_hashes = [k for k in ('source_cover_sha256', 'cover_rgb_sha256', 'cache_file_sha256')
                      if not lock.get(k)]
    if missing_hashes:
        raise ValueError('封面确认底图锁定信息缺少完整散列（' + '、'.join(missing_hashes)
                         + '），请重新 --preview 确认。')
    src = Path(spec['cover']) if spec.get('cover') else None
    if src is not None and src.is_file():
        if _sha256_file(src) != lock.get('source_cover_sha256'):
            raise ValueError('封面底图已变更，请重新 --preview 确认。')
    if not base_path.is_file():
        raise ValueError('封面确认底图缓存缺失，请从原图重新 --preview 确认。')
    try:
        with Image.open(base_path) as im:
            if im.format != 'PNG' or im.size != (W, H - JOURNAL_STYLE['illo_top']):
                raise ValueError('缓存不是 2160×1280 PNG。')
            base = im.convert('RGB')
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('封面确认底图缓存损坏，请重新 --preview 确认。') from exc
    rgb_sha = hashlib.sha256(base.tobytes()).hexdigest()
    if lock.get('cover_rgb_sha256') != rgb_sha:
        raise ValueError('确认底图缓存 RGB 像素散列不符，已停止导出。')
    if lock.get('cover_size') not in ([base.width, base.height], (base.width, base.height)):
        raise ValueError('确认底图缓存尺寸与锁定信息不符。')
    if lock.get('cache_file_sha256') != _sha256_file(base_path):
        raise ValueError('确认底图缓存文件散列不符，已停止导出。')
    spec['_confirmed_base'] = str(base_path)
    if (src is None or not src.is_file()) and lock.get('source_cover_sha256'):
        # Keep the confirmed source hash for a --preview re-run after the original was deleted.
        spec['_preserved_source_cover_sha256'] = lock['source_cover_sha256']
    return lock


def _enforce_cover_lock_meta(spec_file, spec):
    """Formal export via reuse_record restore: a lock left by an earlier --preview of this
    spec must still describe the cover being restored now, otherwise ask for re-confirmation."""
    _, lock_path = _cover_cache_paths(spec_file)
    if not lock_path.is_file():
        return
    lock = _read_preview_lock(lock_path)
    if not isinstance(lock, dict) or not lock.get('locked'):
        return
    if _preview_lock_mismatches(lock, spec):
        raise ValueError('封面来源/底图/裁切已相对上次预览发生变化，请重新 --preview 确认。')


_BODY_LAYOUT_FIELDS = ('title', 'header_title', 'header_title_en', 'footer', 'bilingual',
                       'source_text', 'blocks', 'pairs')


def _body_layout_snapshot(spec):
    """Effective fields that define inner-page typesetting (title_lines line breaks excluded).

    ``title`` falls back to the joined ``title_lines`` when unset, matching the inner-header
    fallback, so a text edit in a title-less spec cannot bypass the reuse_body guard.
    """
    out = {}
    for key in _BODY_LAYOUT_FIELDS:
        value = spec.get(key)
        if key == 'title':
            if not value:
                lines = spec.get('title_lines')
                value = ''.join(lines) if isinstance(lines, list) and all(isinstance(x, str) for x in lines) else ''
            value = str(value).strip()
        elif key == 'bilingual':
            value = bool(value)
        elif key in ('blocks', 'pairs'):
            value = value if isinstance(value, list) else []
        elif value is None:
            value = ''
        else:
            value = str(value).strip()
        out[key] = value
    return out


def _validate_article_reuse_body(reuse, old, record, spec):
    if not isinstance(old, dict) or old.get('mode') != '长文':
        raise ValueError('长文仅可复用当前布局版本长文制作记录的内页；旧图解或其他版式的记录不能复用，请移除 reuse_body/reuse_record 后重新排版。')
    layout_version = old.get('article_layout_version')
    if type(layout_version) is not int or layout_version != ARTICLE_LAYOUT_VERSION:
        raise ValueError(f'旧长文制作记录 article_layout_version={layout_version!r} 与当前版本 {ARTICLE_LAYOUT_VERSION} 不兼容；请移除 reuse_body 与 reuse_record 后重新排版。')
    old_blocks = old.get('blocks') if isinstance(old.get('blocks'), list) else []
    if any(isinstance(b, dict) and 'section_title' in b for b in old_blocks):
        raise ValueError('旧长文制作记录含已停用的 section_title，不能复用内页；请移除 reuse_body 与 reuse_record 后重新排版。')
    pages = (old.get('result') or {}).get('pages')
    if not isinstance(pages, list) or not pages:
        raise ValueError('原长文制作记录缺少 result.pages，无法校验 reuse_body。')
    body_pages = [p for p in pages if isinstance(p, dict) and p.get('kind') != 'cover'
                  and isinstance(p.get('physical_page'), int) and p.get('physical_page') >= 2]
    body_pages.sort(key=lambda p: p['physical_page'])
    if len(body_pages) != len(reuse):
        raise ValueError(f'reuse_body 页数须与原长文制作记录内页一致：记录 {len(body_pages)} 页，传入 {len(reuse)} 页。')
    if not body_pages:
        raise ValueError('原长文制作记录缺少内页，无法校验 reuse_body。')
    if [p['physical_page'] for p in body_pages] != list(range(2, len(body_pages) + 2)):
        raise ValueError('原长文制作记录内页 physical_page 须从 02 起连续，不能跳页或重复；请重新排版。')
    record_dir = Path(record).resolve().parent
    for idx, (reuse_path, page) in enumerate(zip(reuse, body_pages), 1):
        old_file = page.get('file')
        if not isinstance(old_file, str) or not old_file.strip():
            raise ValueError(f'原长文制作记录第 {idx} 页缺少 file，无法校验 reuse_body。')
        old_name = Path(old_file).name
        reuse_path = Path(reuse_path)
        if reuse_path.name != old_name:
            raise ValueError(f'reuse_body 第 {idx} 页与原长文制作记录顺序不一致：期望 {old_name}，收到 {reuse_path.name}。')
        expected = (record_dir / old_name).resolve()
        if reuse_path.resolve() != expected:
            raise ValueError(f'reuse_body 第 {idx} 页须使用原长文制作记录同目录的对应内页 {expected}，收到 {reuse_path.resolve()}；禁止改用其他目录的同名文件。')
        if not expected.is_file():
            raise ValueError(f'reuse_body 第 {idx} 页文件不存在：{expected}。')
        try:
            with Image.open(expected) as im:
                if im.format != 'PNG':
                    raise ValueError(f'reuse_body 第 {idx} 页须为 PNG：{expected}。')
                if im.size != (W, H):
                    raise ValueError(f'reuse_body 第 {idx} 页须为 2160×2880 PNG（当前 {im.size[0]}×{im.size[1]}）：{expected}。')
                im.load()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f'reuse_body 第 {idx} 页不是可读取的 PNG：{expected}。') from exc
        expected_sha = page.get('file_sha256')
        if not isinstance(expected_sha, str) or not expected_sha:
            raise ValueError(f'原长文制作记录第 {idx} 页缺少 file_sha256（0.20.0 或未验散列记录不能复用）；请重新排版内页。')
        if _sha256_file(expected) != expected_sha:
            raise ValueError(f'reuse_body 第 {idx} 页文件散列与原长文制作记录不一致，旧内页已变更，请重新排版内页。')
    if spec is not None:
        if spec.get('source_text') != old.get('source_text'):
            raise ValueError('reuse_body 不可沿用旧内页：source_text 已改动，请移除 reuse_body 后重新排版。')
        if spec.get('paragraph_separator', '\n\n') != old.get('paragraph_separator', '\n\n'):
            raise ValueError('reuse_body 不可沿用旧内页：paragraph_separator 已改动，请移除 reuse_body 后重新排版。')
        if _article_block_snapshot(spec.get('blocks') or []) != _article_block_snapshot(old.get('blocks') or []):
            raise ValueError('reuse_body 不可沿用旧内页：blocks（含 heading/dialogue/figure/marks）已改动，请重新排版内页。')
        if spec.get('channel_label') != old.get('channel_label'):
            raise ValueError('reuse_body 不可沿用旧内页：channel_label（页眉栏目名）已改动，请移除 reuse_body 后重新排版。')
        old_fonts = (old.get('result') or {}).get('article_fonts')
        if not isinstance(old_fonts, dict):
            raise ValueError('原长文制作记录缺少 result.article_fonts（有效字体家族/字重/索引），不能复用；请重新排版内页。')
        try:
            new_fonts = FontBook(spec, '长文').article_audit()
        except ValueError as exc:
            raise ValueError(f'当前长文字体不可用，无法核验 reuse_body：{exc}') from exc
        for role in ARTICLE_FONT_ROLES:
            fresh, saved = new_fonts.get(role) or {}, old_fonts.get(role)
            if not isinstance(saved, dict) or any(k not in saved for k in ('family', 'style', 'index')):
                raise ValueError(f'原长文制作记录缺少有效字体信息（{role} 的家族/样式/索引），不能复用；请重新排版内页。')
            if (fresh.get('family'), fresh.get('style'), fresh.get('index')) != (saved.get('family'), saved.get('style'), saved.get('index')):
                raise ValueError(f'reuse_body 不可沿用旧内页：有效字体（{role}）家族/样式/索引已变化，请重新排版内页。')


def _validate_reuse_body_against_record(reuse, old, record, spec=None):
    if spec is not None and (spec.get('mode') == '长文' or (isinstance(old, dict) and old.get('mode') == '长文')):
        _validate_article_reuse_body(reuse, old, record, spec)
        return
    pages = (old.get('result') or {}).get('pages') if isinstance(old, dict) else None
    if not isinstance(pages, list) or not pages:
        raise ValueError('原制作记录缺少 result.pages，无法校验 reuse_body。')
    body_pages = [p for p in pages if isinstance(p, dict) and p.get('kind') != 'cover'
                  and isinstance(p.get('physical_page'), int) and p.get('physical_page') >= 2]
    body_pages.sort(key=lambda p: p['physical_page'])
    if len(body_pages) != len(reuse):
        raise ValueError(f'reuse_body 页数须与原制作记录内页一致：记录 {len(body_pages)} 页，传入 {len(reuse)} 页。')
    if not body_pages:
        raise ValueError('原制作记录缺少内页，无法校验 reuse_body。')
    if spec is not None:
        new_fields, old_fields = _body_layout_snapshot(spec), _body_layout_snapshot(old)
        changed = [k for k in _BODY_LAYOUT_FIELDS if new_fields[k] != old_fields[k]]
        if changed:
            raise ValueError('reuse_body 不可沿用旧内页：影响内页排版的字段已改动（' + '、'.join(changed)
                             + '），请移除 reuse_body 后重新排版内页。')
    record_dir = Path(record).resolve().parent
    for idx, (reuse_path, page) in enumerate(zip(reuse, body_pages), 1):
        old_file = page.get('file')
        if not isinstance(old_file, str) or not old_file.strip():
            raise ValueError(f'原制作记录第 {idx} 页缺少文件名，无法校验 reuse_body。')
        old_name = Path(old_file).name
        reuse_path = Path(reuse_path)
        if reuse_path.name != old_name:
            raise ValueError(f'reuse_body 第 {idx} 页与原制作记录顺序不一致：期望 {old_name}，收到 {reuse_path.name}。')
        expected = (record_dir / old_name).resolve()
        if reuse_path.resolve() != expected:
            raise ValueError(f'reuse_body 第 {idx} 页须使用原制作记录同目录的对应内页 {expected}，'
                             f'收到 {reuse_path.resolve()}；禁止改用其他目录的同名文件。')
        if not expected.is_file():
            raise ValueError(f'reuse_body 第 {idx} 页文件不存在：{expected}。')
        try:
            with Image.open(expected) as im:
                if im.format != 'PNG':
                    raise ValueError(f'reuse_body 第 {idx} 页须为 PNG：{expected}。')
                if im.size != (W, H):
                    raise ValueError(f'reuse_body 第 {idx} 页须为 2160×2880 PNG（当前 {im.size[0]}×{im.size[1]}）：{expected}。')
                im.load()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f'reuse_body 第 {idx} 页不是可读取的 PNG：{expected}。') from exc
        expected_sha = page.get('file_sha256')
        if expected_sha and _sha256_file(expected) != expected_sha:
            raise ValueError(f'reuse_body 第 {idx} 页文件散列与原制作记录不一致，旧内页已变更，请重新排版内页。')


def _extract_record_cover_base(record_path, old):
    record_path = Path(record_path).resolve()
    if not isinstance(old, dict) or old.get('mode') != '刊物':
        raise ValueError('仅刊物制作记录可恢复已确认封面底图。')
    pages = (old.get('result') or {}).get('pages')
    if not isinstance(pages, list):
        raise ValueError('原制作记录缺少 result.pages，无法恢复封面底图。')
    covers = [p for p in pages if isinstance(p, dict) and p.get('kind') == 'cover' and p.get('physical_page') == 1]
    if len(covers) != 1:
        raise ValueError(f'原制作记录须有且仅有 1 张封面页记录（找到 {len(covers)} 张），不猜文件名。')
    page = covers[0]
    file_val = page.get('file')
    if not isinstance(file_val, str) or not file_val.strip():
        raise ValueError('原制作记录封面页缺少 file，无法定位封面 PNG。')
    cover_file = record_path.parent / Path(file_val).name
    if not cover_file.is_file():
        raise FileNotFoundError(f'原制作记录封面 PNG 不存在：{cover_file}')
    file_sha = _sha256_file(cover_file)
    if page.get('cover_file_sha256') and page['cover_file_sha256'] != file_sha:
        raise ValueError('原封面 PNG 文件散列不符，已停止恢复。')
    try:
        with Image.open(cover_file) as im:
            if im.format != 'PNG':
                raise ValueError('原封面文件须为 PNG。')
            if im.size != (W, H):
                raise ValueError(f'原封面 PNG 尺寸须为 2160×2880（当前 {im.size}），拒绝用预览图恢复。')
            rgb = im.convert('RGB')
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('原封面 PNG 损坏，无法恢复。') from exc
    box = page.get('photo_box')
    if not (isinstance(box, (list, tuple)) and len(box) == 4 and all(type(v) is int for v in box)):
        raise ValueError('原封面页 photo_box 异常，无法定位底图。')
    l, t, r, b = box
    if not (0 <= l < r <= W and 0 <= t < b <= H):
        raise ValueError('原封面页 photo_box 越界。')
    base = rgb.crop((l, t, r, b))
    if base.size != (W, H - JOURNAL_STYLE['illo_top']):
        raise ValueError(f'原封面 photo_box 裁出 {base.size}，须为刊物底半幅 2160×1280。')
    rgb_sha = hashlib.sha256(base.tobytes()).hexdigest()
    if page.get('cover_rgb_sha256') and page['cover_rgb_sha256'] != rgb_sha:
        raise ValueError('原封面底图 RGB 像素散列不符，已停止恢复。')
    return base, {
        'cover_rgb_sha256': rgb_sha,
        'cover_file': str(cover_file),
        'photo_box': [l, t, r, b],
        'photo_source': page.get('photo_source'),
    }


def _validate_cover_style(spec, mode):
    if 'cover_style' not in spec:
        return
    if mode != '刊物':
        raise ValueError('仅刊物版式支持 cover_style。')
    if not isinstance(spec['cover_style'], str) or spec['cover_style'] not in FOLIO_COVER_STYLES:
        raise ValueError('cover_style 仅支持 "folio"。')
    conflicts = [key for key in ('cover', 'cover_crop', 'user_selected_photo', 'gallery_request') if key in spec]
    if conflicts:
        raise ValueError('cover_style 与 ' + '、'.join(conflicts) + ' 不能同时传入。')


def _validate_cover_fields(spec, mode):
    if mode != '刊物':
        for key in ('cover_origin', 'cover_art_style', 'ai_generation_status'):
            if key in spec:
                raise ValueError(f'仅刊物版式支持 {key}。')
        return
    if 'cover_origin' in spec:
        origin = spec['cover_origin']
        if not isinstance(origin, str) or origin not in COVER_ORIGINS:
            raise ValueError('cover_origin 仅支持 "ai_image" / "code_art" / "user_photo" / "gallery" / "folio"。')
    if 'cover_art_style' in spec:
        style = spec['cover_art_style']
        if not isinstance(style, str) or style not in COVER_ART_STYLES:
            raise ValueError('cover_art_style 仅支持 "editorial" / "drybrush" / "watercolor" / "linocut"。')
        if spec.get('cover_origin') != 'code_art':
            raise ValueError('cover_art_style 仅可用于 cover_origin: "code_art"。')
    if 'ai_generation_status' in spec:
        status = spec['ai_generation_status']
        if not isinstance(status, str) or status not in AI_GENERATION_STATUSES:
            raise ValueError('ai_generation_status 仅支持 "success" / "unavailable" / "failed" / "unsuitable"。')
    if 'cover_origin' not in spec:
        return
    origin = spec['cover_origin']
    restored = bool(spec.get('_restored_cover'))
    if origin == 'ai_image':
        if not restored and 'cover' not in spec:
            raise ValueError('cover_origin "ai_image" 须提供有效 cover。')
        if (spec.get('user_selected_photo') is True or 'gallery_request' in spec
                or 'cover_style' in spec or 'cover_art_style' in spec):
            raise ValueError('cover_origin "ai_image" 不能与 user_selected_photo: true、gallery_request、cover_style、cover_art_style 混用。')
    elif origin == 'code_art':
        if not restored and 'cover' not in spec:
            raise ValueError('cover_origin "code_art" 须提供有效 cover。')
        if 'cover_art_style' not in spec:
            raise ValueError('cover_origin "code_art" 须同时提供合法 cover_art_style。')
        if spec.get('user_selected_photo') is True or 'gallery_request' in spec or 'cover_style' in spec:
            raise ValueError('cover_origin "code_art" 不能与 user_selected_photo: true、gallery_request、cover_style 混用。')
    elif origin == 'user_photo':
        if not restored and 'cover' not in spec:
            raise ValueError('cover_origin "user_photo" 须提供有效 cover。')
        if spec.get('user_selected_photo') is not True:
            raise ValueError('cover_origin "user_photo" 须同时设 user_selected_photo: true。')
        if 'cover_art_style' in spec or 'gallery_request' in spec or 'cover_style' in spec:
            raise ValueError('cover_origin "user_photo" 不能与 cover_art_style、gallery_request、cover_style 混用。')
    elif origin == 'gallery':
        if 'gallery_request' not in spec:
            raise ValueError('cover_origin "gallery" 须按既有图库规则提供 gallery_request。')
        if spec.get('user_selected_photo') is True or 'cover_style' in spec or 'cover_art_style' in spec:
            raise ValueError('cover_origin "gallery" 不能与 user_selected_photo: true、cover_style、cover_art_style 混用。')
    elif origin == 'folio':
        if spec.get('cover_style') != 'folio':
            raise ValueError('cover_origin "folio" 须配 cover_style: "folio"。')
        conflicts = [key for key in ('cover', 'cover_crop', 'user_selected_photo', 'gallery_request', 'cover_art_style') if key in spec]
        if conflicts:
            raise ValueError('cover_origin "folio" 与 ' + '、'.join(conflicts) + ' 不能同时传入。')


def _validate_cover_source(spec, mode):
    _validate_cover_style(spec, mode)
    _validate_cover_fields(spec, mode)
    if mode == '刊物' and not any(key in spec for key in ('cover', 'gallery_request', 'cover_style')) \
            and not (spec.get('_confirmed_base') or spec.get('_restored_cover')):
        raise ValueError('刊物需显式指定封面来源：cover_style: "folio"、cover 或 gallery_request。')


def prepare_spec(spec_file, *, preview=False, readonly=False):
    spec_file = Path(spec_file).resolve()
    spec = json.loads(spec_file.read_text(encoding='utf-8-sig'))
    if isinstance(spec, dict):
        reserved = sorted(k for k in spec if isinstance(k, str) and k.startswith('_'))
        if reserved:
            raise ValueError('spec.json 不可传入内部保留字段：' + '、'.join(reserved)
                             + '。请删除以下划线 "_" 开头的内部键（如 _confirmed_base、_restored_cover、_cover_recovered_from）。')
        if 'pagination_revision' in spec:
            raise ValueError('pagination_revision 由渲染器写入。')
        if 'article_layout_version' in spec:
            raise ValueError('article_layout_version 由渲染器写入制作记录，禁止在 spec.json 中输入或伪造。')
    mode = canonical_mode(spec['mode'])
    spec['mode'] = mode
    input_keys = set(spec)
    if readonly and 'title_lines' in spec:
        spec['_explicit_title_lines'] = True
    _validate_cover_style(spec, mode)
    resolve = lambda name: resolved(spec_file.parent, name)
    for key in ('screenshot', 'background', 'cover', 'reuse_body', 'reuse_record'):
        if key in spec:
            spec[key] = [resolve(v) for v in spec[key]] if isinstance(spec[key], list) else resolve(spec[key])
    if 'fonts' in spec:
        spec['fonts'] = font_paths(spec['fonts'], spec_file.parent)
    reuse = spec.get('reuse_body', [])
    if reuse and mode == '备忘录':
        raise ValueError('备忘录不支持reuse_body，须按当前原文整套重排。')
    old, record = None, None
    if reuse or 'reuse_record' in spec:
        record = Path(spec['reuse_record']) if 'reuse_record' in spec else (Path(reuse[0]).parent / '制作记录.json')
        record = record.resolve()
        if record.is_file():
            old = json.loads(record.read_text(encoding='utf-8-sig'))
    if reuse and mode in ('字幕','朋友圈'):
        raise ValueError('短图文不支持 reuse_body。')
    if mode == '字幕':
        if 'page_specs' in spec:
            raise ValueError('page_specs 是旧制作记录，请改用 pages。')
        if 'reuse_record' in spec and old is None:
            raise ValueError('缺少原字幕制作记录。')
        _subtitle_input(spec,spec_file.parent,old)
    if reuse:
        if old is not None:
            style_input = 'cover_style' in input_keys
            gallery_input = 'gallery_request' in input_keys
            photo_input = bool(input_keys & {'cover', 'cover_crop', 'gallery_request'})
            new_origin_input = bool(input_keys & {'cover_origin', 'cover_art_style', 'cover_style'})
            inherit_keys = ('source_text', 'blocks', 'pairs', 'bilingual', 'paragraph_separator', 'fonts',
                            'cover', 'cover_crop', 'footer', 'channel_label',
                            'cover_kicker', 'cover_lead', 'cover_lead_en', 'header_title', 'header_title_en',
                            'publish_copy', 'publish_title', 'user_selected_photo', 'title', 'title_lines', 'cover_style',
                            'cover_origin', 'cover_art_style', 'ai_generation_status')
            for key in inherit_keys:
                if key in spec or key not in old:
                    continue
                if key == 'cover_style' and (photo_input or 'user_selected_photo' in input_keys or new_origin_input):
                    continue
                if key in ('cover_origin', 'cover_art_style', 'ai_generation_status') and new_origin_input:
                    continue
                if key == 'cover' and new_origin_input:
                    continue
                if key in ('cover', 'cover_crop') and (style_input or gallery_input):
                    continue
                if key == 'cover_crop':
                    if new_origin_input:
                        continue
                    if 'cover' not in old or spec.get('cover') != resolved(record.parent, old['cover']):
                        continue
                if key == 'user_selected_photo' and (style_input or gallery_input or new_origin_input):
                    continue
                if key == 'title_lines' and 'title' in input_keys and old.get('title') != spec.get('title'):
                    continue
                value = old[key]
                if key == 'cover':
                    value = resolved(record.parent, value)
                elif key == 'fonts':
                    value = font_paths(value, record.parent)
                spec[key] = value
            spec['reuse_record'] = str(record.resolve())
    if reuse and mode == '刊物':
        if old is None or record is None or not record.is_file():
            raise ValueError('复用正文请提供原制作记录reuse_record。')
        _validate_reuse_body_against_record(reuse, old, record, spec=spec)
    if mode == '刊物' and 'reuse_record' in spec and not any(k in input_keys for k in ('cover', 'cover_style', 'gallery_request')):
        rp = Path(spec['reuse_record']).resolve()
        if not rp.is_file():
            raise FileNotFoundError('恢复已确认封面底图须提供原制作记录reuse_record。')
        if old is None or record != rp:
            old = json.loads(rp.read_text(encoding='utf-8-sig'))
        base, info = _extract_record_cover_base(rp, old)
        for key in ('cover', 'cover_origin', 'cover_art_style', 'ai_generation_status',
                    'user_selected_photo', 'cover_style', 'gallery_request'):
            if key not in spec and key in old:
                value = old[key]
                if key == 'cover' and isinstance(value, str) and not Path(value).is_absolute():
                    value = resolved(rp.parent, value)
                spec[key] = value
        if 'cover_crop' not in input_keys:
            spec.pop('cover_crop', None)
        spec['_restored_cover'] = True
        spec['_cover_recovered_from'] = info['cover_file']
        if not preview:
            _enforce_cover_lock_meta(spec_file, spec)
        if not readonly:
            extra = {
                'recovered_from_record': str(rp),
                'recovered_from_cover_file': info['cover_file'],
                'cover_rgb_sha256': info['cover_rgb_sha256'],
            }
            base_path, _ = _save_cover_cache(spec_file, spec, base, extra=extra)
            spec['_confirmed_base'] = str(base_path)
    elif mode == '刊物' and not spec.get('_restored_cover'):
        # --preview with a present explicit cover must read that current image and refresh the
        # lock, never reuse a stale preview base. Only when the explicit cover has gone missing
        # may a fully matching, hash-complete confirmed cache stand in for it (keeping source hash).
        cover_path = Path(spec['cover']) if spec.get('cover') else None
        if preview:
            if cover_path is not None and not cover_path.is_file():
                _resolve_preview_cover_cache(spec_file, spec, strict=False)
        else:
            # Formal export must honor the last preview lock: a changed cover source/style/crop
            # (e.g. switching to another path after --preview) is rejected, not silently bypassed.
            _resolve_preview_cover_cache(spec_file, spec, strict=True)
    config, personal = load_personal(spec, spec_file.parent)
    apply_personal(spec, mode, config, personal)
    _validate_cover_source(spec, mode)
    if reuse and mode == '长文':
        if old is None or record is None or not record.is_file():
            raise ValueError('复用长文正文请提供可读取的原制作记录 reuse_record（当前布局版本，内页 PNG 同目录）。')
        _validate_reuse_body_against_record(reuse, old, record, spec=spec)
        rev = old.get('pagination_revision',1)
        if type(rev) is not int or rev not in (1, 2, PAGINATION_REVISION):
            raise ValueError('原稿分页版本异常。')
        spec['_pagination_revision'] = rev
        spec['_prior_figures'] = old['result'].get('figures')
    return spec_file, spec, mode, reuse, config, personal


def check_spec(spec_file):
    if not PIL_OK:
        return dict(ok=False, mode=None, total_pages=0,
                    errors=['缺少制图组件（Pillow），请按 references/environment.md 配齐后重试。'], warnings=[])
    errors, warnings, total_pages, mode = [], [], 0, None
    page_details = None
    body_size = None
    extra = None
    try:
        file, spec, mode, reuse, config, personal = prepare_spec(spec_file, readonly=True)
        if mode in ('朋友圈', '字幕'):
            with select_photo(spec,mode,file,config,personal):
                page_details = [dict(detail,physical_page=j,pixels=list(im.size))
                                for j,(im,detail) in enumerate(_short_pages(spec,mode),1)]
            total_pages = len(page_details)
            _warn_page_limit(warnings,total_pages)
        elif mode == '长文':
            text = TextLayout(spec, mode)
            plans = text.pages(cover_only=bool(reuse))
            if not reuse:
                _check_plan(text,plans)
            total_pages = len(plans) + len(reuse)
            extra = text.article_check_report(plans, total_pages, reuse)
            warnings = list(text.article_warnings)
            page_details = extra.get('pages')
            body_size = ARTICLE_STYLE['body_size']
            _warn_page_limit(warnings, total_pages)
        else:
            text = TextLayout(spec, mode)
            plans = text.pages(cover_only=bool(reuse))
            if not reuse:
                _check_plan(text,plans)
            total_pages = len(plans) + len(reuse)
            if mode == '刊物':
                text.journal_cover_layout()
                warnings.extend(text.journal_warnings)
                body_size = JOURNAL_STYLE['bi_cn_size'] if text.bilingual else text.p['size']
            page_details, mark_lines = [], {}
            if mode == '刊物' and text.bilingual:
                for physical, plan in enumerate(plans, 1):
                    if plan['kind'] != 'bilingual_body':
                        continue
                    page_details.append(dict(
                        page=physical, pairs=[it['pair'] for it in plan['items']],
                        bottom_gap_px=JOURNAL_STYLE['bi_bottom'] - plan['bottom'],
                    ))
            else:
                for physical, plan in enumerate(plans, 1):
                    if plan['kind'] != 'body':
                        continue
                    rows_by_block = {}
                    for row in plan['rows']:
                        rows_by_block.setdefault(row['block'], []).append(row)
                    detail = dict(page=physical, rows=len(plan['rows']),
                                  bottom_gap_px=text.p['bottom'] - plan['bottom'], marks_count=0, blocks=[])
                    for bi, rows in rows_by_block.items():
                        content = text.blocks[bi]['text']
                        lo, hi = rows[0]['offset'], rows[-1]['end']
                        detail['blocks'].append(dict(block=bi, full=lo == 0 and hi == len(content), text=content[lo:hi]))
                        for a, z in text.marks[bi]:
                            if a >= hi or z <= lo:
                                continue
                            detail['marks_count'] += 1
                            mark_lines.setdefault((bi, a, z), []).extend(
                                (physical, content[max(a, row['offset']):min(z, row['end'])])
                                for row in rows if a < row['end'] and z > row['offset']
                            )
                    page_details.append(detail)
                    if not detail['marks_count']:
                        warnings.append(f'第{physical}页正文漏标：未命中高亮。')
                    elif mode == '备忘录' and detail['marks_count'] > 1:
                        warnings.append(f'第{physical}页备忘录命中{detail["marks_count"]}处高亮，仅渲染第1处。')

                for (bi, a, z), lines in mark_lines.items():
                    phrase = text.blocks[bi]['text'][a:z]
                    involved = dict.fromkeys(page for page, _ in lines)
                    if len(involved) > 1:
                        page_list = '、'.join(str(page) for page in involved)
                        warnings.append(f'第{page_list}页高亮跨页切断：「{phrase}」。')
                    if len(lines) > 1:
                        for page, fragment in (lines[0], lines[-1]):
                            chars = real_chars(fragment)
                            if len(chars) <= 1:
                                warnings.append(f'第{page}页高亮单字落行：「{phrase}」，落单片段「{chars or fragment}」。')
            _warn_page_limit(warnings, total_pages)
        if mode in ('长文','刊物','备忘录'):
            lines = spec['title_lines'] if spec.get('_explicit_title_lines') else []
            for i, line in enumerate(lines[:-1]):
                if line[-1] in _TITLE_SEPARATORS:
                    hint = ('请去掉换行处的分隔标点，保留正式标题' if _title_separator(line + lines[i+1], len(line)-1)
                            else '请调整断行，保留完整的数字或网址及其中的标点')
                    warnings.append(f'封面 title_lines 第{i+1}行末有「{line[-1]}」，{hint}。')
            if not reuse:
                text.page_break_report(plans, page_details, warnings)
    except Exception as e:
        errors.append(str(e))
    report = dict(ok=not errors, mode=mode, total_pages=total_pages, errors=errors, warnings=warnings)
    if extra:
        report.update(extra)
    if page_details is not None:
        report['pages'] = page_details
    if mode == '刊物':
        report['body_size'] = body_size
    return report

def build_overview_image(images, mode):
    if len(images) == 1:
        return images[0].resize((1080, 1440), Image.Resampling.LANCZOS)
    cols = 4 if len(images) in (7, 8) or len(images) >= 10 else min(3, len(images))
    rows_n, pad = math.ceil(len(images)/cols), 20
    overview = Image.new('RGB', (cols*540+(cols+1)*pad, rows_n*720+(rows_n+1)*pad),
                         '#E6E6EA' if mode == '备忘录' else '#E8E5DE')
    for i, im in enumerate(images):
        overview.paste(im.resize((540, 720), Image.Resampling.LANCZOS),
                       (pad+(i%cols)*(540+pad), pad+(i//cols)*(720+pad)))
    return overview


def _save_preview_cover_cache(spec_file, spec, produced):
    if spec.get('cover_origin') not in ('ai_image', 'code_art', 'user_photo'):
        return
    if spec.get('_restored_cover'):
        return
    covers = [(suffix, im, actual) for suffix, im, actual in produced if actual.get('kind') == 'cover']
    if len(covers) != 1:
        return
    _, im, actual = covers[0]
    box = actual.get('photo_box') or [0, JOURNAL_STYLE['illo_top'], W, H]
    if not (isinstance(box, (list, tuple)) and len(box) == 4):
        raise ValueError('预览确认底图定位失败：封面 photo_box 异常。')
    base = im.convert('RGB').crop(tuple(box))
    _save_cover_cache(spec_file, spec, base)


def _prune_stale_cover_cache(spec_file, spec):
    """After a successful --preview, drop a cover lock that no longer describes this preview.

    A lock is only kept when this preview can be exported against it (confirmed cover origin and
    matching meta); otherwise an obsolete lock from a previous cover source would block a later
    formal export forever because re-preview would never overwrite it.
    """
    _, lock_path = _cover_cache_paths(spec_file)
    if not lock_path.is_file():
        return
    lock = _read_preview_lock(lock_path)
    eligible = (spec.get('cover_origin') in ('ai_image', 'code_art', 'user_photo')
                or bool(spec.get('_restored_cover')))
    if eligible and isinstance(lock, dict) and lock.get('locked') and not _preview_lock_mismatches(lock, spec):
        return
    _cleanup_cover_cache(spec_file)


def _finalize_journal_cover_record(result, mode, folder):
    if mode != '刊物':
        return
    pages = result.get('pages') or []
    covers = [p for p in pages if isinstance(p, dict) and p.get('kind') == 'cover' and p.get('physical_page') == 1]
    if len(covers) != 1:
        raise ValueError('刊物制作记录须有且仅有一张封面页，无法落盘封面散列。')
    page = covers[0]
    file_val = page.get('file')
    if not isinstance(file_val, str) or not (folder/Path(file_val).name).is_file():
        raise ValueError('刊物封面 PNG 文件缺失，无法落盘封面散列。')
    cover_file = folder/Path(file_val).name
    page['cover_file_sha256'] = _sha256_file(cover_file)
    with Image.open(cover_file) as im:
        if im.format != 'PNG' or im.size != (W, H):
            raise ValueError(f'刊物封面 PNG 尺寸异常：{im.size}。')
        rgb = im.convert('RGB')
    box = page.get('photo_box')
    if not (isinstance(box, (list, tuple)) and len(box) == 4):
        raise ValueError('刊物封面页 photo_box 异常，无法落盘底图散列。')
    l, t, r, b = box
    if not (0 <= l < r <= W and 0 <= t < b <= H):
        raise ValueError('刊物封面页 photo_box 越界。')
    page['cover_rgb_sha256'] = hashlib.sha256(rgb.crop((l, t, r, b)).tobytes()).hexdigest()


def _copy_text(spec):
    body = str(spec.get('publish_copy') or spec.get('source_text') or '').strip()
    title = str(spec.get('publish_title') or ' '.join(str(spec.get('title') or '').split())
                or (spec.get('theme') if spec['mode'] not in ('朋友圈','字幕') else '') or '').strip()
    return (title+'\n\n' if title else '')+body+'\n'


def _check_delivery(folder, spec, count):
    saved = json.loads((folder/'制作记录.json').read_text(encoding='utf-8'))
    pages = saved['result']['pages']
    names = [Path(p['file']).name for p in pages]
    expected = set(names) | {'总览.png'}
    if (saved != json.loads(json.dumps(spec)) or len(names)!=count or len(expected)!=count+1
            or {f.name for f in folder.glob('*.png')} != expected):
        raise ValueError('交付页数或制作记录不一致。')
    size = tuple(spec['canvas']) if spec['mode'] in ('字幕','朋友圈') and 'canvas' in spec else (W,H)
    for j,(row,name) in enumerate(zip(pages,names),1):
        path = folder/name
        with Image.open(path,formats=['PNG']) as image:
            image.load()
            if (image.size!=size or list(image.size)!=row['pixels'] or row['physical_page']!=j
                    or row['file_sha256']!=_sha256_file(path)):
                raise ValueError(f'交付第{j}页尺寸、页码或散列异常。')
    if spec['mode']=='字幕':
        sep = saved.get('paragraph_separator','\n\n')
        pieces = []
        for j,page in enumerate(pages):
            if j and not saved['pages'][j].get('continue_previous'):
                pieces.append(sep)
            last = 0
            for row in page['rows']:
                if row['paragraph']!=last:
                    pieces.append(sep)
                    last = row['paragraph']
                pieces.append(row['text'])
        if ''.join(pieces)!=saved.get('image_text',saved['source_text']):
            raise ValueError('字幕交付回读与上图全文不一致。')
    with Image.open(folder/'总览.png',formats=['PNG']) as overview:
        overview.load()
    if (folder/'发布文案.txt').read_text(encoding='utf-8') != _copy_text(spec):
        raise ValueError('发布文案回读不一致。')


def _check_plan(text, plans):
    if text.mode == '刊物' and text.bilingual:
        indices = [i['pair'] for p in plans[1:] for i in p['items']]
        if indices != list(range(len(text.pairs))):
            raise ValueError('双语组未完整分页。')
        return
    if text.mode == '长文':
        if [u['uid'] for p in plans[1:] for u in p['items']] != list(range(len(text._article_units))):
            raise ValueError('长文分页未完整覆盖原文。')
        return
    parts = ['']*len(text.blocks)
    for p in plans:
        for row in p['rows']:
            j = row['block']
            parts[j] += text.blocks[j]['text'][row['offset']:row['end']]
    _check_source_match(parts,text.separator,text.spec['source_text'],'分页后未完整覆盖原文。')


def render(spec_file, output, preview=False):
    if not PIL_OK:
        raise ValueError('请按环境参考配齐 Pillow。')
    file, spec, mode, reuse, config, personal = prepare_spec(spec_file,preview=preview)
    target = Path(output).resolve()
    if preview:
        with select_photo(spec,mode,file,config,personal,preview=True):
            return _produce(file,spec,mode,reuse,target,preview)
    if target.exists():
        raise FileExistsError(f'输出目录已存在：{target}')
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix='.sg-') as temp:
        stage, delivered = Path(temp)/'pages', False
        try:
            with select_photo(spec,mode,file,config,personal,output=target):
                report = _produce(file,spec,mode,reuse,stage,preview,target)
                if target.exists():
                    raise FileExistsError(f'输出目录已存在：{target}')
                stage.rename(target)
                delivered = True
        except BaseException:
            if delivered:
                target.rename(stage)
            raise
    try:
        _cleanup_cover_cache(file)
        file.with_name(f'.{file.stem}.preview-lock.json').unlink(missing_ok=True)
    except OSError:
        report['warnings'].append('已交付，预览缓存未清理。')
    return report


def _produce(spec_file,spec,mode,reuse,output,preview,target_dir=None):
    warnings = []
    result, produced = dict(state='待确认', adopted=[], pages=[]), []
    def add(pair):
        produced.append((f'{len(produced)+1:02d}', *pair))
    if mode in ('朋友圈', '字幕'):
        for pair in _short_pages(spec,mode):
            add(pair)
        if mode == '字幕':
            result.update({k:produced[0][2][k] for k in ('image_coverage_exact','source_coverage_exact')})
    else:
        text = TextLayout(spec, mode)
        plans = text.pages(cover_only=bool(reuse))
        if not reuse:
            _check_plan(text,plans)
        total, body_page = len(plans)+len(reuse), 0
        for n, plan in enumerate(plans, 1):
            is_body = plan['kind'] != 'cover'
            if is_body:
                body_page += 1
            add(text.page_image(plan, n, total, body_page if is_body else None))
        if mode == '刊物' and text.bilingual:
            body_parameters = dict(body_size=JOURNAL_STYLE['bi_cn_size'], en_size=JOURNAL_STYLE['bi_en_size'],
                                   parameters=JOURNAL_STYLE)
        elif mode == '长文':
            body_parameters = dict(body_size=ARTICLE_STYLE['body_size'], parameters=ARTICLE_STYLE)
        else:
            body_parameters = dict(body_size=text.p['size'], parameters=text.p)
        if reuse:
            record = Path(spec['reuse_record']) if spec.get('reuse_record') else None
            old_result = (json.loads(record.read_text(encoding='utf-8-sig')).get('result', {})
                          if record and record.is_file() else {})
            body_parameters = {key: old_result.get(key) for key in body_parameters}
        if mode == '长文':
            warnings.extend(text.article_warnings)
            result['article_fonts'] = text.article_fonts
            result['article_layout_version'] = ARTICLE_LAYOUT_VERSION
            result['figures'] = text._figure_report(text.pages() if reuse else plans)
        elif mode == '刊物':
            warnings.extend(text.journal_warnings)
        result.update(paragraph_separator=text.separator, profile=mode, title=text.title_record,
                      font_engine='RAQM' if RAQM else 'BASIC', **body_parameters)
    reused_images = []
    for path in reuse:
        with Image.open(path, formats=['PNG']) as source:
            reused_images.append(ImageOps.exif_transpose(source).convert('RGB'))
    if preview:
        images = [im for _, im, _ in produced] + reused_images
        _warn_page_limit(warnings, len(images))
        preview_im = build_overview_image(images, mode)
        preview_path = output if output.suffix.lower() in {'.png', '.jpg', '.jpeg', '.webp'} else output/'预览.png'
        preview_path.parent.mkdir(parents=True, exist_ok=True)
        preview_im.save(preview_path)
        photo_key = 'background' if mode in ('朋友圈', '字幕') else 'cover'
        preview_info = dict(
            preview=str(preview_path), mode=mode, total_pages=len(images), pixels=list(preview_im.size),
            gallery_id=spec.get('gallery_id'), photo=spec.get(photo_key), body_size=result.get('body_size'),
            warnings=warnings,
        )
        if mode == '字幕':
            preview_info['pages'] = [dict(page=n, gallery_id=d.get('gallery_id'), photo=d.get('background'))
                                     for n,(_,_,d) in enumerate(produced,1)]
        if mode == '长文':
            preview_info['article_layout_version'] = ARTICLE_LAYOUT_VERSION
            preview_info['figure_previews'] = []
            for fig in result['figures']:
                n = fig['physical_page']
                target = preview_path.with_name(f'{preview_path.stem}-p{n:02d}-390.png')
                images[n-1].resize((390, 520), Image.Resampling.LANCZOS).save(target)
                preview_info['figure_previews'].append(str(target))
        if spec.get('cover_style'):
            preview_info['cover_style'] = spec['cover_style']
        if spec.get('cover_origin'):
            preview_info['cover_origin'] = spec['cover_origin']
        if spec.get('cover_art_style'):
            preview_info['cover_art_style'] = spec['cover_art_style']
        if spec.get('ai_generation_status'):
            preview_info['ai_generation_status'] = spec['ai_generation_status']
        _save_preview_cover_cache(spec_file, spec, produced)
        _prune_stale_cover_cache(spec_file, spec)
        return preview_info
    output.mkdir()
    theme = re.sub(r'[/\\:\x00]', '-', spec.get('theme', '图文'))
    version = re.sub(r'[/\\:\x00]', '-', spec.get('version', '初稿01'))
    images = []
    for suffix, im, actual in produced:
        target = output/f'{theme}-{mode}-{version}-{suffix}.png'
        im.save(target)
        record = dict(actual, file=str(target_dir/target.name), pixels=list(im.size),
                      physical_page=int(suffix), file_sha256=_sha256_file(target))
        result['pages'].append(record)
        images.append(im)
    reused_files = []
    for physical, (path, im) in enumerate(zip(reuse, reused_images), len(produced)+1):
        target = output/f'{theme}-{mode}-{version}-{physical:02d}.png'
        shutil.copyfile(path, target)
        reused_files.append(str(target_dir/target.name))
        result['pages'].append(dict(kind='body', physical_page=physical, file=reused_files[-1], pixels=list(im.size), reused=True,
                                    file_sha256=_sha256_file(target), source_record=spec.get('reuse_record')))
        images.append(im)
    if reused_files:
        spec['reuse_body'] = reused_files
        spec.pop('reuse_record', None)
    build_overview_image(images, mode).save(output/'总览.png')
    (output/'发布文案.txt').write_text(_copy_text(spec), encoding='utf-8')
    result['copy_file'] = str(target_dir/'发布文案.txt')
    _warn_page_limit(warnings, len(images))
    _finalize_journal_cover_record(result, mode, output)
    result['warnings'] = warnings
    spec['result'] = result
    record_spec = {k: v for k, v in spec.items() if not k.startswith('_')}
    if mode == '长文':
        record_spec['article_layout_version'] = ARTICLE_LAYOUT_VERSION
        record_spec['pagination_revision'] = spec.get('_pagination_revision', PAGINATION_REVISION)
    (output/'制作记录.json').write_text(json.dumps(record_spec, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    _check_delivery(output,record_spec,len(images))
    return dict(
        output=str(target_dir), mode=mode, images_written=len(images), total_pages=len(images),
        body_size=result.get('body_size'), copy_file=result.get('copy_file'), warnings=warnings,
    )

def env_check(fonts=None, platform_name=None, user_fonts=USER_FONTS, mode=None):
    found = fonts if fonts is not None else discover_fonts(user_fonts=user_fonts)
    plat = platform_name or sys.platform
    target_mode = canonical_mode(mode) if mode else None
    try:
        import pillow_heif  # noqa: F401
        heif_ok = True
    except ImportError:
        heif_ok = False
    png_ok = False
    if PIL_OK:
        buf = io.BytesIO()
        Image.new('RGB', (16, 16), '#FFFFFF').save(buf, format='PNG')
        png_ok = buf.getvalue()[:8] == bytes.fromhex('89504e470d0a1a0a')
    roles = ('sans_reg', 'sans_med', 'sans_bold', 'serif_reg', 'serif_bold')
    loaded, load_errors, trial_errors = {}, [], []
    for k in roles:
        p, idx = found[k]
        loaded[k] = p
        if not p:
            load_errors.append(k)
        elif PIL_OK:
            try:
                face = ImageFont.truetype(str(p), 32, index=idx)
                canvas = Image.new('L', (360, 64), 0)
                ImageDraw.Draw(canvas).text((8, 12), '测试中文排版 2026', font=face, fill=255)
                if canvas.getbbox() is None:
                    trial_errors.append(k)
            except OSError:
                load_errors.append(k)
    rec_files = dict(
        sans_reg='SourceHanSansCN-Regular.otf', sans_med='SourceHanSansCN-Medium.otf',
        sans_bold='SourceHanSansCN-Bold.otf',
        serif_reg='SourceHanSerifCN-Regular.otf', serif_bold='SourceHanSerifCN-Bold.otf',
    )
    high_sans = ('pingfang', 'sourcehansans', 'notosanscjk')
    high_serif = ('songti', 'sourcehanserif', 'notoserifcjk')
    missing = []
    for k, fname in rec_files.items():
        p = (loaded.get(k) or '').lower()
        ok_keys = high_sans if k.startswith('sans_') else high_serif
        med_fallback = (k == 'sans_med' and 'pingfang' not in p and p == (loaded.get('sans_reg') or '').lower())
        if k in load_errors or k in trial_errors or not any(tok in p for tok in ok_keys) or med_fallback:
            missing.append(fname)
    chinese_trial_ok = bool(PIL_OK and not any(k in load_errors or k in trial_errors for k in roles))
    try:
        numpy_ok = importlib.util.find_spec('numpy') is not None
    except Exception:
        numpy_ok = False
    return dict(
        ready=bool(png_ok and chinese_trial_ok and not missing),
        heic_ready=bool(heif_ok),
        chinese_trial_ok=chinese_trial_ok,
        mode=target_mode,
        platform=plat, python=sys.executable,
        pillow=png_ok, pillow_heif=heif_ok,
        numpy=bool(numpy_ok),
        fonts_dir=str(user_fonts), fonts=loaded,
        font_load_errors=load_errors, font_trial_errors=trial_errors,
        required_fonts_missing=missing, recommended_fonts_missing=list(missing),
    )


def _replace_bytes(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(content)
            f.flush()
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def maintain(args):
    folder = args.maintain.resolve()
    record, copy = folder/'制作记录.json', folder/'发布文案.txt'
    original = record.read_bytes()
    spec = json.loads(original.decode('utf-8-sig'))
    result = spec['result']
    pages = result['pages']
    refs = [spec]+spec.get('pages',[])+spec.get('page_specs',[])+pages
    ids = list(dict.fromkeys(x['gallery_id'] for x in refs if x.get('gallery_id') is not None))
    dest = folder
    if args.date:
        match = re.fullmatch(r'(\d{2}|\d{4})([.-])\d{2}\2\d{2}(-.+)',folder.name)
        if not match or not re.fullmatch(r'\d{4}-\d\d-\d\d',args.date):
            raise ValueError('成品目录须以 YY.MM.DD- 或 YYYY-MM-DD- 等日期开头，参数用 YYYY-MM-DD。')
        date = datetime.strptime(args.date,'%Y-%m-%d')
        fmt = ('%Y' if len(match[1])==4 else '%y')+match[2]+'%m'+match[2]+'%d'
        datetime.strptime(folder.name[:-len(match[3])],fmt)
        dest = folder.with_name(date.strftime(fmt)+match[3])
    if args.publish_title is not None:
        if not args.publish_title.strip() or '\n' in args.publish_title or '\r' in args.publish_title:
            raise ValueError('请提供非空单行发布标题。')
        spec['publish_title'] = args.publish_title.strip()
    if args.publish_copy_file:
        body = args.publish_copy_file.read_text(encoding='utf-8-sig').strip()
        if not body:
            raise ValueError('发布正文为空。')
        spec['publish_copy'] = body
    if args.adopt:
        result.update(state='已采用',adopted=ids)
    state = None
    if any(x.get('gallery_request') for x in refs):
        state = Path(spec['gallery_state']).expanduser() if spec.get('gallery_state') else (
            Path(spec.get('personal_config','~/.config/social-graphics/personal.json')).expanduser().parent/'gallery-state.json')
        if not state.is_absolute():
            raise ValueError('历史图库状态路径不明确，请核对制作记录。')
    def move_file(name):
        path = Path(name)
        return str(dest/path.name) if path.parent==folder else name
    def move_request(req):
        if re.fullmatch(re.escape(str(folder))+r'(?:#p\d+)?:\d+', req):
            return str(dest)+req[len(str(folder)):]
        return req
    lock_key = state
    if lock_key is None:
        digest = hashlib.sha256(os.fsencode(os.path.normcase(str(folder)))).hexdigest()
        lock_key = Path(tempfile.gettempdir())/f'social-graphics-maintain-{digest}.lock'
    with _gallery_lock(lock_key):
        if record.read_bytes()!=original or (dest!=folder and dest.exists()):
            raise ValueError('记录已变或目标目录已存在。')
        saved = copy.read_bytes() if copy.exists() else None
        hashes = {p.name:_sha256_file(p) for p in folder.glob('*.png')}
        if not pages:
            raise ValueError('缺成品页。')
        for page in pages:
            name = Path(page['file']).name
            if name not in hashes or hashes[name] != page.get('file_sha256',page.get('cover_file_sha256',hashes[name])):
                raise ValueError(f'成品缺失或散列不符：{name}')
        requests = {x['gallery_request']:x.get('gallery_id') for x in refs if x.get('gallery_request')}
        if dest != folder:
            for x in refs:
                for key in ('file','background','cover','screenshot','reuse_record'):
                    if x.get(key):
                        x[key] = move_file(x[key])
                if x.get('gallery_request'):
                    x['gallery_request'] = move_request(x['gallery_request'])
            for key in ('copy_file','overview_file'):
                if result.get(key):
                    result[key] = move_file(result[key])
            if spec.get('reuse_body'):
                spec['reuse_body'] = list(map(move_file,spec['reuse_body']))
        if state and state.exists() and (args.adopt or dest!=folder):
            data = _state(state)
            prior = data['legacy_requests']
            data['legacy_requests'] = list(map(move_request,prior))
            if len(set(prior)) != len(set(data['legacy_requests'])):
                raise ValueError('改期后的历史图库请求编号冲突。')
            for u in data['uses']:
                if args.adopt and u['request'] in requests and u['id'] != requests[u['request']]:
                    raise ValueError('原图库请求的编号与制作记录不符。')
                if args.adopt and u['request'] in requests and u['id'] in ids:
                    u['state'] = 'adopted'
                u['request'] = move_request(u['request'])
                u['record'] = move_file(u['record'])
            known = [u['request'] for u in data['uses']]
            if len(set(known)) != len(known):
                raise ValueError('改期后的图库请求编号冲突。')
            for req,ident in requests.items():
                req = move_request(req)
                if ident is not None and req not in known and req in data['legacy_requests']:
                    data['uses'].append(dict(request=req,id=ident,record=str(dest/record.name),
                                             state='adopted' if args.adopt else 'exported'))
        else:
            state = None
        edited = args.publish_title is not None or args.publish_copy_file
        if edited:
            result['copy_file'] = str(dest/copy.name)
        if dest != folder:
            folder.rename(dest)
        try:
            if edited:
                _replace_bytes(dest/copy.name,_copy_text(spec).encode())
            _write_json_atomic(dest/record.name,spec)
            if (json.loads((dest/record.name).read_bytes())!=spec or
                    (edited and (dest/copy.name).read_bytes()!=_copy_text(spec).encode()) or
                    {p.name:_sha256_file(p) for p in dest.glob('*.png')}!=hashes):
                raise ValueError('维护后回读不一致。')
            if state:
                _write_json_atomic(state,data)
        except BaseException:
            if dest != folder:
                dest.rename(folder)
            _replace_bytes(record,original)
            if edited:
                if saved is None:
                    copy.unlink(missing_ok=True)
                else:
                    _replace_bytes(copy,saved)
            raise
    return dict(output=str(dest),png_verified=len(hashes),state=result.get('state'),adopted=result.get('adopted'))


def main():
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, 'reconfigure'):
            _stream.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-check', action='store_true', help='只读检查运行环境、插件与中文字体试排')
    parser.add_argument('--mode', help='可选，记录本次检查关注的版式（必需字重统一按全套 5 款检查）')
    parser.add_argument('--check', action='store_true', help='只读预检 spec：总页数、18页红线、长文封面/字体/内页/重点/对话/示意图与四版式校验')
    parser.add_argument('--preview', action='store_true', help='只生成 1 张轻量总览预览图，不写全套高清 PNG、不推进图库序号')
    parser.add_argument('--spec', type=Path)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--gallery-sheet',action='store_true',help='将图库缩略图与编号写到 --out PNG')
    parser.add_argument('--maintain',type=Path,help='维护成品目录，不重画 PNG')
    parser.add_argument('--publish-title')
    parser.add_argument('--publish-copy-file',type=Path)
    parser.add_argument('--date')
    parser.add_argument('--adopt',action='store_true')
    args = parser.parse_args()
    if sum(map(bool,(args.maintain,args.env_check,args.gallery_sheet,args.preview,args.check)))>1:
        parser.error('请选择一项操作。')
    changes = args.publish_title is not None or args.publish_copy_file or args.date or args.adopt
    if bool(changes)!=bool(args.maintain) or (args.maintain and (args.out or args.spec)):
        parser.error('--maintain 须配维护参数，不与 --out 或 --spec 混用。')
    if args.maintain:
        print(json.dumps(maintain(args),ensure_ascii=False))
        return
    if args.gallery_sheet:
        if not args.out or args.out.suffix.lower()!='.png':
            parser.error('--gallery-sheet 需要 --out 联系表.png。')
        print(json.dumps(gallery_sheet(args.spec,args.out),ensure_ascii=False))
        return

    if args.env_check:
        print(json.dumps(env_check(mode=args.mode), ensure_ascii=False))
        return
    if args.check:
        if not args.spec:
            parser.error('--check 需要提供 --spec。')
        report = check_spec(args.spec)
        print(json.dumps(report, ensure_ascii=False))
        if not report['ok']:
            sys.exit(1)
        return
    if not args.spec or not args.out:
        parser.error('--spec 与 --out 为必填参数（或使用 --env-check / --check）。')
    print(json.dumps(render(args.spec, args.out, preview=args.preview), ensure_ascii=False))


if __name__ == '__main__':
    main()
