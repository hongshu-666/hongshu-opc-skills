"""linocut — Modern Two-Color Warm-Paper Woodcut / Linocut Printmaking Engine (numpy + Pillow, Region low-memory).
Adapted from cloveric/claude-drawing-skill/lib/linocut.py (MIT, Copyright (c) 2026 cloveric, commit 6af36dc717b63d6ddafb54d2eaa120cacd99ab4d).

Key adaptations for hongshu-social-graphics:
- Warm vintage rice-paper stock (#F6EFE7), deep editorial ink key block (#2B1E1A), plus 1–2 misregistered
  spot-color blocks (signature terracotta #8C3B2B and optional burnished copper #B87333 / ochre #D49B4B).
- Intuitive positive + subtractive API (`ink()` leaves dark relief, `carve()` cuts white paper out,
  `accent()` prints spot-color block, `gouge()`/`hatch()`/`flow()` carve tapered V/U woodcut lines!).
- Bold, phone-thumbnail-safe gouge weights (no muddy grey moiré at 360x480!).
- Authentic brayer/baren salty ink film, squeezed solid edges, subtle hand-carved edge crumble,
  automatic white-halo separation (`halo=`), and 2-bone IK anatomical `person()` + `arm()`!
"""
import numpy as np
from PIL import Image, ImageDraw
from .core import (
    H_DEFAULT, W_DEFAULT, Region, blob_pts, blur, closed_spline, curve, ellipse_region,
    fbm1d, hexc, make_journal_paper, mask_bbox, mask_crop, noise2d, polygon_region,
    resample, rrect_region, smoothstep, spline, tube_pts, to_rgb_image,
)
from .shapes import build_person_parts, make_arm_masks, resolve_arm_geometry


def _soft(m):
    p = np.pad(m, 1, mode="edge")
    m = (p[:, :-2] + 2.0 * p[:, 1:-1] + p[:, 2:]) * 0.25
    return (m[:-2] + 2.0 * m[1:-1] + m[2:]) * 0.25


def _shift_arr(a, dx, dy):
    dx, dy = int(round(dx)), int(round(dy))
    if dx == 0 and dy == 0:
        return a
    H, W = a.shape[:2]
    out = np.zeros_like(a)
    out[max(dy, 0):H + min(dy, 0), max(dx, 0):W + min(dx, 0)] = \
        a[max(-dy, 0):H + min(-dy, 0), max(-dx, 0):W + min(-dx, 0)]
    return out


class Linocut:
    """Warm-paper two/three-block modern linocut print engine."""

    def __init__(self, W=W_DEFAULT, H=H_DEFAULT, seed=0, stock="paper",
                 key_color="ink", spot_color="terracotta", spot2_color="ochre"):
        self.W, self.H, self.seed = int(W), int(H), int(seed)
        self.rng = np.random.default_rng(seed)
        self.paper_rgb = make_journal_paper(self.H, self.W, stock=stock, seed=202605)
        self.key_color = hexc(key_color)
        self.spot_color = hexc(spot_color)
        self.spot2_color = hexc(spot2_color)

        # Compact uint8 relief blocks (only 2.64 MiB each -> total ~8 MiB for all 3 blocks!)
        self.key = np.zeros((self.H, self.W), np.uint8)
        self.spot = np.zeros((self.H, self.W), np.uint8)
        self.spot2 = np.zeros((self.H, self.W), np.uint8)
        self.chatter = np.zeros((self.H, self.W), np.uint8)
        self.spot_offset = (5, -3)
        self.spot2_offset = (-4, 3)

        # Compact 512x512 periodic paper tooth & edge crumble tiles (~2 MiB total!)
        g = self.rng.random((512, 512)).astype(np.float32)
        g = 0.55 * _soft(_soft(g)) + 0.45 * noise2d(512, 512, 6.0, 3, seed + 31)
        lo, hi = np.percentile(g[::4, ::4], (2, 98))
        self._tooth_tile = np.clip((g - lo) / max(hi - lo, 1e-4), 0.0, 1.0).astype(np.float32)
        n = _soft(_soft(self.rng.random((512, 512)).astype(np.float32)))
        self._crumble_tile = ((n - n.mean()) / (n.std() + 1e-6)).astype(np.float32)
        self._subjects = []

    def _seed(self):
        return int(self.rng.integers(1 << 30))

    def _block(self, name):
        if name == "spot" or name == "accent":
            return self.spot
        if name == "spot2" or name == "warm":
            return self.spot2
        return self.key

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
        return ellipse_region(self.H, self.W, cx, cy, rx, rx if ry is None else ry, rot=rot)

    def rrect(self, x0, y0, x1, y1, r):
        return rrect_region(self.H, self.W, x0, y0, x1, y1, r)

    def blob(self, cx, cy, rx, ry, rough=0.08, rot=0.0):
        return self.poly(blob_pts(cx, cy, rx, ry, rough=rough, n=64, seed=self._seed(), rot=rot))

    def tube(self, pts, w0, w1=None):
        return self.poly(tube_pts(pts, w0, w1))

    # ------------------------------------------------------------ relief operations
    def _apply_region(self, mask, carve=False, block="key"):
        sl = mask_bbox(mask, pad=1)
        if sl is None:
            return
        t = (np.clip(mask_crop(mask, sl), 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
        blk = self._block(block)
        sub = blk[sl]
        if carve:
            np.minimum(sub, 255 - t, out=sub)
        else:
            np.maximum(sub, t, out=sub)

    def halo(self, mask, width=5.5, carve=True, block="key", avoid=None):
        """Carve a crisp linocut white contour around `mask` so dark-on-dark NEVER merges!"""
        sl = mask_bbox(mask, pad=int(width * 2.5) + 4)
        if sl is None:
            return
        m = mask_crop(mask, sl)
        dil = blur(m, max(1.0, width * 0.60)) > 0.08
        ring = (dil & (m < 0.45)).astype(np.float32)
        if avoid is not None:
            ring = ring * (1.0 - np.clip(mask_crop(avoid, sl), 0.0, 1.0))
        ring = (np.clip(ring, 0.0, 1.0) * 255.0).astype(np.uint8)
        blk = self._block(block)
        sub = blk[sl]
        if carve:
            np.minimum(sub, 255 - ring, out=sub)
        else:
            np.maximum(sub, ring, out=sub)

    def ink(self, mask, halo=0.0):
        """Leave solid dark woodcut ink standing on the key block (set halo=5..7 when overlapping dark bg!)."""
        if halo and halo > 0:
            self.halo(mask, width=float(halo), carve=True, block="key")
        self._apply_region(mask, carve=False, block="key")

    def carve(self, mask, chatter=0.22, angle=0.0, block="key"):
        """Carve an area away to reveal warm rice paper (optional authentic gouge `chatter` ridges)."""
        self._apply_region(mask, carve=True, block=block)
        if not chatter or block != "key":
            return
        sl = mask_bbox(mask, pad=2)
        if sl is None:
            return
        m = mask_crop(mask, sl)
        bh, bw = m.shape
        near = np.clip((1.0 - blur(m, 10.0)) * 2.0, 0.0, 1.0) * (m > 0.85)
        n = min(140, int(near.sum() * chatter / 700))
        if n <= 0:
            return
        ys, xs = np.nonzero(near > 0.15)
        if not len(xs):
            return
        im = Image.new("L", (bw, bh), 0)
        d = ImageDraw.Draw(im)
        r = self.rng
        for k in r.integers(0, len(xs), n):
            x, y = float(xs[k]), float(ys[k])
            a = np.deg2rad(angle + r.normal(0, 12))
            L = r.uniform(10, 38)
            d.line([(x, y), (x + np.cos(a) * L, y + np.sin(a) * L)],
                   fill=int(r.uniform(80, 185)), width=int(r.choice([2, 2, 3])))
        c = (np.asarray(im, np.float32) * (m > 0.5)).astype(np.uint8)
        np.maximum(self.chatter[sl], c, out=self.chatter[sl])

    def accent(self, mask, color="spot", carve_key=False):
        """Print `mask` on a misregistered spot-color block (`color='spot'` terracotta or `'spot2'` ochre/copper).
        Set `carve_key=True` to clear dark key ink underneath so bright spot color shines cleanly!
        """
        blk = "spot2" if color in ("spot2", "warm", "ochre", "copper") else "spot"
        if carve_key:
            self._apply_region(mask, carve=True, block="key")
        self._apply_region(mask, carve=False, block=blk)

    # ------------------------------------------------------------ gouge cuts & hatching
    def _gouge_poly(self, pts, width, tool="v", taper=None, end=None, jitter=0.11, smooth=True):
        r = self.rng
        P = spline(pts, 10) if smooth and len(pts) > 2 else np.asarray(pts, np.float32)
        P = resample(P, max(1.2, min(3.5, width * 0.45)))
        n = len(P)
        if n < 2:
            return None
        t = np.linspace(0.0, 1.0, n, dtype=np.float32)
        seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
        L = float(seg.sum())
        if L < 2.0:
            return None
        s = t * L
        if tool == "v":
            ta, tb = taper if taper else (r.uniform(0.14, 0.36), r.uniform(0.12, 0.30))
            w = width * (np.clip(t / max(ta, 1e-3), 0, 1) ** 0.7) * (np.clip((1 - t) / max(tb, 1e-3), 0, 1) ** 0.55)
        elif tool == "u":
            rad = width * 0.5
            head = np.sqrt(np.clip(1.0 - np.clip(1.0 - s / max(rad, 1e-3), 0, 1) ** 2, 0, 1))
            tb = taper[1] if taper else r.uniform(0.15, 0.38)
            w = width * head * (np.clip((1 - t) / max(tb, 1e-3), 0, 1) ** 0.7)
        elif tool == "brush":
            e = width * 0.22 if end is None else end
            w = width + (e - width) * t
        else:  # knife
            e = min(0.45, 2.0 / max(L, 1.0))
            w = width * (np.clip(np.minimum(t, 1 - t) / e, 0, 1) ** 0.4)
        tg = np.gradient(P, axis=0)
        tg /= (np.linalg.norm(tg, axis=1, keepdims=True) + 1e-6)
        nr = np.stack([-tg[:, 1], tg[:, 0]], 1)
        k = self._seed()
        jl = fbm1d(n, max(3, n / 5), 3, k) * jitter * width
        jr = fbm1d(n, max(3, n / 5), 3, k + 1) * jitter * width
        fade = np.clip(w / max(width, 1e-3) * 3.0, 0.0, 1.0)
        hl = np.maximum(w * 0.5 + jl * fade, 0.0)
        hr = np.maximum(w * 0.5 + jr * fade, 0.0)
        return np.concatenate([P + nr * hl[:, None], (P - nr * hr[:, None])[::-1]])

    def _draw_polys(self, polys, carve=True, block="key", clip=None):
        polys = [p for p in polys if p is not None and len(p) >= 3]
        if not polys:
            return
        allp = np.concatenate(polys)
        x0 = max(0, int(np.floor(allp[:, 0].min())) - 4)
        y0 = max(0, int(np.floor(allp[:, 1].min())) - 4)
        x1 = min(self.W, int(np.ceil(allp[:, 0].max())) + 5)
        y1 = min(self.H, int(np.ceil(allp[:, 1].max())) + 5)
        if clip is not None:
            csl = mask_bbox(clip, pad=2)
            if csl is None:
                return
            y0, y1 = max(y0, csl[0].start), min(y1, csl[0].stop)
            x0, x1 = max(x0, csl[1].start), min(x1, csl[1].stop)
        if x1 <= x0 or y1 <= y0:
            return
        bw, bh = x1 - x0, y1 - y0
        im = Image.new("L", (bw, bh), 0)
        d = ImageDraw.Draw(im)
        for p in polys:
            q = p - (x0, y0)
            d.polygon([(float(vx), float(vy)) for vx, vy in q], fill=255)
        t = np.asarray(im, np.uint8)
        if clip is not None:
            cm = (np.clip(mask_crop(clip, (slice(y0, y1), slice(x0, x1))), 0.0, 1.0) * 255.0).astype(np.uint8)
            t = np.minimum(t, cm)
        blk = self._block(block)
        sub = blk[y0:y1, x0:x1]
        if carve:
            np.minimum(sub, 255 - t, out=sub)
        else:
            np.maximum(sub, t, out=sub)

    def gouge(self, pts, width=5.0, tool="v", carve=True, block="key", smooth=True, clip=None):
        """Carve one tapered V/U gouge cut (carve=True cuts white line in black; carve=False draws dark line)."""
        self._draw_polys([self._gouge_poly(pts, width, tool=tool, smooth=smooth)], carve=carve, block=block, clip=clip)

    def hatch(self, region, angle=0.0, spacing=15.0, width=4.6, dash=(55, 190), gap=(12, 50),
              tool="v", carve=True, block="key", grad=None, bend=0.0):
        """Bold parallel woodcut gouge hatching inside `region` (phone-readable spacing & line weight!).
        `grad`: optional 'left'|'right'|'top'|'bottom' to fade stroke density smoothly across region.
        """
        if (not np.isfinite(spacing) or spacing <= 0
                or any(not isinstance(v, (list, tuple, np.ndarray)) or len(v) != 2
                       or not np.isfinite(v).all() or not 0 <= v[0] <= v[1] for v in (dash, gap))
                or dash[0] + gap[0] <= 0):
            raise ValueError("hatch 需正 spacing、非负递增 dash/gap 区间及正的最小推进量。")
        r = self.rng
        sl = mask_bbox(region, pad=2)
        if sl is None:
            return
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        th = np.deg2rad(angle)
        dv = np.array([np.cos(th), np.sin(th)], np.float32)
        nv = np.array([-dv[1], dv[0]], np.float32)
        c = np.array([(x0 + x1) * 0.5, (y0 + y1) * 0.5], np.float32)
        R = 0.5 * np.hypot(x1 - x0, y1 - y0) + 6.0
        polys = []
        for v in np.arange(-R, R, max(8.0, float(spacing))):
            v = v + r.uniform(-0.18, 0.18) * spacing
            u = -R - r.uniform(0, dash[1] * 0.6)
            while u < R:
                Ld = r.uniform(*dash)
                us = np.linspace(u, u + Ld, max(4, int(Ld / 14)))
                base = c + dv * us[:, None] + nv * v
                if bend:
                    off = bend * np.sin((us - u) / max(Ld, 1.0) * np.pi)
                    pts = base + nv * off[:, None]
                else:
                    pts = base
                mx, my = float(pts[len(pts) // 2, 0]), float(pts[len(pts) // 2, 1])
                if x0 - 40 <= mx <= x1 + 40 and y0 - 40 <= my <= y1 + 40:
                    dn = 1.0
                    if grad == "left":
                        dn = 1.0 - (mx - x0) / max(1.0, x1 - x0)
                    elif grad == "right":
                        dn = (mx - x0) / max(1.0, x1 - x0)
                    elif grad == "top":
                        dn = 1.0 - (my - y0) / max(1.0, y1 - y0)
                    elif grad == "bottom":
                        dn = (my - y0) / max(1.0, y1 - y0)
                    dn = float(np.clip(dn, 0.05, 1.0))
                    if r.random() < dn:
                        polys.append(self._gouge_poly(pts, width * (0.65 + 0.35 * dn), tool=tool, smooth=False))
                u += max(0.5, Ld + r.uniform(*gap))
        self._draw_polys(polys, carve=carve, block=block, clip=region)

    def flow(self, region, angle=15.0, n=70, length=(70, 240), width=(3.8, 6.5),
             wave=10.0, tool="v", carve=True, block="key"):
        """Expressive flowing gouge cuts (wind, rain, light beams, ripples)."""
        r = self.rng
        sl = mask_bbox(region, pad=2)
        if sl is None:
            return
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        polys = []
        for _ in range(int(n)):
            x, y = r.uniform(x0, x1), r.uniform(y0, y1)
            L = r.uniform(*length)
            a0 = np.deg2rad(angle + r.normal(0, 4.0))
            pts = curve((x, y), (x + np.cos(a0) * L, y + np.sin(a0) * L), r.uniform(-wave, wave), 10)
            polys.append(self._gouge_poly(pts, r.uniform(*width), tool=tool, smooth=False))
        self._draw_polys(polys, carve=carve, block=block, clip=region)

    # ------------------------------------------------------------ Figure System 2.0 + 2-bone IK arm!
    def mark_subject(self, mask, role="subject"):
        full = mask.to_full() if isinstance(mask, Region) else np.asarray(mask, np.float32)
        small = np.asarray(
            Image.fromarray((np.clip(full, 0, 1) * 255).astype(np.uint8)).resize((270, 160), Image.Resampling.BILINEAR),
            np.float32,
        ) / 255.0
        self._subjects.append((role, small))

    def person(self, feet, height, facing="right", lean=0.0, head_tilt=0.0,
               build="regular", garment="coat", hair="short", hat=None,
               coat_spot=None, head_light=True, halo_w=6.5, coat_flare=1.0, stride=0.18):
        """Woodcut figure with automatic carved white halo, crisp face profile & coat-fold gouge cuts!
        Args:
            coat_spot: None (black key ink coat) | 'spot' (terracotta) | 'spot2' (ochre/copper)
            head_light: True leaves warm paper face carved inside crisp ink hair/outline (ultra-readable!)
        """
        parts = build_person_parts(
            self.H, self.W, feet=feet, height=height, facing=facing, lean=lean, head_tilt=head_tilt,
            build=build, garment=garment, hair=hair, coat_flare=coat_flare, stride=stride, hat=hat,
        )
        m = parts["masks"]
        a = parts["anchors"]
        # Automatic carved white halo around full silhouette so dark-on-dark NEVER merges!
        if halo_w and halo_w > 0:
            self.halo(m["silhouette"], width=halo_w, carve=True, block="key")
            self.halo(m["head_full"], width=halo_w + 1.0, carve=True, block="key")
        self.ink(m["legs"])
        if coat_spot:
            self.carve(m["torso"], chatter=0.0)
            self.accent(m["torso"], color=coat_spot)
            # Crisp woodcut key outline + shadow fold lines on colored coat
            self.halo(m["torso"], width=3.2, carve=False, block="key")
            self.hatch(m["torso"] - m["lit_torso"], angle=-75 + a["torso_angle"], spacing=14, width=3.4, carve=False)
        else:
            self.ink(m["torso"])
            # Bold carved white woodcut highlight lines on lit side of dark coat
            self.hatch(m["lit_torso"], angle=-78 + a["torso_angle"], spacing=15, width=4.0, dash=(45, 110), gap=(12, 30), carve=True)
        if not m["accent"].empty:
            self.carve(m["accent"], chatter=0.0)
            if garment == "apron":
                self.halo(m["accent"], width=2.8, carve=False, block="key")
        # Crisp carved face + dark hair/hat (classic bold woodcut portrait readability!)
        if head_light:
            self.ink(m["neck"])
            self.carve(m["head"], chatter=0.0)
            self.halo(m["head"], width=3.2, carve=False, block="key")
            # Subtle woodcut jaw/back-of-head shadow cut
            self.hatch(m["head_shade"], angle=55, spacing=9, width=2.5, carve=False)
        else:
            self.ink(m["neck"])
            self.ink(m["head"])
        if not m["hair"].empty:
            self.ink(m["hair"])
        self.mark_subject(m["head_full"], role="person_head")
        self.mark_subject(m["silhouette"], role="person_body")
        res = dict(a)
        res["masks"] = m
        return res

    def arm(self, person_or_shoulder, target=None, elbow=None, hand=None, *,
            side="near", bend="auto", gesture="relaxed", w_shoulder=None, w_wrist=None,
            spot=None, halo_w=4.5, light_hand=True, max_reach=None):
        """Unified anatomical 2-bone IK woodcut arm; halo automatically avoids the torso mask."""
        geom = resolve_arm_geometry(person_or_shoulder, target=target, elbow=elbow, hand=hand,
                                    side=side, bend=bend, gesture=gesture,
                                    w_shoulder=w_shoulder, w_wrist=w_wrist, max_reach=max_reach)
        am = make_arm_masks(self.H, self.W, geom)
        person = geom.get("person")
        torso = (person.get("masks", {}) or {}).get("torso") if isinstance(person, dict) else None
        if halo_w:
            self.halo(am["full"], width=halo_w, carve=True, block="key", avoid=torso)
        if spot:
            self.carve(am["sleeve"], chatter=0.0)
            self.accent(am["sleeve"], color=spot)
            self.halo(am["sleeve"], width=2.8, carve=False, block="key", avoid=torso)
        else:
            self.ink(am["sleeve"])
        if light_hand:
            self.carve(am["hand"], chatter=0.0)
            self.halo(am["hand"], width=2.6, carve=False, block="key", avoid=torso)
        else:
            self.ink(am["hand"])
        return am

    # ------------------------------------------------------------ authentic linocut press pull
    def _tile_full(self, tile):
        ys = np.arange(self.H, dtype=np.int32) % 512
        xs = np.arange(self.W, dtype=np.int32) % 512
        return tile[np.ix_(ys, xs)]

    def _pull_block(self, blk_u8, offset, seed_off, is_key=True):
        m = blk_u8.astype(np.float32) / 255.0
        crumble = self._tile_full(self._crumble_tile)
        m = smoothstep(0.24, 0.76, _soft(m) + crumble * 0.08)
        if offset != (0, 0):
            m = _shift_arr(m, *offset)
        tooth = self._tile_full(self._tooth_tile)
        film = 1.0 + 0.065 * (noise2d(self.H, self.W, 240, 3, self.seed + seed_off) - 0.5) * 2.0
        press = 1.0 - 0.16 * smoothstep(0.58, 0.94, noise2d(self.H, self.W, 360, 2, self.seed + seed_off + 1))
        contact = film * press
        # Salty ink coverage inside big dark solids while edges stay crisp & squeezed solid!
        t = smoothstep(0.42, 0.68, contact * 0.72 + tooth * 0.36)
        edge = np.clip(m - blur(m, 1.8), 0.0, 1.0)
        cov = m * np.maximum(t, smoothstep(0.02, 0.25, edge))
        if is_key and self.chatter.any():
            ch = self.chatter.astype(np.float32) / 255.0
            cov = np.maximum(cov, ch * (1.0 - m) * t * 0.75)
        return np.clip(cov, 0.0, 1.0), m

    def composite(self):
        img = self.paper_rgb.copy()
        # Spot-color blocks printed first (slightly out of register), deep key block on top!
        for blk_u8, col, off, soff, is_key in (
            (self.spot2, self.spot2_color, self.spot2_offset, 201, False),
            (self.spot,  self.spot_color,  self.spot_offset,  101, False),
            (self.key,   self.key_color,   (0, 0),            301, True),
        ):
            if not blk_u8.any():
                continue
            cov, m = self._pull_block(blk_u8, off, soff, is_key=is_key)
            img *= (1.0 - cov[..., None] * (1.0 - col[None, None, :]))
            if is_key:
                # Subtle paper emboss around carved relief edges
                h = blur(1.0 - m, 1.3)
                gy, gx = np.gradient(h)
                sh = np.clip(-(gx * -0.6 + gy * -0.7) * 0.25, -0.028, 0.028)
                img *= (1.0 + sh)[..., None]
        return to_rgb_image(img)

    def save(self, path):
        im = self.composite()
        im.save(path)
        return im
