# 账号作品清单

按主页序收视频、图文及置顶，按 ID 去重，排除广告、推荐、收藏。保留链接参数。按账号与范围分存 `~/.cache/hongshu-work/hongshu-content-collect/lists/`，只交 Markdown。

## 采集

抖音／小红书用专用 Chrome 活动页，短链交脚本解析。B站从已授权投稿批次核题。

`"$NODE" "$SKILL_DIR/scripts/browser_collect.js" list <主页HTTPS链接> <批次.json> [N] [--since-list <已有清单.md>] [--expect-min 原条数] [--tab tabId]`

- 仅最近 N 条传 N，限量批次勿跨轮复用。增量实见非置顶≥30 且连续已知≥15 即停，`incremental_caught_up` 仅报增量。
- 完成或 `bottom_stable` 核题导出。后者报实收 N（有总数报 N/M），已到底、未证实全量。禁加限、重跑或自写脚本探查。
- `stalled_before_bottom`、`step_limit` 先交付说明。后者获准才带原批与返回的 `--tab` 续滑，续页限同任务、同批路径，失效或无新增停报。
- `not_found` 单列继续，`site_restricted` 存进度暂停同平台。登录验证按入口处理，小红书设备超限先查同号互挤。

播放量不算赞。按赞选片或排序遇抖音缺赞，保存前用 `likes <批次.json> [--tab tabId]`。日期按需补一次留原样，仅按核实发布日筛选。

## 核题与封面

逐条核同篇题文。去尾话题、附加 @账号、小助手、署名、开头系列编号及悬空分隔符。句中 @人名留人名，「别@我」「请@你」留 @。封面换行、中文分句空格还原标点，保留英文、数字、专名空格。

长题不截。缺题、截断或超长多句文案用同脚本 `covers <批次.json> <缓存/covers> --ids ID1,ID2` 批看清晰题字，排除字幕、界面叠字，不逐篇开详情。难辨或受限仅据同篇文案提炼≤20字选题，设 `title_generated=true` 标「〔生成〕」，无依据待补。

## 保存与导出

批次含 `source`（url, column, observed_at, evidence）与 `records`（id, url, title, 核后设 `title_reviewed=true`，按需补 likes_display, evidence.likes, published_display, date_kind）。备注 notes，缺赞原因 notes.likes。

用 `"$PYTHON" "$SKILL_DIR/scripts/account_data.py"` 按序执行

1. `init --dir <缓存> --platform <douyin|xiaohongshu|bilibili> --homepage <本批核实的source.url>`
2. `save --dir <缓存> --input <批次.json>`
3. `export --dir <缓存> --clean-titles --output <交付目录/博主名称-平台-作品清单.md>`

导出、更新默认赞降序，同赞保序，缺赞后置，全缺按主页。导出限量用 `export --count N --sort likes`，不得超出 init 限额，最近 N 配 `--select order`，赞前 N 配 `--select likes`。可选 `--sort order|date`，`--with-date` 仅填核实发布日期，编辑日标未知。查 title_review_needed 和缺口，需明细才加 `--records`。

文件名无日期，博主取 source.account_name 或账号标识。YAML 为作者／平台／采集日期／原文链接，保留昵称（如有）、作品清单标题和序号／选题／点赞数／链接／录入状态五列。覆盖与缺口只进简报。跨任务同名异文确认才用 `--replace`，按指定另存。

## 更新已有清单

`source_list.py` 保历史、进度、自定义列。全量限指定目录，YAML 主页去 www、尾斜线和查询去重。同号采一次，`--expect-min` 取最大条数，各表独立更新。缺主页核实才用 `--allow-missing-homepage`，不找新号。

- `update <清单.md> --input <批次JSON或已保存目录> --work-dir <独立缓存>`。遇 `needs_title_review` 仅核新增、补空题后重试。`--sort order` 先主页后历史。跨线用 `--watch-min-likes N`（≥）或 `--watch-gt-likes N`（>），未知旧赞单列。
- `check <清单.md> [--before <更新前备份>]` 验表，附备份时比对丢行、状态、链接与旧题。非赞序加 `--sort order`。禁抽检或正则代验。分报新增、赞变、实采与沿用。
- `reorder <清单.md> --work-dir <独立缓存>` 仅明确删行才加 `--min-likes N`，选片用 `select`。
