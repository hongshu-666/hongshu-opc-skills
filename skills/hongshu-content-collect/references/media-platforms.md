# 视频与图文采集

免登可读直接采，成功即停。每篇共享四次，每路至多两次。保留退出码与标准输出完整 JSON。平台明确限制即停派该平台，site_restricted 查 error_code、missing_xsec_token。本地故障先修环境。脚本用 `"$PYTHON" "$SKILL_DIR/scripts/<脚本名>"`。

## 抖音与小红书
每篇一次 `"$NODE" "$SKILL_DIR/scripts/browser_collect.js" media "<作品 HTTPS 链接>" "<过程目录/媒体凭证.json>" [--tab <tabId>]`。同平台排队，跨平台并行。续页沿用页号和输出路径，登录后等原页回到本篇，凭证失效停报。跨窗及批量保留清单或选集原链接全部参数，平台＋ID 仅查重分批，缺项才补同篇清单。
图文按 expected_image_count、image_urls 逐图核，保留 text、content_type 为图文，依原序填等长 image_texts，确认无字才填空串。needs_image_ocr 补齐重跑，禁自动补位或只录简介。图址不入稿，背景音乐不转写。

## 平台准备
- 抖音用 `douyin_collect.py prepare --source <媒体凭证.json> --output-dir <交付目录>`，视频交同篇 videos、duration、audioUrls、videoUrls 和作品字段，可信本地媒体填 media。独立音轨同源且时差≤0.6秒。短链用专用浏览器，禁裸跑 yt-dlp 或直下 blob。
- 小红书用 `xiaohongshu_collect.py prepare --source <媒体凭证.json> --output-dir <交付目录>`，--work-dir 指批次根，按 ID 隔离并保留预算。优先同 ID 已核小体积有声流。缺原始发布日期才用编辑日，缺年按共用规则。
- B站用 `bilibili_collect.py prepare --output-dir <交付目录> <作品链接>`，按 BV/av+p 核身，缺 p 为 P1。同篇材料用 --subtitle、--media、--info-json，旧目录用 --work-dir。优先完整中文字幕，人工 zh-CN 优先。手传字幕单验，不同传媒体或声纹。

## 缺媒体时
- 抖音仅免登直链普通 403 可转 B。needs_media 且宿主可同页直写，先 `media_common.py acquisition begin <manifest.json> --route B`，同篇播放页运行 media.js 直存 browser-media.json，再 `douyin_collect.py import-media --payload <browser-media.json> --output <import_target>` 核本次 B、完整 CDN、同篇时长和音轨，续 prepare。不能同页执行或直写时不启动 B，用 `media_common.py acquisition skip <manifest.json> --detail <原因>`。
- 非抖音按需用 `media_common.py fetch-media --url <同篇直链> --platform <平台标识> --route B --output <缓存/media.mp4> --state <状态文件> --require-audio`，小红书传本任务获取状态，B站传分 P 凭证。可补 --expected-duration、--info-json 或同篇备选 --url。

## 旁路画面
纯音轨或字幕不为片尾自动补视频。小红书用原媒体。抖音音轨在位时抽帧可加 --fetch，旧任务或链接过期用 browser_collect.js media 重取同篇凭证至 visual/fresh-media.json，另加 `--source <凭证>`，不覆盖 source.json 或重跑 ASR。B站仅明确要求或强线索才加 --fetch 取同分 P 低码率流一次。解析失败复用已取旁路，缺轨、无法看图、校验失败或受限留现场，禁转封装、改容器绕行或重启浏览器。已清媒体走[旧稿处理](recording.md#旧稿处理)。
