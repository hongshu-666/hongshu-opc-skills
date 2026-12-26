"""drybrush — Drybrush 2.0 (mid-century gouache / dry-brush poster, Region low-memory + lighting + Figure 2.0).
Adapted from cloveric/claude-drawing-skill/lib/drybrush.py (MIT, Copyright (c) 2026 cloveric, commit 6af36dc717b63d6ddafb54d2eaa120cacd99ab4d).
"""
import numpy as np
from PIL import Image, ImageDraw
from .core import (
    H_DEFAULT, W_DEFAULT, Region, blob_pts, blur, blur1d, closed_spline, ellipse_region,
    fbm1d, hexc, make_journal_paper, mask_bbox, mask_crop, noise2d, polygon_region,
    resample, smoothstep, spline, tube_pts, to_rgb_image,
)
from .lighting import (
    apply_cast_shadow, apply_contact_shadow, apply_light_cone,
    apply_light_pool, apply_reflection, apply_rim_light,
)
from .shapes import build_person_parts, make_arm_masks, resolve_arm_geometry, smart_separate_rim


def _equalise(t, bins=512):
    hist, edges = np.histogram(t, bins)
    cdf = np.cumsum(hist).astype(np.float32)
    cdf /= max(float(cdf[-1]), 1e-6)
    return np.interp(t, edges[1:], cdf).astype(np.float32)


def _aniso(N, cu, cv, rng):
    f = int(max(1, min(8, cu // 8)))
    while f > 1 and (N % f):
        f -= 1
    n = N // f
    a = rng.random((N, n)).astype(np.float32)
    a = blur1d(a, max(0.35, cu / f / 2.6), 1, "wrap")
    if cv > 1.1:
        a = blur1d(a, cv / 2.6, 0, "wrap")
    if f > 1:
        a = np.concatenate([a[:, -1:], a, a[:, :1]], axis=1)
        a = np.asarray(Image.fromarray(a, "F").resize(((n + 2) * f, N), Image.Resampling.BILINEAR), np.float32)
        a = a[:, f:f + N]
    return ((a - a.mean()) / (a.std() + 1e-6)).astype(np.float32)


def _rot(a, angle, resample_mode=Image.Resampling.BILINEAR):
    if abs(angle) % 360 < 1e-6:
        return np.ascontiguousarray(a, np.float32)
    return np.asarray(
        Image.fromarray(np.ascontiguousarray(a, np.float32), "F").rotate(angle, resample=resample_mode, expand=True),
        np.float32,
    )


def _unrot(a, angle, h, w, resample_mode=Image.Resampling.BICUBIC):
    if abs(angle) % 360 < 1e-6:
        return a[:h, :w]
    b = np.asarray(
        Image.fromarray(np.ascontiguousarray(a, np.float32), "F").rotate(-angle, resample=resample_mode, expand=True),
        np.float32,
    )
    y0, x0 = (b.shape[0] - h) // 2, (b.shape[1] - w) // 2
    return b[y0:y0 + h, x0:x0 + w].copy()


def _smooth(x, e0, e1):
    """In-place float32 smoothstep (one temporary array instead of four)."""
    np.subtract(x, e0, out=x)
    x *= 1.0 / (e1 - e0 + 1e-9)
    np.clip(x, 0.0, 1.0, out=x)
    t2 = x * x
    x *= 2.0
    np.subtract(3.0, x, out=x)
    x *= t2
    return x


class Drybrush:
    def __init__(self, W=W_DEFAULT, H=H_DEFAULT, seed=0, stock="paper"):
        self.W, self.H, self.seed = int(W), int(H), int(seed)
        self.rng = np.random.default_rng(seed)
        self.C = make_journal_paper(self.H, self.W, stock=stock, seed=202605)
        self._tex = None
        self._subjects = []

    def _r(self, seed=None):
        return np.random.default_rng(int(self.rng.integers(1 << 30)) if seed is None else seed)

    def _textures(self):
        if self._tex is not None:
            return
        N = 512
        r = np.random.default_rng(self.seed + 900)
        z = lambda a: (a - a.mean()) / (a.std() + 1e-6)
        sb = 0.5 * _aniso(N, 36, 1.0, r) + 0.2 * _aniso(N, 14, 0.8, r) + 0.3 * _aniso(N, 80, 2.8, r)
        SB = _equalise(sb)
        g = z(blur1d(blur1d(r.random((N, N)).astype(np.float32), 0.8, 0, "wrap"), 0.8, 1, "wrap"))
        TD = _equalise(0.34 * z(sb) + 0.36 * _aniso(N, 40, 4.2, r) + 0.22 * _aniso(N, 110, 12, r) + 0.20 * g)
        RT = _equalise(0.42 * g + 0.30 * _aniso(N, 3.5, 3.0, r) + 0.18 * _aniso(N, 14, 5, r) + 0.22 * _aniso(N, 40, 30, r))
        EN = _equalise(0.40 * _aniso(N, 64, 2.6, r) + 0.40 * _aniso(N, 140, 8.5, r) + 0.20 * z(sb)) * 2.0 - 1.0
        SL = _equalise(0.60 * _aniso(N, 240, 10, r) + 0.40 * _aniso(N, 80, 3.5, r))
        MO = _equalise(0.55 * _aniso(N, 220, 64, r) + 0.30 * _aniso(N, 90, 26, r) + 0.15 * _aniso(N, 34, 9, r))
        LO = _equalise(0.70 * _aniso(N, 180, 52, r) + 0.30 * _aniso(N, 60, 14, r))
        self._tex = dict(N=N, SB=SB, TD=TD, RT=RT, EN=EN, SL=SL, MO=MO, LO=LO)

    # ------------------------------------------------------------ Region shapes
    def poly(self, pts, smooth=False):
        P = closed_spline(pts, 8) if smooth and len(pts) > 2 else pts
        return polygon_region(self.H, self.W, P, ss=2)

    def rect(self, x0, y0, x1, y1, rot=0.0):
        if not rot:
            return self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        a = np.deg2rad(rot)
        c, s = np.cos(a), np.sin(a)
        P = np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], np.float32) - (cx, cy)
        return self.poly(np.stack([cx + P[:, 0] * c - P[:, 1] * s, cy + P[:, 0] * s + P[:, 1] * c], 1))

    def circle(self, cx, cy, r):
        return ellipse_region(self.H, self.W, cx, cy, r, r)

    def ellipse(self, cx, cy, rx, ry=None, rot=0.0):
        ry = rx if ry is None else ry
        return ellipse_region(self.H, self.W, cx, cy, rx, ry, rot=rot)

    def blob(self, cx, cy, rx, ry, rough=0.08, rot=0.0):
        return self.poly(blob_pts(cx, cy, rx, ry, rough=rough, n=72, seed=int(self.rng.integers(1 << 30)), rot=rot))

    def tube(self, pts, w0, w1=None):
        return self.poly(tube_pts(pts, w0, w1))

    def _to_region(self, shape):
        if isinstance(shape, Region):
            return shape
        if isinstance(shape, np.ndarray) and shape.shape == (self.H, self.W):
            return Region.from_array(shape)
        a = np.asarray(shape, np.float32)
        if a.ndim == 1 and len(a) == 4:
            return self.rect(*a)
        return self.poly(a)

    def _lay(self, sl, cov, col, mode="opaque"):
        C = self.C[sl]
        a = np.clip(cov, 0.0, 1.0)[..., None]
        if mode == "multiply":
            self.C[sl] = C * (1.0 - a + a * col)
        elif mode == "screen":
            self.C[sl] = np.clip(1.0 - (1.0 - C) * (1.0 - a * col), 0.0, 1.0)
        else:
            self.C[sl] = C + (col - C) * a

    def _lay_shaded(self, sl, cov, c1, mix_c, Mx, V, mode="opaque"):
        """Apply brush coverage + tinted variation in small row chunks (no giant 3-channel temporaries)."""
        Cfull = self.C[sl]
        h = cov.shape[0]
        for y0 in range(0, h, 256):
            y1 = min(h, y0 + 256)
            Cs = Cfull[y0:y1]
            a = np.clip(cov[y0:y1], 0.0, 1.0)
            Vs = V[y0:y1] if V is not None else None
            Mxs = Mx[y0:y1] if Mx is not None else None
            for ch in range(3):
                if Vs is None:
                    col = np.full(a.shape, float(c1[ch]), np.float32)
                else:
                    col = Vs.astype(np.float32, copy=True)
                    col *= float(c1[ch])
                if Mxs is not None and mix_c is not None:
                    delta = float(mix_c[ch] - c1[ch])
                    if delta:
                        if Vs is not None:
                            tmp = Mxs * Vs
                            tmp *= delta
                        else:
                            tmp = Mxs * delta
                        col += tmp
                        del tmp
                np.clip(col, 0.0, 1.0, out=col)
                Cc = Cs[..., ch]
                if mode == "multiply":
                    col *= a
                    col += (1.0 - a)
                    Cc *= col
                elif mode == "screen":
                    col *= a
                    np.subtract(1.0, col, out=col)
                    np.subtract(1.0, Cc, out=Cc)
                    Cc *= col
                    np.subtract(1.0, Cc, out=Cc)
                    np.clip(Cc, 0.0, 1.0, out=Cc)
                else:
                    one_minus_a = 1.0 - a
                    Cc *= one_minus_a
                    del one_minus_a
                    col *= a
                    Cc += col
                del col

    # ------------------------------------------------------------ brush engine (bbox-only!)
    def _tile_offsets(self, r):
        self._textures()
        N = self._tex["N"]
        return int(r.integers(0, N)), int(r.integers(0, N))

    def _sample_tile_rows(self, key, y0, y1, w, oy, ox):
        self._textures()
        tile = self._tex[key]
        N = self._tex["N"]
        ys = (np.arange(y0, y1, dtype=np.int32) + oy) % N
        xs = (np.arange(w, dtype=np.int32) + ox) % N
        return tile[np.ix_(ys, xs)]

    def _sample_tile_full(self, key, h, w, oy, ox):
        return self._sample_tile_rows(key, 0, h, w, oy, ox)

    def _sample_tile_block(self, key, y0, y1, x0, x1, oy, ox):
        self._textures()
        tile = self._tex[key]
        N = self._tex["N"]
        ys = (np.arange(y0, y1, dtype=np.int32) + oy) % N
        xs = (np.arange(x0, x1, dtype=np.int32) + ox) % N
        return tile[np.ix_(ys, xs)]

    def _brush(self, reg, sl, angle, load, dry, lane, fringe, side, tines, scumble, streak, vary,
               direction, passes, seam, mix_amt, edge, stagger, dry_from, stroke_len, tooth, r):
        if not np.isfinite(lane) or lane <= 0:
            raise ValueError("lane 必须是有限正数。")
        if stroke_len is not None and (not np.isfinite(stroke_len) or stroke_len < 0):
            raise ValueError("stroke_len 须为非负有限数。")
        crop = mask_crop(reg, sl)
        h0, w0 = crop.shape
        R = _rot(crop, angle)
        del crop
        h, w = R.shape
        inside = R > 0.5
        rows_in = inside.any(axis=1)
        if not rows_in.any():
            return None
        first = np.where(rows_in, inside.argmax(axis=1), 0)
        last = np.where(rows_in, w - 1 - inside[:, ::-1].argmax(axis=1), 0)
        ext_u = float(np.median((last - first)[rows_in]))
        ext_v = float(rows_in.sum())
        del inside
        fr = float(min(fringe, 0.30 * ext_u))
        sd = float(min(side, 0.20 * ext_v))
        lane = float(min(lane, max(6.0, ext_v)))

        Mi = blur(R, max(0.5, sd * 0.6)) if sd > 0.3 else R
        Mb = blur1d(Mi, max(0.4, fr * 0.5), 1) if fr > 0.6 else Mi
        del Mi
        U = np.arange(w, dtype=np.float32)[None, :]
        self._textures()
        mo_off = self._tile_offsets(r)
        lo_off = self._tile_offsets(r)

        if edge:
            ew = max(3.0, min(lane * 0.35, ext_v * 0.15, ext_u * 0.15))
            inner = blur(R, ew)
            LO_edge = self._sample_tile_full("LO", h, w, *lo_off)
            stretch = _smooth(LO_edge, 0.55, 0.80)
            del LO_edge
            gv, gu = np.gradient(inner)
            side_w = np.abs(gv)
            denom = np.abs(gu) + np.abs(gv) + 1e-6
            side_w /= denom
            del gv, gu, denom
            tmp = blur(side_w, ew)
            del side_w
            side_w = _smooth(tmp, 0.35, 0.80)
            side_w *= 0.75
            side_w += 0.25
            fade = inner.copy()
            _smooth(fade, 0.50, 0.97)
            np.subtract(1.0, fade, out=fade)
            edge_drop = stretch
            edge_drop *= side_w
            edge_drop *= fade
            edge_drop *= float(edge)
            del stretch, side_w, fade, inner
        else:
            edge_drop = None
        del R

        passes = max(1, int(passes))
        key = "RT" if tooth == "roller" else "TD"
        pass_params = []
        for _ in range(passes):
            td_off = self._tile_offsets(r)
            lw = max(0.5, lane * r.uniform(0.9, 1.1))
            bounds = [float(r.uniform(-lw, 0))]
            while bounds[-1] < h + lw:
                bounds.append(bounds[-1] + lw * r.uniform(0.6, 1.4))
            B = np.array(bounds, np.float32)
            nl = len(B) - 1
            wob = (fbm1d(w, max(40.0, lane * 2.5), 3, int(r.integers(1 << 30))) * lane * 0.12).astype(np.float32)[None, :]
            row_lane = np.clip(np.searchsorted(B, np.arange(h, dtype=np.float32)) - 1, 0, nl - 1)
            u0 = np.full(nl, np.inf, np.float32)
            u1 = np.full(nl, -np.inf, np.float32)
            np.minimum.at(u0, row_lane[rows_in], first[rows_in].astype(np.float32))
            np.maximum.at(u1, row_lane[rows_in], last[rows_in].astype(np.float32))
            bad = ~np.isfinite(u0)
            u0[bad], u1[bad] = 0.0, float(w)
            L = np.maximum(u1 - u0, 8.0).astype(np.float32)
            if direction == 2:
                sgn = np.where(np.arange(nl) % 2 == 0, 1.0, -1.0) * (1 if r.random() < 0.5 else -1)
            elif direction in (1, -1):
                sgn = np.full(nl, float(direction))
            else:
                sgn = r.choice([-1.0, 1.0], nl)
            st = None
            K = 0
            if stroke_len:
                K = int(np.ceil((w + 2 * stroke_len) / (stroke_len * 0.6))) + 2
                st = np.full((nl, K), np.inf, np.float32)
                for i in range(nl):
                    a_, c_list = float(u0[i]) - stroke_len * r.uniform(0.0, 0.6), []
                    while a_ < u1[i] and len(c_list) < K:
                        c_list.append(a_)
                        a_ += stroke_len * r.uniform(0.55, 1.45)
                    c_list.append(max(a_, float(u1[i]) + 1))
                    c_list = c_list[:K]
                    st[i, :len(c_list)] = c_list
                nsid = nl * K
                sgn_s = (r.choice([-1.0, 1.0], nsid) if direction == 0
                         else np.repeat(sgn, K))
            else:
                nsid = nl
                sgn_s = sgn
            dl = (dry * (r.uniform(0.0, 1.6, nsid) ** 1.2)).astype(np.float32)
            ld = (load * r.uniform(0.985, 1.01, nsid)).astype(np.float32)
            dstart = r.uniform(*dry_from, nsid).astype(np.float32)
            off = r.normal(0.0, 1.0, nsid).astype(np.float32) * (1.0 / passes)
            noise = (r.normal(0.0, 1.0, nl).astype(np.float32) * (1.0 / passes)) if stagger else None
            pass_params.append(dict(td_off=td_off, B=B, nl=nl, wob=wob, u0=u0, u1=u1, L=L,
                                    sgn_s=sgn_s, nsid=nsid, dl=dl, ld=ld, dstart=dstart,
                                    off=off, noise=noise, st=st, K=K))
        del rows_in, first, last

        if tooth != "roller":
            en_off = self._tile_offsets(r)
            rt_shape_off = None
        else:
            en_off = None
            rt_shape_off = self._tile_offsets(r)
        sl_off = self._tile_offsets(r)
        if tooth == "roller":
            sb_off = None
            rt_v_off = self._tile_offsets(r)
        else:
            sb_off = self._tile_offsets(r)
            rt_v_off = None

        out_cov = np.empty((h, w), np.float32)
        out_V = np.empty((h, w), np.float32)
        out_Mx = np.empty((h, w), np.float32) if mix_amt else None
        strip_h, strip_w = 128, 384
        for y0 in range(0, h, strip_h):
            y1 = min(h, y0 + strip_h)
            for x0 in range(0, w, strip_w):
                x1 = min(w, x0 + strip_w)
                th, tw = y1 - y0, x1 - x0
                Ux = U[:, x0:x1]
                Vv = np.arange(y0, y1, dtype=np.float32)[:, None]
                cov_total = np.zeros((th, tw), np.float32)
                val = np.zeros((th, tw), np.float32)
                t_dry = np.zeros((th, tw), np.float32)
                sh_f = np.zeros((th, tw), np.float32) if stagger else None
                edge_s = edge_drop[y0:y1, x0:x1] if edge_drop is not None else None
                MO_t = (self._sample_tile_block("MO", y0, y1, x0, x1, *mo_off)
                        if (scumble or mix_amt) else None)
                for pd in pass_params:
                    TDp = self._sample_tile_block(key, y0, y1, x0, x1, *pd["td_off"])
                    B, nl = pd["B"], pd["nl"]
                    vq = Vv + pd["wob"][:, x0:x1]
                    lid64 = np.searchsorted(B, vq, side="right") - 1
                    np.clip(lid64, 0, nl - 1, out=lid64)
                    lid = lid64.astype(np.int32)
                    del lid64
                    if seam:
                        frac = vq - B[lid]
                        den = np.maximum(B[lid + 1] - B[lid], 1e-4)
                        frac /= den
                        del den
                    else:
                        frac = None
                    del vq
                    if stroke_len:
                        K, st = pd["K"], pd["st"]
                        j = np.zeros((th, tw), np.int32)
                        for k in range(K):
                            threshold = np.take(st[:, k], lid)
                            j += (Ux >= threshold)
                            del threshold
                        j -= 1
                        np.clip(j, 0, K - 2, out=j)
                        s0 = st[lid, j]
                        s1 = st[lid, j + 1]
                        s1 = np.where(np.isfinite(s1), s1, s0 + stroke_len)
                        ov = stroke_len * 0.12
                        t = Ux - s0 + ov
                        t /= np.maximum(s1 - s0 + 2 * ov, 6.0)
                        del s0, s1
                        sid = lid * K + j
                        del j
                    else:
                        t = np.empty((th, tw), np.float32)
                        np.take(pd["u0"], lid, out=t)
                        np.subtract(Ux, t, out=t)
                        den = np.empty((th, tw), np.float32)
                        np.take(pd["L"], lid, out=den)
                        np.divide(t, den, out=t)
                        del den
                        sid = lid
                    neg = pd["sgn_s"][sid] < 0
                    if neg.any():
                        t[neg] = 1.0 - t[neg]
                    del neg
                    lane_load = np.empty((th, tw), np.float32)
                    np.take(pd["ld"], sid, out=lane_load)
                    ds = np.empty((th, tw), np.float32)
                    np.take(pd["dstart"], sid, out=ds)
                    cut = t.copy()
                    cut -= ds
                    den = np.maximum(1.08 - ds, 1e-9)
                    cut /= den
                    np.clip(cut, 0.0, 1.0, out=cut)
                    t2 = cut * cut
                    cut *= 2.0
                    np.subtract(3.0, cut, out=cut)
                    cut *= t2
                    del t2, ds, den
                    np.power(cut, 1.1, out=cut)
                    dls = np.empty((th, tw), np.float32)
                    np.take(pd["dl"], sid, out=dls)
                    cut *= dls
                    np.subtract(1.0, cut, out=cut)
                    lane_load *= cut
                    del cut, dls
                    if seam:
                        sf = np.abs(frac - 0.5)
                        sf *= 2.0
                        _smooth(sf, 0.84, 1.0)
                        sf *= float(seam)
                        np.subtract(1.0, sf, out=sf)
                        lane_load *= sf
                        del sf, frac
                    if edge_s is not None:
                        tmp = edge_s.copy()
                        np.subtract(1.0, tmp, out=tmp)
                        lane_load *= tmp
                        del tmp
                    if scumble:
                        tmp = _smooth(MO_t.copy(), 0.58, 0.95)
                        tmp *= float(scumble)
                        np.subtract(1.0, tmp, out=tmp)
                        lane_load *= tmp
                        del tmp
                    np.clip(lane_load, 0.0, 1.08, out=lane_load)
                    np.subtract(1.0, lane_load, out=lane_load)
                    np.subtract(TDp, lane_load, out=TDp)
                    del lane_load
                    _smooth(TDp, -0.04, 0.04)
                    tmp = np.subtract(1.0, cov_total)
                    tmp *= TDp
                    cov_total += tmp
                    del tmp, TDp
                    tmp = np.empty((th, tw), np.float32)
                    np.take(pd["off"], sid, out=tmp)
                    val += tmp
                    del tmp
                    tl = np.empty((th, tw), np.float32)
                    np.take(pd["u0"], lid, out=tl)
                    np.subtract(Ux, tl, out=tl)
                    den = np.empty((th, tw), np.float32)
                    np.take(pd["L"], lid, out=den)
                    np.divide(tl, den, out=tl)
                    del den
                    neg = pd["sgn_s"][sid] < 0
                    if neg.any():
                        np.subtract(1.0, tl, out=tl, where=neg)
                    del neg
                    _smooth(tl, 0.5, 1.0)
                    tl *= (0.6 + 0.4 * (1.0 if dry > 0 else 0.0))
                    np.maximum(t_dry, tl, out=t_dry)
                    del tl
                    if stagger and sh_f is not None:
                        tmp = np.empty((th, tw), np.float32)
                        np.take(pd["noise"], lid, out=tmp)
                        sh_f += tmp
                        del tmp
                    del t, lid, sid
                t_dry *= 0.7
                t_dry += 0.3
                t_dry *= float(tines)
                reach = Mb[y0:y1, x0:x1].copy()
                _smooth(reach, 0.03, 0.30)
                if tooth != "roller":
                    en = self._sample_tile_block("EN", y0, y1, x0, x1, *en_off)
                else:
                    en = self._sample_tile_block("RT", y0, y1, x0, x1, *rt_shape_off)
                    en -= 0.5
                    en *= 1.2
                    tmp = self._sample_tile_block("LO", y0, y1, x0, x1, *lo_off)
                    tmp -= 0.5
                    tmp *= 0.8
                    en += tmp
                    del tmp
                en *= t_dry
                del t_dry
                en *= 0.42
                if stagger and sh_f is not None:
                    sh_f *= (float(stagger) * 0.16)
                    en += sh_f
                    del sh_f
                en *= reach
                en += Mb[y0:y1, x0:x1]
                del reach
                cov = _smooth(en, 0.47, 0.53)
                cov *= cov_total
                del cov_total, en
                np.clip(cov, 0.0, 1.0, out=cov)
                out_cov[y0:y1, x0:x1] = cov
                del cov
                SL = self._sample_tile_block("SL", y0, y1, x0, x1, *sl_off)
                V = val
                del val
                V *= float(vary)
                V += 1.0
                if tooth == "roller":
                    RT = self._sample_tile_block("RT", y0, y1, x0, x1, *rt_v_off)
                    LO_t = self._sample_tile_block("LO", y0, y1, x0, x1, *lo_off)
                    tmp = LO_t
                    tmp -= 0.5
                    tmp *= (float(streak) * 0.10)
                    V += tmp
                    tmp = RT
                    tmp -= 0.5
                    tmp *= (float(streak) * 0.06)
                    V += tmp
                    del tmp, RT
                else:
                    SB = self._sample_tile_block("SB", y0, y1, x0, x1, *sb_off)
                    tmp = SL.copy()
                    tmp -= 0.5
                    tmp *= (float(streak) * 0.20)
                    V += tmp
                    tmp = SB
                    tmp -= 0.5
                    tmp *= (float(streak) * 0.09)
                    V += tmp
                    del tmp, SB
                out_V[y0:y1, x0:x1] = V
                del V
                if mix_amt:
                    q = SL.copy()
                    q *= 0.65
                    tmp = MO_t
                    tmp *= 0.35
                    q += tmp
                    Mx = _smooth(q, 1.0 - mix_amt - 0.05, 1.0 - mix_amt + 0.05)
                    out_Mx[y0:y1, x0:x1] = Mx
                    del Mx
                del SL, edge_s, MO_t

        del pass_params, Mb
        if edge_drop is not None:
            del edge_drop
        cov = _unrot(out_cov, angle, h0, w0)
        del out_cov
        np.clip(cov, 0.0, 1.0, out=cov)
        V = _unrot(out_V, angle, h0, w0, Image.Resampling.BILINEAR)
        del out_V
        Mx = None
        if out_Mx is not None:
            Mx = _unrot(out_Mx, angle, h0, w0, Image.Resampling.BILINEAR)
            del out_Mx
            np.clip(Mx, 0.0, 1.0, out=Mx)
        return cov, V, Mx

    @staticmethod
    def _constrain(cov, sl, avoid, clip):
        if avoid is not None:
            tmp = mask_crop(avoid, sl)
            np.subtract(1.0, tmp, out=tmp)
            cov *= tmp
            del tmp
        if clip is not None:
            cov *= mask_crop(clip, sl)
        np.clip(cov, 0.0, 1.0, out=cov)

    def slab(self, shape, color, angle=0.0, load=1.01, dry=0.28, lane=105.0, fringe=22.0, side=2.8,
             tines=0.65, scumble=0.12, streak=0.52, vary=0.024, direction=0, passes=2, seam=0.02,
             edge=0.22, stagger=0.8, dry_from=(0.62, 0.90), stroke_len=None, tooth="brush",
             mix=None, mode="opaque", alpha=1.0, avoid=None, clip=None, seed=None):
        """Dry-brushed gouache block returning a compact Region."""
        r = self._r(seed)
        reg = self._to_region(shape)
        sl = mask_bbox(reg, pad=fringe * 1.5 + side * 3 + 8)
        if sl is None:
            return Region.empty_like(self.W, self.H)
        res = self._brush(reg, sl, angle, load, dry, lane, fringe, side, tines, scumble, streak, vary,
                          direction, passes, seam, (mix[1] if mix else 0.0), edge, stagger,
                          dry_from, stroke_len, tooth, r)
        if res is None:
            return Region.empty_like(self.W, self.H)
        cov, V, Mx = res
        if alpha != 1.0:
            cov *= float(alpha)
        self._constrain(cov, sl, avoid, clip)
        c1 = hexc(color)
        mix_c = hexc(mix[0]) if mix else None
        self._lay_shaded(sl, cov, c1, mix_c, Mx, V, mode)
        del V, Mx
        return Region(sl[1].start, sl[0].start, cov, self.W, self.H)

    def backdrop(self, box, color="apricot", angle=-90.0, scratches=20, seed=None, **kw):
        r = self._r(seed)
        x0, y0, x1, y1 = box
        kw.setdefault("load", 0.995)
        kw.setdefault("dry", 0.28)
        kw.setdefault("lane", 180.0)
        kw.setdefault("fringe", 16.0)
        kw.setdefault("side", 3.5)
        kw.setdefault("scumble", 0.10)
        kw.setdefault("streak", 0.48)
        kw.setdefault("vary", 0.015)
        kw.setdefault("passes", 2)
        kw.setdefault("dry_from", (0.78, 0.96))
        kw.setdefault("tines", 0.35)
        kw.setdefault("edge", 0.40)
        kw.setdefault("tooth", "roller")
        kw.setdefault("direction", -1)
        kw.setdefault("seam", 0.0)
        cov = self.slab(self.rect(x0, y0, x1, y1), color, angle=angle, seed=int(r.integers(1 << 30)), **kw)
        if scratches:
            self._scratches(cov, color, n=scratches, seed=int(r.integers(1 << 30)))
        return cov

    def _scratches(self, region, color, n=20, seed=None):
        r = self._r(seed)
        if region.empty:
            return
        yy, xx = np.nonzero(region.data > 0.8)
        if not len(yy):
            return
        base = hexc(color)
        col = base + (hexc("paper") - base) * 0.24
        for idx in r.integers(0, len(yy), n):
            x, y = float(xx[idx] + region.x0), float(yy[idx] + region.y0)
            a = np.deg2rad(r.uniform(0, 180))
            L = r.uniform(24, 110) * 0.5
            self.stroke([(x - np.cos(a) * L, y - np.sin(a) * L), (x + np.cos(a) * L, y + np.sin(a) * L)],
                        r.uniform(1.2, 2.2), col, load=0.82, dry=0.6, clip=region, seed=int(r.integers(1 << 30)))

    def piece(self, shape, color, torn=6.0, cut=0.5, rim=3.0, angle=0.0, load=1.01, dry=0.14,
              mode="opaque", alpha=1.0, avoid=None, clip=None, seed=None, **kw):
        r = self._r(seed)
        reg = self._to_region(shape)
        sl = mask_bbox(reg, pad=torn * 3 + 8)
        if sl is None:
            return Region.empty_like(self.W, self.H)
        m = mask_crop(reg, sl)
        h, w = m.shape
        stretch = None
        if torn > 0:
            mb = blur(m, max(1.0, torn * 0.55))
            nz = noise2d(h, w, max(6.0, torn * 3.5), 3, int(r.integers(1 << 30)))
            nz -= 0.5
            nz *= 0.55
            tmp = noise2d(h, w, max(2.0, torn * 0.9), 2, int(r.integers(1 << 30)))
            tmp -= 0.5
            tmp *= 0.45
            nz += tmp
            del tmp
            nz *= 2.0
            stretch = noise2d(h, w, max(40.0, np.sqrt(h * w) * 0.35), 2, int(r.integers(1 << 30)))
            _smooth(stretch, cut - 0.08, cut + 0.08)
            nz *= stretch
            nz *= 0.42
            np.subtract(m, mb, out=m)
            np.subtract(1.0, stretch, out=stretch)  # now 1-stretch
            m *= stretch
            m += nz
            m += mb  # mb holds original soft mask
            del nz, mb
            _smooth(m, 0.46, 0.54)
            np.subtract(1.0, stretch, out=stretch)  # restore stretch for rim
            torn_m = m
        else:
            torn_m = m
        Mt = Region(sl[1].start, sl[0].start, torn_m, self.W, self.H)
        if rim > 0 and torn > 0:
            bm = blur(torn_m, rim * 0.5)
            band = _smooth(bm.copy(), 0.08, 0.5)
            _smooth(bm, 0.5, 0.92)
            np.subtract(1.0, bm, out=bm)
            band *= bm
            band *= stretch
            band *= (0.80 * alpha)
            self._constrain(band, sl, avoid, clip)
            self._lay(sl, band, hexc("paper"), "opaque")
            del band, bm
        del m, stretch
        if torn > 0:
            del torn_m
        kw.setdefault("fringe", 0.0)
        kw.setdefault("side", 0.9)
        kw.setdefault("tines", 0.3)
        return self.slab(Mt, color, angle=angle, load=load, dry=dry, mode=mode, alpha=alpha,
                         avoid=avoid, clip=clip, seed=int(r.integers(1 << 30)), **kw)

    def _footprint(self, Q, reach):
        x0 = max(0, int(np.floor(Q[:, 0].min() - reach - 2)))
        x1 = min(self.W, int(np.ceil(Q[:, 0].max() + reach + 3)))
        y0 = max(0, int(np.floor(Q[:, 1].min() - reach - 2)))
        y1 = min(self.H, int(np.ceil(Q[:, 1].max() + reach + 3)))
        if x1 <= x0 or y1 <= y0:
            return None
        im = Image.new("I", (x1 - x0, y1 - y0), 0)
        d = ImageDraw.Draw(im)
        q = Q - [x0 - 0.5, y0 - 0.5]
        n = len(q)
        rr = reach + 0.5
        for k in range(n):
            j = min(k, n - 2) + 1
            d.ellipse([q[k][0] - rr, q[k][1] - rr, q[k][0] + rr, q[k][1] + rr], fill=int(j))
        seg = q[1:] - q[:-1]
        L = np.hypot(seg[:, 0], seg[:, 1]) + 1e-6
        t = seg / L[:, None]
        nr = np.stack([-t[:, 1], t[:, 0]], 1) * rr
        e = t * 0.6
        A, B = q[:-1] - e, q[1:] + e
        quads = np.stack([A + nr, B + nr, B - nr, A - nr], 1)
        for k in range(n - 1):
            d.polygon([tuple(p) for p in quads[k].tolist()], fill=k + 1)
        a = np.asarray(im, np.int32)
        yy, xx = np.nonzero(a)
        if not len(yy):
            return None
        return yy + y0, xx + x0, a[yy, xx] - 1

    def stroke(self, path, width, color, load=0.96, dry=0.42, taper=(0.06, 0.25), wobble=1.0,
               smooth=True, streak=0.5, rough=1.0, square=0.6, mode="opaque", alpha=1.0, clip=None, seed=None):
        r = self._r(seed)
        self._textures()
        P = np.asarray(path, np.float32).reshape(-1, 2)
        if len(P) < 2:
            return
        if smooth and len(P) > 2:
            P = spline(P, 8)
        Q = resample(P, 2.5)
        n = len(Q)
        if wobble and n > 3:
            d = np.gradient(Q, axis=0)
            d /= (np.linalg.norm(d, axis=1, keepdims=True) + 1e-6)
            nrm = np.stack([-d[:, 1], d[:, 0]], 1)
            Q = Q + nrm * (fbm1d(n, 40, 3, int(r.integers(1 << 30))) * 1.2 * wobble)[:, None]
        seg = Q[1:] - Q[:-1]
        sL = np.hypot(seg[:, 0], seg[:, 1]) + 1e-6
        cum = np.concatenate([[0.0], np.cumsum(sL)])
        L = float(cum[-1])
        if L < 1.0:
            return
        fp = self._footprint(Q, width * 0.5 + 2 + rough)
        if fp is None:
            return
        ys, xs, k = fp
        k = np.clip(k, 0, len(seg) - 1)
        dx, dy = seg[k, 0] / sL[k], seg[k, 1] / sL[k]
        rx, ry = xs - Q[k, 0], ys - Q[k, 1]
        p = rx * dx + ry * dy
        u = np.clip(p, 0.0, sL[k])
        over = np.where(k == 0, np.maximum(0.0, -p), 0.0) + np.where(k == len(seg) - 1, np.maximum(0.0, p - sL[k]), 0.0)
        dist = np.hypot(rx - p * dx, ry - p * dy)
        side = np.sign(-rx * dy + ry * dx)
        s = cum[k] + np.where(over > 0, p, u)
        s01 = np.clip((cum[k] + u) / L, 0.0, 1.0)
        prof = np.clip(np.minimum(s01 / max(taper[0], 1e-3), (1.0 - s01) / max(taper[1], 1e-3)), 0.0, 1.0)
        prof = square + (1.0 - square) * (prof ** 0.7)
        hw = 0.5 * width * prof
        T = self._tex
        N = T["N"]
        oy, ox = int(r.integers(0, N)), int(r.integers(0, N))
        iv = (np.round(side * dist).astype(np.int64) + oy) % N
        iu = (np.round(s).astype(np.int64) + ox) % N
        Td, Sb, Sl = T["TD"][iv, iu], T["SB"][iv, iu], T["SL"][iv, iu]
        e = dist - hw - rough * 1.3 * (Sb - 0.5) * 2.0
        body = smoothstep(0.7, -0.7, e) * smoothstep(0.7, -0.7, over * 1.6 - (0.5 + 2.2 * rough) * (T["EN"][iv, iu] + 0.4))
        contact = load * (1.0 - dry * (smoothstep(0.15, 1.0, s01) ** 1.2)) * (1.0 - 0.25 * smoothstep(0.6, 1.0, dist / (hw + 1e-3)))
        dep = body * smoothstep(-0.05, 0.05, Td - (1.0 - contact)) * alpha
        if clip is not None:
            if isinstance(clip, Region):
                in_b = (ys >= clip.y0) & (ys < clip.y1) & (xs >= clip.x0) & (xs < clip.x1)
                cval = np.zeros_like(dep)
                cval[in_b] = clip.data[ys[in_b] - clip.y0, xs[in_b] - clip.x0]
                dep = dep * cval
            else:
                dep = dep * clip[ys, xs]
        keep = dep > 0.003
        if not keep.any():
            return
        ys, xs, dep = ys[keep], xs[keep], dep[keep]
        col = np.clip(hexc(color)[None, :] * (1.0 + streak * 0.12 * (Sl[keep] - 0.5) * 2.0)[:, None], 0.0, 1.0)
        idx = (ys, xs)
        C = self.C[idx]
        a = dep[:, None]
        if mode == "multiply":
            self.C[idx] = C * (1.0 - a + a * col)
        elif mode == "screen":
            self.C[idx] = np.clip(1.0 - (1.0 - C) * (1.0 - a * col), 0.0, 1.0)
        else:
            self.C[idx] = C + (col - C) * a

    def scumble(self, mask, color, n=28, length=(36, 100), width=(10, 24), angle=0.0, spread=25.0,
                load=0.80, dry=0.55, alpha=1.0, clip=None, seed=None):
        r = self._r(seed)
        reg = self._to_region(mask)
        if reg.empty:
            return
        yy, xx = np.nonzero(reg.data > 0.5)
        if not len(yy):
            return
        for idx in r.integers(0, len(yy), n):
            x, y = float(xx[idx] + reg.x0), float(yy[idx] + reg.y0)
            a = np.deg2rad(angle + r.normal(0, spread * 0.5))
            Lh = r.uniform(*length) * 0.5
            self.stroke([(x - np.cos(a) * Lh, y - np.sin(a) * Lh), (x + np.cos(a) * Lh, y + np.sin(a) * Lh)],
                        r.uniform(*width), color, load=load, dry=dry, alpha=alpha,
                        clip=clip, seed=int(r.integers(1 << 30)))

    # ------------------------------------------------------------ shared lighting
    def light_pool(self, cx, cy, rx, ry, color="cream", strength=0.42, angle=0.0):
        apply_light_pool(self.C, cx, cy, rx, ry, color=color, strength=strength, angle=angle)

    def light_cone(self, pts, color="cream", strength=0.38, feather=22.0):
        apply_light_cone(self.C, pts, color=color, strength=strength, feather=feather)

    def contact_shadow(self, cx, cy, rx, ry, color="ink", alpha=0.48, angle=0.0):
        apply_contact_shadow(self.C, cx, cy, rx, ry, color=color, alpha=alpha, angle=angle)

    def cast_shadow(self, mask, ground_y=None, dx=130.0, dy=26.0, squash=0.28, color="ink", alpha=0.34, soft=12.0):
        apply_cast_shadow(self.C, mask, ground_y=ground_y, dx=dx, dy=dy, squash=squash, color=color, alpha=alpha, soft=soft)

    def rim_light(self, mask, light_from="left", color="cream", width=6.5, strength=0.62):
        apply_rim_light(self.C, mask, light_from=light_from, color=color, width=width, strength=strength)

    def reflection(self, y_water, height=320, strength=0.44, breakup=0.55, tint=None):
        apply_reflection(self.C, y_water, height=height, strength=strength, breakup=breakup, tint=tint, seed=int(self.rng.integers(1 << 30)))

    # ------------------------------------------------------------ Figure System 2.0 & separation
    def mark_subject(self, mask, role="subject"):
        full = mask.to_full() if isinstance(mask, Region) else np.asarray(mask, np.float32)
        small = np.asarray(
            Image.fromarray((np.clip(full, 0, 1) * 255).astype(np.uint8)).resize((270, 160), Image.Resampling.BILINEAR),
            np.float32,
        ) / 255.0
        self._subjects.append((role, small))

    def separate(self, mask, tone="paper", width=4.5, contrast_thresh=0.13):
        smart_separate_rim(self.C, mask, tone=tone, width=width, contrast_thresh=contrast_thresh)

    def person(self, feet, height, facing="right", lean=0.0, head_tilt=0.0,
               build="regular", garment="coat", hair="short", hat=None,
               coat="brick", lit_coat="terracotta", accent_color="cream",
               head_color="apricot", head_shade="copper", hair_color="ink", hat_color=None,
               coat_flare=1.0, stride=0.18, auto_separate=True, cast_shadow=False):
        if hat_color is not None:
            hair_color = hat_color
        parts = build_person_parts(
            self.H, self.W, feet=feet, height=height, facing=facing, lean=lean, head_tilt=head_tilt,
            build=build, garment=garment, hair=hair, coat_flare=coat_flare, stride=stride, hat=hat,
        )
        m = parts["masks"]
        a_coat = -82.0 + parts["anchors"]["torso_angle"]
        if cast_shadow:
            self.cast_shadow(m["silhouette"], ground_y=feet[1])
        self.contact_shadow(feet[0], feet[1] + 4, height * 0.19, height * 0.032, alpha=0.42)
        self.slab(m["legs"], "ink", angle=-90, load=1.02, dry=0.20, lane=46, fringe=8, scumble=0.10, passes=2)
        self.slab(m["neck"], head_shade if head_color != "ink" else "ink", angle=-90, load=1.01, dry=0.15, lane=28, fringe=4, scumble=0.06, passes=2)
        self.slab(m["torso"], coat, angle=a_coat, load=1.01, dry=0.24, lane=72, fringe=12, scumble=0.12, passes=2,
                  mix=(lit_coat, 0.16) if lit_coat else None)
        if lit_coat:
            self.slab(m["lit_torso"], lit_coat, angle=a_coat + 12, load=0.96, dry=0.35, lane=52, fringe=10,
                      scumble=0.16, passes=2, alpha=0.88, clip=m["torso"])
        if not m["accent"].empty:
            self.slab(m["accent"], accent_color, angle=a_coat, load=1.02, dry=0.18, lane=48, fringe=6, scumble=0.08, passes=2)
        self.slab(m["head"], head_color, angle=-80, load=1.02, dry=0.16, lane=40, fringe=5, scumble=0.08, passes=2,
                  mix=("cream", 0.22) if head_color in ("apricot", "sand") else None)
        if head_color != "ink" and head_shade:
            self.slab(m["head_shade"], head_shade, angle=-76, load=0.90, dry=0.35, lane=32, fringe=6,
                      scumble=0.16, passes=1, mode="multiply", alpha=0.36, clip=m["head"])
        if not m["hair"].empty:
            hc = "mist" if hair == "grey" else hair_color
            self.slab(m["hair"], hc, angle=-18, load=1.02, dry=0.20, lane=36, fringe=6, scumble=0.08, passes=2)
        if auto_separate:
            self.separate(m["head_full"], tone="paper", width=4.0, contrast_thresh=0.12)
            self.separate(m["silhouette"], tone="paper", width=3.5, contrast_thresh=0.10)
        self.mark_subject(m["head_full"], role="person_head")
        self.mark_subject(m["silhouette"], role="person_body")
        res = dict(parts["anchors"])
        res["masks"] = m
        return res

    def arm(self, person_or_shoulder, target=None, elbow=None, hand=None, *,
            side="near", bend="auto", gesture="relaxed", w_shoulder=None, w_wrist=None,
            sleeve_color="brick", hand_color="apricot", auto_separate=False, max_reach=None):
        geom = resolve_arm_geometry(person_or_shoulder, target=target, elbow=elbow, hand=hand,
                                    side=side, bend=bend, gesture=gesture,
                                    w_shoulder=w_shoulder, w_wrist=w_wrist, max_reach=max_reach)
        am = make_arm_masks(self.H, self.W, geom)
        ang = float(np.degrees(np.arctan2(am["hand_pos"][1] - am["shoulder"][1],
                                          am["hand_pos"][0] - am["shoulder"][0])))
        self.slab(am["sleeve"], sleeve_color, angle=ang, load=1.02, dry=0.22, lane=40,
                  fringe=8, scumble=0.10, passes=2)
        self.slab(am["hand"], hand_color, angle=ang, load=1.02, dry=0.14, lane=28,
                  fringe=4, scumble=0.06, passes=2)
        if auto_separate:
            self.separate(am["full"], tone="paper", width=3.5, contrast_thresh=0.11)
        return am

    def printed(self, amount=0.85):
        if amount <= 0:
            return
        r = np.random.default_rng(self.seed + 777)
        luma = 0.299 * self.C[..., 0] + 0.587 * self.C[..., 1] + 0.114 * self.C[..., 2]
        grain = (r.normal(0.0, 0.011 * amount, (self.H, self.W)).astype(np.float32))[..., None]
        self.C = np.clip(self.C + grain, 0.0, 1.0)
        specks = ((luma < 0.26) & (r.random((self.H, self.W)) < 0.008 * amount)).astype(np.float32) * 0.26
        self.C = self.C * (1.0 - specks[..., None]) + hexc("paper")[None, None, :] * specks[..., None]

    def composite(self):
        return to_rgb_image(self.C)

    def save(self, path):
        im = self.composite()
        im.save(path)
        return im
