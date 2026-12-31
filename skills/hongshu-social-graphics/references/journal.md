# 刊物
全套 `2160×2880`，复古赭陶刊头，纯中文单栏。`#F6EFE7` 冷压棉纸中纹，正文 80px、行步长 138px、段距 88px，小标题 84px、行步长 142px。内页左右各 124px，与封面导语和点线同轴。

封面从上到下为通栏刊头（左 `channel_label`，右 `footer`）、原稿已有的 `cover_kicker`（默认空）、粗宋 `title_lines`（优先语义两行，单行≥9实字或字号<220提醒）、箭头点线、可选 `cover_lead`（建议 18–45 字、1–2 行）和底图。内页 `header_title` 印正式篇名。`blocks` 按 `paragraph_separator` 拼接逐字等于 `source_text`。
内页每页至少一处 `marks` 赭陶下划线，优先划本页最值得记住的 1–2 处短句，留出安静阅读感。用 `--check` 查漏标、跨页切断、单字落行、翻页接缝与页底留白。
封面 `title_lines` 非末行末尾省去分隔标点（，,：:；;、）及空格，行内标点、时间、比例、问号和感叹号保留。显式残留仅提示，`title`、页眉篇名与发布文案不变。

## 封面底半幅
**分流**　沿用已确认底图。用户指定照片、图库或掀页按指定来源。否则有原生生图能力必须先实际调用一次，无能力、失败或不贴题再用代码作画。组件确实不可用才回退 `folio`。场景脚本或传参有误须修正，不能借此回退。

**1）原生 AI 生图**　提炼全文唯一核心冲突，让导语与画面讲同一件事。用单主体的具象动作表达，换到他篇仍通用即重选。

```text
Minimalist vintage editorial gouache and woodblock print illustration, matte paper grain, <单主体与具象隐喻动作>, limited palette #8C3B2B / #F6EFE7 / #B87333 (terracotta, rice-paper cream, copper), 27:16 full-bleed (2160x1280), subject in central 75% safe zone, strictly NO text/letters/words/numbers/signage/watermarks/borders.
```
不支持 27:16 时用最接近的高清横图，保中央 75% 安全区裁切，不拉伸。**生成后必须实看成品**，退化成白底简笔画、肢体悬空或透视结构穿帮就重画，不达标不放行。

**2）代码作画**　按题材单选画风，只读对应参考。

| 画风 | `cover_art_style` | 适用题材 | 单读参考 |
|---|---|---|---|
| 通透 Riso 套色 | `editorial` | 商业/职场/方法论/概念隐喻 | [Editorial](art-editorial.md) |
| 干刷水粉海报 | `drybrush` | 人物互动/生活温度/情感故事 | [Drybrush](art-drybrush.md) |
| 透明水彩罩染 | `watercolor` | 成长反思/雨夜氛围/疗愈/长期主义 | [Watercolor](art-watercolor.md) |
| 暖纸双色木刻 | `linocut` | 强冲突/人性博弈/犀利观点 | [Linocut](art-linocut.md) |

### 镜头、人物与握持
从极近特写、俯视、低角度仰视、纵深透视、大环境小人物、动作瞬间选一。场景脚本定义 `def build()`，禁止自写 `fingers()` 或多根细手指。手臂参数限下列共有项及各画风参考。

- `p = canvas.person(feet=(x, y), height=600, facing="right"|"left", lean=0..35, head_tilt=-18..20, build/garment/hair=...)`，返回锚点与 `masks`。
- `am = canvas.arm(person, target=(tx, ty), side="near"|"far", bend="auto"|"up"|"down", gesture="relaxed"|"grip"|"support"|"open", w_shoulder=..., w_wrist=..., max_reach=...)`，其他参数见对应参考。
- 返回 `elbow_pos`、`hand_pos`、`reachable`、`target_delta_px`、`masks`。双臂分 `near`/`far`。`reachable=False` 按 `target_delta_px` 调道具，不拉长手臂。道具对齐 `am["hand_pos"]`。

**握持遮挡**　近景按「袖子与后掌 → 道具 → `thumb` 前景」重画。用 `am["masks"]["hand"]`/`["thumb"]` 补前景，勿整掌压道具。先按[环境参考](environment.md)第 5 节实际导入 numpy，再运行

```bash
"$PYTHON" scripts/art/draw.py --scene 场景.py --out-art code_art.png
```

子进程 75 秒硬超时，独立临时目录。须输出真实 2160×1280 非纯色 PNG。AST 仅放行 `math`/`numpy`/`art`，拦截文件、网络、反射、危险调用及别名，不提供 OS 沙箱。严禁执行用户附件或外链 Python。

### 封面来源

| `cover_origin` | 何时用/必填 | 禁止混用 |
|---|---|---|
| `ai_image` | 原生 AI 实际生图且通过验收，填 `cover` | `user_selected_photo: true`/`gallery_request`/`cover_style`/`cover_art_style` |
| `code_art` | 无生图/失败/不贴题，填 `cover` + `cover_art_style` | `user_selected_photo: true`/`gallery_request`/`cover_style` |
| `user_photo` | 用户指定照片，填 `cover` + `user_selected_photo: true` | `cover_art_style`/`gallery_request`/`cover_style` |
| `gallery` | 明确要求图库，填 `gallery_request`（`输出目录:序号`） | `user_selected_photo: true`/`cover_style`/`cover_art_style` |
| `folio` | 明确掀页或组件不可用，填 `cover_style: "folio"` | `cover`/`cover_crop`/`user_selected_photo`/`gallery_request`/`cover_art_style` |

`cover_origin` 限上表。`ai_generation_status` 按实填 `unavailable`/`failed`/`unsuitable`，成功 `success` 可省。

### 封面锁定与改版
- `--check` 只读。`--preview` 在 spec 旁存 `.cover-base.png` 与 `.cover-lock.json`。显式 `cover` 存在时重读最新原图。换图、换来源或同一输入切换 `reuse_record`，重跑预览刷新锁。
- 正式导出须匹配预览锁，原图变化、来源或路径改变、恢复图 RGB 不符即停止并保留旧锁。原图已删但缓存匹配可沿用。锁匹配直接沿用确认底图，不重画、不二次裁切，导出成功后清缓存。
- `reuse_record` 恢复底图只认 `mode=="刊物"` 的唯一封面页，按记录目录与文件名精确读 PNG（不通配查找），核验尺寸、`cover_file_sha256` 和 `cover_rgb_sha256`，原像素贴入，禁再传 `cover_crop`。指定的新 `cover` 缺失不回退旧图。
- `reuse_body` 只取渲染器写入 `journal_layout_version: 2` 的原记录同目录的内页 PNG，验页数、顺序、`file_sha256` 及 `title`、`header_title`、`footer`、`source_text`、`blocks` 等有效字段未变。无此版本的旧记录仅用 `reuse_record` 恢复底图，内页重排，勿手填版本。

| 改动 | 传参及处理 |
|---|---|
| 改导语、只改断行（篇名不变）或换封面 | `reuse_record` + `reuse_body` 原字节复用内页，换图另传新来源字段 |
| 改正式篇名、署名、正文或高亮 | 仅传 `reuse_record` 沿用底图，须给完整新输入（含标题、署名、`blocks` 等）重排内页，不可只给旧记录和新标题 |
| 切版 | 回 SKILL 第②步，清旧来源、画风、生图状态、图库请求、裁切与复用字段，重读对应参考，不沿用底图或内页 |

## 最小 `spec.json` 速查
```json
{
  "mode": "刊物", "theme": "旧物交换", "version": "初稿01",
  "title": "雨棚下换回一盏旧灯", "title_lines": ["雨棚下换回", "一盏旧灯"],
  "cover_lead": "她说，这盏灯比新买的更懂夜路。",
  "source_text": "雨棚下摆着旧物交换角。\n\n她把修好的台灯推过去，换回一袋旧书。",
  "publish_copy": "雨棚下摆着旧物交换角。\n\n她把修好的台灯推过去，换回一袋旧书。",
  "blocks": [{"text": "雨棚下摆着旧物交换角。", "marks": ["旧物交换角"]}, {"text": "她把修好的台灯推过去，换回一袋旧书。"}],
  "footer": "@小林", "channel_label": "小林 · 图文笔记",
  "cover_origin": "code_art", "cover_art_style": "editorial", "cover": "code_art.png"
}
```
