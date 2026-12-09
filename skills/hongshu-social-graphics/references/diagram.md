# 图解
全文主线有明确结构模型，且≥2页不同图形骨架能串起核心论证时选`图解`。口语铺垫不降级；只有局部对照或三步法时按主线选`长文`/`备忘录`。全套`2160×2880`暖米白（`#FAF8F4`），系统无衬线。
封面`title_lines`逐字保留已确认标题（只去逗号），按自然语义分1–2行，避开劈词，尽量均衡，核心词置次行橙字。仅获准才精简封面大字，`publish_title`保留完整原标题。15–20字自然断行后仍提示字号偏小时，按最顺断行出图并在交付时说明可按需精简。单行`cover_subtitle`默认留空，仅应用户要求填写，不自拟、不继承长文固定副题。
内页：`pages[]`含`title`（可选正整数`number`，无编号标“前言”；同章续页沿用）、`upper`段数组、`diagram`图形、`lower`段数组及`marks`重点原句数组（文内半高暖杏荧光笔，不设底部结论条）。所有内页`upper`+`lower`须逐字承接完整原文（严禁未经同意删段、掐头去尾、跳过开场白或删去首句只留页标题；仅`diagram`框内短标签可提炼，仅获准精简才存`image_text`）。
按页义选 `diagram.kind`，相邻页默认换型。关系、对象、单位与数值依原文，出图前用 `--check` 回查。
- `columns`、`timeline`：`items[].title/sub/highlight`，分栏另可加 `caption`。 `branch`：`root` + `branches[].title/sub/highlight`。
- `versus`：`left`、`right` 各含 `tag/title/sub`，中间可设 `op`。左 ✕ 划线、右 ✓ 对勾，仅用于误区与正解；中性并列用 `columns` 或 `branch`。
- `funnel`：`layers[].title/note`，至少2层。 `venn`：`items` 为2–3个字符串或含 `title` 的对象，`center` 不超过8字。 `cycle`：`center` + 3–4个 `items[].title/highlight`。
- `bars`：`cols[].header/value/sub/ratio/highlight`，仅同单位真实可比数值，默认按数值计算柱高。独立插图用 `kind: "image"` + `image`（可加 `caption`），并记提示词。
排版按上下正文与图形高度自适应留白，按上4下6黄金视觉重心排布，严禁文字压线或底部悬空断层。

## 最小 `spec.json` 字段速查（免翻源码）
```json
{
  "mode": "图解", "theme": "主题", "version": "初稿01",
  "title": "完整标题", "publish_title": "完整标题", "title_lines": ["首行黑字", "次行橙字"],
  "source_text": "上段原句重点\n\n下段", "publish_copy": "≤1000字发布文案", "gallery_request": "/输出目录:1",
  "pages": [{"number": 1, "title": "章题", "upper": ["上段原句重点"], "diagram": {"kind": "versus", "op": "VS", "left": {"tag": "误区", "title": "旧做法", "sub": "简述"}, "right": {"tag": "正解", "title": "新做法", "sub": "简述"}}, "lower": ["下段"], "marks": ["原句重点"]}]
}
```
> 无图库指定封面照改为`"user_selected_photo": true, "cover": "/照片路径"`；无封面纯内页省去`gallery_request`/`cover`。
