"""watercolor — transparent watercolour on warm cold-press rice paper (numpy + Pillow, Region low-memory).
Adapted from cloveric/claude-drawing-skill/lib/watercolor.py (MIT, Copyright (c) 2026 cloveric, commit 6af36dc717b63d6ddafb54d2eaa120cacd99ab4d).

Key adaptations for hongshu-social-graphics:
- Native 2160x1280 canvas harmonized with warm vintage journal rice paper (#F6EFE7).
- Tight bbox-scoped Region masks & glazing (10x lower memory, ~2-4s render).
- Transparent wet-edge glazing, cold-press granulation, cauliflower back-run blooms, lift, splatter,
  water reflections, Figure System 2.0, and unified lighting layer.
"""
import numpy as np
from PIL import Image, ImageDraw
from .core import (
    H_DEFAULT, W_DEFAULT, Region, blob_pts, blur, bristle_stroke_region, closed_spline,
    ellipse_region, hexc, mask_bbox, mask_crop, noise2d, polygon_region, region_union,
    smoothstep, spline, tube_pts, to_rgb_image,
)
from .lighting import (
    apply_cast_shadow, apply_contact_shadow, apply_light_cone,
    apply_light_pool, apply_reflection, apply_rim_light,
)
from .shapes import build_person_parts, make_arm_masks, resolve_arm_geometry, smart_separate_rim


class Watercolor:
    def __init__(self, W=W_DEFAULT, H=H_DEFAULT, seed=0, stock="paper"):
        self.W, self.H = int(W), int(H)
        self.rng = np.random.default_rng(seed)
        # Cold-press paper tooth (compact 512x512 periodic tile -> only ~1 MiB instead of 10.5 MiB!)
        t = (0.55 * noise2d(512, 512, 3.0, 2, seed + 11)
             + 0.30 * noise2d(512, 512, 12.0, 3, seed + 12)
             + 0.15 * noise2d(512, 512, 56.0, 3, seed + 13))
        self._tooth_tile = t.astype(np.float32)
        base_val = hexc(stock)
        t_full = self._tooth_crop((slice(0, self.H), slice(0, self.W)))
        gy, gx = np.gradient(blur(t_full, 1.0))
        shade = np.clip(gx + gy, -0.35, 0.35)
        del gy, gx, t_full
        mottle = noise2d(self.H, self.W, 280, 3, seed + 14) - 0.5
        self.base = np.empty((self.H, self.W, 3), np.float32)
        for y0 in range(0, self.H, 128):
            y1 = min(self.H, y0 + 128)
            chunk = self.base[y0:y1]
            chunk[...] = base_val
            fac = mottle[y0:y1] * 0.024
            fac += 1.0
            chunk *= fac[..., None]
            fac = shade[y0:y1] * (-0.18)
            fac += 1.0
            chunk *= fac[..., None]
            np.clip(chunk, 0.0, 1.0, out=chunk)
        del shade, mottle
        self.img = self.base.copy()
        self._subjects = []

    def _seed(self):
        return int(self.rng.integers(1 << 30))

    def _tooth_crop(self, sl):
        sy, sx = sl
        ys = np.arange(sy.start, sy.stop, dtype=np.int32) % 512
        xs = np.arange(sx.start, sx.stop, dtype=np.int32) % 512
        return self._tooth_tile[np.ix_(ys, xs)]

    # ------------------------------------------------------------ watercolour masks (all Region)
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

    def ellipse(self, cx, cy, rx, ry, rot=0.0):
        return ellipse_region(self.H, self.W, cx, cy, rx, ry, rot=rot)

    def soften(self, mask, soft=2.5, ragged=0.18, seed=None):
        """Give any Region a wet-edge / wet-in-wet ragged watercolour border."""
        if soft <= 0.3:
            return mask if isinstance(mask, Region) else Region.from_array(mask)
        sl = mask_bbox(mask, pad=int(soft * 3) + 6)
        if sl is None:
            return Region.empty_like(self.W, self.H)
        m = blur(mask_crop(mask, sl), soft)
        bh, bw = m.shape
        n = noise2d(bh, bw, max(6.0, soft * 3.0), 3, seed if seed is not None else self._seed())
        out = smoothstep(0.25, 0.75, m + (n - 0.5) * ragged)
        return Region(sl[1].start, sl[0].start, out, self.W, self.H)

    def shape(self, pts, soft=2.5, ragged=0.18, smooth=False, seed=None):
        """Closed polygon -> soft, organic watercolour mask (soft 1-4 crisp wet edge; 12-35 wet-in-wet)."""
        return self.soften(self.poly(pts, smooth=smooth), soft=soft, ragged=ragged, seed=seed)

    def blobs(self, items, rough=0.24, soft=3.5, ragged=0.30):
        """Union of organic blobs [(cx, cy, rx, ry), ...] -> one soft watercolour cluster (foliage, clouds, mist)."""
        regs = [polygon_region(self.H, self.W, blob_pts(cx, cy, rx, ry, rough=rough, n=64, seed=self._seed()))
                for (cx, cy, rx, ry) in items]
        return self.soften(region_union(regs, self.W, self.H), soft=soft, ragged=ragged)

    def band(self, pts, width, soft=2.0):
        """Soft brushed band along polyline `pts` -> compact Region."""
        P = np.asarray(pts, np.float32)
        if len(P) < 2:
            return Region.empty_like(self.W, self.H)
        pad = int(width + soft * 3 + 8)
        x0 = max(0, int(np.floor(P[:, 0].min())) - pad)
        y0 = max(0, int(np.floor(P[:, 1].min())) - pad)
        x1 = min(self.W, int(np.ceil(P[:, 0].max())) + pad)
        y1 = min(self.H, int(np.ceil(P[:, 1].max())) + pad)
        if x1 <= x0 or y1 <= y0:
            return Region.empty_like(self.W, self.H)
        im = Image.new("L", (x1 - x0, y1 - y0), 0)
        ImageDraw.Draw(im).line([(float(x - x0), float(y - y0)) for x, y in P], fill=255, width=max(1, int(width)), joint="curve")
        m = blur(np.asarray(im, np.float32) / 255.0, soft)
        return Region(x0, y0, m, self.W, self.H)

    # ------------------------------------------------------------ watercolour washes & brushes
    def gradient_wash(self, y0, y1, top, bottom, strength=0.65, soft_bottom=60, gran=0.25):
        """Wet-in-wet vertical sky / wall wash blending `top` -> `bottom` colour cleanly."""
        ya = max(0, int(y0))
        yb = min(self.H, int(y1 + soft_bottom))
        if yb <= ya:
            return
        sl = (slice(ya, yb), slice(0, self.W))
        bh = yb - ya
        yy = np.arange(ya, yb, dtype=np.float32)[:, None]
        t = np.clip((yy - y0) / max(1.0, float(y1 - y0)), 0.0, 1.0)
        t = np.clip(t + (noise2d(bh, self.W, 240, 3, self._seed()) - 0.5) * 0.22, 0.0, 1.0)
        mask = np.clip((y1 + soft_bottom - yy) / max(1.0, 2.0 * soft_bottom), 0.0, 1.0)
        c_top, c_bot = hexc(top), hexc(bottom)
        col = c_top[None, None, :] * (1.0 - t[..., None]) + c_bot[None, None, :] * t[..., None]
        tooth = self._tooth_crop(sl)
        d = mask * strength * (0.86 + 0.14 * noise2d(bh, self.W, 130, 3, self._seed())) * (1.0 + gran * (tooth - 0.5) * 1.8)
        d = np.clip(d, 0.0, 1.15)
        self.img[sl] *= (1.0 - d[..., None] * (1.0 - col))

    def glaze(self, mask, color, strength=0.78, edge=0.55, gran=0.32, bloom=0, variation=0.24, seed=None):
        """Transparent subtractive watercolour glaze with wet-edge pooling, granulation & blooms (bbox-scoped!)."""
        sl = mask_bbox(mask, pad=10)
        if sl is None:
            return
        seed = seed if seed is not None else self._seed()
        m = mask_crop(mask, sl)
        bh, bw = m.shape
        col = hexc(color)[None, None, :]
        d = m * (1.0 - variation + variation * noise2d(bh, bw, min(95, max(16, min(bh, bw) * 0.45)), 3, seed))
        ring = np.clip(m - blur(m, 5.0), 0.0, None)
        d = d + edge * 2.1 * ring * (m > 0.2)
        tooth = self._tooth_crop(sl)
        d = d * (1.0 + gran * (tooth - 0.5) * 2.0)
        if bloom > 0:
            ys, xs = np.nonzero(m > 0.6)
            if len(xs) > 0:
                YY, XX = np.mgrid[0:bh, 0:bw].astype(np.float32)
                nz_b = noise2d(bh, bw, 22, 2, seed + 7)
                for _ in range(int(bloom)):
                    k = int(self.rng.integers(len(xs)))
                    cx, cy = float(xs[k]), float(ys[k])
                    r0 = float(self.rng.uniform(28, 76))
                    dist = np.hypot(XX - cx, YY - cy) / (r0 * (0.8 + 0.4 * nz_b))
                    inner = np.clip(1.0 - dist, 0.0, 1.0)
                    rim = np.exp(-((dist - 1.0) / 0.09) ** 2)
                    d = d * (1.0 - 0.50 * inner * m) + 0.32 * rim * m
        d = np.clip(d * float(strength), 0.0, 1.25)
        self.img[sl] = np.clip(self.img[sl] * (1.0 - d[..., None] * (1.0 - col)), 0.0, 1.0)

    def paint_opaque(self, mask, color, alpha=0.92):
        """Opaque gouache accent on watercolour paper (for tiny bright focal highlights over dark washes)."""
        sl = mask_bbox(mask, pad=4)
        if sl is None:
            return
        m = np.clip(mask_crop(mask, sl) * float(alpha), 0.0, 1.0)
        col = hexc(color)[None, None, :]
        self.img[sl] = self.img[sl] * (1.0 - m[..., None]) + col * m[..., None]

    def lift(self, mask, amount=0.60):
        """Lift wet pigment back toward warm cream paper (highlights, rain streaks, light beams, ripples!)."""
        sl = mask_bbox(mask, pad=4)
        if sl is None:
            return
        a = np.clip(mask_crop(mask, sl) * float(amount), 0.0, 1.0)[..., None]
        self.img[sl] = self.img[sl] + (self.base[sl] - self.img[sl]) * a

    def stroke(self, pts, width, color, strength=0.82, dry=0.28, taper=(0.16, 0.35), jitter=0.40):
        """Bristle brush watercolour stroke (flying-white dry texture from `dry` + paper tooth)."""
        reg = bristle_stroke_region(self.H, self.W, pts, width, ink=1.0, dry=dry, taper=taper, jitter=jitter, seed=self._seed())
        sl = reg.bbox(pad=2)
        if sl is None:
            return
        m = reg.crop(sl)
        tooth = self._tooth_crop(sl)
        d = np.clip(m * float(strength) * (1.0 + 0.45 * (tooth - 0.5)), 0.0, 1.0)
        col = hexc(color)[None, None, :]
        self.img[sl] = np.clip(self.img[sl] * (1.0 - d[..., None] * (1.0 - col)), 0.0, 1.0)

    def line(self, pts, width=2.4, color="ink", strength=0.62, smooth=False):
        """Delicate line-and-wash ink definition line."""
        P = spline(pts, 10) if smooth and len(pts) > 2 else pts
        self.stroke(P, width, color, strength=strength, dry=0.14, taper=(0.08, 0.16), jitter=0.22)

    def splatter(self, color, n=30, box=None, size=(2.0, 6.5), strength=0.62):
        x0, y0, x1, y1 = box or (0, 0, self.W, self.H)
        col = hexc(color)[None, None, :]
        for _ in range(int(n)):
            cx = float(self.rng.uniform(x0, x1))
            cy = float(self.rng.uniform(y0, y1))
            r = float(self.rng.uniform(*size))
            reg = ellipse_region(self.H, self.W, cx, cy, r, r)
            sl = reg.bbox(pad=1)
            if sl is None:
                continue
            d = np.clip(reg.crop(sl) * float(strength), 0.0, 1.0)
            self.img[sl] = np.clip(self.img[sl] * (1.0 - d[..., None] * (1.0 - col)), 0.0, 1.0)

    # ------------------------------------------------------------ shared lighting & reflection
    def light_pool(self, cx, cy, rx, ry, color="cream", strength=0.45, angle=0.0):
        apply_light_pool(self.img, cx, cy, rx, ry, color=color, strength=strength, angle=angle)

    def light_cone(self, pts, color="cream", strength=0.40, feather=26.0):
        apply_light_cone(self.img, pts, color=color, strength=strength, feather=feather)

    def contact_shadow(self, cx, cy, rx, ry, color="ink", alpha=0.44, angle=0.0):
        apply_contact_shadow(self.img, cx, cy, rx, ry, color=color, alpha=alpha, angle=angle)

    def cast_shadow(self, mask, ground_y=None, dx=130.0, dy=26.0, squash=0.28, color="ink", alpha=0.30, soft=14.0):
        apply_cast_shadow(self.img, mask, ground_y=ground_y, dx=dx, dy=dy, squash=squash, color=color, alpha=alpha, soft=soft)

    def rim_light(self, mask, light_from="left", color="cream", width=6.5, strength=0.60):
        apply_rim_light(self.img, mask, light_from=light_from, color=color, width=width, strength=strength)

    def reflection(self, y_water, height=340, strength=0.48, breakup=0.52, tint=None):
        """Reflect already-painted scene above `y_water` into rain puddles or lake water below!"""
        apply_reflection(self.img, y_water, height=height, strength=strength, breakup=breakup, tint=tint, seed=self._seed())

    # ------------------------------------------------------------ Figure System 2.0 (watercolour line-and-wash)
    def mark_subject(self, mask, role="subject"):
        full = mask.to_full() if isinstance(mask, Region) else np.asarray(mask, np.float32)
        small = np.asarray(
            Image.fromarray((np.clip(full, 0, 1) * 255).astype(np.uint8)).resize((270, 160), Image.Resampling.BILINEAR),
            np.float32,
        ) / 255.0
        self._subjects.append((role, small))

    def separate(self, mask, tone="paper", width=4.5, contrast_thresh=0.13):
        smart_separate_rim(self.img, mask, tone=tone, width=width, contrast_thresh=contrast_thresh)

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
        if cast_shadow:
            self.cast_shadow(m["silhouette"], ground_y=feet[1])
        self.contact_shadow(feet[0], feet[1] + 4, height * 0.19, height * 0.032, alpha=0.38)
        # First lift paper cleanly under figure so transparent watercolour washes stay luminous & never muddy!
        self.lift(m["silhouette"], amount=0.82)
        self.glaze(self.soften(m["legs"], soft=1.4, ragged=0.10), "ink", strength=0.88, edge=0.45, gran=0.25)
        self.glaze(self.soften(m["neck"], soft=1.2, ragged=0.08), head_shade if head_color != "ink" else "ink", strength=0.72, edge=0.3)
        self.glaze(self.soften(m["torso"], soft=1.8, ragged=0.14), coat, strength=0.86, edge=0.55, gran=0.35, bloom=1)
        if lit_coat:
            self.lift(m["lit_torso"], amount=0.30)
            self.glaze(self.soften(m["lit_torso"], soft=2.0, ragged=0.14), lit_coat, strength=0.62, edge=0.35, gran=0.25)
        if not m["accent"].empty:
            self.lift(m["accent"], amount=0.75)
            self.glaze(self.soften(m["accent"], soft=1.4, ragged=0.10), accent_color, strength=0.65, edge=0.35)
        self.glaze(self.soften(m["head"], soft=1.4, ragged=0.08), head_color, strength=0.75, edge=0.40, gran=0.20)
        if head_color != "ink" and head_shade:
            self.glaze(self.soften(m["head_shade"], soft=1.6, ragged=0.10), head_shade, strength=0.48, edge=0.25)
        if not m["hair"].empty:
            hc = "mist" if hair == "grey" else hair_color
            self.glaze(self.soften(m["hair"], soft=1.4, ragged=0.12), hc, strength=0.90, edge=0.50, gran=0.28)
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
        self.lift(am["full"], amount=0.75)
        self.glaze(self.soften(am["sleeve"], soft=1.4, ragged=0.12), sleeve_color,
                   strength=0.86, edge=0.50, gran=0.28)
        self.glaze(self.soften(am["hand"], soft=1.2, ragged=0.08), hand_color,
                   strength=0.76, edge=0.35, gran=0.20)
        if auto_separate:
            self.separate(am["full"], tone="paper", width=3.5, contrast_thresh=0.11)
        return am

    def composite(self):
        return to_rgb_image(self.img)

    def save(self, path):
        im = self.composite()
        im.save(path)
        return im
