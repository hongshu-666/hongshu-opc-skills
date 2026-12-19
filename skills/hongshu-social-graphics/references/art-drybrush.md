# 刊物代码作画指南 · Drybrush（干刷色块水粉海报）

适用题材：人物互动/生活温度/情感故事/线下日常。顺笔干刷毛齿、滚筒墙面、撕纸拼贴、厚重水粉；光要打在人物、道具与地面。`2160×1280`｜零文字数字图表｜启用见 journal.md。

> **红线锚点**：先读 [journal.md](journal.md)「公共规则」；统一 IK、双臂分 near/far、道具贴 hand_pos、禁自画细手指/文字/照抄示例。

## 1. 本画风专属 API 速查

- 干刷 `backdrop(box, color="apricot", angle=-90, scratches=20)`、`slab(shape, color, angle=0, load=1.01, dry=0.28, lane=105, fringe=22, passes=2, scumble=0.12, mix=(color, amount), mode="opaque"|"multiply"|"screen", alpha=1.0)`、`piece(shape, color, torn=6, cut=0.5, rim=3, angle=0)`、`stroke(path, width, color, dry=0.42, ...)`、`scumble(mask, color, n=28, ...)`。
- 形状 `poly/rect/circle/ellipse/blob/tube`；光影 `light_pool/rim_light/contact_shadow/cast_shadow/reflection`、`separate(mask, tone="paper", contrast_thresh=...)`；`arm()` 另有 `sleeve_color`/`hand_color`。
- `person()` 用 `build/garment/hair/coat/lit_coat/accent_color/head_color`；收尾必调 `d.printed(0.85)`；`mark_subject(mask, role)` 供 critic 检查。

## 2. 可运行示范

```python
"""Drybrush 教学示范：修车师傅扶住刚卸下的车轮。"""
from art import Drybrush

def build():
    d = Drybrush(2160, 1280, seed=19)
    d.backdrop((60, 60, 2100, 900), "apricot", angle=-88, scratches=20)
    d.piece((1500, 90, 2080, 890), "brick", torn=7, cut=0.54, rim=4, angle=-86, dry=0.28)
    d.slab(d.poly([(0, 900), (2160, 856), (2160, 1280), (0, 1280)]), "sand",
           angle=-3, load=0.97, dry=0.40, lane=110, fringe=24, scumble=0.16)
    d.slab(d.ellipse(965, 470, 150, 170), "slate", angle=-84, load=0.94, dry=0.38, lane=44,
           fringe=14, scumble=0.12, alpha=0.72, mode="multiply", mix=("ink", 0.30))

    p = d.person(feet=(900, 1100), height=720, facing="right", lean=10, head_tilt=4,
                 build="regular", garment="apron", hair="cap", hair_color="ink",
                 coat="ink", lit_coat="slate", accent_color="ochre", head_color="apricot", head_shade="copper")
    wheel = d.circle(1200, 920, 180) - d.circle(1200, 920, 150)
    d.slab(wheel, "ink", angle=-45, load=0.98, dry=0.24, lane=34, fringe=8, passes=2)
    d.slab(d.circle(1200, 920, 40), "copper", angle=0, load=0.98, dry=0.18, lane=22, fringe=6)
    d.stroke([(1020, 920), (1200, 920), (1380, 920)], 8, "slate", load=0.96, dry=0.30)
    d.stroke([(1200, 740), (1200, 920), (1200, 1100)], 8, "slate", load=0.96, dry=0.30)
    d.mark_subject(wheel, role="hero_wheel")
    am = d.arm(p, target=(1100, 780), side="near", bend="auto", gesture="support",
               w_shoulder=54, w_wrist=29, sleeve_color="ink", hand_color="apricot")

    d.separate(p["masks"]["head_full"], tone="paper", width=8.0, contrast_thresh=0.18)
    d.rim_light(p["masks"]["head_full"], light_from="left", color="paper", width=8, strength=0.82)
    d.rim_light(am["full"], light_from="top", color="paper", width=6, strength=0.62)
    d.contact_shadow(900, 1104, 180, 25, alpha=0.42)
    d.contact_shadow(1200, 1108, 205, 24, alpha=0.46)
    d.cast_shadow(p["masks"]["silhouette"], ground_y=1100, dx=-160, dy=20, alpha=0.28)
    d.light_pool(1200, 800, 400, 280, color="cream", strength=0.26)
    d.printed(0.85)
    return d
```

实测 `reachable=True`、`target_delta_px=0`：IK 目标即轮缘点，`hand∩hero_wheel=1332px`（旧示范悬空 136.9px）。**禁照抄构图**。

## 3. 本画风独有避坑

1. 笔触分工：大面 `dry=0.30–0.45, lane=100–110, fringe=22–24`；小件 `dry=0.18–0.26, lane=22–44, fringe=6–14`。
2. `printed(0.85)` 不能漏；`backdrop` 的 `scratches`、`piece` 的 `torn/cut/rim` 出拼贴破边，别用规则矩形。
3. 头/手/轮圈要 `rim_light` + `light_pool`，脚下/轮下补 `contact_shadow`/`cast_shadow`；暗部 15–48%、高光 ≥16%、std ≥42（本示范暗部仅 19%，靠深砖门洞+slate 光斑过线）。
4. 托物先定接触点：`arm(target=...)` 落轮缘、`hand_pos` 与道具真重叠，不接触就重摆不拉长臂。
