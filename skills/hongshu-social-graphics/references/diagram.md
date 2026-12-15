# 图解
全套`2160×2880`暖米白（`#FAF8F4`），系统无衬线。封面`title_lines`逐字保留已确认标题（只去换行处的行尾逗号，保留行内逗号），按完整语义分1–2行，避开劈词：前提/现象/条件类优先置首行，核心问题或结论完整置次行橙字，允许上短下长，不为凑等宽拆散语义；仅获准才精简或改字，`publish_title`保留完整原标题。15–20字自然断行后仍提示字号偏小时，按最顺断行出图并在交付时说明可按需精简。单行`cover_subtitle`默认留空，仅应用户要求填写，不自拟、不继承长文固定副题。
内页：`pages[]`含`title`（可选正整数`number`，无编号默认“前言”；同章续页沿用，可加“（续）”；异题同号或逆序报错，跳号、首号非1或编号后无号提醒）、`upper`段数组、`diagram`图形、`lower`段数组及`marks`重点原句数组（文内半高暖杏荧光笔，不设底部结论条）。`upper`+`lower`须逐字承接完整原文（严禁擅自删段、掐头去尾或跳过开场白；仅`diagram`短标签可提炼，仅获准精简才存`image_text`）。有图内页默认把`diagram`穿插在正文中间（逗号、顿号、分号、冒号结段报错，按完整句界分置`upper`和`lower`，逐字不改原文），禁止整套连续沉底（`lower`留空）；`--check`遇连续或过半有图页沉底时会发提醒。
按页义选`diagram.kind`，相邻页宜换型。必填字段如下，方括号内可选，`--check`核对数值与原文（“个”转具体计数词时核实指代）：
- `columns`、`timeline` 用 `items[].title` [`sub/highlight`，分栏可加`caption`]。`branch` 用 `root` 和 `branches[].title` [`sub/highlight`]。
- `versus` 用 `left.title` 和 `right.title` [各自`tag/sub`，居中`op`]。左✕右✓只用于误区与正解，纯故事反转或中性对照用`columns`或`branch`。
- `funnel` 用≥2层 `layers[].title` [`note`]。`venn` 用 `center`（≤8字）和2–3项 `items`（字符串或含`title`对象）。`cycle` 用3–4项 `items[].title` [`highlight`，中心`center`建议≤8字]。
- `bars` 用 `cols[].header/value` [`sub/highlight`]，限同单位真实可比数值，按值算柱高。`image` 用 `image` [`caption`]，另记提示词。
全套内页正文统一70–84px；`--check`列字号和决定字号的成品页码。70px仍超高时按句拆续页、保原文顺序，并给续页补选原句高亮。

## 最小 `spec.json` 速查
```json
{
  "mode": "图解", "theme": "主题", "version": "初稿01",
  "title": "完整标题", "title_lines": ["首行黑字", "次行橙字"],
  "source_text": "上段原句重点\n\n下段", "publish_copy": "≤1000字发布文案", "gallery_request": "/输出目录:1",
  "pages": [{"number": 1, "title": "章题", "upper": ["上段原句重点"], "diagram": {"kind": "versus", "op": "VS", "left": {"tag": "误区", "title": "旧做法", "sub": "简述"}, "right": {"tag": "正解", "title": "新做法", "sub": "简述"}}, "lower": ["下段"], "marks": ["原句重点"]}]
}
```
> 无图库指定封面照改传`"user_selected_photo": true, "cover": "/照片路径"`；无封面纯内页省去`gallery_request`/`cover`。
