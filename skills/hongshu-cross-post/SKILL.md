---
name: hongshu-cross-post
description: 多账号分发视频与图文，立即、批量、预约、公众号与小红书图文存草稿。打开平台后台，记录发布后数据、同步飞书月表、列低表现候选，经确认清理作品，检查本技能更新。跨对话追问约上了吗、查批次进度、续跑、排期、草稿、回执或偏好，设置、取消配乐与声明，查看、备份或恢复个人分发配置，即使没提平台名也使用。
metadata:
  version: "1.2.3"
  release_date: "2026-12-28"
  short-description: 多账号批量分发视频与图文，支持个人配置备份、配乐版本、预约防撞、草稿、跨对话查回执、数据追踪、经确认的作品清理与检查更新。
  origin: hongshu
---
# 洪树 · 一键分发

问版本只答本页。查更新免追问和环境检查。核受管来源、目标、登记散列、客户端完整性，有 Python 3 才用 `python3 -I -B scripts/skill_update.py check`。个人版、未登记或缺条件只读[官网清单](https://imhongshu.pages.dev/versions.json)，禁覆盖。仅 update_available 报新旧版、目标和摘要。本人确认本次单项才用 `python3 -I -B scripts/skill_update.py upgrade --approval <本次摘要>`。计划变化重问，冲突或校验失败停止，仅 updated 报成功。

在技能目录执行 `sh scripts/run.sh`（Windows `./scripts/run.ps1`）。多组加 `--profile 组名`，原批自动定位。首次使用网页先运行 `env status`，按需绑定账号，如 `env bind douyin mp`。仅用内置专用浏览器。启动失败立即停止，查看[启动排错](references/access.md)。禁止重试、翻看或修改 JS、电脑操控及另开 Chrome。

分发时只问缺少的信息「视频或图文、平台、立即/预约/草稿？」优先提议组内常用。图文可选抖音、小红书、公众号，视频前两者加视频号、B站。草稿限小红书图文和公众号。范围未明确时先等用户回答，再读素材和对应章节、代填清单。

| 意图 | 按需执行 |
|---|---|
| 分发 | 读[清单](references/run.md#清单)、相应体裁和平台，按需读预约、配乐。视频发表、公众号群发须当次明示。“预览一下”默认本地查看。已明确授权平台预览才用 `sh scripts/run.sh run --preview 任务.json --compact`，会上传素材但不提交。 |
| 进度、续跑 | 询问进度只查 `sh scripts/run.sh run --status 批次号 --compact`。login 提醒本人原页验证。暂停或中断且本次授权明确覆盖续跑才用 `sh scripts/run.sh run --resume 批次号 --compact` 集中验证。busy 等待或保存后关闭全部手动专窗标签。 |
| 回执、排期、草稿 | 仅读本页。`sh scripts/run.sh query --batch 批次号`，单项加 `--item 1-xhs-photo`。如 `query --platform douyin --type photo --date YYYY-MM-DD`，筛预约日、回执日或北京时间提交日。草稿箱用 `query --platform xhs --drafts`。--local 只查本机，官网要求扫码才加 --login。普通查询只看后台可见页，未见则待核。问抖音或小红书某时刻是否撞期用 `query --platform douyin --check "YYYY-MM-DD HH:mm"`（小红书换 xhs），报告冲突与间隔提醒，覆盖不全不得报无冲突。 |
| 打开后台 | `sh scripts/run.sh open 目标...` 可多选 douyin、xhs、mp、channels、bilibili、xhs-drafts。 |
| 配置 | 本机 `config show` 只报所需。修改读[偏好](references/run.md#偏好)，按需读平台和配乐。导入导出读[备份与恢复](references/run.md#备份与恢复)。 |
| 账号组、数据、清理 | 读[数据与清理](references/data-clean.md)。仅本人明示才更新数据。stats collect 未设去向先问，默认本地，已绑定飞书按配置同步。clean scan 只列候选。报账号、作品、编号和风险，本人逐批确认才可删。公众号只手删。 |

run 默认等 55 秒，--wait 0 至 60，短超时用 --wait 10。增量报变化，终态或 --wait 0 报全表。--compact 合并同偏好，tasks 每对为偏好原序（0 起）和任务键，保留例外、关闭值和警告。跨对话沿用原 HOME。报批次号和五列（篇目与平台、账号、动作与预约分钟、结果、下一步）。异常报是否已点，已点不明只续查，其余安全项继续。收尾禁查主页、另记账、写表、统计及清理。
