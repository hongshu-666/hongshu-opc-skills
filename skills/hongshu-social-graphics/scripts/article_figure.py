"""Bounded, data-only geometry for long articles. No script or asset loading."""
import math
import re

from PIL import Image, ImageChops, ImageDraw

W, H, Q, PAD = 1728, 608, 4, 24
PAPER, INK, ACCENT, SAND = '#FAF7F2', '#292623', '#A55232', '#EDE2D3'
RULES = {
    'paths': (1, 4, ('points',), ('dash', 'thin', 'arrow', 'accent')),
    'boxes': (0, 3, ('rect',), ('outline', 'hollow', 'accent', 'radius')),
    'dots': (0, 6, ('at',), ('hollow', 'accent')),
    'labels': (1, 6, ('at', 'text'), ('accent',)),
}


def normalize(raw, block):
    """Validate before allocation, materialize defaults for stable reuse checks."""
    base = f'blocks[{block}].figure'

    def require(ok, reason):
        if not ok:
            raise ValueError(f'{loc}：{reason}。')

    def coords(values, sizes):
        require(isinstance(values, list) and len(values) in sizes and all(
            type(v) is int and PAD <= v <= (H if k % 2 else W) - PAD
            for k, v in enumerate(values)), '坐标长度有误或超界，须用整数并留足 24px')

    loc = base
    require(isinstance(raw, dict) and not raw.keys() - RULES.keys(), '只接受 paths、boxes、dots、labels 对象')
    result, chars = {}, 0
    for key, (lo, hi, required, flags) in RULES.items():
        loc = f'{base}.{key}'
        items = raw.get(key, [])
        require(isinstance(items, list) and lo <= len(items) <= hi, f'须为 {lo}–{hi} 项的数组')
        result[key] = []
        for j, item in enumerate(items):
            loc = f'{base}.{key}[{j}]'
            require(isinstance(item, dict) and set(required) <= item.keys() <= set(required + flags),
                    f'必填 {required}，可选 {flags}')
            row = dict(item)
            for flag in flags:
                if flag != 'radius':
                    require(type(row.setdefault(flag, False)) is bool, f'{flag} 须为布尔值')
            if key == 'paths':
                points = row['points']
                require(isinstance(points, list) and 2 <= len(points) <= 21, '须有起点和 1–20 段')
                for k, p in enumerate(points):
                    loc = f'{base}.paths[{j}].points[{k}]'
                    coords(p, (2, 6) if k else (2,))
                    if k:
                        require(any(p[z:z+2] != points[k-1][-2:] for z in range(0, len(p), 2)), '零长线段')
                require(not row['arrow'] or len(p) == 2 or p[-4:-2] != p[-2:], '箭头缺少末端方向')
            elif key == 'boxes':
                coords(row['rect'], (4,))
                l, y, r, b = row['rect']
                radius = row.setdefault('radius', 0)
                require(l < r and y < b and type(radius) is int and 0 <= radius <= min(80, (r-l)//2, (b-y)//2),
                        '矩形须正宽高，圆角须为 0–80 的整数且不超过短边一半')
                require(row['outline'] or not (row['accent'] or row['hollow']), '空框或描边色须开启 outline')
            else:
                coords(row['at'], (2,))
                if key == 'labels':
                    text = row['text']
                    require(isinstance(text, str) and len(text) <= 16
                            and re.fullmatch(r'[\u3400-\u4dbf\u4e00-\u9fffA-Za-z0-9%]+', text)
                            and not re.search(r'(?<![0-9])%|[A-Za-z]{5}', text),
                            '标注用中文、数字、数字后百分号或至多 4 个字母的缩写')
                    chars += len(text)
            result[key].append(row)
    loc = base
    require(2 <= chars <= 16 and sum(map(len, result.values())) <= 12, '合计 2–16 个字符、最多 12 个图元')
    return result


def _samples(points):
    x, y = points[0]
    yield x, y
    for part in points[1:]:
        if len(part) == 6:
            a, b, c, d, u, v = part
            for k in range(1, 96):
                t = k / 96
                s = 1 - t
                yield (s**3*x + 3*s*s*t*a + 3*s*t*t*c + t**3*u,
                       s**3*y + 3*s*s*t*b + 3*s*t*t*d + t**3*v)
        x, y = part[-2:]
        yield x, y


def _dashes(points):
    # Arc length carries through vertices, including sampled cubic curves.
    phase = 0.0
    for (x, y), (u, v) in zip(points, points[1:]):
        length = math.hypot(u-x, v-y)
        pos = 0.0
        while pos < length:
            stop = min(length, pos + 22 - phase % 22)
            if phase < 22:
                yield [(x+(u-x)*z/length, y+(v-y)*z/length) for z in (pos, stop)]
            if stop <= pos:
                break
            phase = round(phase + stop - pos, 8) % 44
            pos = stop


def paint(data, block, font, lang, measure, bounds, draw_text):
    """Use the article's font provider and mixed-run metrics. Return final pixels only."""
    where = f'blocks[{block}].figure'
    im = Image.new('RGB', (W*Q, H*Q), PAPER)
    mask = Image.new('L', im.size)
    pen, hit = ImageDraw.Draw(im), ImageDraw.Draw(mask)
    def check(rect, field):
        l, y, r, b = rect
        if l < PAD*Q or y < PAD*Q or r > (W-PAD)*Q or b > (H-PAD)*Q:
            raise ValueError(f'{where}.{field} 图形或文字越界，请往内移。')

    objects = []
    for j,item in enumerate(data['boxes']):
        objects.append(f'boxes[{j}]')
        rect = tuple(n*Q for n in item['rect'])
        radius = Q * item['radius']
        color = ACCENT if item['accent'] else INK
        pen.rounded_rectangle(rect, radius, None if item['hollow'] else SAND,
                              color if item['outline'] else None, 6*Q)
        if item['outline']:
            hit.rounded_rectangle(rect, radius, outline=len(objects), width=6*Q)
    for j, path in enumerate(data['paths']):
        objects.append(f'paths[{j}]')
        pts = list(_samples(path['points']))
        color, width = (ACCENT if path['accent'] else INK), Q*(6 if path['thin'] else 9)
        def stroke(segment):
            scaled = [(round(x*Q), round(y*Q)) for x, y in segment]
            for x, y in scaled:
                h = width//2
                check((x-h, y-h, x+h, y+h), f'paths[{j}]')
            pen.line(scaled, color, width, joint='curve')
            hit.line(scaled, len(objects), width, joint='curve')
        if path['dash']:
            for part in _dashes(pts):
                stroke(part)
        else:
            stroke(pts)
        if path['arrow']:
            x, y = pts[-1]
            u, v = pts[-2]
            angle = math.atan2(y-v, x-u)
            for turn in (-.54, .54):
                stroke([(x, y), (x-38*math.cos(angle+turn), y-38*math.sin(angle+turn))])
    for j, dot in enumerate(data['dots']):
        objects.append(f'dots[{j}]')
        x, y = dot['at']
        rect = tuple(n*Q for n in (x-25, y-25, x+25, y+25))
        check(rect, f'dots[{j}]')
        color = ACCENT if dot['accent'] else INK
        pen.ellipse(rect, PAPER if dot['hollow'] else color, color, 7*Q)
        hit.ellipse(rect, len(objects))
    labels = []
    for j, label in enumerate(data['labels']):
        text, (x, y) = label['text'], label['at']
        face = font(72*Q, 'article_medium' if label['accent'] else 'article_regular')
        loc = f'labels[{j}]'
        if measure(face, text, lang) > (W-2*PAD)*Q:
            raise ValueError(f'{where}.{loc} 标注超宽。')
        l, t, r, b = bounds(text, face, lang)
        ox, oy = round(x*Q-(l+r)/2), round(y*Q-(t+b)/2)
        box = (l+ox, t+oy, r+ox, b+oy)
        check(box, loc)
        gap = 16*Q
        def collision(dx,dy):
            l,t,r,b = box
            return mask.crop((l+dx-gap,t+dy-gap,r+dx+gap,b+dy+gap)).getextrema()[1]
        conflict = collision(0,0)
        if conflict:
            hint = '请调整附近图元'
            for step in range(4, max(W,H), 4):
                for xdir,ydir,name in ((0,-1,'上'),(0,1,'下'),(-1,0,'左'),(1,0,'右')):
                    dx,dy = xdir*step*Q,ydir*step*Q
                    if (PAD*Q <= box[0]+dx and box[2]+dx <= (W-PAD)*Q and PAD*Q <= box[1]+dy
                            and box[3]+dy <= (H-PAD)*Q and not collision(dx,dy)):
                        hint = f'建议向{name}移动约 {step}px'
                        break
                else:
                    continue
                break
            raise ValueError(f'{where}.{loc} 与 {objects[conflict-1]} 距离不足 16px，{hint}。')
        objects.append(loc)
        hit.rectangle(box, len(objects))
        labels.append([round(z/Q) for z in box])
        draw_text(pen, ox, oy, text, face, ACCENT if label['accent'] else INK, lang)
    del pen, hit, mask
    small = im.resize((W, H), Image.Resampling.LANCZOS)
    _, top, _, bottom = ImageChops.difference(small, Image.new('RGB', small.size, PAPER)).getbbox()
    return small.crop((0, top, W, bottom)), [[l, t-top, r, b-top] for l, t, r, b in labels]
