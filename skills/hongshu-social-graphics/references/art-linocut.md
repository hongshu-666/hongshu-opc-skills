# 刊物代码作画指南 · Linocut（暖纸双色现代木刻版画）

适用题材：强冲突/人性博弈/犀利观点/反直觉洞察。暖米纸底 + 深墨主版 + 1–2 个轻微错版套色版；大胆黑白块面、粗犷 V/U 刀痕与反白边，细排线缩图糊成灰泥。`2160×1280`｜零文字数字图表｜启用见 journal.md。

> **红线锚点**：先读 [journal.md](journal.md)「公共规则」；统一 IK、双臂分 near/far、道具贴 hand_pos、禁自画细手指/文字/照抄示例。

## 1. 本画风专属 API 速查

- 三块版 `key/spot/spot2`（印序 `spot2→spot→key`）：`ink(mask, halo=0.0)`；`carve(mask, chatter=0.22, angle=0.0, block="key")` 在指定版挖掉（`block="key"|"spot"|"spot2"`，`chatter` 仅 `key`）；`accent(mask, color="spot"|"spot2", carve_key=False)`；`halo(mask, width=5.5, carve=True, block="key", avoid=None)`（`carve=False` 粗黑边）。
- 刀痕 `gouge(pts, width=5.0, tool="v"|"u"|"knife"|"brush", carve=True, clip=None)`、`hatch(region, angle=0.0, spacing=15.0, width=4.6, dash=..., gap=..., carve=True, grad=None)`、`flow(region, angle=15.0, n=70, length=..., width=..., wave=10.0, carve=True)`；形状 `poly/rect/circle/ellipse/rrect/blob/tube`。
- 人物 `person(..., coat_spot="spot"|"spot2"|None, head_light=True, halo_w=6.5)`、`arm(..., spot=None, halo_w=4.5, light_hand=True)`。
- **套色挖白**：`carve(mask, block="spot")` 刻套色版非主版，暖纸白从红/黄透出（折痕/高光/雨丝）；底下有主版黑墨先 `carve(mask)` 清掉再 `accent(...)`。

## 2. 可运行示范

```python
"""Linocut 教学示范：她逆着狂风后仰，把固定篷布的绳子拉紧。"""
from art import Linocut

def build():
    L = Linocut(2160, 1280, seed=55, key_color="ink", spot_color="terracotta", spot2_color="ochre")

    sky = L.poly([(0, 0), (2160, 0), (2160, 660), (0, 740)])
    L.ink(sky)
    L.flow(sky, angle=168, n=90, length=(110, 320), width=(4.5, 8.5), wave=18, carve=True)
    L.carve(L.circle(1540, 235, 112), chatter=0.08)
    L.accent(L.circle(1540, 235, 108), color="spot2")

    ground = L.poly([(0, 740), (760, 690), (1460, 708), (2160, 650), (2160, 1280), (0, 1280)])
    L.carve(ground, chatter=0.30, angle=-5)
    L.hatch(ground, angle=-5, spacing=24, width=4.6, dash=(90, 220), gap=(36, 90), carve=False, grad="bottom")

    tarp = L.poly([(1330, 600), (1372, 430), (1510, 310), (1760, 258), (1998, 300),
                   (2120, 420), (2100, 560), (1930, 646), (1760, 608), (1608, 690), (1460, 646)], smooth=True)
    L.halo(tarp, width=8.0, carve=True)
    L.carve(tarp, chatter=0.0)
    L.accent(tarp, color="spot")
    folds = (L.tube([(1410, 596), (1560, 512), (1740, 458), (1980, 430)], 26, 4)
             | L.tube([(1570, 652), (1740, 568), (1980, 502)], 24, 3)
             | L.tube([(1760, 612), (1900, 556), (2040, 520)], 20, 3))
    L.carve(folds, chatter=0.0, block="spot")          # 套色挖白：只在 spot 版挖，露出暖纸
    L.halo(tarp, width=4.2, carve=False)

    p = L.person(feet=(820, 1090), height=640, facing="right", lean=-16, head_tilt=8,
                 build="sturdy", garment="coat", hair="cap", coat_spot=None, head_light=True,
                 halo_w=7.0, coat_flare=1.10, stride=0.26)
    am = L.arm(p, target=(960, 680), side="near", bend="auto", gesture="grip",
               w_shoulder=50, halo_w=5.0, light_hand=True)
    hx, hy = am["hand_pos"]

    rope = L.tube([(hx - 22, hy + 14), (hx, hy), (1060, 646), (1200, 618), (1336, 600)], 13, 9)
    L.ink(rope, halo=4.0)

    L.carve(am["masks"]["hand"], chatter=0.0)
    L.halo(am["masks"]["hand"], width=3.0, carve=False, block="key", avoid=p["masks"]["torso"])
    L.carve(am["masks"]["thumb"], chatter=0.0)
    L.halo(am["masks"]["thumb"], width=2.6, carve=False, block="key", avoid=p["masks"]["torso"])

    L.hatch(L.poly([(470, 1078), (930, 1078), (800, 1182), (300, 1182)]), angle=-8, spacing=14, width=4.5, carve=False)
    return L
```

实测 `reachable=True`、`target_delta_px=0`。篷布走 `spot` 版：`carve(folds, block="spot")` 在 spot 版挖掉 17,695px，终稿折痕亮度 0.86 vs 未刻红版 0.32；绳先画再用 `am["masks"]["hand"]`/`["thumb"]` 刻回描边，`hand∩rope=541px`。**禁照抄构图**。

## 3. 本画风独有避坑

1. 套色只点睛：`spot/spot2` 只落 1–3 处焦点；`carve(..., block="spot")` 须在 `accent(..., "spot")` 之后，否则白刻痕被填红。
2. 握持遮挡：道具画在手臂之后会盖手；用 `carve(am["masks"]["hand"], chatter=0.0)` 与 `["thumb"]` 刻回，再 `halo(..., carve=False)` 描边，`avoid=p["masks"]["torso"]`。
3. 黑压黑先 `halo(mask, width=6–8, carve=True)`；`arm` 的 `halo_w` 自动避开躯干；别刻太细（`hatch(spacing=14–22, width=3.8–6.5)`），暗部 15–48%、留白 ≥16%、std ≥42。
4. `head_light=True` 留纸白脸；`coat_spot` 先 `carve(torso)` 再 `accent`。
