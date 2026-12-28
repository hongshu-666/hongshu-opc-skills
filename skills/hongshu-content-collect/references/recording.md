# 逐篇录入

高赞续录分账号选足指定篇数，仅补排名所需字段，报实选与缺口。复用同篇完整字幕或可信媒体，核源即 `prepare`，可并取下篇。转写与声纹跨窗排队。缓存 `~/.cache/hongshu-work/hongshu-content-collect/`，失败原目录续办。

**主 Agent 逐篇通读、直校、定标签。** 跨窗先核 `draft_sha256`。禁底稿直存、正则或词表批改、定长切段、关键词打标。建议每 15–20 篇回读。

## 来源清单状态回写

仅回写指定清单。用 `"$PYTHON" "$SKILL_DIR/scripts/source_list.py"`，缺状态列先 `init <清单>`。

- `select <清单> [--gt-likes N] [--unrecorded] [--exclude-file held.txt] [--limit N] --save <本批目录/selection.json>` 按行选，至少 N 赞改用 `--min-likes N`。type_counts、url_type 仅供参考，按页面核类型，含图文。续原选集按身份跳过已录。复核旧题，重复、截断或空格分句按同篇证据修正后传 `finalize --title`。
- `held.txt` 只列本项目留守或失效链接（UTF-8，每行一条，# 注释），禁排中断、登录验证或环境受阻项。无新候选即停，列累计未完成项。
- 回读 saved 或核实完整旧稿后 `mark <清单> (--manifest 凭证 | --verified-note 成稿)` 标已录入。明确门槛用 `--include-status 阈值以下` 补选，标记加 `--from-status 阈值以下`。

## 视频与图文处理校对

默认单人。题文或画面见对谈、专访、访谈、对话、连麦、采访、问答、播客、嘉宾、共创或分屏用 `prepare --speakers`（B站手传字幕先单独核验，再补声纹）。稿中问答、人称互换或对白用 `diarize --manifest <manifest.json>` 复用同篇材料补声纹，标说话人 1／2／3。跨人段缺词时码按原音语义拆，核准才去待复核标记。缺声纹按语义分段并说明，共创照录注明。

按 `visual_hint`（B站逐项）跑 `visual_sheet.py <模式> --manifest <manifest.json>`。短片、no_speech、低密度或长文卡必扫 overview，强线索用 cues，教程或线索片加 tail。audio 默认直校，弱词看语境。定位才用 plan，段级时间仅供选窗。

- 纯画面或背景音配长文先写 `## 画面文字`，可附 `## 作品文案`，有声底稿末尾必附 `## 背景音频`。
- 口播连贯无标签，独立画面信息末附 `## 画面补充`，同步字幕、装饰标题不加。口播单验，混排短稿也须保留去重有效字数的 **78%**。

choose_window 或 remaining 逐窗核。持续画图、坐标展开或数字悬空（如“这个数字来到了”）用 `window` 或 `detail --at` 核后续成图定格帧。换卡用 `window --window 起秒 止秒`（每窗≤60秒，半秒一帧），细字疑字看原帧。无水印按 pages_ms 逐行从左读。逐张看完用 `review --read 相对图路径 …` 登记，漏帧、未读或不清待核，换片或重转须重抽。模糊遮挡标 [画面模糊/被遮挡]，禁猜填或混入补录时间、过程时码和核验说明。

1. **通读**。据题文原音核专名、同音字、数字、否定词、序数词、重叠字及约数（三四个、两三万）。原序保留原话、有效重复、英文、网址、代码和小数。禁臆改、续写、摘要、删段、省略或机械断句。长稿通读后优先在底稿副本按语义分段、定点校对，直接传副本，免重输出全文。
2. **复听**。repetition_loop 查 asr.json 时码复听。抖音／小红书仅重复被拦的旧视频可原地 prepare 验签重评。抖音循环可用一次 `recover --manifest`。invalid_draft 先恢复，仍受阻留现场单列。
3. **补缺**。low_text_ratio 核原音画面。遇【未覆盖 X–Ys】或专名、地名、品牌、术语、数字、同音词存疑用 `retry-excerpt --manifest <manifest.json> --clip <起秒> <止秒>`。同窗一次，复用结果，禁直调内部函数、微调重跑或手填凭证。仍疑必用 `visual_sheet.py detail --at 秒数` 核字幕与画面文字，禁盲抄。无证据不猜，标“（此处转写存疑）”，核清去标。据语境字幕纠成语，通顺不改。补齐口播，纯配乐停顿可删标。无漏转才用 `--verified-silence`，大段坏音停存单列。
4. **保存**。图文逐图核，必要时留【图N】。平台脚本 `finalize --manifest <manifest.json> --reviewed <文件或-> --tags <词1> <词2>`（标签分两参传入）。只交正文，`-` 读 UTF-8。受阻按报错修正，禁改底稿、状态或借 save-note 绕过。回读首尾、分段及七字段，核返回 tags。改稿或标签重跑 finalize，保链接，匹配 output_sha256 才备份原位更新。

## 旧稿处理

属性正文分修。规范化先备份，按七字段映射（tags→标签）或清已废项（点赞数采集日期），保正文。未知、冲突留原件。保留非空标签，首词超长、空标等异常单列，按明确要求统一。仅摘要、纯链接或指定替换才备份补全文。重命名先核引用，难保全留原名。

## 批末验收

以最新实跑 `media_common.py audit-batch --dir <本批目录> [--source-list <清单.md>]` 和最新成稿散列为准。按 selection.json（另存加 `--selection <路径>`）核成稿、manifest、清单、status、issues。`metrics` 含口播保留率，供抽检。跨目录按身份去重，有凭证才计时，阶段耗时之和不作墙钟。仅余核实的零星 doubtful 可说明交付并留原媒体，其余处理或单列。

验收后同脚本 `cleanup-batch --dir <本批目录>` 预览，`--apply` 仅将用完的下载媒体、声纹音频、登记画面与旁路视频移入废纸篓。保留 media_hold、无凭证文件、原件、补转片段、底稿、元数据与失败现场。受限留存并报告，禁永久删除。
