---
name: hongshu-cross-post
description: 多账号分发视频与图文，立即、批量、预约、公众号与小红书图文存草稿。打开平台后台，记录发布后数据，经确认清理作品，检查本技能更新。跨对话追问约上了吗、查批次进度、续跑、排期、草稿、回执或偏好，即使没提平台名也使用。
metadata:
  version: "1.0.0"
  release_date: "2026-12-27"
  short-description: 多账号批量分发视频与图文，支持定时、草稿、跨对话查回执、发布后数据追踪、经确认的作品清理与检查更新。
  origin: hongshu
---
# 洪树 · 一键分发

先分流版本与更新。仅问版本读本页，主动查更新才执行。跳过发稿追问和 Chrome、Node 体检。核实受管学员来源、目标、登记散列及客户端完好，有 Python 3 时在本目录运行 `python3 -I -B scripts/skill_update.py check`。个人版、未登记、缺 Python 或客户端时只读对照[官网清单](https://imhongshu.pages.dev/versions.json)中本项版本，禁止覆盖。仅 update_available 展示新旧版本、摘要、目标，用户确认本次单项更新后运行 `python3 -I -B scripts/skill_update.py upgrade --approval <本次摘要>`，仅 updated 报成功。计划变化重问，冲突或校验失败停止。

在技能目录按表执行，前缀 `sh scripts/run.sh`（Windows 用 `./scripts/run.ps1`）。仅账号组、数据或清理读[数据与清理](references/data-clean.md)。多组须指明 `--profile 组名`，旧批次自动定位。首次用 env status，按需 `sh scripts/run.sh env bind douyin mp`。缺环境查[启动排错](references/access.md)。专用浏览器只用内置入口，禁用系统 Chrome 命令、open -na 或 --user-data-dir 裸开。

仅分发意图不清时先问一次「发视频还是图文，哪些平台，立即、预约还是草稿？」问清前不读素材、脚本或详情。追问后仍未点平台，先用组内常用平台，未设时视频默认抖音/视频号/小红书/B站，图文默认抖音/小红书/公众号。禁翻旧账本猜平台。只说存草稿先问小红书图文还是公众号。

| 意图 | 入口 |
|---|---|
| 发布或存稿 | 读[任务清单](references/run.md)，完整清单或明确指令即授权对应发布动作。JSON 存素材目录外，`sh scripts/run.sh run 任务.json`，已核实分钟直接报。只预览用 `sh scripts/run.sh run --preview 任务.json`，禁提交。 |
| 进度或补跑 | running、login 用 `sh scripts/run.sh run --status 批次号` 跟进，按官网提示验证。增量报变化，终态或 --wait 0 看全表。paused 或中断直接 `sh scripts/run.sh run --resume 批次号`，按需弹窗，无需另开后台。手动打开的专用窗口先保存并关全部标签。 |
| 回执、排期、草稿 | `sh scripts/run.sh query --batch 批次号`，单项加 --item 任务键。平台用 `sh scripts/run.sh query --platform 平台`，小红书图文草稿加 --drafts。无需另查进度。 |
| 打开后台 | `sh scripts/run.sh open 目标...`，可多选 mp、douyin、xhs、bilibili、channels、xhs-drafts（小红书图文草稿箱）。 |
| 偏好 | `sh scripts/run.sh pref show`，设置读[偏好](references/run.md#偏好)，清除用 pref clear 平台-体裁。亮出生效项，当次要求优先。 |
| 数据与清理 | stats collect 先问去向。clean scan 只列候选，逐批列明账号、作品、编号及风险，用户明确确认具体清单后才能执行删除。公众号只手删。 |

只在新建清单或设置偏好时读 run.md。视频缺信息给四行（条数、素材目录、标题、简介和话题）。报批次号与五列结果，异常写篇目、平台、是否已点与下一步。已点击不明只续查，其他平台继续。禁翻 JS、复制或改脚本试错、电脑操控。
