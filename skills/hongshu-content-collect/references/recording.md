# 逐篇录入

核源即 prepare，复用同篇完整字幕或可信媒体，可并取下篇。转写与声纹跨窗排队。缓存 `~/.cache/hongshu-work/hongshu-content-collect/`，失败原目录续办。遇在途先等，按最新凭证续办。

## 视频与图文处理校对
主 Agent 逐篇直校定标签，跨窗核 draft_sha256。禁底稿直存、词表或正则批改、定长切段、关键词打标。建议每 15–20 篇回读。图文逐图核，必要时留【图N】，直接按保存步骤交稿。

### 视频
按题文原音核专名、同音字、数字、否定、序数、重叠字及约数（三四个、两三万）。原序保留原话、有效重复、英文、网址、代码和小数。禁臆改、续写、摘要、删段、省略或机械断句。长稿通读后在底稿副本按语义分段校对，直接传副本。
- 看 review_hints 和 visual_hint（B站逐项）。单簇、未对齐、三人、密集短句或高频换人均回听。audio 默认直校，强画面线索须核 cues，弱词看语境。短片、no_speech、低密度或长文卡必核全片 overview，单帧不可代替。
- 口播连贯无标签。独立画面增量末附 `## 画面补充`，同步字幕、装饰标题不加。纯画面或背景音配长文依次写 `## 画面文字`、可选 `## 作品文案`，有声底稿必附 `## 背景音频`。混排口播仍须保留去重有效字数的 78%。仅画面优先、≤60秒、底稿去重不足150字的纯背景歌无口播短片，核完 overview 和 tail 才可在背景音频写“背景歌曲，无作者口播。”并加 --verified-silence。

## 保存
先做适用核查，再用平台脚本 `finalize --manifest <manifest.json> --reviewed <文件或-> --tags <词1> [词2]`。1–2 词分参传，只交正文，- 读 UTF-8。跨窗先加 --dry-run 核正文散列、预计路径和标签，不写稿或备份。按报错修正，禁改底稿、状态或借 save-note 绕过。回读首尾、分段、七字段和返回 tags。

## 按需核查
- 声纹默认单人。题文或画面见对谈、专访、访谈、连麦、采访、问答、播客、嘉宾、共创或分屏用 `prepare --speakers`。B站手传字幕先单验，或稿中发现对白、人称互换，用 `diarize --manifest <凭证>` 补声纹，标说话人 1／2／3。跨人段缺词时码按原音语义拆，核准才去待复核标记。缺声纹按语义分段并说明，共创照录注明。
- 画面用 `visual_sheet.py <模式> --manifest <凭证>`。plan 定位，≤180秒准备时提示至多五处切屏，长片按需加 --scan-scenes。scene_scan 失败或跳过都不证明无切屏。段级时间仅选窗。
- 本地真视频轨含旁路必核最后两秒，内嵌封面不算。全幅帧够密或极少帧全抽已读可复用，否则 tail 看一页九帧，留意短卡、黑场或淡出前一刻。片尾不能代全片或线索窗。
- choose_window、remaining 逐窗核。持续绘图、坐标展开或数字悬空看后续定格。换卡用 `window --window 起秒 止秒`（≤60秒，半秒一帧），细字表格看 `detail --at 秒数`，仍难辨加 `--crop X Y W H`（旋转后左上角及宽高，0–1000 千分比）。裁剪不计全幅，禁另存未登记裁图。无水印按 pages_ms 逐行从左读。
- 全幅和局部逐图读完用 `review --read 相对图路径 …` 登记，无增量也登记。漏帧、未读或不清待核，换片重转须重抽。遮挡标 [画面模糊/被遮挡]，禁猜填、混入补录时间、过程时码或核验说明。
- repetition_loop 查 asr.json 时码复听，真实短重复用同篇补转覆盖原段复现，仅重复被拦可原地 prepare 验签重评。抖音循环可用一次 `recover --manifest <凭证>`。invalid_draft 先恢复，仍受阻保留现场单列。
- low_text_ratio 核原音画面。【未覆盖 X–Ys】或地名、品牌、术语、数字等存疑用 `retry-excerpt --manifest <凭证> --clip 起秒 止秒`，多窗追加 --clip 一次批转。等锁可通读核图，同窗只转一次，禁直调内部函数、微调重跑或手填凭证。逐窗核结果，仍疑必查 detail 字幕画面，禁盲抄。无证据标“（此处转写存疑）”，核清去标。成语据语境字幕纠正，通顺不改。补齐口播，纯配乐停顿可删标，无漏转才用 --verified-silence，大段坏音停存单列。

## 来源清单状态回写
仅指定清单用 `"$PYTHON" "$SKILL_DIR/scripts/source_list.py"`，缺状态列先 `init <清单>`。高赞续录分账号选足，仅补排名字段，报实选与缺口。
- `select <清单> [--gt-likes N] [--unrecorded] [--exclude-file held.txt] [--limit N] --save <本批目录/selection.json>` 按行选，至少 N 赞用 `--min-likes N`。type_counts、url_type 仅参考，按页面核类型含图文。续选集按身份跳过已录。旧题重复、截断或空格分句据同篇修正后传 finalize --title。
- held.txt 仅列本项目留守或失效链接（UTF-8 每行一条，# 注释），禁排中断、登录或环境受阻项。无新候选即停，列累计未完成项。
- 回读 saved 或核实完整旧稿后 `mark <清单> (--manifest 凭证 | --verified-note 成稿)`。明确门槛用 --include-status 阈值以下 补选，标记加 --from-status 阈值以下。

## 批末验收
`media_common.py audit-batch` 与 `media_common.py cleanup-batch` 必须沿用同一组范围参数：
`--dir <本批目录> --output-dir <正式目录> [--source-list <清单.md>] [--selection <选集.json>]`
- 按最新批审、成稿散列与 selection.json 核稿、凭证、清单、status、issues、output_dirs。核 selection_bound，未绑定须说明。metrics 可抽检口播保留率，--summary 省逐篇指标。跨目录按身份去重，有凭证才计时，阶段和不作墙钟。仅余核实的零星 doubtful 可说明交付并留原媒体，其余处理或单列。
- 先预览核 selection_bound、source_list_checked。--apply 仅移入废纸篓，含已用下载、声纹音频、登记画面、旁路视频及临时凭证、旧画面和 B 载荷。files=[] 只表示无合格登记件。保留存疑主媒体、未登记件、原件、补转与底稿。受限留存，禁永久删除。
- --final 先盘点五类，核准再加 --apply。仅额外回收验签干净稿的补转 clip.wav（旧版核底稿、转写与 PCM）、有凭据的冗余声纹 WAV 和已核销登记件。

## 旧稿处理
- 补声纹用 `diarize --allow-saved --manifest <凭证>`，保留原底稿，核 draft.speakers.txt 后重新 finalize 才能标记回收。返工验原散列、备份、原位更新。仅明确替换同篇正式稿加 `--replace-existing <原稿> --replace-sha256 <改前散列>`，用可信回执或备份，禁盲算。核新落点，保留暂存稿。
- 属性正文分修。先备份，按七字段映射（tags→标签）或清废项（点赞数采集日期），保正文与非空标签。异常单列，明确要求才统一。未知、冲突留原件。仅摘要、纯链接或指定替换才补全文。重命名先核引用，难保全留原名。
- 已清媒体禁 --fetch。用 `media_common.py recheck-media --manifest <凭证> [--need both|audio|video]`，抖音、小红书补取加 `--source <同篇 fresh.json>`，B站同分 P。核身份时长，分流配对，共享四次，复用在位轨。旧版已清主媒体附 `--cleanup-receipt <实际回收回执>`，异常丢失停。复验轨用 `visual_sheet.py probe|overview|tail|window|detail --manifest <凭证> --recheck`，仅比对，不替换原证据或计已读。

## 历史核销
仅明确核销用 `media_common.py retire-stale --manifest <凭证> --reason <原因>`。skipped、removed-ad 加 --note <说明>，已保存禁 skipped，广告原稿须已移除。superseded 加 --formal-note <同篇正式稿>，旧稿非正式或已移除，新稿无存疑或缺口。兄弟 stage 加 `--dir <批次根目录>`，旧稿在内、新稿在外。stale-retry 仅标记无 PID 且无结果的遗留补转或已确认进程退出的复验，保记录和预算。
