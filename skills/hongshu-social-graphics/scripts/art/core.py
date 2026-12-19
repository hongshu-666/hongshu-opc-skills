"""core — shared low-memory Region masks, numpy + Pillow helpers & unified vintage journal palette.
Adapted from cloveric/claude-drawing-skill/lib/core.py & grainbook.py (MIT, Copyright (c) 2026 cloveric, commit 6af36dc717b63d6ddafb54d2eaa120cacd99ab4d).
"""
import numpy as np
from PIL import Image, ImageDraw

W_DEFAULT, H_DEFAULT = 2160, 1280

# Unified vintage editorial journal palette (harmonized with #8C3B2B terracotta header & #F6EFE7 rice paper)
PALETTE = {
    "paper": "#F6EFE7",       # warm rice paper (matches journal top half)
    "cream": "#FAF4EC",       # warm highlight / sunlit paper
    "apricot": "#E4C4A4",     # soft warm light plane / lit skin
    "sand": "#D2AA82",        # warm midtone / wood / skin base
    "ochre": "#D49B4B",       # warm lamp / golden accent
    "copper": "#B87333",      # burnished copper accent
    "terracotta": "#8C3B2B",  # signature vintage terracotta red
    "brick": "#622D23",       # deep shadow brick red
    "umber": "#4E2B1E",       # warm dark brown shadow
    "ink": "#2B1E1A",         # deep editorial key ink
    "slate": "#4B5D67",       # restrained cool slate-blue (rain/night contrast)
    "mist": "#8A9DA8",        # soft cool mist blue-grey (watercolor sky/rain)
    "sage": "#6F826A",        # muted vintage sage contrast
}


def hexc(c):
    """Named palette color, '#rrggbb', or RGB 0..1 triple -> float32 RGB array."""
    if not isinstance(c, str):
        return np.asarray(c, np.float32)
    h = PALETTE.get(c, c).lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255.0


class Region:
    """Compact bounding-box float32 mask (saves ~95% memory vs full 2160x1280 float32 arrays).
    Transparently supports union (|), intersection (&), subtraction (-), scaling (*), and canvas slicing.
    """
    __slots__ = ("x0", "y0", "data", "W", "H")

    def __init__(self, x0, y0, data, W=W_DEFAULT, H=H_DEFAULT):
        self.x0 = int(x0)
        self.y0 = int(y0)
        self.data = np.ascontiguousarray(data, np.float32)
        self.W = int(W)
        self.H = int(H)

    @property
    def x1(self):
        return self.x0 + self.data.shape[1]

    @property
    def y1(self):
        return self.y0 + self.data.shape[0]

    @property
    def empty(self):
        return self.data.size == 0 or float(self.data.max()) <= 1e-4

    @property
    def shape(self):
        return (self.H, self.W)

    def bbox(self, pad=0):
        if self.empty:
            return None
        p = int(np.ceil(pad))
        return (
            slice(max(0, self.y0 - p), min(self.H, self.y1 + p)),
            slice(max(0, self.x0 - p), min(self.W, self.x1 + p)),
        )

    def crop(self, sl):
        """Return float32 mask cropped to canvas slice (slice_y, slice_x)."""
        sy, sx = sl
        out = np.zeros((sy.stop - sy.start, sx.stop - sx.start), np.float32)
        if self.empty:
            return out
        iy0, iy1 = max(sy.start, self.y0), min(sy.stop, self.y1)
        ix0, ix1 = max(sx.start, self.x0), min(sx.stop, self.x1)
        if iy1 > iy0 and ix1 > ix0:
            out[iy0 - sy.start:iy1 - sy.start, ix0 - sx.start:ix1 - sx.start] = \
                self.data[iy0 - self.y0:iy1 - self.y0, ix0 - self.x0:ix1 - self.x0]
        return out

    def to_full(self):
        return self.crop((slice(0, self.H), slice(0, self.W)))

    def copy(self):
        return Region(self.x0, self.y0, self.data.copy(), self.W, self.H)

    @staticmethod
    def empty_like(W=W_DEFAULT, H=H_DEFAULT):
        return Region(0, 0, np.zeros((0, 0), np.float32), W, H)

    @staticmethod
    def from_array(arr, pad=0):
        H, W = arr.shape[:2]
        sl = bbox_of(arr, pad=pad)
        if sl is None:
            return Region.empty_like(W, H)
        sy, sx = sl
        return Region(sx.start, sy.start, arr[sl].astype(np.float32), W, H)

    def _combine(self, other, op):
        if isinstance(other, (int, float)):
            if op == "mul":
                return Region(self.x0, self.y0, np.clip(self.data * float(other), 0.0, 1.0), self.W, self.H)
            raise TypeError(f"Unsupported scalar op {op}")
        if not isinstance(other, Region):
            other = Region.from_array(np.asarray(other, np.float32))
        if self.empty:
            if op == "or":
                return other.copy()
            return Region.empty_like(self.W, self.H)
        if other.empty:
            if op in ("or", "sub"):
                return self.copy()
            return Region.empty_like(self.W, self.H)
        if op == "or":
            x0, y0 = min(self.x0, other.x0), min(self.y0, other.y0)
            x1, y1 = max(self.x1, other.x1), max(self.y1, other.y1)
            sl = (slice(y0, y1), slice(x0, x1))
            return Region(x0, y0, np.maximum(self.crop(sl), other.crop(sl)), self.W, self.H)
        if op == "and":
            x0, y0 = max(self.x0, other.x0), max(self.y0, other.y0)
            x1, y1 = min(self.x1, other.x1), min(self.y1, other.y1)
            if x1 <= x0 or y1 <= y0:
                return Region.empty_like(self.W, self.H)
            sl = (slice(y0, y1), slice(x0, x1))
            return Region(x0, y0, np.minimum(self.crop(sl), other.crop(sl)), self.W, self.H)
        if op == "mul":
            x0, y0 = max(self.x0, other.x0), max(self.y0, other.y0)
            x1, y1 = min(self.x1, other.x1), min(self.y1, other.y1)
            if x1 <= x0 or y1 <= y0:
                return Region.empty_like(self.W, self.H)
            sl = (slice(y0, y1), slice(x0, x1))
            return Region(x0, y0, self.crop(sl) * other.crop(sl), self.W, self.H)
        if op == "sub":
            sl = (slice(self.y0, self.y1), slice(self.x0, self.x1))
            return Region(self.x0, self.y0, np.clip(self.data - other.crop(sl), 0.0, 1.0), self.W, self.H)
        raise ValueError(op)

    def __or__(self, other): return self._combine(other, "or")
    def __and__(self, other): return self._combine(other, "and")
    def __sub__(self, other): return self._combine(other, "sub")
    def __mul__(self, other): return self._combine(other, "mul")
    def __rmul__(self, other): return self._combine(other, "mul")


def ensure_region(mask, W=W_DEFAULT, H=H_DEFAULT):
    if isinstance(mask, Region):
        return mask
    return Region.from_array(np.asarray(mask, np.float32))


def mask_bbox(mask, pad=0, thr=0.004):
    if isinstance(mask, Region):
        return mask.bbox(pad=pad)
    return bbox_of(mask, pad=pad, thr=thr)


def mask_crop(mask, sl):
    if isinstance(mask, Region):
        return mask.crop(sl)
    return mask[sl].astype(np.float32)


def region_union(regions, W=W_DEFAULT, H=H_DEFAULT):
    non_empty = [r for r in regions if isinstance(r, Region) and not r.empty]
    if not non_empty:
        return Region.empty_like(W, H)
    x0 = min(r.x0 for r in non_empty)
    y0 = min(r.y0 for r in non_empty)
    x1 = max(r.x1 for r in non_empty)
    y1 = max(r.y1 for r in non_empty)
    out = np.zeros((y1 - y0, x1 - x0), np.float32)
    for r in non_empty:
        sl = (slice(r.y0 - y0, r.y1 - y0), slice(r.x0 - x0, r.x1 - x0))
        np.maximum(out[sl], r.data, out=out[sl])
    return Region(x0, y0, out, W, H)


def _box_axis(out, sigma, axis, mode="edge"):
    """One separable box pass in float32 (in-place cumsum, no float64/int64 temporaries)."""
    w = int(np.sqrt(12 * sigma * sigma / 3 + 1))
    w += (w % 2 == 0)
    r = w // 2
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r + 1, r)
    buf = np.pad(out, pad, mode=mode).astype(np.float32, copy=True)
    np.add.accumulate(buf, axis=axis, out=buf)
    hi = [slice(None), slice(None)]
    lo = [slice(None), slice(None)]
    hi[axis] = slice(w, None)
    lo[axis] = slice(None, -w)
    res = buf[tuple(hi)] - buf[tuple(lo)]
    del buf
    res *= (1.0 / w)
    return res


def blur(a, sigma):
    """Fast 2D Gaussian approximation via 3 separable box passes (numpy only, float32)."""
    if sigma <= 0.3 or a.size == 0:
        return a.copy()
    out = np.ascontiguousarray(a, dtype=np.float32)
    for _ in range(3):
        out = _box_axis(out, sigma, 0)
        out = _box_axis(out, sigma, 1)
    return out


def blur1d(a, sigma, axis, mode="constant"):
    if sigma <= 0.3 or a.size == 0:
        return a
    out = np.ascontiguousarray(a, dtype=np.float32)
    for _ in range(3):
        out = _box_axis(out, sigma, axis, mode=mode)
    return out


def fbm1d(n, scale, octaves=4, seed=0):
    r = np.random.default_rng(seed)
    x = np.arange(n, dtype=np.float32)
    out = np.zeros(n, np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        k = max(2, int(n / max(1.0, scale) * (2 ** o)) + 2)
        out += amp * np.interp(x, np.linspace(0, max(1, n - 1), k), r.random(k).astype(np.float32) * 2 - 1)
        tot += amp
        amp *= 0.5
    return out / max(tot, 1e-6)


def noise2d(h, w, scale, octaves=3, seed=0):
    r = np.random.default_rng(seed)
    out = np.zeros((h, w), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        gh = max(2, int(h / max(1.0, scale) * (2 ** o)) + 2)
        gw = max(2, int(w / max(1.0, scale) * (2 ** o)) + 2)
        g = Image.fromarray(r.random((gh, gw)).astype(np.float32))
        out += amp * np.asarray(g.resize((w, h), Image.Resampling.BICUBIC), np.float32)
        tot += amp
        amp *= 0.5
    out /= max(tot, 1e-6)
    lo, hi = float(out.min()), float(out.max())
    return (out - lo) / (hi - lo + 1e-6)


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0 + 1e-9), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def curve(p0, p1, bend, n=24, wig=0.0, seed=0):
    p0, p1 = np.array(p0, np.float32), np.array(p1, np.float32)
    t = np.linspace(0, 1, n)[:, None]
    d = p1 - p0
    nrm = np.array([-d[1], d[0]], np.float32) / (float(np.linalg.norm(d)) + 1e-6)
    off = (4.0 * t * (1.0 - t)) * bend
    if wig:
        off = off + fbm1d(n, 6, 2, seed)[:, None] * wig
    return p0 + d * t + nrm * off


def spline(pts, per=12):
    P = np.asarray(pts, np.float32)
    if len(P) < 3:
        return P
    P = np.vstack([P[0] * 2 - P[1], P, P[-1] * 2 - P[-2]])
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for t in np.linspace(0, 1, per, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t
                              + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-2])
    return np.array(out, np.float32)


def closed_spline(pts, per=10):
    P = np.asarray(pts, np.float32)
    if len(P) < 3:
        return P
    n = len(P)
    ext = np.vstack([P[-1:], P, P[:2]])
    out = []
    for i in range(1, n + 1):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for t in np.linspace(0, 1, per, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t
                              + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    return np.array(out, np.float32)


def resample(pts, step=3.0):
    P = np.asarray(pts, np.float32)
    if len(P) < 2:
        return P
    seg = np.hypot(*np.diff(P, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    if s[-1] < 1e-3:
        return P[:1]
    n = max(2, int(np.ceil(s[-1] / step)) + 1)
    ss = np.linspace(0.0, s[-1], n)
    return np.stack([np.interp(ss, s, P[:, 0]), np.interp(ss, s, P[:, 1])], 1).astype(np.float32)


def polygon_region(H, W, pts, ss=2):
    """Filled polygon -> compact Region (0..1 float32 in tight bbox)."""
    P = np.asarray(pts, np.float32)
    if len(P) < 3:
        return Region.empty_like(W, H)
    x0 = max(0, int(np.floor(P[:, 0].min())) - 2)
    y0 = max(0, int(np.floor(P[:, 1].min())) - 2)
    x1 = min(W, int(np.ceil(P[:, 0].max())) + 3)
    y1 = min(H, int(np.ceil(P[:, 1].max())) + 3)
    if x1 <= x0 or y1 <= y0:
        return Region.empty_like(W, H)
    bw, bh = x1 - x0, y1 - y0
    im = Image.new("L", (bw * ss, bh * ss), 0)
    local = [((float(x) - x0) * ss, (float(y) - y0) * ss) for x, y in P]
    ImageDraw.Draw(im).polygon(local, fill=255)
    if ss > 1:
        im = im.resize((bw, bh), Image.Resampling.BILINEAR)
    return Region(x0, y0, np.asarray(im, np.float32) / 255.0, W, H)


def ellipse_region(H, W, cx, cy, rx, ry, rot=0.0):
    R = max(rx, ry) + 4
    x0, y0 = max(0, int(np.floor(cx - R))), max(0, int(np.floor(cy - R)))
    x1, y1 = min(W, int(np.ceil(cx + R)) + 1), min(H, int(np.ceil(cy + R)) + 1)
    if x1 <= x0 or y1 <= y0:
        return Region.empty_like(W, H)
    Y, X = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    X, Y = X - cx, Y - cy
    if rot:
        a = np.deg2rad(rot)
        c, s = np.cos(a), np.sin(a)
        X, Y = X * c + Y * s, -X * s + Y * c
    d = np.sqrt((X / max(rx, 1e-3)) ** 2 + (Y / max(ry, 1e-3)) ** 2)
    e = 1.0 / max(2.0, min(rx, ry))
    return Region(x0, y0, smoothstep(1.0 + e, 1.0 - e, d), W, H)


def rrect_region(H, W, x0, y0, x1, y1, r):
    bx0, by0 = max(0, int(np.floor(x0)) - 2), max(0, int(np.floor(y0)) - 2)
    bx1, by1 = min(W, int(np.ceil(x1)) + 3), min(H, int(np.ceil(y1)) + 3)
    if bx1 <= bx0 or by1 <= by0:
        return Region.empty_like(W, H)
    Y, X = np.mgrid[by0:by1, bx0:bx1].astype(np.float32)
    cx = np.clip(X, x0 + r, x1 - r)
    cy = np.clip(Y, y0 + r, y1 - r)
    return Region(bx0, by0, np.clip(r - np.hypot(X - cx, Y - cy) + 0.5, 0.0, 1.0), W, H)


def blob_pts(cx, cy, rx, ry, rough=0.08, n=72, seed=0, rot=0.0):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    wob = 1.0 + rough * fbm1d(n, max(3, n / 6), 4, seed)
    x, y = np.cos(t) * rx * wob, np.sin(t) * ry * wob
    a = np.deg2rad(rot)
    c, s = np.cos(a), np.sin(a)
    return np.stack([cx + x * c - y * s, cy + x * s + y * c], 1).astype(np.float32)


def tube_pts(path, w0, w1=None, per=10):
    P = np.asarray(path, np.float32)
    Q = spline(P, per) if len(P) > 2 else resample(P, 4.0)
    w1 = w0 if w1 is None else w1
    d = np.gradient(Q, axis=0)
    d /= (np.linalg.norm(d, axis=1, keepdims=True) + 1e-6)
    nrm = np.stack([-d[:, 1], d[:, 0]], 1)
    hw = np.linspace(w0, w1, len(Q))[:, None] * 0.5
    return np.vstack([Q + nrm * hw, (Q - nrm * hw)[::-1]]).astype(np.float32)


def bbox_of(mask, pad=0, thr=0.004):
    H, W = mask.shape[:2]
    rows = np.flatnonzero(mask.max(axis=1) > thr)
    if not len(rows):
        return None
    cols = np.flatnonzero(mask.max(axis=0) > thr)
    pad = int(np.ceil(pad))
    return (
        slice(max(0, int(rows[0]) - pad), min(H, int(rows[-1]) + 1 + pad)),
        slice(max(0, int(cols[0]) - pad), min(W, int(cols[-1]) + 1 + pad)),
    )


def bristle_stroke_region(H, W, pts, width, ink=1.0, dry=0.32, taper=(0.18, 0.35), jitter=0.45, seed=0):
    """Bbox-scoped bristle brush along polyline `pts` -> compact Region in [0, 1].
    Adapted from cloveric/claude-drawing-skill/lib/core.py (MIT).
    """
    pts = np.asarray(pts, np.float32)
    if len(pts) < 2:
        return Region.empty_like(W, H)
    pad = int(width * 1.8 + 14)
    x0 = max(0, int(np.floor(pts[:, 0].min())) - pad)
    y0 = max(0, int(np.floor(pts[:, 1].min())) - pad)
    x1 = min(W, int(np.ceil(pts[:, 0].max())) + pad)
    y1 = min(H, int(np.ceil(pts[:, 1].max())) + pad)
    if x1 <= x0 or y1 <= y0:
        return Region.empty_like(W, H)
    bh, bw = y1 - y0, x1 - x0
    buf = np.zeros((bh, bw), np.float32)
    r = np.random.default_rng(seed)
    lp = pts - np.array([x0, y0], np.float32)
    seg = np.linalg.norm(np.diff(lp, axis=0), axis=1)
    L = float(seg.sum())
    if L < 2.0:
        return Region.empty_like(W, H)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    nb = max(3, min(18, int(width * 1.1)))
    br = max(0.7, width / nb * 1.65)
    step = max(0.8, min(width * 0.25, br * 0.85))
    n = int(L / step) + 2
    ss = np.linspace(0, L, n)
    px = np.interp(ss, s, lp[:, 0])
    py = np.interp(ss, s, lp[:, 1])
    tx = np.gradient(px)
    ty = np.gradient(py)
    tl = np.hypot(tx, ty) + 1e-6
    tx /= tl
    ty /= tl
    nx, ny = -ty, tx
    t = ss / L
    press = 0.35 + 0.65 * (np.clip(np.minimum(t / max(taper[0], 1e-3), (1 - t) / max(taper[1], 1e-3)), 0, 1) ** 0.6)
    offs = np.linspace(-0.5, 0.5, nb) + r.normal(0, 0.04, nb)
    load0 = r.uniform(0.75, 1.0, nb)
    wob = fbm1d(n, 40, 3, int(r.integers(1 << 30))) * jitter * width * 0.5
    rad = int(br * 2 + 2)
    ky, kx = np.mgrid[-rad:rad + 1, -rad:rad + 1].astype(np.float32)
    for b in range(nb):
        load = load0[b] * (1 - dry * (t ** 1.2) * r.uniform(0.6, 1.4))
        gate = fbm1d(n, 25, 3, int(r.integers(1 << 30)))
        alive = (load * (0.75 + 0.5 * gate)) > (dry * 0.88)
        for i in range(n):
            if not alive[i]:
                continue
            w_cur = width * press[i]
            cx = px[i] + nx[i] * (offs[b] * w_cur + wob[i])
            cy = py[i] + ny[i] * (offs[b] * w_cur + wob[i])
            ix, iy = int(cx), int(cy)
            if ix < rad or iy < rad or ix >= bw - rad - 1 or iy >= bh - rad - 1:
                continue
            k = np.exp(-((kx - (cx - ix)) ** 2 + (ky - (cy - iy)) ** 2) / (2 * (br * press[i]) ** 2 + 1e-3))
            sl = buf[iy - rad:iy + rad + 1, ix - rad:ix + rad + 1]
            np.copyto(sl, 1.0 - (1.0 - sl) * (1.0 - k * ink * load[i] * 0.55))
    return Region(x0, y0, buf, W, H)


def to_rgb_image(arr):
    """Convert float RGB canvas to uint8 PIL image in small row chunks (low peak memory)."""
    H, W = arr.shape[:2]
    out = np.empty((H, W, 3), np.uint8)
    for y0 in range(0, H, 128):
        y1 = min(H, y0 + 128)
        tmp = np.array(arr[y0:y1], dtype=np.float32, copy=True)
        tmp *= 255.0
        tmp += 0.5
        np.clip(tmp, 0.0, 255.0, out=tmp)
        out[y0:y1] = tmp.astype(np.uint8)
    return Image.fromarray(out)


def make_journal_paper(H, W, stock="paper", seed=202605):
    """Warm rice-paper stock matching formal 0.19.0 journal_paper() tone and fine fibers (chunked low peak memory)."""
    rng = np.random.default_rng(seed)
    base = hexc(stock)
    mottle = noise2d(H, W, 220, 3, seed + 1) - 0.5
    fine = noise2d(H, W, 24, 2, seed + 2) - 0.5
    fib = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(fib)
    for _ in range(int(W * H / 1700)):
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        ang = rng.uniform(0, np.pi)
        L = rng.uniform(8, 28)
        d.line([(x, y), (x + np.cos(ang) * L, y + np.sin(ang) * L)], fill=int(rng.uniform(35, 95)), width=1)
    fib_arr = np.asarray(fib, np.float32) / 255.0
    paper = np.empty((H, W, 3), np.float32)
    for y0 in range(0, H, 128):
        y1 = min(H, y0 + 128)
        chunk = paper[y0:y1]
        chunk[...] = base
        factor = mottle[y0:y1] * 0.024
        factor += fine[y0:y1] * 0.012
        factor += 1.0
        chunk *= factor[..., None]
        factor = fib_arr[y0:y1] * (-0.030)
        factor += 1.0
        chunk *= factor[..., None]
        np.clip(chunk, 0.0, 1.0, out=chunk)
    return paper
