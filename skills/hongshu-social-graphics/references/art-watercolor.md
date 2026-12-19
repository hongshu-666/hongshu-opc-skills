# 刊物代码作画指南 · Watercolor（透明水彩湿画罩染 + 倒影）

适用题材：成长反思/雨夜氛围/心理疗愈/长期主义。先浅后深、透明减法混色；最亮高光提前留白或 `lift()` 提白。湿画天空、水渍罩染、破碎倒影与暖灯池。`2160×1280`｜零文字数字图表｜启用见 journal.md。

> **红线锚点**：先读 [journal.md](journal.md)「公共规则」；统一 IK、双臂分 near/far、道具贴 hand_pos、禁自画细手指/文字/照抄示例。

## 1. 本画风专属 API 速查

- 软边 `shape(pts, soft=2.5, ragged=0.18, smooth=False)`、`blobs(items, rough=0.24, soft=3.5, ragged=0.30)`、`band(pts, width, soft=2.0)`、`soften(mask, soft, ragged)`；硬遮罩 `poly/rect/circle/ellipse`。
- 罩染 `gradient_wash(y0, y1, top, bottom, strength=0.65, soft_bottom=60, gran=0.25)`、`glaze(mask, color, strength=0.78, edge=0.55, gran=0.32, bloom=0, variation=0.24)`、`lift(mask, amount=0.60)`、`paint_opaque(mask, color, alpha=0.92)`、`stroke(pts, width, color, strength=0.82, dry=0.28, ...)`、`line(pts, width=2.4, color="ink", strength=0.62)`。
- 倒影/光影 `reflection(y_water, height=340, strength=0.48, breakup=0.52, tint=None)`、`light_pool/rim_light/contact_shadow/cast_shadow`、`separate(mask, tone="paper", contrast_thresh=...)`；`arm()` 另有 `sleeve_color`/`hand_color`。

## 2. 可运行示范

```python
"""Watercolor 教学示范：暮色渡口，守灯人提灯站在木栈桥上，倒影落进河面。"""
from art import Watercolor

def build():
    w = Watercolor(2160, 1280, seed=108)
    Y0, Y_W = 660, 870

    w.gradient_wash(0, 1280, top="apricot", bottom="ink", strength=0.34, soft_bottom=24)
    w.lift(w.shape([(-40, -40), (2200, -40), (2200, 210), (0, 252)], soft=30, ragged=0.20), amount=0.82)
    w.glaze(w.shape([(0, Y0), (820, Y0 - 44), (1400, Y0 - 18), (2160, Y0 - 56), (2160, Y0 + 22), (0, Y0 + 22)], soft=16, ragged=0.30),
            "slate", strength=0.58, edge=0.28, gran=0.36)

    river = w.shape([(-20, Y0 + 10), (2180, Y0 - 8), (2180, 1300), (-20, 1300)], soft=22, ragged=0.20)
    w.glaze(river, "slate", strength=0.58, edge=0.34, gran=0.32)
    w.gradient_wash(1000, 1280, top="mist", bottom="ink", strength=0.84, soft_bottom=42)

    dock = w.shape([(850, 812), (2160, 752), (2160, 852), (780, 870)], soft=2.4, ragged=0.10)
    w.lift(dock, amount=0.60)
    w.glaze(dock, "umber", strength=0.76, edge=0.42, gran=0.30)
    hx0, hy0 = 1300, 680
    lx, ly = hx0, hy0 + 90
    bail = w.band([(lx - 20, ly - 26), (lx - 28, ly - 44), (lx - 17, ly - 62), (hx0, hy0),
                   (lx + 17, ly - 62), (lx + 28, ly - 44), (lx + 20, ly - 26)], 4.6, soft=1.2)
    cap = w.shape([(lx - 17, ly - 26), (lx + 17, ly - 26), (lx + 12, ly - 38), (lx - 12, ly - 38)], soft=1.2, ragged=0.10)
    chimney = w.rect(lx - 10, ly - 44, lx + 10, ly - 24)
    globe = w.ellipse(lx, ly, 24, 30)
    base = w.shape([(lx - 20, ly + 20), (lx + 20, ly + 20), (lx + 15, ly + 37), (lx - 15, ly + 37)], soft=1.2, ragged=0.10)
    for part, col in ((bail, "umber"), (cap, "umber"), (chimney, "ink"), (base, "umber")):
        w.glaze(part, col, strength=0.90, edge=0.42)
    w.paint_opaque(globe, "cream", alpha=0.95)
    w.glaze(globe, "ochre", strength=0.58, edge=0.52)
    w.lift(w.ellipse(lx, ly + 3, 9, 15), amount=0.78)
    w.light_pool(lx, ly, 280, 230, color="ochre", strength=0.44)
    lantern = bail | cap | chimney | globe | base
    w.mark_subject(lantern, role="hero_lantern")

    p = w.person(feet=(1400, 860), height=360, facing="left", lean=6, head_tilt=5,
                 build="sturdy", garment="apron", hair="bun", hair_color="ink",
                 coat="umber", lit_coat="slate", accent_color="ochre",
                 head_color="sand", head_shade="brick", stride=0.10)
    am = w.arm(p, target=(hx0, hy0), side="near", bend="auto", gesture="grip",
               w_shoulder=26, w_wrist=15, sleeve_color="umber", hand_color="apricot")
    hx, hy = am["hand_pos"]
    w.rim_light(p["masks"]["head_full"], light_from="left", color="cream", width=4, strength=0.60)

    w.reflection(Y_W, height=400, strength=0.48, breakup=0.48, tint="mist")

    for k in range(8):
        yy = 900 + k * 42
        w.lift(w.band([(100 + k * 135, yy), (290 + k * 135, yy + 4)], 4.2, soft=1.4), amount=0.40)
    w.light_pool(hx, 1090, 170, 100, color="ochre", strength=0.30)
    return w
```

实测 `reachable=True`、`target_delta_px=0`。**倒影时序**：`reflection(870, height=400)` 在灯/栈桥/人物之后；源带 470–870 含整灯 3634px、整身人物 26612px（含头 4465px），镜像处 99.9%/95.7% 被重写、相关 0.65；`Y_W=870` 在栈桥下沿外。**禁照抄构图**。

## 3. 本画风独有避坑

1. 倒影最后画：灯/码头/人物画完再调 `reflection()`，提前调只映空天空；倒影后 `lift(w.band(...))` 拉碎波，别画硬镜面。
2. 先浅后深、同区罩染 ≤3 层；最亮灯芯/水光用 `lift()`/`paint_opaque()` 留白，别大面积铺 `paint_opaque`。
3. 湿背景的头要 `separate(head_full)` + 向光侧 `rim_light`；浅脸压亮天空换深一档 `head_color="sand"`，否则 `person_head` 边缘告警；雨夜 slate/mist/ink、焦点 ochre/cream/terracotta，暗部 15–48%、高光 ≥16%、std ≥42。
4. 别每篇远山孤舟；轮廓用湿边 `glaze` + `separate`。
