# 图库、朋友圈与字幕
配置`gallery`指`assets[].id/source`原片清单。朋友圈/字幕/图解封面/长文封面/明确使用图库照时的刊物封面共用配置旁`gallery-state.json`：已配图库时默认用图即使已有`background`/`cover`也须按编号循环领取；必填`gallery_request`=主记录路径:选图次数（同次复用、换图加1）。仅本次用户明确指定图（含首次试做先发1张照）才设`user_selected_photo: true`并传图片路径，新单不从旧记录继承；仅`reuse_body`沿用旧记录已确认封面时按旧记录继承。备忘录/图解仅正文/指定图不推进。无图库时凭1张指定照即可出首稿，后续需轮换再建议补5～10张原片建图库。测试另设`gallery_state`；同原片留裁切、换原片清旧裁切，采用号回主记录。
朋友圈/字幕短文顶部216px（1086宽基准）；文案超高缩至100，不缩字，仍不够则分页。原片优先全景，不适配顺延，真字重。
朋友圈保头像至正文末行/昵称/格式/白底，去配图/UI；偏左、左右约5%安全边，完整露头发/脸/手势，余景居中。单轴只动该轴，放大注明锚点；不足调取景/换照。扩图获准才做，含旧扩图均回贴原片核衔接。
字幕躯干可遮、头脸不可遮；最终画布真实头脸整数半开框`face_keepout`与白底字条零相交；不适配换图/分页，不扩背景。

## 最小 `spec.json` 速查
- **朋友圈**：`{"mode":"朋友圈","theme":"主题","version":"初稿01","title":"标题","source_text":"完整原文","publish_copy":"发布文案","screenshot":"/截图路径","crop":[x0,y0,x1,y1],"gallery_request":"/输出目录:1"}`（可选`placement:{"x":176,"width":1760}`、`background_crop`）
- **字幕**：`{"mode":"字幕","theme":"主题","version":"初稿01","title":"标题","source_text":"完整原文","publish_copy":"发布文案","face_keepout":[[x0,y0,x1,y1]],"gallery_request":"/输出目录:1"}`（可选`image_text`、`line_breaks`、`background_crop`）
> 无图库指定单照改传`"user_selected_photo": true, "background": "/照片路径"`。
