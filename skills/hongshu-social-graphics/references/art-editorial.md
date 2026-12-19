# 刊物代码作画指南 · Editorial（通透 Riso 复古套色手绘）

适用题材：商业分析/职场规律/方法论/概念隐喻。专色错版叠印 + 半调网点 + 通透光锥；先定唯一主光与核心动作。`2160×1280`｜零文字数字图表｜启用见 journal.md。

> **红线锚点**：先读 [journal.md](journal.md)「公共规则」；统一 IK、双臂分 near/far、道具贴 hand_pos、禁自画细手指/文字/照抄示例。

## 1. 本画风专属 API 速查

- 印刷（**`ink`，不是 `color=`**）：`paint/overprint(mask, ink, alpha=..., density=..., grain=..., misreg=..., clip=...)`、`glow(mask, ink="cream", ...)`、`halftone(mask, ink, cell=..., angle=..., amount=..., grad=..., ...)`、`line(pts, ink="ink", width=..., wobble=...)`。
- 形状 `poly/rect/circle/ellipse/rrect/blob/tube`（`| & -`）；光影 `light_pool/rim_light/contact_shadow/cast_shadow/reflection`、`separate(mask, tone="paper", contrast_thresh=...)`、`mark_subject(mask, role)`；`arm()` 另有 `sleeve_color`/`hand_color`；前景用 `am["masks"]["hand"|"thumb"]`。

## 2. 可运行示范

```python
"""Editorial Riso 教学示范：修表师把一枚黄铜齿轮举到窗光下。"""
import math
import numpy as np
from art import Editorial

def build():
    e = Editorial(2160, 1280, seed=42)

    e.paint(e.rect(0, 0, 2160, 820), "apricot", density=0.65, grain=0.20)
    e.overprint(e.poly([(0, 0), (880, 0), (1460, 820), (0, 820)]), "cream", density=0.55, grain=0.14)
    e.overprint(e.circle(1420, 440, 280), "ochre", density=0.52, grain=0.22)
    e.halftone(e.circle(1420, 440, 280), "terracotta", cell=13, angle=35, amount=0.45, grad="br")

    bench = e.poly([(0, 810), (2160, 760), (2160, 1280), (0, 1280)])
    e.paint(bench, "brick", density=0.92, grain=0.20)
    e.halftone(bench, "ink", cell=12, angle=25, amount=0.48, grad="bottom")
    e.line([(0, 810), (2160, 760)], "ink", width=6, wobble=2.0)

    p = e.person(feet=(920, 1180), height=760, facing="right", lean=12,
                 coat="ink", lit_coat="brick", head_color="ink", hair="cap", hair_color="terracotta",
                 coat_flare=1.05, stride=0.16)
    am = e.arm(p, target=(1240, 560), side="near", bend="auto", gesture="grip",
               w_shoulder=58, w_wrist=30, sleeve_color="brick", hand_color="apricot")
    hx, hy = am["hand_pos"]

    def gear_mask(cx, cy, r_out, r_in, teeth=12, rot=0.0):
        i = np.arange(teeth * 4)
        k = i // 2
        a = rot + (k + (i % 2) * 0.55) * math.pi / teeth
        r = np.where(k % 2 == 0, r_out, r_in)
        return e.poly(np.stack([cx + np.cos(a) * r, cy + np.sin(a) * r], axis=1))

    gx, gy = hx, hy - 30
    hero_gear = gear_mask(gx, gy, 130, 98, teeth=14, rot=0.15)
    e.paint(hero_gear, "cream", density=0.97, grain=0.15)
    e.rim_light(hero_gear, light_from="right", color="cream", width=8.0, strength=0.85)
    e.paint(e.circle(gx, gy, 52), "ochre", density=0.95, grain=0.12, misreg=False)
    e.paint(e.circle(gx, gy, 34), "brick", density=0.94, grain=0.10, misreg=False)
    for a in (0.15, 1.197, 2.244, 3.291, 4.337, 5.384):
        e.line([(gx + math.cos(a) * 46, gy + math.sin(a) * 46),
                (gx + math.cos(a) * 94, gy + math.sin(a) * 94)], "ink", width=4.0, wobble=1.2, alpha=0.65)
    e.mark_subject(hero_gear, role="hero_gear")

    e.paint(am["masks"]["hand"], "apricot", alpha=0.97, grain=0.10, misreg=False)
    e.overprint(am["masks"]["thumb"], "copper", alpha=0.42, grain=0.10, misreg=False)
    e.rim_light(am["masks"]["hand"], light_from="right", color="cream", width=5.0, strength=0.62)

    for k, (cx, cy, ro, col) in enumerate([
        (300, 965, 56, "sand"), (470, 1075, 42, "slate"), (680, 1000, 48, "apricot"),
        (1105, 1010, 58, "sand"), (1360, 1015, 68, "slate"), (1620, 1070, 52, "sand"),
        (1830, 930, 66, "apricot"), (1950, 1135, 50, "slate"),
    ]):
        gm = gear_mask(cx, cy, ro, ro * 0.72, teeth=9, rot=0.2 + k * 0.63)
        e.paint(gm, col, density=0.90, grain=0.18)
        e.paint(e.circle(cx, cy, ro * 0.30), "brick", density=0.90, misreg=False)

    e.overprint(e.poly([(1120, 0), (1680, 0), (1860, 820), (1040, 820)]), "cream", density=0.22, misreg=False)
    return e
```

实测 `reachable=True`、`target_delta_px=0`：齿轮圆心在 `hand_pos` 上 30px，`hand∩hero_gear=1799px`；**禁照抄构图**。

## 3. 本画风独有避坑

1. `paint/overprint/glow/halftone` 一律 `ink=`；`color=` 只归 `light_pool`/`rim_light`/`contact_shadow` 等光影方法。
2. 先 `paint` 盖底，再 `overprint` + `halftone`（cell 12–15、amount 0.35–0.55）；别反复平涂，别用实心圆当光源。
3. 焦点手/道具要 `rim_light` + `light_pool` + 台下 `contact_shadow`，`mark_subject` 主体 Δ≥0.14；按 `critic_notes` 调到暗部 15–48%、高光 ≥16%、std ≥42。
4. 握持：按 `hand_pos` 摆道具，再用 `am["masks"]["hand"]`/`["thumb"]` 压回前景；不可达先改目标，不拉长臂。
