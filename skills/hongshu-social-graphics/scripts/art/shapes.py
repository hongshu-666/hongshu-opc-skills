"""shapes — Figure System 2.0 (compact Region masks, varied builds/hair/garments/head-planes, smart rim).
Inspired by cloveric/claude-drawing-skill's SpotIllustration & DryBrush head planes (MIT, Copyright (c) 2026 cloveric, commit 6af36dc717b63d6ddafb54d2eaa120cacd99ab4d).
Eliminates wooden egg-head clones while keeping memory tiny (~2 MiB/person instead of ~84 MiB).
"""
import numpy as np
from .core import (
    Region, blur, closed_spline, ellipse_region, hexc, mask_bbox, mask_crop,
    polygon_region, region_union, smoothstep, tube_pts,
)

BUILD_PRESETS = {
    "slim":    dict(sh_w=0.088, torso_w=0.095, leg_w=0.062, head_r=0.082),
    "regular": dict(sh_w=0.102, torso_w=0.110, leg_w=0.072, head_r=0.088),
    "sturdy":  dict(sh_w=0.122, torso_w=0.132, leg_w=0.084, head_r=0.092),
}


def build_person_parts(H, W, feet, height, facing="right", lean=0.0, head_tilt=0.0,
                       build="regular", garment="coat", hair="short",
                       coat_flare=1.0, stride=0.18, hat=None):
    """Build proportional, expressive editorial figure using compact Region masks.

    Args:
        build: 'slim' | 'regular' | 'sturdy'
        garment: 'coat' (long editorial coat) | 'jacket' (hip-length jacket) | 'shirt' | 'apron' (shopkeeper apron!)
        hair: 'short' | 'parted' | 'bob' | 'long' | 'bun' | 'brim' | 'cap' | 'grey' | False
              (back-compat: if `hat` is passed as 'brim'/'cap'/'bun', it overrides hair headwear cleanly)
        head_tilt: degrees (-22 look up .. +24 look down)
    """
    if hat and hat is not True:
        hair = hat
    bp = BUILD_PRESETS.get(build, BUILD_PRESETS["regular"])
    fx, fy = float(feet[0]), float(feet[1])
    h = float(height)
    sgn = 1.0 if facing == "right" else -1.0

    leg_h = h * 0.39
    torso_h = h * 0.39
    neck_h = h * 0.044
    head_r = h * bp["head_r"]
    hip = np.array([fx, fy - leg_h], np.float32)

    la = np.deg2rad(lean * sgn)
    up_t = np.array([np.sin(la), -np.cos(la)], np.float32)
    fwd_t = np.array([np.cos(la) * sgn, np.sin(la) * sgn], np.float32)

    shoulder_center = hip + up_t * torso_h
    waist = hip + up_t * (torso_h * 0.32)
    neck_base = shoulder_center + up_t * (h * 0.014)
    ha = np.deg2rad((lean * 0.55 + head_tilt) * sgn)
    up_h = np.array([np.sin(ha), -np.cos(ha)], np.float32)
    fwd_h = np.array([np.cos(ha) * sgn, np.sin(ha) * sgn], np.float32)
    neck_top = neck_base + up_h * neck_h
    head_center = neck_top + up_h * (head_r * 0.90) + fwd_h * (head_r * 0.12)

    # 1. Legs & grounded shoes
    st = h * stride
    foot_front = np.array([fx + sgn * st * 0.62, fy], np.float32)
    foot_back = np.array([fx - sgn * st * 0.52, fy - h * 0.008], np.float32)
    knee_f = (hip + foot_front) * 0.5 + np.array([sgn * h * 0.032, -h * 0.012], np.float32)
    knee_b = (hip + foot_back) * 0.5 + np.array([-sgn * h * 0.010, 0.0], np.float32)

    lw = h * bp["leg_w"]
    leg_f = polygon_region(H, W, tube_pts([hip + fwd_t * (h * 0.03), knee_f, foot_front], lw, lw * 0.60))
    leg_b = polygon_region(H, W, tube_pts([hip - fwd_t * (h * 0.035), knee_b, foot_back], lw * 0.96, lw * 0.58))
    shoe_f = polygon_region(H, W, [
        foot_front + np.array([-sgn * h * 0.025, -h * 0.028]),
        foot_front + np.array([sgn * h * 0.068, -h * 0.018]),
        foot_front + np.array([sgn * h * 0.072, h * 0.004]),
        foot_front + np.array([-sgn * h * 0.028, h * 0.004]),
    ])
    shoe_b = polygon_region(H, W, [
        foot_back + np.array([-sgn * h * 0.025, -h * 0.026]),
        foot_back + np.array([sgn * h * 0.062, -h * 0.016]),
        foot_back + np.array([sgn * h * 0.066, h * 0.004]),
        foot_back + np.array([-sgn * h * 0.028, h * 0.004]),
    ])
    legs_r = region_union([leg_f, leg_b, shoe_f, shoe_b], W, H)

    # 2. Garment-varied Torso (coat vs jacket vs shirt vs apron!)
    sw = h * bp["sh_w"]
    tw = h * bp["torso_w"]
    if garment == "jacket":
        hem_y_off, flare = h * 0.02, 0.85 * coat_flare
    elif garment == "shirt":
        hem_y_off, flare = h * 0.05, 0.78 * coat_flare
    elif garment == "apron":
        hem_y_off, flare = -h * 0.08, 0.95 * coat_flare
    else:  # coat
        hem_y_off, flare = -h * 0.14, 1.08 * coat_flare

    sh_back = shoulder_center - fwd_t * (sw * 0.94) - up_t * (h * 0.014)
    sh_front = shoulder_center + fwd_t * (sw * 0.86) - up_t * (h * 0.014)
    hem_back = hip + up_t * hem_y_off - fwd_t * (tw * 1.24 * flare)
    hem_front = hip + up_t * hem_y_off + fwd_t * (tw * 1.08 * flare)
    mid_back = waist - fwd_t * (tw * (0.68 + 0.36 * flare))
    mid_front = waist + fwd_t * (tw * (0.62 + 0.32 * flare))

    torso_r = polygon_region(H, W, closed_spline([
        neck_base - fwd_t * (sw * 0.42) + up_t * (h * 0.012),
        sh_back, mid_back, hem_back,
        hip + up_t * (hem_y_off - h * 0.010),
        hem_front, mid_front, sh_front,
        neck_base + fwd_t * (sw * 0.42) + up_t * (h * 0.012),
    ], per=10))

    lit_torso_r = torso_r & polygon_region(H, W, closed_spline([
        neck_base + up_t * (h * 0.015),
        sh_front if sgn < 0 else sh_back,
        mid_front if sgn < 0 else mid_back,
        hem_front if sgn < 0 else hem_back,
        hip + up_t * hem_y_off,
        waist,
    ], per=10))

    # Optional crisp collar / apron bib accent (gives instant character without clutter!)
    accent_r = Region.empty_like(W, H)
    if garment == "apron":
        ap_top = shoulder_center - up_t * (h * 0.07)
        accent_r = torso_r & polygon_region(H, W, [
            ap_top - fwd_t * (sw * 0.30),
            ap_top + fwd_t * (sw * 0.72),
            hem_front + fwd_t * (h * 0.01),
            hip + up_t * hem_y_off - fwd_t * (tw * 0.32),
            waist - fwd_t * (tw * 0.25),
        ])
    elif garment in ("coat", "jacket"):
        # Clean editorial V-lapel / collar wedge at neckline
        accent_r = torso_r & polygon_region(H, W, [
            neck_base - fwd_t * (sw * 0.38) + up_t * (h * 0.018),
            neck_base + fwd_t * (sw * 0.45) + up_t * (h * 0.018),
            shoulder_center + fwd_t * (sw * 0.50) - up_t * (h * 0.085),
            shoulder_center - fwd_t * (sw * 0.12) - up_t * (h * 0.055),
        ])

    # 3. Neck & 2-plane Stylized Editorial Profile Head (NO ugly wooden egg!)
    neck_r = polygon_region(H, W, tube_pts(
        [neck_base - up_h * (h * 0.025), neck_top + up_h * (h * 0.025)],
        h * 0.050, h * 0.044
    ))

    # Expressive stylized side/3/4 profile head (subtle brow + nose bridge + jaw, zero cartoon mouth/eyebrows)
    profile_local = [
        (-0.82, -0.45), (-0.42, -0.96), (0.28, -0.96), (0.76, -0.58),
        (0.86, -0.18), (1.02, 0.08), (0.86, 0.22), (0.82, 0.58),
        (0.46, 0.94), (-0.18, 0.96), (-0.68, 0.64), (-0.90, 0.10),
    ]
    head_pts = np.array([
        head_center + fwd_h * (lx * head_r * 0.92) + (-up_h) * (ly * head_r * 1.04)
        for lx, ly in profile_local
    ], np.float32)
    head_r_mask = polygon_region(H, W, closed_spline(head_pts, per=6))

    # Back-side shadow plane on head (creates instant 3D editorial volume instead of flat oval!)
    shade_local = [
        (-0.98, -0.95), (0.05, -1.05), (-0.08, -0.10), (0.10, 0.45),
        (-0.15, 1.08), (-1.05, 0.95),
    ]
    hshade_pts = np.array([
        head_center + fwd_h * (lx * head_r) + (-up_h) * (ly * head_r * 1.08)
        for lx, ly in shade_local
    ], np.float32)
    head_shade_r = head_r_mask & polygon_region(H, W, hshade_pts)

    # 4. Expressive Hair & Headwear (8 distinct styles!)
    hair_r = Region.empty_like(W, H)
    if hair in ("short", "grey", "parted"):
        hp = [
            (-0.96, 0.28), (-1.02, -0.35), (-0.75, -0.98), (-0.05, -1.10),
            (0.66, -0.95), (0.94, -0.50), (0.68, -0.35 if hair == "parted" else -0.45),
            (0.10, -0.48), (-0.42, -0.25), (-0.52, 0.24),
        ]
        hair_r = polygon_region(H, W, closed_spline([
            head_center + fwd_h * (lx * head_r * 0.96) + (-up_h) * (ly * head_r * 1.06)
            for lx, ly in hp
        ], per=6))
    elif hair == "bob":
        hp = [
            (-1.05, 0.85), (-1.10, -0.25), (-0.75, -1.04), (0.05, -1.10),
            (0.76, -0.92), (0.94, -0.42), (0.52, -0.38), (0.05, -0.42),
            (-0.32, 0.25), (-0.45, 0.92),
        ]
        hair_r = polygon_region(H, W, closed_spline([
            head_center + fwd_h * (lx * head_r * 0.98) + (-up_h) * (ly * head_r * 1.06)
            for lx, ly in hp
        ], per=6))
    elif hair == "long":
        hp = [
            (-1.22, 1.55), (-1.18, 0.35), (-1.02, -0.55), (-0.55, -1.08),
            (0.20, -1.10), (0.80, -0.82), (0.85, -0.40), (0.28, -0.42),
            (-0.28, 0.05), (-0.45, 1.35),
        ]
        hair_r = polygon_region(H, W, closed_spline([
            head_center + fwd_h * (lx * head_r * 0.98) + (-up_h) * (ly * head_r * 1.06)
            for lx, ly in hp
        ], per=6))
    elif hair == "bun":
        cap_hp = [
            (-0.96, 0.22), (-1.00, -0.42), (-0.65, -1.02), (0.12, -1.08),
            (0.76, -0.88), (0.88, -0.44), (0.22, -0.48), (-0.40, -0.18), (-0.54, 0.22),
        ]
        cap_r = polygon_region(H, W, closed_spline([
            head_center + fwd_h * (lx * head_r * 0.96) + (-up_h) * (ly * head_r * 1.05)
            for lx, ly in cap_hp
        ], per=6))
        bun_c = head_center - fwd_h * (head_r * 1.04) + up_h * (head_r * 0.22)
        bun_r = ellipse_region(H, W, bun_c[0], bun_c[1], head_r * 0.44, head_r * 0.42)
        hair_r = cap_r | bun_r
    elif hair == "brim":
        brim_c = head_center + up_h * (head_r * 0.56)
        brim = polygon_region(H, W, tube_pts(
            [brim_c - fwd_h * (head_r * 1.58), brim_c + fwd_h * (head_r * 1.58)],
            head_r * 0.24, head_r * 0.22
        ))
        crown = polygon_region(H, W, closed_spline([
            brim_c - fwd_h * (head_r * 0.84),
            brim_c + up_h * (head_r * 0.84) - fwd_h * (head_r * 0.62),
            brim_c + up_h * (head_r * 0.90) + fwd_h * (head_r * 0.58),
            brim_c + fwd_h * (head_r * 0.84),
        ], per=6))
        hair_r = brim | crown
    elif hair == "cap":
        top_c = head_center + up_h * (head_r * 0.50)
        dome = polygon_region(H, W, closed_spline([
            top_c - fwd_h * (head_r * 0.94),
            top_c + up_h * (head_r * 0.64) - fwd_h * (head_r * 0.45),
            top_c + up_h * (head_r * 0.60) + fwd_h * (head_r * 0.55),
            top_c + fwd_h * (head_r * 0.94),
        ], per=6))
        visor = polygon_region(H, W, tube_pts(
            [top_c + fwd_h * (head_r * 0.45), top_c + fwd_h * (head_r * 1.50) - up_h * (head_r * 0.08)],
            head_r * 0.22, head_r * 0.12
        ))
        hair_r = dome | visor

    head_full_r = region_union([head_r_mask, neck_r, hair_r], W, H)
    silhouette_r = region_union([legs_r, torso_r, head_full_r], W, H)

    anchors = {
        "feet": (float(fx), float(fy)),
        "hip": (float(hip[0]), float(hip[1])),
        "waist": (float(waist[0]), float(waist[1])),
        "back": (float((sh_back[0] + mid_back[0]) * 0.5), float((sh_back[1] + mid_back[1]) * 0.5)),
        "chest": (float((sh_front[0] + mid_front[0]) * 0.5), float((sh_front[1] + mid_front[1]) * 0.5)),
        "shoulder": (float(shoulder_center[0] - fwd_t[0] * h * 0.015), float(shoulder_center[1] + h * 0.032)),
        "shoulder_far": (float(shoulder_center[0] + fwd_t[0] * h * 0.042), float(shoulder_center[1] + h * 0.032)),
        "neck_top": (float(neck_top[0]), float(neck_top[1])),
        "head_center": (float(head_center[0]), float(head_center[1])),
        "head_radius": float(head_r),
        "torso_angle": float(lean * sgn),
        "height": h,
        "facing": float(sgn),
    }
    return {
        "masks": {
            "legs": legs_r,
            "torso": torso_r,
            "lit_torso": lit_torso_r,
            "accent": accent_r,
            "neck": neck_r,
            "head": head_r_mask,
            "head_shade": head_shade_r,
            "hair": hair_r,
            "head_full": head_full_r,
            "silhouette": silhouette_r,
        },
        "anchors": anchors,
    }


ARM_GESTURES = ("relaxed", "grip", "support", "open")
ARM_BENDS = ("auto", "up", "down")
ARM_SIDES = ("near", "far")


def _is_point(value):
    return (isinstance(value, (tuple, list, np.ndarray)) and len(value) == 2
            and all(isinstance(v, (int, float, np.floating, np.integer)) for v in value))


def _mask_at(mask, x, y):
    if isinstance(mask, Region):
        ix, iy = int(round(x)) - mask.x0, int(round(y)) - mask.y0
        if mask.empty or ix < 0 or iy < 0 or iy >= mask.data.shape[0] or ix >= mask.data.shape[1]:
            return 0.0
        return float(mask.data[iy, ix])
    return 0.0


def _arm_lengths(max_reach):
    return max_reach * 0.52, max_reach * 0.48


def _elbow_candidates(shoulder, hand, L1, L2):
    sh, hd = np.asarray(shoulder, np.float32), np.asarray(hand, np.float32)
    vec = hd - sh
    d = float(np.linalg.norm(vec))
    if d < 1e-6:
        return sh.copy(), sh.copy()
    u = vec / d
    cos_a = float(np.clip((L1 * L1 + d * d - L2 * L2) / (2.0 * L1 * d), -1.0, 1.0))
    sin_a = float(np.sqrt(max(0.0, 1.0 - cos_a * cos_a)))
    n = np.array([-u[1], u[0]], np.float32)
    base = sh + u * (L1 * cos_a)
    e1, e2 = base + n * (L1 * sin_a), base - n * (L1 * sin_a)
    return (e1, e2) if e1[1] <= e2[1] else (e2, e1)


def _person_facing(person, default=1.0):
    if not isinstance(person, dict):
        return default
    val = person.get("facing")
    if val is None:
        val = (person.get("anchors") or {}).get("facing")
    return float(val or default)


def _head_circle(person):
    anchors = person.get("anchors", {}) if isinstance(person, dict) else {}
    if "head_center" in anchors and "head_radius" in anchors:
        return np.asarray(anchors["head_center"], np.float32), float(anchors["head_radius"])
    if "head_center" in person and "head_radius" in person:
        return np.asarray(person["head_center"], np.float32), float(person["head_radius"])
    return None, 0.0


def _elbow_penalty(elbow, hand, shoulder, person):
    elbow, hand, sh = (np.asarray(v, np.float32) for v in (elbow, hand, shoulder))
    penalty = 0.0
    head_c, hr = _head_circle(person)
    if head_c is not None and hr > 0:
        upper_mid = sh * 0.45 + elbow * 0.55
        fore_mid = elbow * 0.70 + hand * 0.30
        for pt in (elbow, upper_mid, fore_mid):
            if float(np.linalg.norm(pt - head_c)) < hr * 1.15:
                penalty += 1_000_000.0
    torso = (person.get("masks", {}) or {}).get("torso") if isinstance(person, dict) else None
    facing = _person_facing(person)
    if torso is not None:
        # Near-side arms are drawn above the coat/torso; never heavy-penalize grazing the coat edge.
        # Only a genuinely backward torso tunnel gets a mild nudge so gravity still dominates.
        fore_a = elbow * 0.72 + hand * 0.28
        forward = facing * float(hand[0] - sh[0])
        if forward < -10.0:
            if _mask_at(torso, elbow[0], elbow[1]) > 0.65:
                penalty += 60.0
            if _mask_at(torso, fore_a[0], fore_a[1]) > 0.65:
                penalty += 30.0
    # Screen y grows downward: -elbow_y rewards the lower (natural hanging) elbow.
    natural = -float(elbow[1]) + facing * 0.12 * float(elbow[0] - sh[0])
    return penalty + natural


def _explicit_elbow_valid(elbow, shoulder, hand, L1, L2, person):
    el, sh, hd = (np.asarray(v, np.float32) for v in (elbow, shoulder, hand))
    seg1, seg2 = float(np.linalg.norm(el - sh)), float(np.linalg.norm(hd - el))
    if not (L1 * 0.30 <= seg1 <= L1 * 1.30 + 10.0):
        return False
    if not (L2 * 0.30 <= seg2 <= L2 * 1.30 + 10.0):
        return False
    v1, v2 = sh - el, hd - el
    denom = float(np.linalg.norm(v1) * np.linalg.norm(v2)) + 1e-6
    angle = float(np.degrees(np.arccos(np.clip(float(np.dot(v1, v2)) / denom, -1.0, 1.0))))
    if angle < 18.0 or angle > 178.0:
        return False
    if isinstance(person, dict):
        head_c, hr = _head_circle(person)
        if head_c is not None and hr > 0:
            for pt in (el, sh * 0.48 + el * 0.52, el * 0.72 + hd * 0.28):
                if float(np.linalg.norm(pt - head_c)) < hr * 1.06:
                    return False
        torso = (person.get("masks", {}) or {}).get("torso")
        if torso is not None:
            facing = _person_facing(person)
            forward = facing * float(hd[0] - sh[0])
            el_val = _mask_at(torso, el[0], el[1])
            if forward < -10.0:
                if el_val > 0.65:
                    return False
                for t in (0.16, 0.32, 0.48):
                    pt = el * (1.0 - t) + hd * t
                    if _mask_at(torso, pt[0], pt[1]) > 0.72:
                        return False
            elif el_val > 0.65 and el[1] < sh[1] - 2.0:
                # Near-side elbow over the coat is allowed when hanging naturally downward;
                # an elbow lifted above the shoulder inside the torso is still abnormal.
                return False
    return True


def solve_arm_ik_full(shoulder, target, max_reach, bend="down", person=None, explicit_elbow=None):
    """2-bone IK with reach auditing and optional explicit-elbow validation."""
    if bend not in ARM_BENDS:
        raise ValueError(f'bend 仅支持 {" / ".join(ARM_BENDS)}。')
    sh, tg = np.asarray(shoulder, np.float32), np.asarray(target, np.float32)
    L1, L2 = _arm_lengths(float(max_reach))
    vec = tg - sh
    dist = float(np.linalg.norm(vec))
    facing = _person_facing(person)
    if dist < 1e-6:
        vec = np.array([facing, 0.0], np.float32)
        dist = 1.0
    u = vec / dist
    limit_hi = float(max_reach) * 0.96
    limit_lo = abs(L1 - L2) + 1.0
    reachable = (limit_lo - 1e-6) <= dist <= (limit_hi + 1e-6)
    d = float(np.clip(dist, limit_lo, limit_hi))
    hand = sh + u * d
    delta = round(float(np.linalg.norm(hand - tg)), 3) if dist > 1e-6 else round(float(np.linalg.norm(hand - np.asarray(target, np.float32))), 3)
    if reachable:
        delta = 0.0
    up, down = _elbow_candidates(sh, hand, L1, L2)
    used_explicit = False
    elbow = None
    if explicit_elbow is not None and reachable and _is_point(explicit_elbow):
        cand = np.asarray(explicit_elbow, np.float32)
        if _explicit_elbow_valid(cand, sh, hand, L1, L2, person):
            elbow, used_explicit = cand, True
    if elbow is None:
        if bend == "up":
            elbow = up
        elif bend == "down":
            elbow = down
        elif person is not None:
            elbow = up if _elbow_penalty(up, hand, sh, person) < _elbow_penalty(down, hand, sh, person) - 1e-6 else down
        else:
            elbow = down
    return {
        "shoulder": (float(sh[0]), float(sh[1])),
        "target": (float(tg[0]), float(tg[1])),
        "elbow": (float(elbow[0]), float(elbow[1])),
        "hand": (float(hand[0]), float(hand[1])),
        "elbow_pos": (float(elbow[0]), float(elbow[1])),
        "hand_pos": (float(hand[0]), float(hand[1])),
        "reachable": bool(reachable),
        "target_delta_px": float(delta),
        "elbow_explicit": bool(used_explicit),
        "L1": float(L1), "L2": float(L2), "max_reach": float(max_reach),
    }


def solve_arm_ik(shoulder, target, max_reach, bend="down"):
    """Backward-compatible 2-bone IK helper returning `(elbow, hand)`."""
    r = solve_arm_ik_full(shoulder, target, max_reach, bend=bend)
    return r["elbow"], r["hand"]


def resolve_arm_geometry(person_or_shoulder, target=None, elbow=None, hand=None, side="near", bend="auto",
                         gesture="relaxed", w_shoulder=None, w_wrist=None, max_reach=None):
    if side not in ARM_SIDES:
        raise ValueError(f'side 仅支持 {" / ".join(ARM_SIDES)}。')
    if bend not in ARM_BENDS:
        raise ValueError(f'bend 仅支持 {" / ".join(ARM_BENDS)}。')
    if gesture not in ARM_GESTURES:
        raise ValueError(f'gesture 仅支持 {" / ".join(ARM_GESTURES)}。')
    person = person_or_shoulder if isinstance(person_or_shoulder, dict) else None
    explicit_elbow = None
    if person is not None:
        sh_key = "shoulder_far" if side == "far" else "shoulder"
        if sh_key not in person:
            raise ValueError(f'人物对象缺少 {sh_key}，请先调用 person()。')
        shoulder = person[sh_key]
        height = float(person.get("height", 600.0))
        max_reach = float(max_reach or height * 0.43)
        w_shoulder = float(w_shoulder if w_shoulder is not None else height * 0.075)
        if target is None:
            if hand is not None and _is_point(hand):
                target = hand
            else:
                raise ValueError('统一 IK 手臂须提供 target=(x, y)。')
        if not _is_point(target):
            raise ValueError('target 须为 (x, y) 两个数字。')
        if elbow is not None and _is_point(elbow):
            explicit_elbow = elbow
    else:
        if not _is_point(person_or_shoulder):
            raise ValueError('arm 第一参数须为 person 对象或肩部坐标 (x, y)。')
        shoulder = person_or_shoulder
        w_shoulder = float(w_shoulder if w_shoulder is not None else 44.0)
        max_reach = float(max_reach or max(190.0, w_shoulder * 5.2))
        if target is None and hand is not None and _is_point(hand):
            target, hand = hand, None
        if not _is_point(target):
            raise ValueError('target 须为 (x, y) 两个数字。')
        # Legacy 3-point positional call: arm(shoulder, elbow, hand) -> target holds elbow, elbow holds hand.
        if _is_point(target) and _is_point(elbow) and hand is None:
            explicit_elbow, target = target, elbow
        elif _is_point(elbow):
            explicit_elbow = elbow
    w_wrist = float(w_wrist if w_wrist is not None else w_shoulder * 0.52)
    ik = solve_arm_ik_full(shoulder, target, max_reach, bend=bend, person=person, explicit_elbow=explicit_elbow)
    ik.update(dict(side=side, bend=bend, gesture=gesture, person=person, w_shoulder=w_shoulder, w_wrist=w_wrist))
    return ik


def make_arm_masks(H, W, geom):
    sh = np.asarray(geom["shoulder"], np.float32)
    el = np.asarray(geom["elbow"], np.float32)
    hd = np.asarray(geom["hand"], np.float32)
    w_shoulder, w_wrist, gesture = float(geom["w_shoulder"]), float(geom["w_wrist"]), geom["gesture"]
    w_elbow = max(w_wrist * 1.16, w_shoulder * 0.68)
    hw = max(w_wrist * 1.10, w_shoulder * 0.44)
    u2 = hd - el
    L2v = float(np.linalg.norm(u2))
    u2n = u2 / L2v if L2v > 1e-6 else np.array([1.0, 0.0], np.float32)
    n2 = np.array([-u2n[1], u2n[0]], np.float32)
    ang = float(np.degrees(np.arctan2(u2n[1], u2n[0])))
    wrist = hd - u2n * (hw * 0.42)
    upper = polygon_region(H, W, tube_pts([sh, el], w_shoulder, w_elbow, per=10))
    forearm = polygon_region(H, W, tube_pts([el, wrist], w_elbow * 0.99, w_wrist * 0.88, per=10))
    joint = ellipse_region(H, W, el[0], el[1], w_elbow * 0.52, w_elbow * 0.52)
    cuff_c = wrist + u2n * (w_wrist * 0.02)
    cuff_w = max(w_wrist * 1.16, w_shoulder * 0.45)
    cuff = ellipse_region(H, W, cuff_c[0], cuff_c[1], cuff_w * 0.62, cuff_w * 0.23, rot=ang + 90.0)
    sleeve = region_union([upper, forearm, joint, cuff], W, H)

    S = hw
    if gesture == "relaxed":
        palm = ellipse_region(H, W, hd[0], hd[1], 0.84 * S, 0.58 * S, rot=ang)
        thumb = Region.empty_like(W, H)
    elif gesture == "grip":
        palm = ellipse_region(H, W, hd[0], hd[1], 0.78 * S, 0.64 * S, rot=ang)
        t0 = hd - n2 * (0.30 * S) + u2n * (0.06 * S)
        t1 = hd - n2 * (0.78 * S) + u2n * (0.18 * S)
        thumb = polygon_region(H, W, tube_pts([t0, t1], 0.57 * S, 0.37 * S, per=8))
    elif gesture == "support":
        palm = ellipse_region(H, W, hd[0], hd[1], 0.64 * S, 0.88 * S, rot=ang)
        thumb = ellipse_region(H, W, hd[0] + n2[0] * 0.78 * S + u2n[0] * 0.04 * S,
                               hd[1] + n2[1] * 0.78 * S + u2n[1] * 0.04 * S,
                               0.30 * S, 0.24 * S, rot=ang + 90.0)
    else:  # open
        palm = ellipse_region(H, W, hd[0], hd[1], 0.98 * S, 0.56 * S, rot=ang)
        thumb = ellipse_region(H, W, hd[0] - n2[0] * 0.51 * S, hd[1] - n2[1] * 0.51 * S,
                               0.39 * S, 0.27 * S, rot=ang + 38.0)
    hand = region_union([palm, thumb], W, H)
    full = region_union([sleeve, hand], W, H)
    masks = dict(upper=upper, forearm=forearm, elbow=joint, cuff=cuff, sleeve=sleeve,
                 palm=palm, thumb=thumb, hand=hand, full=full)
    out = {k: v for k, v in geom.items() if k != "person"}
    out.update(dict(masks=masks, sleeve=sleeve, hand=hand, full=full,
                    elbow_pos=geom["elbow_pos"], hand_pos=geom["hand_pos"],
                    reachable=geom["reachable"], target_delta_px=geom["target_delta_px"],
                    shoulder_pos=geom["shoulder"]))
    return out


def build_arm_mask(H, W, shoulder, elbow=None, hand=None, w_shoulder=44.0, w_wrist=None,
                   max_reach=None, bend="down", gesture="relaxed", side="near", target=None):
    """Unified 2-bone IK arm & gesture masks (legacy `build_arm_mask(H,W,shoulder,elbow,hand)` retained)."""
    if isinstance(shoulder, dict):
        geom = resolve_arm_geometry(shoulder, target=target, elbow=elbow, hand=hand, side=side,
                                    bend=bend, gesture=gesture, w_shoulder=w_shoulder,
                                    w_wrist=w_wrist, max_reach=max_reach)
    elif target is not None:
        geom = resolve_arm_geometry(shoulder, target=target, elbow=elbow, hand=hand, side=side,
                                    bend=bend, gesture=gesture, w_shoulder=w_shoulder,
                                    w_wrist=w_wrist, max_reach=max_reach)
    else:
        if elbow is not None and hand is not None:
            geom = resolve_arm_geometry(shoulder, target=hand, elbow=elbow, side=side, bend=bend,
                                        gesture=gesture, w_shoulder=w_shoulder, w_wrist=w_wrist,
                                        max_reach=max_reach)
        else:
            geom = resolve_arm_geometry(shoulder, target=elbow, elbow=None, hand=hand, side=side,
                                        bend=bend, gesture=gesture, w_shoulder=w_shoulder,
                                        w_wrist=w_wrist, max_reach=max_reach)
    return make_arm_masks(H, W, geom)


def smart_separate_rim(img_rgb, mask, tone="paper", width=4.0, contrast_thresh=0.11, strength=0.78):
    """Local contour protection: ONLY carves subtle warm rim where `mask` merges into same-tone bg."""
    sl = mask_bbox(mask, pad=int(width * 3) + 8)
    if sl is None:
        return img_rgb
    m = mask_crop(mask, sl)
    crop = img_rgb[sl]
    luma = 0.299 * crop[..., 0] + 0.587 * crop[..., 1] + 0.114 * crop[..., 2]
    dil = blur(m, max(1.0, width * 0.65))
    outer_ring = smoothstep(0.06, 0.42, dil) * (1.0 - smoothstep(0.45, 0.85, m))
    in_w = np.clip(m, 0.0, 1.0)
    out_w = np.clip(1.0 - m, 0.0, 1.0)
    r_cmp = max(6.0, width * 2.2)
    in_luma = blur(luma * in_w, r_cmp) / (blur(in_w, r_cmp) + 1e-4)
    out_luma = blur(luma * out_w, r_cmp) / (blur(out_w, r_cmp) + 1e-4)
    delta = np.abs(in_luma - out_luma)
    conflict = smoothstep(contrast_thresh * 1.15, contrast_thresh * 0.35, delta)
    rim = np.clip(outer_ring * conflict * strength, 0.0, 1.0)
    if rim.max() < 0.01:
        return img_rgb
    col = hexc(tone)[None, None, :]
    img_rgb[sl] = crop * (1.0 - rim[..., None]) + col * rim[..., None]
    return img_rgb
