# 逐篇录入

高赞续录按账号各选指定篇数，只补影响排名的字段，报缺口与实际选集。复用同篇完整字幕或可信媒体。核源后即跑 `prepare`，可同时取下一篇，转写和声纹跨窗排队。过程目录用 `~/.cache/hongshu-work/hongshu-content-collect/`，失败补录续原项原目录。

**主 Agent 逐篇通读、直校、定标签。** 跨窗接力先核 `draft_sha256` 再通读。禁存底稿原文，禁用正则、词表批改字词数字、定长切段或关键词打标代替判断。建议每 15–20 篇校对回读一次。

## 来源清单状态回写

独立链接不回写。仅读指定清单，缺状态列才用 `source_list.py init "$SOURCE_LIST"`。`select` 按行序选，`--gt-likes N` 大于，`--min-likes N` 至少。看 `type_counts`、`url_type`（旧选集可缺），类型以页面为准，不漏图文。续用原选集，按身份跳过完成项。核实题名传 `finalize --title`。

```sh
"$PYTHON" "$SKILL_DIR/scripts/source_list.py" select "$SOURCE_LIST" [--gt-likes N] [--unrecorded] [--exclude-file held.txt] [--limit N] --save "<本批目录/selection.json>"
"$PYTHON" "$SKILL_DIR/scripts/source_list.py" mark "$SOURCE_LIST" --manifest "$SAVED_MANIFEST"
"$PYTHON" "$SKILL_DIR/scripts/source_list.py" mark "$SOURCE_LIST" --verified-note "$COMPLETE_NOTE"
```

仅 `saved` 回读通过或核实有完整稿才选一种 `mark` 标「已录入」。门槛明确可 `--include-status 阈值以下` 补选未录项，核实后 `mark --from-status 阈值以下`。同号分轮 `--exclude-file held.txt` 仅排本项目留守或失效链接（UTF-8，每行一条，# 注释），禁排中断、登录验证或环境受阻项。无新候选即停，列累计未完成项。

## 视频与图文处理校对

默认单人。标题、文案或画面有对谈、访谈、专访、对话、连麦、采访、问答、播客、嘉宾、共创或分屏信号用 `prepare --speakers`。读稿见问答交替、人称对调或情景对白，用 `diarize --manifest <manifest.json>` 复用音频／字幕和 `asr.json` 补声纹，标说话人 1／2／3。无词级对齐的跨人段按原音语义拆分，核准归属才去待复核标记。缺声纹按语义分段并说明。共创照录并注明。

**画面核查**。按 `prepare` 的 `visual_hint`（B站逐项）跑 `visual_sheet.py <模式> --manifest <manifest.json>`。短片、`no_speech`、低密度或长文卡必扫 `overview`。强线索用 `cues`，教程或线索片加 `tail`。`audio` 默认直校，弱词看语境。定位才用 `plan`，段级时间仅供选窗。

| 内容 | 正文排版 |
|---|---|
| 纯画面或背景音配长文 | 首段 `## 画面文字`，可附 `## 作品文案`，有声底稿最后必写 `## 背景音频` |
| 口播另有独立画面信息 | 口播保持连贯，文末加 `## 画面补充`，不插口播标签 |
| 纯口播、同步字幕或装饰标题 | 只写口播原文 |

`choose_window` 或 `remaining` 逐窗核。换卡用 `window --window 起秒 止秒`（每窗≤60秒，半秒一帧），细字或疑字定点看原帧。无水印按 `pages_ms` 从左到右逐行读。逐张看完用 `review --read 相对图路径 …` 登记，漏帧、未读或不清留待核，换片或重转后重抽。遮挡模糊只标 [画面模糊/被遮挡]，禁猜填或混入补录时间、过程时码和核验说明。单独核音频，混排短稿也须保留去重底稿有效字数的 **78%**，画面不抵口播。

1. **通读**。结合标题、文案和原音核对专名、同音字、数字、否定词、序数词、重叠字与约数（如“三四个”“两三万”）。保留原话、顺序、有意义重复、英文、网址、代码和小数，禁臆改、续写、摘要、删段或用省略号代原话。按语义断句，禁机械插句号。长稿带上下文按话题分段，通读后仅在副本定向修正已核错点。
2. **复听**。`draft.txt` 无时码，查 `asr.json`。`repetition_loop` 须复听。抖音／小红书仅因重复被拦的旧视频可原目录重跑 `prepare` 验签重评。抖音模型循环可用一次 `recover --manifest`。`invalid_draft` 先恢复，仍受阻留现场单列。
3. **补缺**。`low_text_ratio` 核原音画面。`【未覆盖 X–Ys】` 或专名、地名、品牌、术语、数字、同音词存疑，统一用 `retry-excerpt --manifest <manifest.json> --clip <起秒> <止秒>`（同窗一次，复用结果，禁直调内部函数、微调重跑或手填凭证）。仍存疑须 `visual_sheet.py detail --at 秒数` 核原片字幕与画面文字（同步字幕仅校词不另附，有误不盲抄）。无画面证据禁猜填，疑词标“（此处转写存疑）”，核清去标。按语境和字幕纠成语，通顺原句不改。补齐口播，仅配乐停顿可删标。空档核清无漏转才用 `--verified-silence`，大段坏音停存单列。
4. **保存**。图文逐图核对，必要时留 `【图N】`。统一用平台脚本 `finalize --manifest <manifest.json> --reviewed <文件或-> --tags <词1> <词2>`（分两参传入，以返回 `tags` 为准），只交正文，`-` 读 UTF-8。受阻据报错修正，禁改底稿、篡改状态或借 `save-note` 绕过凭证。回读首尾、分段与七字段。改正文或标签重跑 `finalize`，保完整链接，匹配 `output_sha256` 才备份原位更新。

## 旧稿处理

合规稿沿用，属性与正文分开修。规范化先备份，按七字段映射（如 `tags→标签`）或清已知废弃项（如 `点赞数采集日期`），不动正文。未知、冲突或不明留原件。保留非空旧标签，首词超长、空标或异常单列，明确要求才统一。仅摘要、纯链接或指定替换才备份补全文。重命名先核引用，难保全留原名。

## 批末验收

`media_common.py audit-batch --dir <本批目录> [--source-list <清单.md>]`，按 `selection.json`（另存加 `--selection <路径>`）核成稿、manifest、清单与 `status`、`issues`。跨目录按身份去重，仅计有凭证时段，阶段和不作墙钟。`review` 若仅含核实保留的个别 `doubtful`，可带说明交付并留原媒体，其余缺口须处理或单列。

验收后 `media_common.py cleanup-batch --dir <本批目录>` 预览。仅将用完的下载媒体、声纹音频、登记画面和旁路视频，加 `--apply` 移入废纸篓。保留 `media_hold`、无凭证文件、原件、补转片段、底稿、元数据和失败现场。受限则保留并报告，禁永久删除。
