# 账号作品清单

按主页顺序（含置顶）收图文、视频的选题和链接，按 ID 去重，排除推荐、收藏和广告。默认按赞降序展示，同赞保序，缺赞后置，全缺时保留主页顺序。点赞用页面标注值，日期按需补读一次并保留原样。时间范围以核实的发布日期为准。

## 采集与输出

PowerShell 用 `& $NODE` / `& $PYTHON`。抖音／小红书在专用 Chrome 活动页翻页，抖音分享短链交脚本解析，禁直接用浏览器打开。**交付目录只放最终 `.md`**。在 `~/.cache/hongshu-work/hongshu-content-collect/lists/` 按账号和范围隔离 `run.json`、`batches/` 等过程文件。`init` 用本批核实后的 `source.url`。采全部不限量，仅「最近 N 条」在 `list` 末尾加 `N`。B 站从获授权的投稿批次走 `init / save / export`。保留链接访问参数。

- `limit_reached / count_reached / explicit_end` 直接保存、按要求排序并导出。
- `bottom_stable` 直接保存导出，禁重跑 `list`、提高上限或自写浏览器／CDP 脚本探查。报「实收 N 条，已到页面底部，平台未提供全量证明」，已知总数不足时报 N/M。
- `stalled_before_bottom / step_limit` 先交付已有结果并说明原因，禁自行重跑或写浏览器脚本。仅用户明确续采时复用该批。仅有 `tab_kept_open` 和 `tab_id` 才引导处理门禁并带 `--tab` 续跑。

```sh
"$NODE" "$SKILL_DIR/scripts/browser_collect.js" list "<主页 HTTPS 链接>" "<缓存目录/过程批次.json>" [--expect-min <原清单条数>] [--tab <tabId>]
"$NODE" "$SKILL_DIR/scripts/browser_collect.js" covers "<缓存目录/过程批次.json>" "<缓存目录/covers>" --ids "<缺题ID1,ID2,...>"
"$PYTHON" "$SKILL_DIR/scripts/account_data.py" init --dir "<缓存目录>" --platform <douyin|xiaohongshu|bilibili> --homepage "<已核实主页>" [--count N]
"$PYTHON" "$SKILL_DIR/scripts/account_data.py" save --dir "<缓存目录>" --input "<缓存目录/过程批次.json>"
"$PYTHON" "$SKILL_DIR/scripts/account_data.py" export --dir "<缓存目录>" --clean-titles --output "<用户交付目录/博主名称-平台-作品清单.md>"
```

通读核题后设 `title_reviewed=true` 再保存。查 `status / export` 的 `title_review_needed`、截断题和长文案，按 ID 用 `covers`，不逐篇开详情。封面不清或受 Referer 限制时，仅凭同篇文案提炼并标 `〔生成〕`，无依据待补。正常长题不硬截。

按示例命名，不加日期。博主名取 `source.account_name`，缺失用账号标识。只写四字段 YAML（作者／平台／采集日期／原文链接）、有昵称时的一级标题、作品清单二级标题及序号／选题／点赞数／链接／录入状态五列。说明、覆盖与缺口只进简报。「最近 N 条再按赞排」用 `--select order --sort likes`，「取点赞前 N 条」用 `--select likes --sort likes`。可指定 `--sort order` 或 `--sort date`，`--with-date` 仅填已核实的发布日期。

- 新增或刷新用 `source_list.py update <清单.md> --input <本轮批次JSON或已保存批次目录> --work-dir <本表独立缓存>`，分报新增、点赞变化、本轮刷新与历史沿用。`--watch-min-likes N` 列出本次新跨线待复核项，不改状态。保留旧题、历史行、进度和自定义列，按赞重排，`--sort order` 按本批主页顺序再列历史。缺主页须先核实才加 `--allow-missing-homepage`。用 `source_list.py check <清单.md>` 核验，非按赞表加 `--sort order`。
- 更新全部仅查指定目录已有清单。按 YAML 原文链接的 `homepage_key`（去 www、尾斜线和查询）去重。同号只采一次，`--expect-min` 取副本最大条数，同批分表更新，进度独立。缺主页先报，不找新号。
- 只重排用 `source_list.py reorder <清单.md> --work-dir <独立缓存>`。仅明确删减表行时加 `--min-likes N`，选片用 `select`。另存按指定位置，跨任务整体重建同名异文须确认后用 `--replace`。

抖音卡片的播放量不能填点赞。用户明确要按赞选集或排序且有缺值时，运行 `"$NODE" "$SKILL_DIR/scripts/browser_collect.js" likes "<缓存目录/过程批次.json>" [--tab <tabId>]`，补完再 `save` 及导出。已有表用 `update` 刷新。
`not_found` 单列该篇不可见，继续其他作品。`site_restricted` 保存进度、暂停本平台批量访问，在保留页人工处理或切换账号后带 `--tab` 续跑。小红书遇「电脑设备登录超限」先确认是否有其他浏览器登录同一账号，在原任务页处理后用 `--tab` 续采。

已有授权批次可直接 `save`，含 `source`（`url、column、observed_at、evidence`）及 `records`（`id、url、title、title_reviewed`；按需加 `likes_display、evidence.likes、published_display、date_kind`）。`notes` 字符串为普通备注，点赞未显示可记 `notes.likes`。
