# 微信公众号文章

只录指定文章。桌面打开本篇，明确受登录或验证阻挡时留页续做。将渲染后的 `document.documentElement.outerHTML` 存过程目录，单篇传 `--html`，多篇按原输入序号（重复项也占号）存为 `item-01/article.html` 等。已有 HTML 直接解析，缺失才用命令行拉取，`needs_chrome` 则补存同篇 HTML 后带原 `--work-dir` 重跑。

```sh
"$PYTHON" "$SKILL_DIR/scripts/weixin_collect.py" prepare '文章链接' --output-dir '正式目录' --work-dir '过程目录' [--html '单篇页面.html'] [--vault-root '授权查重根']
"$PYTHON" "$SKILL_DIR/scripts/weixin_collect.py" finish --manifest 'manifest.json' --decisions 'decisions.json'
```

`existing` 按旧稿处理。`ready` 核对全文和 `risk_flags`，作者填公众号名，保留字词、数字、标点、列表、段落顺序和个人署名，发现截断或采集错漏须重取完整同篇 HTML、原目录重跑 prepare，禁改底稿或散列。按正文定标签，决策格式为 `{"items":[{"index":"01","tags":["主题"]}]}`。解析器去重复题名、编辑栏和引流尾段，保留案例、署名与勘误。同批重复报原序号，同日同名异文加序号。写前固定日期与路径，中断用原凭证续跑 finish。保存验签并回读，受阻留存，`partial` 如实报告。
