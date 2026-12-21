# 图库、朋友圈与字幕
配置 `gallery` 指向含 `assets[].id/source` 的清单，可手填 `scene/mood`，编号稳定。朋友圈、字幕、长文封面和明确指定图库的刊物共用轮换。默认用图须传 `gallery_request`，已有照片路径也按请求领取。同次复用，换照增加冒号后的次数，新照重做裁切与保护框。试选与预览不占轮换，正式出稿才登记，优先错开场景。测试另传隔离 `gallery_state`。
- 本次用户指定的照片用 `user_selected_photo: true` 和图片路径，换单不继承。无图库先用一张指定照，后续需轮换可补 5～10 张。备忘录、指定照片不推进轮换。
- `scripts/render.py --gallery-sheet --out 联系表.png` 看编号与标签，可加 `--spec 输入.json` 指定配置。多篇独立预览可传 `exclude_gallery_ids: ["01","02"]` 避开本批已选图，核过全部预览并满足确认要求后，集中逐篇导出。

## 图片与坐标
默认 2160×2880。原片优先全景，`crop`（截图）、`cover_crop`（封面）、`background_crop`（底图）用 EXIF 转正后原片像素。字幕 `face_keepout` 在最终画布逐一框住头脸。矩形均用左上原点、整数 [左,上,右,下]，右下不含。单轴只动该轴，放大注明锚点。
- 朋友圈单张不拆页，截图保头像、昵称、格式和全部正文，去配图与 UI。偏左、左右约 5% 安全边，露头发、脸与手势。贴片微圆角柔影，底部留白不足自动补齐。程序验裁框与像素，预览逐字核对。扩图须获准，含旧扩图均回贴原片核衔接。
- 字幕白条可遮躯干，避开头脸。顶部默认 216，过高时上移至最小 100（1086 宽基准，等比换算），不缩字，换照或分节。短金句用单张，长朋友圈挤占画面、影响字或人脸时改连续字幕，按原段人工分节。缺标题先出图，交付附三条备选。

## 最小输入
顶层共用 `theme`、`version`、完整 `source_text` 和发布正文 `publish_copy`。获准精简才另设顶层 `image_text`。有标题填 `title`。
- 朋友圈加 `"mode":"朋友圈","screenshot":"截图.png","crop":[0,299,1320,884],"gallery_request":"输出目录:1"`。可选 `placement: {"x":176,"y":430,"width":1760}` 为最终画布的贴片左上角及宽度，省略 y 时按高度上移。
- 单张字幕加 `"mode":"字幕","gallery_request":"输出目录:1","canvas":[2160,2880],"face_keepout":[[1500,400,2100,1200]]`，无头脸用空数组。旧单页有保护框须写原 `canvas`。用 `reuse_record` 改版沿用记录尺寸，另指定高清画布会自动换算旧保护框，原片裁框不变。
- 连续字幕示意如下。页内用 `gallery_request` 或指定 `background`，逐页检查裁切和头脸。按 `paragraph_separator`（默认两个换行）连接须等于上图全文。单段跨页时续页标 `continue_previous: true`，直接续接。可选 `line_breaks` 逐段给段内递增字符偏移，空数组自然折行。微调单页只改该页输入，整套复检导出。

```json
{
  "mode":"字幕","theme":"练习","version":"初稿01",
  "source_text":"先试一次。\n\n再看看结果。","publish_copy":"先试一次。\n\n再看看结果。",
  "pages":[
    {"text":"先试一次。","gallery_request":"输出目录#p01:1","face_keepout":[[1390,380,2100,1120]]},
    {"text":"再看看结果。","gallery_request":"输出目录#p02:1","face_keepout":[[1500,710,2000,1400]]}
  ]
}
```

## 维护
`scripts/render.py --maintain 成品目录` 后组合 `--publish-title "发布标题"`、`--publish-copy-file 正文.txt`、`--date YYYY-MM-DD`、`--adopt`。正文文件不含标题。仅改发布信息、目录日期前缀与引用或采用状态。画面篇名和成品 PNG 保持原样。
