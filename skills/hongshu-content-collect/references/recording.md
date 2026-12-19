# 逐篇录入

高赞续录按账号各选指定篇数。只补影响排名的字段，缺项报缺口与实际选集。复用同篇完整字幕或可信媒体。取源核验后即跑 `prepare`，可同时取下一篇，转写和声纹跨窗口排队。过程目录放 `~/.cache/hongshu-work/hongshu-content-collect/`。失败续本项，补录用原目录。

**主 Agent 须逐篇通读、直校、定标签。** 跨窗口接力先核 `draft_sha256`，接收方仍须通读。禁直接保存底稿，禁用自编正则、词表批改字词数字、固定字数切段或关键词打标替代判断。建议每 15–20 篇校对回读一次。

## 来源清单状态回写

独立链接不回写。只读指定清单，缺状态列才用 `source_list.py init "$SOURCE_LIST"`。`select` 按行序选片，`--gt-likes N` 为大于，`--min-likes N` 为至少。看 `type_counts` 和 `url_type`（旧选集可缺），以页面类型为准，不跳过图文。续做复用原选集，按身份跳过已完成项。核实题名传 `finalize --title`。

```sh
"$PYTHON" "$SKILL_DIR/scripts/source_list.py" select "$SOURCE_LIST" [--gt-likes N] [--unrecorded] [--exclude-file held.txt] [--limit N] --save "<本批目录/selection.json>"
"$PYTHON" "$SKILL_DIR/scripts/source_list.py" mark "$SOURCE_LIST" --manifest "$SAVED_MANIFEST"
"$PYTHON" "$SKILL_DIR/scripts/source_list.py" mark "$SOURCE_LIST" --verified-note "$COMPLETE_NOTE"
```

两种 `mark` 选一。仅 `saved` 回读通过或既有完整稿核验无误才标「已录入」，其余保留原状态。明确门槛后可用 `--include-status 阈值以下` 补选跨线未录项，核实后用 `mark --from-status 阈值以下`。同号分轮用 `--exclude-file held.txt` 排除本项目确认留守或失效的链接（UTF-8，每行一条，# 开头为注释）。不得排除中断、登录验证或环境受阻项。无新候选即停，单列累计未完成项。

## 视频与图文处理校对

默认单人。标题、文案或画面有对谈、访谈、专访、对话、连麦、采访、问答、播客、嘉宾、共创或分屏等信号时用 `prepare --speakers`。读稿发现问答交替、人称对调或情景对白，用 `diarize --manifest <manifest.json>` 复用音频／字幕和 `asr.json` 补跑声纹，标说话人 1／2／3。无词级对齐的跨人段按原音与语义拆分，核准归属才去掉待复核标记。未配置声纹时按语义分段并说明。共创照常录入，简报注明。

**画面核查**。看 `prepare` 的 `visual_hint`（B站逐项看），用 `visual_sheet.py <模式> --manifest <manifest.json>`。短片、`no_speech`、低密度或长文卡必扫 `overview`。强线索用 `cues`，教程或线索片加 `tail` 查片尾。`audio` 默认直校，弱词结合语境判断。需要定位时才用 `plan`，段级时间仅供选窗。

| 内容 | 正文排版 |
|---|---|
| 纯画面或背景音配长文 | 首段 `## 画面文字`，可附 `## 作品文案`，有声底稿最后必写 `## 背景音频` |
| 口播另有独立画面信息 | 口播保持连贯，文末加 `## 画面补充`，不插口播标签 |
| 纯口播、同步字幕或装饰标题 | 只写口播原文 |

遇 `choose_window` 或 `remaining` 逐窗核对。换卡用 `window --window 起秒 止秒`（每窗≤60秒，半秒一帧），细字或存疑字幕用 `visual_sheet.py detail --at 秒数 …`。无水印按 `pages_ms` 毫秒从左到右逐行读。逐张看完用 `review --read 相对图路径 …` 登记，漏帧、未读或无法核清则留待核实，换片或重转后重新抽帧。模糊遮挡仅标 [画面模糊/被遮挡]，禁猜填或混入补录时间、过程时间码和核验说明。音频独立核对，混排短稿也须保留去重底稿有效字数的 **78%**，画面不抵口播。

1. **通读**。结合标题、文案和原音核对专名、同音字、数字、否定词、序数词、重叠字与约数（如“三四个”“两三万”）。保留原话、顺序和有意义重复，禁臆改、续写、摘要、删段或以省略号代原话。按语义补标点，禁机械插句号过关。保留英文、网址、代码和小数。长稿按话题带上下文分段，通读后可在底稿副本上定向修正核实的错点。
2. **复听**。`draft.txt` 不带时码，时间轴见 `asr.json`。`repetition_loop` 须复听。抖音／小红书仅因重复被拦的旧视频可原目录重跑 `prepare` 验签重评。抖音模型循环可用一次 `recover --manifest`。`invalid_draft` 须先恢复，仍受阻则保留现场单列。
3. **补缺**。遇 `low_text_ratio` 核对原音和画面。遇 `【未覆盖 X–Ys】` 或关键专名、数字存疑，用 `retry-excerpt --manifest <manifest.json> --clip <起秒> <止秒>`，同窗一次。补齐口播，纯配乐或停顿才删标。核清全部空档且无漏转才用 `--verified-silence`。结合语境与清晰字幕纠正常见成语，通顺原句不改。仅个别未核实词句标“（此处转写存疑）”，核清即去标。大段坏音缺失则停存单列。
4. **保存**。图文逐图按平台要求核对，必要时保留 `【图N】`。视频和图文均走同篇平台脚本 `finalize --manifest <manifest.json> --reviewed <文件或-> --tags <主题>`。只交正文，`-` 读 UTF-8 标准输入。受阻按报错核实修正，严禁改底稿、篡改任务状态或借 `save-note` 绕过底稿和画面凭证。回读首尾、分段与七字段。修正文或标签重跑 `finalize`，保留完整链接参数。原稿存在且与 `output_sha256` 一致才备份并原路径更新。

## 旧稿处理

合规稿沿用。保留非空历史标签，差异汇总，首词超长、空标签或结构异常单列，仅按明确要求统一。可安全映射（如 `tags→标签`）时先备份，正文逐字不动。未知属性、冲突或完整性不明则留原件报告。确属摘要、纯链接或用户指定替换才备份补全文。重命名先核引用，无法保全留原名说明。

## 批末验收

跑 `media_common.py audit-batch --dir <本批目录> [--source-list <清单.md>]`，按 `selection.json`（另存加 `--selection <路径>`）逐一核成稿、manifest、清单状态与 `status`、`issues`。跨目录补录按作品身份去重。仅计有凭证的时段，阶段之和不作墙钟。

验收后用 `media_common.py cleanup-batch --dir <本批目录>` 预览，确认只含用完的下载媒体、声纹音频、登记画面和旁路视频后加 `--apply` 移入废纸篓。保留 `media_hold`、无凭证文件、用户原件、补转片段、底稿、元数据与失败现场。受限则留存汇报，禁永久删除。
