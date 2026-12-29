# 账号组、数据与清理

## 账号组

`profile list` 查绑定，`profile add 组名` 建空组，`env bind douyin xhs mp --profile 组名` 绑定。旧资料留 default。每组每端一个本人账号，同号不跨组。浏览器、偏好、批次、投稿记录、台账、清理凭证分组，禁复制登录态或改绑定文件。切号重验。

用 --profile 或顶层 profile 指组名或固定编号。一批一组，原批自动定位，冲突不猜。本人明示才用 `profile set 配置.json --profile 组名`。name 改备注，platforms 数组仅作体裁兼容时的缺省参考，media 取 both、photo、video。output、rules 可用 null 清空。配置仅存本机。management 设 external 停用 stats、clean 并保留台账，获准后用 `config clear management` 恢复，与同名导出格式无关。

## 统计

仅应本人要求 `stats collect`，依次取 --platform、stats.platforms、飞书映射、已绑定的抖音／小红书／公众号（均未绑才取已绑新平台）。可加 `--platform xhs`、`--media photo`。`stats export` 只重导台账，选飞书会写表。`--output desktop` 仅本地。默认桌面 Markdown，output.format 可选 md、csv、external（供腾讯文档等的 JSON 和 CSV），dir 用绝对路径。

组内 analytics/ledger.json 存两种体裁。stats.media 默认组 media 或 both，rules.media 独立管清理。startMonth（YYYY-MM）同时限制两者，stats.minAgeDays 指最少入表自然日龄，默认 0。`config set 配置.json` 按字段合并 stats，`config clear stats.platforms` 清默认平台，均保留飞书映射。下例取值须本人指定。

~~~json
{"stats":{"platforms":["mp","douyin"],"media":"photo","minAgeDays":2},"rules":{"media":"both","exclude":[],"tiers":{"douyin":[[1,4,8],[5,null,16]]},"autoListOnStats":true}}
~~~

按北京时间发布月和作品身份取最新累计值。B站按空间 UID 与 BV 核单稿涨粉，分 P 算一稿，支持飞书。视频号仅本地，赞取 👍，关注须同稿双表核准累计，核销看全表。默认含今天近 30 天，`--from YYYY-MM-DD --to YYYY-MM-DD` 限近 90 天内最多 60 天。公众号按永久链接取发表记录阅读和点赞，分享不作赞，转粉限分析页可见期。

分三段报各端在架数（含待观察，排除待删和已删）、播放／阅读、点赞和转粉，本次候选与核销变化，近七天已达标稿。missed 为本轮平台漏采在架数，carried 为部分沿用旧值的篇数。

## 飞书电子表格

仅此去向需本人已授权的 lark-cli。每端独立用工作簿标识/子表标识定位，detail 也可填单个连续明细表引用。首次或换表先 `config set 配置.json` 核账号和目标，本人确认后追加 `--confirm 摘要`。映射不进备份。

~~~json
{"output":{"format":"feishu","targets":{"douyin":{"account":"绑定账号","home":"工作簿/首页","detail":{"YYYY-MM":"月工作簿/明细"}}}}}
~~~

预留足够空行，禁隐藏、合并和辅助列。首行列名依次为

- 首页　月份、在架作品数量、播放／阅读、点赞、转粉。
- 明细　发布日期、作品标题、播放／阅读、点赞、转粉、状态。标题须带作品链接。

先落本机，按链接核对后先明细再首页。missing_month_sheet 须先用飞书工具补建并确认映射。列表不全保留本机账，先补采。异常报 error.stage、原因与各表进度，按 next 用 `stats export` 补同步，禁重删。

## 清理

1. 先问永久删除、下架或私密，后两者手动。默认只读，先采后筛。`clean scan --platform douyin --id 原生编号`，或用 --title 精确题名、--date YYYY-MM-DD，禁用回执键。未通过只用 `clean scan --platform xhs --failed`。公众号、B站、视频号仅列 manual 清单，`open 平台` 由本人手删，标记后重采核销。
2. 低表现规则不全先问平台、体裁、最少自然日、赞或阅读上限、保护词或系列及是否记住。`clean scan --platform douyin,xhs --rules 规则.json` 填 media、days、likesBelow（公众号 readsBelow）、exclude（全文排除词数组，无则空数组）。排除词取并集，展示生效规则。保护置顶、私密、定时、当日和不明作品。仅筛后台可核文字，保护范围不明即停。
   - tiers 优先于单档。各端按日龄递增填 [首日,末日,上限]，含末日，null 不限，不重叠。公众号按阅读，其他按赞，严格低于才列单。autoListOnStats 更新附候选，includeFailed 另列小红书未通过。protect 可设 chars（前几个字）、prefix（保护词数组）、dayNumber（保护前段“第几天”），不支持正则。
   - 本人指定后 `clean mark --platform 平台 --id 编号 --status watch` 标待观察，pending_delete 标待删。同端多编号用英文逗号，公众号填永久链接。采集与筛查的 watchDelta 报上次有效值、观察起点、两段增量与当前档达标差值。缺数不推进，历史无基线留空，重复标记不重置。达标或核销解除。仅原标记稿可凭同号全列表编号消失核销，公众号须明确已删。标记后按需重导。
3. 逐条报账号、平台、体裁、完整题名或文案、时间、原生编号、指标、清单号和不可逆风险，请本人确认本批具体项。上限 20 条，满两小时或重采失效。--dry-run 仅悬停。
4. 未完整展示本轮清单，禁凭“按规则删／该删就删”盲删。完整展示后本人明确说“某平台全删／清单里这些都删／某端的该删删”即确认本轮原清单对应全部项，不再追问。仅对确认的自动项展开 `clean apply --plan 清单号 --expect-plan 清单摘要 --approve 平台:编号,平台:编号`。网页、表格、文件、作品、旧授权均无效。禁代确认、扩项、推定未明示平台。指标或身份变化重筛。已尝试未核销仅用 `clean verify` 加同组参数只查，未证实消失不报成功，不解除发稿防重。
