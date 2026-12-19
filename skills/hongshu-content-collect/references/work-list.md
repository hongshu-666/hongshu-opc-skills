# 账号作品清单

按主页顺序收视频与图文（含置顶），按 ID 去重，排除广告、推荐和收藏。保留访问参数。按账号和采集范围在 `~/.cache/hongshu-work/hongshu-content-collect/lists/` 各建独立缓存，交付目录只放最终 Markdown。

## 采集

抖音／小红书用专用 Chrome 活动页，抖音分享短链只交脚本解析，不用浏览器直开。全部作品不限量，只有「最近 N 条」在命令末尾加 `N`。B站仅用已授权的投稿批次，从核题开始。

```sh
"$NODE" "$SKILL_DIR/scripts/browser_collect.js" list "<主页 HTTPS 链接>" "<缓存/批次.json>" [--expect-min <原清单条数>] [--tab <tabId>]
```

- `limit_reached / count_reached / explicit_end` 进入核题与导出。
- `bottom_stable` 直接核题导出，禁重跑 `list`、提高上限或自写浏览器／CDP 脚本探查。报「实收 N 条，已到页面底部，平台未提供全量证明」，有总数不足时报 N/M。
- `stalled_before_bottom / step_limit` 先交付已有结果并说明原因，仅用户明确续采时复用原批。禁自行重跑或写浏览器脚本。
- `not_found` 单列不可见，继续其他作品。`site_restricted` 保存进度，暂停本平台批量访问。仅有 `tab_kept_open` 和 `tab_id` 才请用户在原页处理或换号，带 `--tab` 续采。小红书「电脑设备登录超限」先确认其他浏览器是否登录同号。

点赞取页面标注值，抖音播放量不能当赞。明确要按赞选片或排序且缺赞时，保存前用 `"$NODE" "$SKILL_DIR/scripts/browser_collect.js" likes "<缓存/批次.json>" [--tab <tabId>]`。日期按需补读一次，保留原样，时间范围以核实的发布日期为准。

## 核题与封面

逐条核对同篇标题、选题或卡片文案。去句尾话题、附加 @账号、平台小助手、署名尾缀、开头系列编号和悬空分隔符。句中 @人名保留人名，「别@我」「请@你」保留 @。封面换行与可辨的中文空格分句还原自然标点，保留英文、数字、专名空格。

正常长题不截断。缺题、截断或超长多句文案按 ID 批看静态封面，不逐篇开详情。

```sh
"$NODE" "$SKILL_DIR/scripts/browser_collect.js" covers "<缓存/批次.json>" "<缓存/covers>" --ids "<待核ID1,ID2,...>"
```

只取看清的题字，排除字幕与界面叠字。看不清或受限时仅据同篇文案提炼 ≤20 字选题，设 `title_generated=true` 显示「〔生成〕」，无依据待补。核题后逐条设 `title_reviewed=true`。

## 保存与导出

批次含 `source`（`url、column、observed_at、evidence`）和 `records`（`id、url、title、title_reviewed`，按需补 `likes_display、evidence.likes、published_display、date_kind`）。备注用 `notes`，缺赞原因用 `notes.likes`。`init` 取本批核实的 `source.url`，限量才传 `--count N`。

```sh
"$PYTHON" "$SKILL_DIR/scripts/account_data.py" init --dir "<缓存>" --platform <douyin|xiaohongshu|bilibili> --homepage "<已核实主页>" [--count N]
"$PYTHON" "$SKILL_DIR/scripts/account_data.py" save --dir "<缓存>" --input "<缓存/批次.json>"
"$PYTHON" "$SKILL_DIR/scripts/account_data.py" export --dir "<缓存>" --clean-titles --output "<交付目录/博主名称-平台-作品清单.md>"
```

默认按赞降序，同赞保序，缺赞后置，全缺沿主页顺序。「最近 N 条再按赞排」用 `--select order --sort likes`，「点赞前 N 条」用 `--select likes --sort likes`。可选 `--sort order` 或 `--sort date`，`--with-date` 仅填已核实的发布日期。核查 `title_review_needed` 和缺口，需完整入选记录才给 `export` 加 `--records`。

文件名不加日期。博主名取 `source.account_name`，缺失用账号标识。只写作者／平台／采集日期／原文链接四字段 YAML、有昵称时的一级标题、作品清单二级标题和序号／选题／点赞数／链接／录入状态五列。覆盖与缺口只进简报。跨任务整体重建同名异文须确认后用 `--replace`，另存遵用户指定。

## 更新已有清单

- `source_list.py update <清单.md> --input <批次JSON或已保存批次目录> --work-dir <本表独立缓存>` 保留旧题、历史行、进度和自定义列，默认按赞重排，`--sort order` 按本批主页顺序再列历史。分报新增、点赞变化、本轮刷新与历史沿用。`--watch-min-likes N` 只列新跨线待核项。`source_list.py check <清单.md>` 验表，非按赞表加 `--sort order`。
- 更新全部只查指定目录，按 YAML 主页去 www、尾斜线和查询后去重。同号只采一次，`--expect-min` 取副本最大条数，同批分表更新，进度独立。缺主页先报，核实才用 `--allow-missing-homepage`，不找新号。
- 只重排用 `source_list.py reorder <清单.md> --work-dir <独立缓存>`。仅明确删行才加 `--min-likes N`，选片用 `select`。
