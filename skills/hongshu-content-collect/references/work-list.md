# 账号作品清单

按主页顺序（含置顶）收图文、视频的选题和链接，按 ID 去重，排除推荐、收藏和广告。仅按用户要求改范围或排序。点赞用页面标注值，日期按需补读一次并保留原样。时间范围以核实的发布日期为准。

## 采集与输出

下方 `$NODE` / `$PYTHON` 复用 `env status` 实测路径（PowerShell 用 `& $NODE` / `& $PYTHON`）。抖音／小红书用专用 Chrome 活动任务页翻页（抖音分享短链由脚本自动落地，禁直接扔给浏览器）。**用户交付目录只放最终 `.md`**。过程文件与 `run.json`／`batches/` 放在 `~/.cache/reach-tools/work/lists/` 下，不同账号或采集范围用独立目录，`init` 用本批核实后的 `source.url`。续做可用 `account_data.py status --for-list "<清单.md>" --records`。采全部不传上限，明确「最近 N 条」才在 `list` 末尾传 `N`。B 站从已有获授权的投稿批次开始走 `init / save / export`。链接保留访问参数。

- `limit_reached / count_reached / explicit_end` 直接保存、按要求排序并导出。
- `bottom_stable` 采集至此结束，严禁重跑整页 `list`、提高上限或自写浏览器／CDP 探查脚本。直接保存并导出，回报「实收 N 条，已到页面底部，平台未提供全量证明」，有总数不足时报告 N/M。
- `stalled_before_bottom / step_limit` 先交付已有结果、说明停止原因。仅用户明确要求续采时复用该批次。仅当返回 `tab_kept_open` 和 `tab_id` 时，才提示用户处理门禁并带 `--tab` 沿原页续跑。

```sh
"$NODE" "$SKILL_DIR/scripts/browser_collect.js" list "<主页 HTTPS 链接>" "<缓存目录/过程批次.json>" [--tab <tabId>]
"$NODE" "$SKILL_DIR/scripts/browser_collect.js" covers "<缓存目录/过程批次.json>" "<缓存目录/covers>" --ids "<缺题ID1,ID2,...>"
"$PYTHON" "$SKILL_DIR/scripts/account_data.py" init --dir "<缓存目录>" --platform <douyin|xiaohongshu|bilibili> --homepage "<已核实主页>" [--count N]
"$PYTHON" "$SKILL_DIR/scripts/account_data.py" save --dir "<缓存目录>" --input "<缓存目录/过程批次.json>"
"$PYTHON" "$SKILL_DIR/scripts/account_data.py" export --dir "<缓存目录>" --clean-titles --output "<用户交付目录/博主名称-平台-作品清单.md>"
```

通读批次题名，确认后设 `title_reviewed=true` 再 `save` 和 `export`。完整标题直接用。空题、明显截断或长正文用 `covers` 批量按 ID 看封面补题，禁止逐篇开详情。封面无清晰题字时，有文案依据才提炼并标 `〔生成〕`，否则留待补。清单名用 `source.account_name`，缺昵称直接用账号标识，Markdown 清单顶部统一写 `作者／平台／采集日期／原文链接` 四字段 YAML，文件名严禁自动加日期。**同份清单按赞重排直接运行 `source_list.py reorder <清单.md> --work-dir <过程缓存>`，可加 `--min-likes N`，按整行保留修改与进度。另存按指定位置。跨任务重建时，同名异文用 `--replace` 前确认。** 默认按主页顺序。「最近 N 条再按赞排」用 `--select order --sort likes`，「取点赞前 N 条」用 `--select likes --sort likes`。`--with-date` 显示日期，证实发布日才填「发布日期」。日期未证实时可用已确认的 `selected_ids` 保留主页顺序，汇报选集依据。

抖音卡片的播放量不能填点赞。用户明确要按赞选集或排序且有缺值时，运行 `"$NODE" "$SKILL_DIR/scripts/browser_collect.js" likes "<缓存目录/过程批次.json>" [--tab <tabId>]`，补完再 `save` 及导出。已有清单的缺值不会随 `reorder` 补齐，按需另存或确认替换。
小红书遇「电脑设备登录超限」先确认是否有其他浏览器登录同一账号，在原任务页处理后用 `--tab` 续采。

已有采集通道生成的批次可直接用同一保存入口。批次含 `source`（`url、column、observed_at、evidence`）及 `records`（`id、url、title、title_reviewed`；按需加 `likes_display、evidence.likes、published_display、date_kind`）。`notes` 字符串为普通备注，点赞未显示可记 `notes.likes`。
