# 刊物
全套`2160×2880`、唯一锁定「复古赭陶」纸本杂志风格（不设切色参数），**默认全简体中文**，仅明确要求中英对照时设`"bilingual": true`，绝不自造英文装饰。

封面：通栏刊头（左`channel_label`沿用`personal.json`，缺省`{name} · 图文笔记`，右`footer`）→ 眉题`cover_kicker`默认留空自动收紧（**纯中文严禁自拟「深度思考 · XX」类标签**，仅中英对照放英文篇名或用户明确指定时填写）→ 居中粗宋`title_lines`（优先按语义分两行，宽比>1.60×提醒；单行≥9实字或字号<220px提醒，避免上下空旷。字号`<180px`另提醒）→ 箭头点线与可选导语（中文导语末行≤3个实字且跨行时提醒；默认`cover_lead`；双语加`cover_lead_en`左英右中并排）→ 底半幅封面按来源分流：用户明确指定作封面的照片（文章截图/素材不算）直接用原色照片（`user_selected_photo: true` + `cover`，坏文件如实报错；明确使用图库照时才走`gallery_request`）；自动模式且当前窗口有可用生图工具→仅尝试 1 次强贴题 AI 叙事插画（不跑测试生图，失败/权限受限/画面不贴题→无感转暖纸掀页，不反复重试）；无生图工具（含个人版默认）→直接用`"cover_style": "folio"`内置暖纸掀页装帧，免照片、免图库，不默认抓私人生活照。已确认封面锁定，后续换窗口或正式导出沿用同来源不漂移。内页刊头印正式篇名：仅换封面底图且正文不变才用`reuse_body`配`reuse_record`，修改正式篇名需同步内页刊头时须重渲内页。

内页一版双态（刊头篇名默认取`title`/`title_lines`或`header_title`，双语用`header_title_en`）：
- **默认纯中文单栏**：`blocks`同`长文`（`text`/`heading`/`bold`/`marks`，末页附`END`），逐字核对`source_text`；**每页至少1处`marks`**（摘核心原句渲染为赭陶细下划线），先跑`--check`消漏标、跨页切断和单字落行。
- **按需中英对照（`bilingual: true`）**：`pairs: [{"en": "...", "zh": "...", "marks": [...]}]`左英右中段首齐平（英文左对齐不拉空格，中文支持赭陶下划线），超长段组报错报物理页码；**`pairs[].zh`拼接须逐字等于`source_text`**。

## 封面配图：AI 叙事插画与暖纸掀页装帧
有生图能力时优先 AI 叙事插画，但须遵守三条铁律：①**先找正文里的核心冲突，再画具体动作与后果**（例：讲反复练习的复利，画“满是红笔/墨迹修改的旧稿与正在改的新稿”，而非抽象叠石）；②**明确规避易歧义团块**（如堆叠光滑圆石/泥团等易画成怪异形状的静物）；③**换题筛选法**：把拟画的意象换到另外两篇完全不同的文章上，如果同样说得通，就说明过于泛泛——别为了有插画而硬画，直接走暖纸掀页装帧。底半幅用单主体单隐喻、零文字零水印零边框、中央75%安全区。
```text
Minimalist vintage editorial gouache and woodblock print illustration, fine matte paper grain, <单主体与具象隐喻动作>, harmonized limited palette of vintage terracotta (#8C3B2B), warm rice-paper cream (#F6EFE7), and burnished copper (#B87333), 3:2 full-bleed horizontal composition with main subject cleanly inside central 75% safe zone, strictly NO text, NO letters, NO words, NO numbers, NO signage, NO watermarks, NO borders.
```
`"cover_style": "folio"`是无生图唯一默认封面：复用同源暖米纸纹，底半幅只留右下斜掀页角（露温润古铜底层）与克制短纸影，高留白精装纸本装帧、百搭不误导。仅`刊物`支持`cover_style`（当前仅`"folio"`），与`cover`/`cover_crop`/`user_selected_photo`/`gallery_request`严格互斥（`gallery`/`gallery_state`配置测试字段不受影响）；`刊物`仍须显式指定一个封面来源（`cover_style`、`cover`或`gallery_request`），不得用假文件路径冒充照片。交付白话可换项：“可换成你指定的照片，或（有生图工具时）AI 主题插画。”

## 最小 `spec.json` 速查
无图默认（推荐，无需照片/图库/生图）：
```json
{
  "mode": "刊物", "theme": "主题短名", "version": "初稿01",
  "title": "完整标题", "title_lines": ["首行语义", "次行语义"], "cover_lead": "可选1–2行中文导语",
  "source_text": "段1原句重点\n\n段2", "publish_copy": "≤1000字发布文案",
  "blocks": [{"text": "段1原句重点", "marks": ["原句重点"]}, {"text": "段2"}],
  "cover_style": "folio"
}
```
> 指定照片改传`"user_selected_photo": true, "cover": "/照片或插画路径"`；明确用图库改传`"gallery_request": "/输出目录:1"`；中英对照加`"bilingual": true`、`header_title_en`/`cover_lead_en`（可选`cover_kicker`），正文改`"pairs": [{"en": "English.", "zh": "段1原句重点", "marks": ["原句重点"]}]`。
