"""lighting — shared editorial light, shadow, rim-light, and water/wet-pavement reflection engine.
Used identically across Editorial 2.0, Drybrush 2.0, and Watercolor 1.0 to create real atmosphere & depth.
Adapted from cloveric/claude-drawing-skill (MIT, Copyright (c) 2026 cloveric, commit 6af36dc717b63d6ddafb54d2eaa120cacd99ab4d).
"""
import numpy as np
from PIL import Image
from .core import blur, hexc, mask_bbox, mask_crop, noise2d, smoothstep


def apply_light_pool(img, cx, cy, rx, ry, color="cream", strength=0.42, angle=0.0, falloff=1.8):
    """Soft directional warm lamp / window light pool that truly illuminates surfaces underneath (screen lift)."""
    H, W = img.shape[:2]
    R = max(rx, ry) * 1.15 + 4
    x0, y0 = max(0, int(np.floor(cx - R))), max(0, int(np.floor(cy - R)))
    x1, y1 = min(W, int(np.ceil(cx + R)) + 1), min(H, int(np.ceil(cy + R)) + 1)
    if x1 <= x0 or y1 <= y0:
        return img
    Y, X = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    X, Y = X - cx, Y - cy
    if angle:
        a = np.deg2rad(angle)
        c, s = np.cos(a), np.sin(a)
        X, Y = X * c + Y * s, -X * s + Y * c
    r = np.sqrt((X / max(rx, 1.0)) ** 2 + (Y / max(ry, 1.0)) ** 2)
    w = (np.clip(1.0 - r, 0.0, 1.0) ** falloff) * float(strength)
    col = hexc(color)[None, None, :]
    crop = img[y0:y1, x0:x1]
    # Soft screen illumination: brightens shadows warmly without clipping flat white
    lit = 1.0 - (1.0 - crop) * (1.0 - w[..., None] * col)
    img[y0:y1, x0:x1] = np.clip(lit, 0.0, 1.0)
    return img


def apply_light_cone(img, pts, color="cream", strength=0.38, feather=22.0):
    """Soft feathered light beam (hanging lamp cone or window shaft) using screen illumination."""
    from .core import polygon_region
    H, W = img.shape[:2]
    reg = polygon_region(H, W, pts, ss=2)
    sl = reg.bbox(pad=int(feather * 2.5) + 4)
    if sl is None:
        return img
    m = blur(reg.crop(sl), feather)
    # Gently fade toward bottom of cone
    sy, sx = sl
    gy = np.linspace(1.0, 0.35, sy.stop - sy.start, dtype=np.float32)[:, None]
    w = np.clip(m * gy * float(strength), 0.0, 0.92)
    col = hexc(color)[None, None, :]
    crop = img[sl]
    img[sl] = np.clip(1.0 - (1.0 - crop) * (1.0 - w[..., None] * col), 0.0, 1.0)
    return img


def apply_contact_shadow(img, cx, cy, rx, ry, color="ink", alpha=0.48, angle=0.0):
    """Grounded dark contact shadow right under feet, objects, counters, or bags."""
    H, W = img.shape[:2]
    R = max(rx, ry) * 1.4 + 8
    x0, y0 = max(0, int(np.floor(cx - R))), max(0, int(np.floor(cy - R)))
    x1, y1 = min(W, int(np.ceil(cx + R)) + 1), min(H, int(np.ceil(cy + R)) + 1)
    if x1 <= x0 or y1 <= y0:
        return img
    Y, X = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    X, Y = X - cx, Y - cy
    if angle:
        a = np.deg2rad(angle)
        c, s = np.cos(a), np.sin(a)
        X, Y = X * c + Y * s, -X * s + Y * c
    r = np.sqrt((X / max(rx, 1.0)) ** 2 + (Y / max(ry, 1.0)) ** 2)
    # Crisp darker core + soft outer penumbra
    core = smoothstep(0.95, 0.15, r) * 0.75 + smoothstep(1.25, 0.55, r) * 0.25
    a_m = np.clip(core * float(alpha), 0.0, 0.95)
    col = hexc(color)[None, None, :]
    crop = img[y0:y1, x0:x1]
    img[y0:y1, x0:x1] = crop * (1.0 - a_m[..., None] * (1.0 - col))
    return img


def apply_cast_shadow(img, mask, ground_y=None, dx=130.0, dy=28.0, squash=0.28,
                      color="ink", alpha=0.34, soft=12.0):
    """Project a directional cast shadow of `mask` onto the ground plane (multiplicative, realistic)."""
    H, W = img.shape[:2]
    sl = mask_bbox(mask, pad=2)
    if sl is None:
        return img
    sy, sx = sl
    m = mask_crop(mask, sl)
    gy = float(ground_y) if ground_y is not None else float(sy.stop)
    sh_h = max(8, int(round((sy.stop - sy.start) * squash)))
    # Squash mask vertically, then shear horizontally by dx across height
    m_sq = np.asarray(
        Image.fromarray((np.clip(m, 0, 1) * 255).astype(np.uint8)).resize((sx.stop - sx.start, sh_h), Image.Resampling.BILINEAR),
        np.float32,
    ) / 255.0
    # Flip vertically so top of silhouette stretches furthest along (dx, dy)
    m_flip = m_sq[::-1, :]
    pad_x = int(abs(dx)) + int(soft * 2.5) + 8
    pad_y = int(abs(dy)) + int(soft * 2.5) + 8
    bw = m_flip.shape[1] + pad_x * 2
    bh = sh_h + pad_y * 2
    buf = np.zeros((bh, bw), np.float32)
    for row in range(sh_h):
        frac = row / max(1, sh_h - 1)  # 0 at ground contact, 1 at far tip
        ox = int(round(pad_x + dx * frac))
        oy = int(round(pad_y + row + dy * frac))
        if 0 <= oy < bh:
            x_end = min(bw, ox + m_flip.shape[1])
            x_start = max(0, ox)
            if x_end > x_start:
                buf[oy, x_start:x_end] = np.maximum(
                    buf[oy, x_start:x_end],
                    m_flip[row, x_start - ox:x_end - ox] * (1.0 - 0.45 * frac),
                )
    buf = blur(buf, soft)
    # Place on canvas with row=0 anchored at gy
    dst_y0 = int(round(gy)) - pad_y
    dst_x0 = sx.start - pad_x
    iy0, iy1 = max(0, dst_y0), min(H, dst_y0 + bh)
    ix0, ix1 = max(0, dst_x0), min(W, dst_x0 + bw)
    if iy1 <= iy0 or ix1 <= ix0:
        return img
    sh_c = buf[iy0 - dst_y0:iy1 - dst_y0, ix0 - dst_x0:ix1 - dst_x0]
    a_m = np.clip(sh_c * float(alpha), 0.0, 0.90)
    col = hexc(color)[None, None, :]
    crop = img[iy0:iy1, ix0:ix1]
    img[iy0:iy1, ix0:ix1] = crop * (1.0 - a_m[..., None] * (1.0 - col))
    return img


def apply_rim_light(img, mask, light_from="left", color="cream", width=7.0, strength=0.62):
    """Directional sunlit/lamplit rim highlight along the light-facing inner edge of `mask`."""
    H, W = img.shape[:2]
    sl = mask_bbox(mask, pad=int(width * 2) + 6)
    if sl is None:
        return img
    m = mask_crop(mask, sl)
    dirs = {
        "left": (1, 0), "right": (-1, 0), "top": (0, 1),
        "tl": (1, 1), "tr": (-1, 1),
    }
    dx, dy = dirs.get(light_from, (1, 1))
    s_px = max(2, int(round(width)))
    shifted = np.zeros_like(m)
    bh, bw = m.shape
    dy_s, dx_s = dy * s_px, dx * s_px
    shifted[max(dy_s, 0):bh + min(dy_s, 0), max(dx_s, 0):bw + min(dx_s, 0)] = \
        m[max(-dy_s, 0):bh + min(-dy_s, 0), max(-dx_s, 0):bw + min(-dx_s, 0)]
    edge = np.clip(m - shifted, 0.0, 1.0)
    edge = blur(edge, max(1.0, width * 0.25)) * m
    a_m = np.clip(edge * float(strength), 0.0, 0.95)
    col = hexc(color)[None, None, :]
    crop = img[sl]
    img[sl] = np.clip(crop * (1.0 - a_m[..., None]) + col * a_m[..., None], 0.0, 1.0)
    return img


def apply_reflection(img, y_water, height=340, strength=0.45, breakup=0.55, tint=None, seed=7):
    """Mirror the already-painted scene above `y_water` onto wet rain pavement or lake water below,
    softened and broken by horizontal ripples!
    """
    H, W = img.shape[:2]
    y0 = int(np.clip(y_water, 20, H - 20))
    rh = min(int(height), H - y0, y0)
    if rh < 10:
        return img
    src = img[y0 - rh:y0, :, :][::-1, :, :].copy()
    # Soft vertical smear + horizontal ripple breakup
    src = np.stack([blur(src[..., c], 3.2) for c in range(3)], axis=-1)
    # Horizontal wave displacement
    rng = np.random.default_rng(seed)
    wave = (np.sin(np.arange(rh, dtype=np.float32) * 0.28 + rng.uniform(0, 6.28)) * 7.0
            + np.sin(np.arange(rh, dtype=np.float32) * 0.63) * 3.5)
    for row in range(rh):
        sh = int(round(wave[row] * (0.3 + 0.7 * row / rh)))
        if sh:
            src[row] = np.roll(src[row], sh, axis=0)
    # Ripple breakup mask (stretched horizontally)
    rip = noise2d(rh, max(24, W // 32), 6, 2, seed + 11)
    rip = np.asarray(Image.fromarray(rip).resize((W, rh), Image.Resampling.BILINEAR), np.float32)
    fade = np.linspace(1.0, 0.12, rh, dtype=np.float32)[:, None]
    w = fade * float(strength) * (1.0 - breakup + breakup * smoothstep(0.28, 0.74, rip))
    if tint:
        tc = hexc(tint)[None, None, :]
        src = src * 0.72 + tc * 0.28
    dst = img[y0:y0 + rh, :, :]
    img[y0:y0 + rh, :, :] = np.clip(dst * (1.0 - w[..., None]) + src * w[..., None], 0.0, 1.0)
    return img
