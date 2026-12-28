# 账号与环境

在本人创作后台扫码，核实名与投稿权限。公众号贴图走[公众号后台](https://mp.weixin.qq.com/)，免 API 和白名单。企业代发另行申请。

创作后台：[抖音](https://creator.douyin.com/)、[小红书](https://creator.xiaohongshu.com/new/home)、[B站](https://member.bilibili.com/platform/home)、[视频号助手](https://channels.weixin.qq.com/)。

开放能力依据：[抖音适用范围](https://developer.open-douyin.com/docs/resource/zh-CN/dop/operation-standard/platform-capabilities/usage-spec/)、[B站](https://openhome.bilibili.com/doc)、[小红书](https://agora.xiaohongshu.com/doc/js)、[视频号](https://developers.weixin.qq.com/doc/channels/api/channels/)。

## 启动排错

缺 Chrome 给大陆官网 https://www.google.cn/chrome/ ，同意才协助安装。优先 WorkBuddy 内置 Node 20+。首次 `setup` 需 npm，按锁文件装 playwright-core，官方源网络故障可退国内镜像，再查 `env status`。保留 CROSSPOST_HOME 专用资料，避开日常浏览器。

`env status` 检查依赖，不能证明 Chrome 能启动。启动失败立即停止并报告原因，禁止重试、翻 JS、调整权限或关闭沙箱。WorkBuddy 明确提示沙箱受限时，本次无法核实后台。占用、超时或扫码都只用内置入口，禁止用系统命令打开专用目录。

遇到 busy，等待任务结束，或先保存编辑并关闭专用窗口全部标签。登录过期且批次为 paused 时用 `run --resume 批次号`，无需 open。login 在当前官网验证，用 `run --status 批次号` 跟进。扫码核号后自动关窗转后台复验。发表确认仅限当前篇。
