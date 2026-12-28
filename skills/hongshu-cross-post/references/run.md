# 分发

## 清单

按授权生成 UTF-8 JSON，逐篇逐端执行，逐一核对账号。顶层 profile 与命令行组须一致。原成品只读。外稿用已授权工具取齐最新标题、正文和正式原图，按定稿顺序放独立临时目录，缺页或歧义即停。

优先 `sh scripts/run.sh run - --compact`，文件用 `sh scripts/run.sh run 任务.json --compact`。预览用 `sh scripts/run.sh run --preview - --compact`，也可将 `-` 换成文件名。预览会上传素材，核对文案和预约后关窗，不提交、不记提交账。Windows 前缀 `./scripts/run.ps1`。

任务和回执放原件目录外。仅终态且无需恢复时，凭创建记录和摘要确认本次自建临时清单及缓存，按宿主安全方式合批处理，不递归删目录。部分完成、待核、待处理或归属不明均保留。禁清用户文件、来稿、批次、账本、绑定、偏好和登录资料。

- 每篇填 type、绝对路径 folder、非空数组 targets（继承或整组替换）。mode 仅顶层。action 写篇或目标，draft 覆盖继承发表，同篇冲突停该端。立即省略时间，明示立即用 publish。动作、时间、目标禁 null、空白、错位。布尔值不用字符串。
- 依次取当篇目标、篇目、继承目标、平台体裁偏好、组策略、默认值。偏好不解锁。开启、explicit、条款授权只写适用篇或目标。条款逐端授权，原创不代同意条款，未获独立授权遇协议即停，复核不勾选。
- CROSSPOST_HOME 存绑定、偏好、批次、提交账本及浏览器资料，CROSSPOST_DATA 存截图缓存。偏好只影响新批，原批按快照复核身份和收紧限制。未执行项原意不明先核实再重编。成功跳过，已点只查，禁换批、改素材或改账绕过防重。batchTag 只区分批次。手删不解锁。同稿另开批次须原稿已移除、本人授权重发、旧账合规标为 removed（本版无此入口）。

## 预约

scheduleAt 按目标、篇、整批取北京时间 YYYY-MM-DD HH:mm。仅给时刻用 `sh scripts/run.sh config times 09:30 14:00`，明日连排加 --tomorrow，回填日期和分钟，跨日歧义再问。提交前复核，冲突不改期、不转立即。预约批次公众号须明示 draft 且自身不填时间。小红书图文明示预约覆盖草稿偏好。

## 图文

~~~json
{"items":[{"type":"photo","folder":"第一篇绝对路径","targets":[{"platform":"douyin","scheduleAt":"YYYY-MM-DD HH:mm"},{"platform":"xhs","action":"draft"},{"platform":"mp","action":"draft"}]},{"type":"photo","folder":"第二篇绝对路径","targets":[{"platform":"xhs"}]}]}
~~~

依制作记录和文案，缺记录取「发布文案.txt」首行标题，正文保留分段。正式图按文件名末尾页码排序，排除总览。1–18 张，每张 ≤10 MB，标题 ≤20 字符，含话题正文 ≤1000 字符。篇内可改 title、body、topics（裸话题数组）。下列关闭值可按批、篇或目标指定。整批只许关闭，冲突先核对。

### 抖音图文

douyin 默认无标题、配乐或声明。按需填 includeTitle、music、declaration（平台选项原文）。关闭用 music:false 或 declaration:false。

### 小红书图文

xhs 授权原创填 original:true，转载或关闭用 original:false。条款另获当次授权才填 acceptOriginalTerms:true。平台未开放仅偏好开启可降为普通笔记并注明。`{"platform":"xhs","action":"draft"}` 存稿，目标不填时间，忽略篇和整批时间。publish 覆盖草稿偏好。草稿仅本机专用浏览器可见，手机和日常 Chrome 不可见。95 篇提醒，100 篇先腾空间。可在草稿箱查看、编辑或发表。

### 公众号图文

mp 用 draft 存稿。缺动作按草稿偏好，无偏好暂停。本人当次明示群发或立即发表才给该目标填 broadcast 或 publish。混合任务禁共用动作授权群发。测试禁群发，不支持预约。额度用完转草稿，扫码转可见窗续跑。草稿重开核对，发表查发表记录。

## 配乐

仅抖音图文。music 填曲名或对象。title 曲名，artist 作者，source 取 favorites 或 search，duration 首选 mm:ss，fallback 有序备选时长数组，exclude 禁用时长数组。来源完整且前选缺失才回退。来源、作者、版本不明暂停该端。不试听、不下载、不换曲。onMissing 默认 pause，仅本人允许缺曲不配乐才用 silent。编辑后及提交前回读。

## 视频

~~~json
{"items":[{"type":"video","folder":"视频成品绝对路径","title":"标题","body":"简介","topics":["话题"],"targets":[{"platform":"douyin","explicit":true}]}]}
~~~

缺项分四行问条数、素材目录、标题、简介及话题。仅明示发视频才在该篇或目标填 explicit:true。视频自带成品音轨。多素材用 video、portrait、landscape、wide 选文件。主页面逐槽核封面，不符停该项。声明逐篇核，不共用根层关闭指令。options 可省，仅可重复已选原创或自制选项。

### 抖音视频

douyin 用竖封面和 4:3，标题 ≤30 字符，正文 ≤1000 字符。

### 小红书与视频号

xhs、channels 用竖封面。视频号填 shortTitle。获授权给 declaration.value 填「原创声明」或「声明原创」，另获条款授权才填 declaration.acceptOriginalTerms:true。

### B站视频

bilibili 仅自制，转载上传前拦截。declaration.value 填「自制」，另填 declaration.category 和独立标签 topics，简介可空。保存后重开比对首页 4:3、个人空间 16:9 原图，退出后复核主页面 4:3。

## 偏好

本人明示才保存。`sh scripts/run.sh config show xhs-photo` 看单项，`config set 文件.json` 按字段更新，配乐和清理规则整项替换。`config clear douyin-photo.music` 取消配乐，去掉 .music 清该体裁，`config clear schedule` 清组排期。兼容 pref show、pref set mp-photo '{"action":"draft"}'、pref clear mp-photo 和 profile list/add/set。

例如用户明确要求“小红书和公众号图文默认存草稿”，将以下内容保存为 `偏好.json`，执行 `sh scripts/run.sh config set 偏好.json`，再用 `config show` 核对生效账号与动作。

~~~json
{"xhs-photo":{"action":"draft"},"mp-photo":{"action":"draft"}}
~~~

仅授权作品开启原创，转载当次关闭。douyin-photo 见抖音图文。仅 xhs-video、channels-video、bilibili-video 支持视频 declaration 偏好，禁存条款授权。

- gates 按 photo、video、平台或平台-体裁设 allow（仍受通用限制）、deny、explicit 或 draft（限可存稿目标）。限制叠加。explicit 须当次明示并标 explicit:true，禁凭素材或习惯推定。
- clock 取 ask 或 next（已过时刻推至次日）。schedule 按 all 或平台设 minMinutes、mode（warn 或 block）、backend（仅抖音、小红书可开启）。默认不足两小时提醒，后台核查关闭。同号同分钟必拦。开启后查完整列表，证据不足暂停。只读 `query --check` 跨日期、跨体裁核对同号间隔，不代替提交前复核。
- management 用 external 交外部统计和清理，builtin 恢复内置。

## 备份与恢复

`sh scripts/run.sh config export 新文件.json` 仅导本组可迁移设置和身份提示，私密保管。output 自定义目录在本机重设。

`sh scripts/run.sh config import 文件.json --profile 目标组` 预览来源、绑定、组影响、变更和跳过项。同号逐端逐字段合并，保留组名和无关设置。未绑定仅恢复中性设置，验号后重试。获准后依次加选项重预览。--copy 异号复制。双方绑定平台齐全并核准才加 --group 恢复全组门禁、通用排期、管理、输出、清理规则。改已有门禁或排期值、放松硬间隔须加 --policy，逐项说明影响。本人核准绑定、范围和差异后原命令加 `--apply 本次摘要`。恢复不登录、不绑定、不授权发表或删除。
