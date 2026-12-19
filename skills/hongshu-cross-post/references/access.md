# 账号与环境

普通账号从本人创作后台扫码，按当前页面核对实名与投稿权限。公众号贴图网页扫码，免配 API 或白名单。企业代发需独立获批，本 Skill 走网页。

创作后台：[抖音](https://creator.douyin.com/)、[小红书](https://creator.xiaohongshu.com/new/home)、[B站](https://member.bilibili.com/platform/home)、[视频号助手](https://channels.weixin.qq.com/)。

开放能力依据：[抖音适用范围](https://developer.open-douyin.com/docs/resource/zh-CN/dop/operation-standard/platform-capabilities/usage-spec/)、[B站](https://openhome.bilibili.com/doc)、[小红书](https://agora.xiaohongshu.com/doc/js)、[视频号](https://developers.weixin.qq.com/doc/channels/api/channels/)。

## 启动排错

缺 Chrome 时给学员大陆官方中文页 https://www.google.cn/chrome/ ，同意后协助安装。CLI 优先复用 WorkBuddy 内置 Node（需 20 或以上）；依赖缺失时用 setup 按锁文件安装 playwright-core，官方源失败时回退国内镜像，然后重新 env status。macOS 与 Windows 首装均已实测。保留 CROSSPOST_HOME 的专用登录资料，避开日常浏览器。
WorkBuddy 若提示沙箱阻止启动，说明原因，获准后选「仅本次允许」在 WorkBuddy 沙箱外启动；Chrome 自身沙箱保持开启。macOS 若单列共享目录中的 RlzStore.plist，按当次获准范围处理。

专用资料目录只由 Skill 内置 Playwright 入口（`run`、`query`、`env bind`、`open`）启动。遇到占用、超时或需扫码也沿用同一入口，禁止用系统 Chrome 命令直接启动该目录。

登录过期暂停（paused）直接用 `run --resume 批次号`，无需 open 补登。扫码后核对目标账号，自动关窗并在后台复验。发表确认只处理当前篇。login 时在当前官网完成验证，用 `run --status 批次号` 跟进。遇 busy，等占用任务结束，或先保存编辑并关闭手动打开的专用 Chrome 全部标签页再续跑。
