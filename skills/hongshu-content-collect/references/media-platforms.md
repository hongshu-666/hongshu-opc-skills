# 视频与图文采集

免登可读直接采，登录／验证带原页续跑。已有同篇字幕、媒体或草稿时直接续做。获取总预算 4 次，每路最多 2 次，支持 B→A→B→A。平台明确限制则停。Python 命令用 `"$PYTHON" "$SKILL_DIR/scripts/<脚本名>"` 运行。中间件放过程缓存，交付目录只放正式稿。

抖音和小红书各访问作品一次，命令 `"$NODE" "$SKILL_DIR/scripts/browser_collect.js" media "<作品 HTTPS 链接>" "<过程目录/媒体凭证.json>" [--tab <tabId>]`。优先用本页字段，缺项才复用同篇清单证据。

## 平台准备

- **抖音**：同篇凭证的 `videos、duration、audioUrls` 与作品字段一起交 `douyin_collect.py prepare --source <source.json> --output-dir <交付目录>`。可信本地输入填 `media`，图文可带 `image_texts`。专用浏览器处理短链，禁对抖音网页裸跑 yt-dlp 或直接下载 blob。独立音轨需严格核对同源及 ≤0.6 秒时长差。
- **抖音备选**：直链耗尽并返 `needs_media` 且宿主支持结果直写盘时，用 `media_common.py acquisition begin <manifest.json> --route B`，在仍可正常播放的同篇任务页运行 `media.js`，直存 `browser-media.json`。用 `douyin_collect.py import-media --payload <browser-media.json> --output <import_target>` 核对本次 B、完整 CDN 证据、同篇播放器时长与音轨，再续 `prepare`。宿主不能在同篇页执行或不能直写时，用 `acquisition skip` 记缺口。
- **B 站**：`bilibili_collect.py prepare --output-dir <交付目录> <作品链接>`。支持 `--subtitle`、`--media`、`--info-json` 传同篇材料，历史输出目录可用 `--work-dir`。以 BV/av+p 核身份，无 p 为 P1。完整中文字幕优先（人工 zh-CN 优先），需恢复空档或补声纹时取同篇原音。
- **小红书**：`xiaohongshu_collect.py prepare --source <媒体凭证.json> --output-dir <交付目录>`，可用 `--work-dir` 指定批次缓存根，脚本按作品 ID 隔离，保留获取预算。视频优先已核实的同 ID 小体积有声流，图文先按图序补 `image_texts`（需要 OCR 时），结合 `expected_image_count` 核对。编辑日期按小红书现行口径写入发布日期，无年禁猜补，文件名用上海录入日。

## 共用成稿与取源命令

平台脚本共用 `diarize --manifest <manifest.json>`、`retry-excerpt --manifest <manifest.json> --clip <起秒> <止秒>` 和 `finalize --manifest <manifest.json> --reviewed <文件或-> --tags <主题>`。传 `-` 从 UTF-8 标准输入读正文，两种输入共用门禁，见[校对与落盘](recording.md#视频与图文处理校对)。多人按需加 `prepare --speakers`。

必要时 `media_common.py fetch-media --url <同篇直链> --platform <平台标识> --route B --output <缓存/media.mp4> --state <状态文件> --require-audio`。抖音／小红书用当前任务的获取状态文件，B站用分 P 的 manifest。可补 `--expected-duration`、`--info-json` 或同篇备选 `--url`。
