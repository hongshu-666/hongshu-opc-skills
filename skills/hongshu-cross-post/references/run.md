# 分发

## 清单

`run - --compact` 读 UTF-8 JSON，`-` 可换任务文件。授权平台预览见入口，核完文案和预约关窗，不记提交账。原件只读，任务、回执另存。外稿用授权工具取最新标题、正文、正式原图，按定稿顺序暂存，缺页或歧义即停。

每篇指定 type 和绝对路径 folder。targets 用非空数组，逐篇指定则整组替换，逐端验号。mode、profile 仅顶层，组须与命令一致。action 写篇或目标，draft 覆盖继承发表，同篇冲突停该端。立即省略时间，可明示 publish。动作、时间、目标禁空值和错位，布尔值不用字符串。

依次取当篇目标、篇、继承目标、平台体裁偏好、组策略、默认值。开启和 explicit 仅写适用篇或目标。偏好不解锁，原创不含条款同意。条款逐端当次授权，未获准遇协议即停，复核不勾选。

CROSSPOST_HOME 存组内资料，CROSSPOST_DATA 存留图。旧批按快照核身份和收紧限制，原意不明先核再编。成功跳过，已点只查。batchTag 只分批，禁换批、改素材或改账绕防重。手删不解锁。换批重发须本人授权、原稿移除、旧账合规标 removed（本版无此入口）。

核实编号和状态后留结构化回执，草稿须重开核图文。弱身份、异常、待核或指定 receiptDir 时留图。仅终态无需恢复时，可依宿主安全方式批量清理创建记录和摘要均吻合的自建临时清单与缓存，禁递归。保留来稿等用户文件、批次、账本、绑定、偏好、登录资料和归属不明项。

## 预约

scheduleAt 按目标、篇、批取北京时间 YYYY-MM-DD HH:mm。只给时刻用 `config times 09:30 14:00`，明日连排加 --tomorrow，回填到分钟。跨日不明再问。提交前复查，冲突不改期、不转立即。预约批公众号须明示 draft。小红书图文明示预约覆盖草稿偏好。

## 图文

~~~json
{"type":"photo","folder":"绝对路径","targets":["douyin",{"platform":"xhs","action":"draft"},{"platform":"mp","action":"draft"}]}
~~~

多篇放入 items。按制作记录和文案，缺记录取「发布文案.txt」首行标题，保留分段。按文件名末尾页码取正式图，排除总览，1–18 张，每张 ≤10 MB。篇内可填 title（≤20 字符）、body、topics（裸话题数组），含话题正文 ≤1000 字符。关闭值可按批、篇或目标指定，整批只许关闭，冲突先核。draft 目标禁填时间，忽略篇和批时间。

### 抖音图文
默认无标题、音乐或声明。按需填 includeTitle、music、declaration（选项原文）。关闭用 music:false、declaration:false。

### 小红书图文
原创授权用 original:true，转载或关闭用 false。条款另获准才填 acceptOriginalTerms:true。平台未开放时仅偏好开启可降为普通笔记并注明。publish 覆盖草稿偏好。草稿仅本机专窗可查、改、发，手机和日常 Chrome 不可见。95 篇提醒，100 篇先腾空间。

### 公众号图文
缺动作取草稿偏好，无则暂停。本人当次明示群发或立即发表才在该目标填 broadcast 或 publish。混合任务禁共用授权，测试禁群发，不支持预约。额度用完转草稿，扫码转可见窗续跑。存稿只点一次，提示延迟靠编号重开核对。发表查发表记录。

## 配乐

仅抖音图文。music 填曲名或对象，含 title 曲名、artist 作者、source（favorites/search）、duration（首选 mm:ss）、fallback 有序备选和 exclude 禁用时长数组。来源完整且前选缺失才回退，来源、作者、版本不明暂停。onMissing 默认 pause，本人允许缺曲静默才用 silent。禁试听、下载、换曲。编辑和提交前回读。

## 视频

~~~json
{"items":[{"type":"video","folder":"绝对路径","title":"标题","body":"简介","topics":["话题"],"targets":[{"platform":"douyin","explicit":true}]}]}
~~~

分四行问缺项（条数、目录、标题、简介及话题）。只按明示填 explicit:true。音轨用成品，多素材用 video、portrait、landscape、wide 选文件。主页面逐槽核封面，不符停该项。声明逐篇核，禁整批关闭。options 可省，仅重复已选原创或自制项。

### 抖音视频
竖封面和 4:3，标题 ≤30、正文 ≤1000 字符。

### 小红书与视频号
用竖封面，视频号填 shortTitle。获准后 declaration.value 填「原创声明」或「声明原创」，条款另获准才填 declaration.acceptOriginalTerms:true。

### B站视频
仅自制，上传前拦转载。declaration.value 填「自制」，另填 declaration.category 和独立标签 topics，简介可空。重开核首页 4:3、空间 16:9 原图，退出复核首页封面。

## 偏好

本人明示才存。将 `{"xhs-photo":{"action":"draft"},"mp-photo":{"action":"draft"}}` 写入偏好.json，用 `config set 偏好.json` 更新，再用 `config show xhs-photo` 等核对。按字段合并，配乐和清理规则整项替换。`config clear douyin-photo.music` 清配乐，去掉 .music 清该体裁。`config clear schedule` 清组排期。旧命令 `pref show`、`pref set mp-photo '{"action":"draft"}'`、`pref clear mp-photo` 仍可用。

- douyin-photo 见抖音图文。仅 xhs-video、channels-video、bilibili-video 可存视频 declaration，禁存条款授权。
- gates 按体裁、平台、平台-体裁叠加 allow（不解锁）、deny、explicit（须本人当次明示并填 explicit:true，禁推定）、draft（仅可存稿端）。
- clock 用 ask 或 next（已过顺延一天）。schedule 按 all 或平台设 minMinutes、mode（warn/block）、backend（仅抖音、小红书）。默认不足两小时提醒、后台核查关。同号同分钟必拦。开启后须查完整列表，否则暂停。`query --check` 跨日跨体裁查同号，不能替代提交复查。
- management 见[账号组](data-clean.md#账号组)。

## 备份与恢复
`config export 新文件.json` 仅导本组可迁移设置和身份提示，私密保管，自定义目录本机重设。

`config import 文件.json --profile 目标组` 预览来源、绑定、组影响、差异和跳过项。同号逐端逐字段合并，保留组名和无关项。未绑定仅恢复中性设置，验号后重试。获准后依次加选项重预览。异号复制用 --copy，双方绑定平台齐全并核准才用 --group 恢复组门禁、排期、管理、输出和清理。改已有门禁或排期、放松硬间隔须 --policy 并逐项说明。本人核准绑定、范围与差异后追加 `--apply 本次摘要`。不登录、不绑定、不授权发表或删除。
