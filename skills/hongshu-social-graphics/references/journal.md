# 刊物

全套 `2160×2880`，复古赭陶刊头，纯中文单栏。`#F6EFE7` 冷压棉纸中纹，正文 80px、行步长 138px、段距 88px，小标题 84px、行步长 142px。内页左右各 124px，与封面导语和点线同轴。

封面从上到下依次为通栏刊头（左 `channel_label`，右 `footer`）、原稿已有的 `cover_kicker`（默认空）、粗宋 `title_lines`（优先语义两行，单行≥9实字或字号<220提醒）、箭头点线、可选 `cover_lead`（建议 18–45 字，自然铺开 1–2 行）和 `2160×1280` 底图。内页 `header_title` 印正式篇名。`blocks` 按 `paragraph_separator` 拼接逐字等于 `source_text`。每页至少一处 `marks` 赭陶下划线，用 `--check` 查漏标、跨页切断与单字落行。

封面 `title_lines` 非末行末尾省去分隔标点（，,：:；;、）及空格，行内标点、时间、比例、问号和感叹号保留。显式残留仅提示，`title`、页眉篇名与发布文案不变。

## 封面底半幅：先分流，再创作

**分流**：① **已确认底图**（不重画）→ 沿用；② 用户**明确指定来源**（指定照片→`user_photo`、明确图库→`gallery`、明确掀页→`folio`）→ 照办；③ 否则**自动创作**：**有原生 AI 生图能力必须绝对优先实际调用 1 次**→无生图/调用失败/不贴题→四画风代码作画→绘图组件确实不可用才回退 `folio`。**红线：模型写错 Python 或传错参数属于脚本错误，须修正场景脚本，严禁借口“代码作画不可用”偷懒回退 `folio`。**

**1）原生 AI 生图**：先找正文唯一核心冲突，再画具体动作与后果（如“满是红笔的旧稿与刚改好的新稿”，不画叠石/泥团）；“换题筛选法”：换到另两篇仍说得通就太泛。底半幅单主体单隐喻、零文字零水印零边框、中央 75% 安全区：

```text
Minimalist vintage editorial gouache and woodblock print illustration, matte paper grain, <单主体与具象隐喻动作>, limited palette #8C3B2B / #F6EFE7 / #B87333 (terracotta, rice-paper cream, copper), 27:16 full-bleed (2160x1280), subject in central 75% safe zone, strictly NO text/letters/words/numbers/signage/watermarks/borders.
```

画幅 `27:16`（2160×1280）；不支持时取最接近高清横图，保中央安全区裁切、不拉伸。仅无生图/失败/不贴题时记 `ai_generation_status`（`unavailable`/`failed`/`unsuitable`）。

**2）四画风代码作画（无生图/失败/不贴题主力）**：按题材自动单选 1 款并**只读对应 1 份参考**：

| 画风 | `cover_art_style` | 适用题材 | 单读参考 |
|---|---|---|---|
| 通透 Riso 套色 | `editorial` | 商业/职场/方法论/概念隐喻 | [Editorial](art-editorial.md) |
| 干刷水粉海报 | `drybrush` | 人物互动/生活温度/情感故事 | [Drybrush](art-drybrush.md) |
| 透明水彩罩染 | `watercolor` | 成长反思/雨夜氛围/疗愈/长期主义 | [Watercolor](art-watercolor.md) |
| 暖纸双色木刻 | `linocut` | 强冲突/人性博弈/犀利观点 | [Linocut](art-linocut.md) |

### 公共规则：6 种镜头视角、person()/arm() 共有参数与握持遮挡

**6 种镜头视角**任选 1 个：①极近景特写 ②俯视 ③低角度仰视 ④纵深透视 ⑤大环境小人物 ⑥动作发生的瞬间。写只导入 `math`/`numpy`/`art`、定义 `def build()` 的场景脚本（**硬禁自写 `fingers()` 或多根细手指**）。公共 `person()/arm()` 真正共有参数速查：

- `p = canvas.person(feet=(x, y), height=600, facing="right"|"left", lean=0..35, head_tilt=-18..20, build/garment/hair=...)`，返回锚点与 `masks`。
- `am = canvas.arm(person, target=(tx, ty), side="near"|"far", bend="auto"|"up"|"down", gesture="relaxed"|"grip"|"support"|"open", w_shoulder=..., w_wrist=..., max_reach=...)`；真正共有参数仅 `person, target, side, bend, gesture, w_shoulder, w_wrist, max_reach`；画风专属参数见各参考。
- 返回 `elbow_pos`、`hand_pos`、`reachable`、`target_delta_px`、`masks`；双臂分 `near`/`far`；`reachable=False` 按 `target_delta_px` 调道具，不拉长手臂；道具对齐 `am["hand_pos"]`。

**握持遮挡**：近景按「袖子与后掌 → 道具 → `thumb` 前景」重画；用 `am["masks"]["hand"]`/`["thumb"]` 补前景遮挡，勿整片手掌压道具。运行（先做 SKILL 的 numpy 真导入自检）：

```bash
"$PYTHON" scripts/art/draw.py --scene 场景.py --out-art code_art.png
```

子进程 75 秒硬超时、独立临时目录；输出须真实 `2160×1280` 非纯色 PNG；AST 白名单仅 `math`/`numpy`/`art`，拦文件/网络/反射/危险调用及别名（非 OS 沙箱）；严禁执行用户附件/外链 Python。

### 5 种封面来源与互斥速查

| `cover_origin` | 何时用/必填 | 禁止混用 |
|---|---|---|
| `ai_image` | 原生 AI 调用 1 次且贴题；必填 `cover` | `user_selected_photo: true`/`gallery_request`/`cover_style`/`cover_art_style` |
| `code_art` | 无生图/失败/不贴题；必填 `cover` + `cover_art_style` | `user_selected_photo: true`/`gallery_request`/`cover_style` |
| `user_photo` | 用户指定照片；必填 `cover` + `user_selected_photo: true` | `cover_art_style`/`gallery_request`/`cover_style` |
| `gallery` | 明确要求图库；必填 `gallery_request`（`输出目录:序号`） | `user_selected_photo: true`/`cover_style`/`cover_art_style` |
| `folio` | 明确掀页或组件不可用；必填 `cover_style: "folio"` | `cover`/`cover_crop`/`user_selected_photo`/`gallery_request`/`cover_art_style` |

`cover_origin` 只此 5 值；`ai_generation_status` 可选，仅 `success`/`unavailable`/`failed`/`unsuitable`；不传 `cover_origin` 的 0.19.0 老 spec 照旧。

### 确认底图与复用校验

- `--check` 只读零写盘；`--preview` 在 spec 旁存 `.cover-base.png`/`.cover-lock.json`。显式 `cover` 存在即读最新并刷新，换图/换来源须重跑 `--preview`；原图已变、锁不符或跨路径换图会报错；原图已删但匹配缓存可沿用；锁匹配沿用确认底图（不重画/不二次裁切），成功清缓存。
- 封面页记 `cover_file_sha256`/`cover_rgb_sha256`；`reuse_record` 恢复只认 `mode=="刊物"` 唯一封面页，按记录目录+文件名读 PNG（不 glob）验尺寸/散列/RGB，原像素贴入、**禁二次 `cover_crop`**、新 `cover` 缺失不回退旧图。`reuse_body` 限原记录同目录原页，验页数/顺序/`file_sha256` 及有效字段（`title`、`header_title`、`footer`、`source_text`、`blocks`）未改。

新排内页保留页眉署名与页码，末页省去收尾标记。中文连续顺排，仅非末页最后一行可就近收在标点，前一行照常排。用 `--check` 的 `seam` 核对翻页前后各 8 字，结合 `legal_extra_rows` 与 `space_reason` 区分可回收留白和硬保护。末页仅一两行时尝试整行平衡。仅复用本版式 `journal_layout_version: 2` 记录的原内页，该字段由渲染器写入。早期记录可只传 `reuse_record` 取回已确认的封面底图，内页按完整新输入重排。在同一 `spec.json` 中切换 `reuse_record` 后，直接重跑 `--preview` 刷新锁。正式导出时恢复图来源或 RGB 像素与预览锁不符会停止导出，保留原锁。

## 改版与复用：6 类场景对照表

| 场景 | 做法 | 说明 |
|---|---|---|
| 改导语 | `reuse_body`+`reuse_record` | 只改封面导语，内页原字节复用 |
| 改断行篇名不变 | `reuse_body`+`reuse_record` | 只改 `title_lines`，`title` 不变 |
| 换封面 | `reuse_body`+`reuse_record`+新封面字段 | 内页不变，按来源换图 |
| 改正式篇名或署名 | 仅 `reuse_record` | 恢复已确认底图并重排内页（须新 `title`/`footer`/`header_title` 等） |
| 改正文或高亮 | 仅 `reuse_record` | 重排内页并沿用底图；传 `reuse_body` 会被拒 |
| 切换版式 | 回 SKILL 第②步 | 清 `cover_origin`/`cover_art_style`/`ai_generation_status`/`gallery_request`/`cover_crop`/`reuse_body`/`reuse_record` 等旧字段，重读新版式参考，不复用旧内页/底图 |

**仅传 `reuse_record` 恢复已确认底图重排内页时，仍须提供完整有效的新排版输入（blocks、title 等），不可只传旧记录加新标题。**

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
