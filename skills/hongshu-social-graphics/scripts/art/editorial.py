"""editorial — Editorial 2.0 (vintage Risograph spot-ink illustration, Region low-memory, fixed alpha/glow).
Adapted from cloveric/claude-drawing-skill/lib/editorial.py (MIT, Copyright (c) 2026 cloveric, commit 6af36dc717b63d6ddafb54d2eaa120cacd99ab4d).
"""
import numpy as np
from PIL import Image, ImageDraw
from .core import (
    H_DEFAULT, W_DEFAULT, Region, blob_pts, blur, closed_spline, ellipse_region,
    fbm1d, hexc, make_journal_paper, mask_bbox, mask_crop, noise2d, polygon_region,
    rrect_region, spline, tube_pts, to_rgb_image,
)
from .lighting import (
    apply_cast_shadow, apply_contact_shadow, apply_light_cone,
    apply_light_pool, apply_reflection, apply_rim_light,
)
from .shapes import build_person_parts, make_arm_masks, resolve_arm_geometry, smart_separate_rim


class Editorial:
    def __init__(self, W=W_DEFAULT, H=H_DEFAULT, seed=0, stock="paper", misreg=4.0):
        self.W, self.H = int(W), int(H)
        self.rng = np.random.default_rng(seed)
        self.img = make_journal_paper(self.H, self.W, stock=stock, seed=202605)
        self.misreg = float(misreg)
        self.offsets = {}
        self._subjects = []

    def _seed(self):
        return int(self.rng.integers(1 << 30))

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

    def ellipse(self, cx, cy, rx, ry, rot=0.0):
        return ellipse_region(self.H, self.W, cx, cy, rx, ry, rot=rot)

    def rrect(self, x0, y0, x1, y1, r):
        return rrect_region(self.H, self.W, x0, y0, x1, y1, r)

    def blob(self, cx, cy, rx, ry, rough=0.07, rot=0.0):
        return self.poly(blob_pts(cx, cy, rx, ry, rough=rough, n=72, seed=self._seed(), rot=rot))

    def tube(self, pts, w0, w1=None):
        return self.poly(tube_pts(pts, w0, w1))

    # ------------------------------------------------------------ inks (fixed true alpha + grain separation!)
    def _ink_offset(self, ink):
        key = ink if isinstance(ink, str) else tuple(ink)
        if key not in self.offsets:
            if self.misreg <= 0:
                self.offsets[key] = (0, 0)
            else:
                a = self.rng.uniform(0, 2 * np.pi)
                self.offsets[key] = (int(round(np.cos(a) * self.misreg)), int(round(np.sin(a) * self.misreg)))
        return self.offsets[key]

    def _print_ink(self, mask, ink, mode="paint", alpha=None, density=None, grain=0.14, misreg=True, clip=None):
        """True separated opacity (`alpha`) & paper tooth (`grain`), fixing v1's 0.84 floor bug!
        Back-compat: if caller passes `density` without `alpha`, `density` directly scales effective opacity.
        """
        eff_alpha = 1.0 if alpha is None else float(alpha)
        if density is not None:
            eff_alpha *= float(np.clip(density, 0.0, 1.0))
        eff_alpha = float(np.clip(eff_alpha, 0.0, 1.0))
        if eff_alpha <= 1e-4:
            return
        dx, dy = self._ink_offset(ink) if misreg else (0, 0)
        sl = mask_bbox(mask, pad=max(abs(dx), abs(dy)) + 6)
        if sl is None:
            return
        sy, sx = sl
        bh, bw = sy.stop - sy.start, sx.stop - sx.start
        m = mask_crop(mask, sl)
        if dx or dy:
            shifted = np.zeros_like(m)
            ys_dst = slice(max(dy, 0), bh + min(dy, 0))
            ys_src = slice(max(-dy, 0), bh + min(-dy, 0))
            xs_dst = slice(max(dx, 0), bw + min(dx, 0))
            xs_src = slice(max(-dx, 0), bw + min(-dx, 0))
            shifted[ys_dst, xs_dst] = m[ys_src, xs_src]
            m = shifted
        if clip is not None:
            m = m * mask_crop(clip, sl)
        col = hexc(ink)[None, None, :]
        # Subtle uneven Riso ink density + clean fine grain (NEVER clamps eff_alpha!)
        uneven = 1.0 - 0.07 * noise2d(bh, bw, min(140, max(18, min(bh, bw) * 0.45)), 3, self._seed())
        g_tex = 1.0 - grain * (0.35 + 0.65 * self.rng.random((bh, bw)).astype(np.float32))
        dots = np.clip(blur(np.clip(m, 0.0, 1.0), 0.45) * uneven * g_tex * eff_alpha, 0.0, 1.0)
        C = self.img[sl]
        if mode == "overprint":
            self.img[sl] = C * (1.0 - dots[..., None] * (1.0 - col))
        elif mode == "screen":
            self.img[sl] = np.clip(1.0 - (1.0 - C) * (1.0 - dots[..., None] * col), 0.0, 1.0)
        else:
            self.img[sl] = C * (1.0 - dots[..., None]) + col * dots[..., None]

    def paint(self, mask, ink, alpha=0.96, density=None, grain=0.12, misreg=True, clip=None):
        """Opaque matte spot ink (cleanly covers dark backgrounds)."""
        self._print_ink(mask, ink, mode="paint", alpha=alpha, density=density, grain=grain, misreg=misreg, clip=clip)

    def overprint(self, mask, ink, alpha=0.88, density=None, grain=0.14, misreg=True, clip=None):
        """Translucent multiply spot ink (true transparency down to 0.05 for soft shadows & washes!)."""
        self._print_ink(mask, ink, mode="overprint", alpha=alpha, density=density, grain=grain, misreg=misreg, clip=clip)

    def glow(self, mask, ink="cream", alpha=0.38, grain=0.06, misreg=False, clip=None):
        """Warm screen-blend illumination (brightens surfaces underneath for window shafts & lamp pools!)."""
        self._print_ink(mask, ink, mode="screen", alpha=alpha, grain=grain, misreg=misreg, clip=clip)

    fill = overprint

    def halftone(self, mask, ink, cell=12, angle=35.0, amount=0.60, alpha=0.92, grad=None, mode="overprint"):
        """Risograph halftone dots (angle in degrees, optional grad='left'|'right'|'top'|'bottom'|'tl'|'br')."""
        sl = mask_bbox(mask, pad=6)
        if sl is None:
            return
        sy, sx = sl
        bh, bw = sy.stop - sy.start, sx.stop - sx.start
        Y, X = np.mgrid[sy.start:sy.stop, sx.start:sx.stop].astype(np.float32)
        m = mask_crop(mask, sl)
        if grad:
            gx = (X - sx.start) / max(1.0, bw - 1.0)
            gy = (Y - sy.start) / max(1.0, bh - 1.0)
            gmap = {
                "left": 1.0 - gx, "right": gx, "top": 1.0 - gy, "bottom": gy,
                "tl": 1.0 - 0.5 * (gx + gy), "br": 0.5 * (gx + gy),
            }.get(grad, 1.0)
            m = m * np.clip(gmap, 0.0, 1.0)
        rad_a = np.deg2rad(angle)
        c, s = np.cos(rad_a), np.sin(rad_a)
        u = (X * c + Y * s) / cell
        v = (-X * s + Y * c) / cell
        d = np.hypot(u - np.round(u), v - np.round(v))
        rad = np.sqrt(np.clip(m * amount, 0.0, 1.0)) * 0.62
        dots_reg = Region(sx.start, sy.start, np.clip((rad - d) * cell / 1.2, 0.0, 1.0), self.W, self.H)
        self._print_ink(dots_reg, ink, mode=mode, alpha=alpha, grain=0.08, misreg=True)

    def line(self, pts, ink="ink", width=5.0, wobble=2.0, closed=False, smooth=False, breaks=0.0, alpha=0.95):
        P = np.asarray(pts, np.float32)
        if len(P) < 2:
            return
        if smooth and len(P) > 2:
            P = closed_spline(P, 8) if closed else spline(P, 10)
        if closed:
            P = np.vstack([P, P[:1]])
        n = len(P)
        wob = np.stack([
            fbm1d(n, max(3, n / 6), 3, self._seed()),
            fbm1d(n, max(3, n / 6), 3, self._seed()),
        ], 1) * wobble
        if closed:
            wob[-1] = wob[0]
        P = P + wob
        pad = int(width * 2 + wobble * 2 + 8)
        x0 = max(0, int(np.floor(P[:, 0].min())) - pad)
        y0 = max(0, int(np.floor(P[:, 1].min())) - pad)
        x1 = min(self.W, int(np.ceil(P[:, 0].max())) + pad)
        y1 = min(self.H, int(np.ceil(P[:, 1].max())) + pad)
        if x1 <= x0 or y1 <= y0:
            return
        bw, bh = x1 - x0, y1 - y0
        im = Image.new("L", (bw * 2, bh * 2), 0)
        d = ImageDraw.Draw(im)
        wv = width * (0.78 + 0.44 * (fbm1d(n, max(3, n / 4), 2, self._seed()) + 1.0) * 0.5)
        for i in range(n - 1):
            if breaks and self.rng.random() < breaks:
                continue
            ax, ay = (P[i, 0] - x0) * 2, (P[i, 1] - y0) * 2
            bx, by = (P[i + 1, 0] - x0) * 2, (P[i + 1, 1] - y0) * 2
            w2 = max(2, int(round(wv[i] * 2)))
            d.line([(ax, ay), (bx, by)], fill=255, width=w2)
            r = wv[i]
            d.ellipse((bx - r, by - r, bx + r, by + r), fill=255)
        reg = Region(x0, y0, np.asarray(im.resize((bw, bh), Image.Resampling.LANCZOS), np.float32) / 255.0, self.W, self.H)
        self.paint(reg, ink, alpha=alpha, grain=0.08, misreg=False)

    # ------------------------------------------------------------ shared lighting
    def light_pool(self, cx, cy, rx, ry, color="cream", strength=0.40, angle=0.0):
        apply_light_pool(self.img, cx, cy, rx, ry, color=color, strength=strength, angle=angle)

    def light_cone(self, pts, color="cream", strength=0.36, feather=22.0):
        apply_light_cone(self.img, pts, color=color, strength=strength, feather=feather)

    def contact_shadow(self, cx, cy, rx, ry, color="ink", alpha=0.46, angle=0.0):
        apply_contact_shadow(self.img, cx, cy, rx, ry, color=color, alpha=alpha, angle=angle)

    def cast_shadow(self, mask, ground_y=None, dx=130.0, dy=26.0, squash=0.28, color="ink", alpha=0.32, soft=12.0):
        apply_cast_shadow(self.img, mask, ground_y=ground_y, dx=dx, dy=dy, squash=squash, color=color, alpha=alpha, soft=soft)

    def rim_light(self, mask, light_from="left", color="cream", width=6.5, strength=0.60):
        apply_rim_light(self.img, mask, light_from=light_from, color=color, width=width, strength=strength)

    def reflection(self, y_water, height=320, strength=0.42, breakup=0.55, tint=None):
        apply_reflection(self.img, y_water, height=height, strength=strength, breakup=breakup, tint=tint, seed=self._seed())

    # ------------------------------------------------------------ Figure System 2.0 & separation
    def mark_subject(self, mask, role="subject"):
        full = mask.to_full() if isinstance(mask, Region) else np.asarray(mask, np.float32)
        small = np.asarray(
            Image.fromarray((np.clip(full, 0, 1) * 255).astype(np.uint8)).resize((270, 160), Image.Resampling.BILINEAR),
            np.float32,
        ) / 255.0
        self._subjects.append((role, small))

    def separate(self, mask, tone="paper", width=4.5, contrast_thresh=0.14):
        smart_separate_rim(self.img, mask, tone=tone, width=width, contrast_thresh=contrast_thresh)

    def person(self, feet, height, facing="right", lean=0.0, head_tilt=0.0,
               build="regular", garment="coat", hair="short", hat=None,
               coat="ink", lit_coat=None, accent_color="cream",
               head_color="apricot", head_shade="sand", hair_color="ink", hat_color=None,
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
        self.contact_shadow(feet[0], feet[1] + 4, height * 0.19, height * 0.032, alpha=0.42)
        self.paint(m["legs"], "ink", alpha=0.95, grain=0.10)
        self.paint(m["neck"], head_shade if head_color != "ink" else "ink", alpha=0.95, grain=0.10, misreg=False)
        self.paint(m["torso"], coat, alpha=0.96, grain=0.14)
        if lit_coat:
            self.paint(m["lit_torso"], lit_coat, alpha=0.82, grain=0.16, clip=m["torso"])
        if not m["accent"].empty:
            self.paint(m["accent"], accent_color, alpha=0.92, grain=0.10, misreg=False)
        self.paint(m["head"], head_color, alpha=0.97, grain=0.10, misreg=False)
        if head_color != "ink" and head_shade:
            self.overprint(m["head_shade"], head_shade, alpha=0.52, grain=0.10, misreg=False)
        if not m["hair"].empty:
            hc = "mist" if hair == "grey" else hair_color
            self.paint(m["hair"], hc, alpha=0.96, grain=0.12, misreg=False)
        if auto_separate:
            self.separate(m["head_full"], tone="paper", width=4.5, contrast_thresh=0.13)
            self.separate(m["silhouette"], tone="paper", width=3.5, contrast_thresh=0.11)
        self.mark_subject(m["head_full"], role="person_head")
        self.mark_subject(m["silhouette"], role="person_body")
        res = dict(parts["anchors"])
        res["masks"] = m
        return res

    def arm(self, person_or_shoulder, target=None, elbow=None, hand=None, *,
            side="near", bend="auto", gesture="relaxed", w_shoulder=None, w_wrist=None,
            sleeve_color="ink", hand_color="apricot", auto_separate=False, max_reach=None):
        geom = resolve_arm_geometry(person_or_shoulder, target=target, elbow=elbow, hand=hand,
                                    side=side, bend=bend, gesture=gesture,
                                    w_shoulder=w_shoulder, w_wrist=w_wrist, max_reach=max_reach)
        am = make_arm_masks(self.H, self.W, geom)
        self.paint(am["sleeve"], sleeve_color, alpha=0.96, grain=0.12, misreg=False)
        self.paint(am["hand"], hand_color, alpha=0.96, grain=0.10, misreg=False)
        if auto_separate:
            self.separate(am["full"], tone="paper", width=3.5, contrast_thresh=0.12)
        return am

    def composite(self):
        return to_rgb_image(self.img)

    def save(self, path):
        im = self.composite()
        im.save(path)
        return im
