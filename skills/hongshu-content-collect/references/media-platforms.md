# 视频与图文采集

免登可读直接采。成功即停，失败仅走允许路线，每篇≤4次、每路≤2次。平台限制即停，遇 `site_restricted` 查 `error_code`、`missing_xsec_token`，调度方停派同平台任务。脚本用 `"$PYTHON" "$SKILL_DIR/scripts/<脚本名>"`。

抖音、小红书每篇一次 `"$NODE" "$SKILL_DIR/scripts/browser_collect.js" media "<作品 HTTPS 链接>" "<过程目录/媒体凭证.json>" [--tab <tabId>]`，同平台排队，跨平台并行。续页用本任务页号和原输出路径，登录回跳目标不明时等原页回到本篇，凭证失效停报。批量及跨窗用原清单或选集完整链接，保查询参数。平台＋ID 仅供查重分批，禁去参拼链。缺项才补同篇清单。

## 平台准备

- **抖音视频** 同篇凭证的 `videos、duration、audioUrls、videoUrls` 及作品字段交 `douyin_collect.py prepare --source <source.json> --output-dir <交付目录>`。可信本地媒体填 `media`。短链用专用浏览器，禁对抖音网页裸跑 yt-dlp 或直下 blob。独立音轨须同源且时差≤0.6秒。
- **抖音／小红书图文** 按凭证 `expected_image_count`、`image_urls` 逐图核对，保留 `text` 和 `content_type: "图文"`，按原序填等长 `image_texts`，仅确认无字才填 `""`，禁自动补位。`needs_image_ocr` 补齐重跑 `prepare`，禁只录简介。图址不入稿，背景音乐不转写。
- **抖音备选** 仅未登录直链请求普通 403 可转 B，明确受限停采，本地故障先修环境。返回 `needs_media` 且宿主能直写结果时，执行 `media_common.py acquisition begin <manifest.json> --route B`，在同篇可播放任务页运行 `media.js` 直存 `browser-media.json`。用 `douyin_collect.py import-media --payload <browser-media.json> --output <import_target>` 核对本次 B、完整 CDN、同篇播放器时长与音轨，再续 `prepare`。无法同页执行或直写用 `acquisition skip` 记缺口。
- **B 站** `bilibili_collect.py prepare --output-dir <交付目录> <作品链接>`。同篇材料用 `--subtitle`、`--media`、`--info-json`，旧目录用 `--work-dir`。按 BV/av+p 核身，缺 p 为 P1。优先完整中文字幕（人工 zh-CN 优先）。手传字幕单独核验，不与媒体或声纹同传，需声纹再用 diarize。
- **小红书** `xiaohongshu_collect.py prepare --source <媒体凭证.json> --output-dir <交付目录>`。`--work-dir` 指批次根，按 ID 隔离并保留预算。优先同 ID 已核小体积有声流。优先取同篇原始发布日期，缺时回退编辑日，仍缺年按共用规则。

本地真视频轨核片尾，音频内嵌封面不算。纯音轨、B站字幕不为片尾自动补视频或占用获取额度。
抽帧核视频轨。小红书用本篇原媒体。抖音仅音轨时，抽帧加 `--fetch` 按需补旁路视频，历史任务或链接过期用 `browser_collect.js media` 重取本篇凭证存至本篇 `visual/fresh-media.json`（不覆盖原 `source.json`），再加 `--source <凭证.json>`，严禁换主媒体重跑 ASR。B 站字幕或音频默认不补视频，明确要求或强线索才加 `--fetch` 取同分 P 低码率流一次，共用四次额度。无法看图、无可读轨或受限留待核报缺口，不重启浏览器。

[补转、画面与成稿](recording.md#视频与图文处理校对)

非抖音任务必要时用 `media_common.py fetch-media --url <同篇直链> --platform <平台标识> --route B --output <缓存/media.mp4> --state <状态文件> --require-audio`。小红书用本任务获取状态，B站用分 P 的 manifest。可补 `--expected-duration`、`--info-json` 或同篇备选 `--url`。
