# 微信公众号文章

只录指定文章，沿用[共用文章流程](recording.md#文章正文公众号与知乎共用)。桌面打开本篇，明确受登录或验证阻挡时留页续做。将渲染后的 `document.documentElement.outerHTML` 存过程目录，单篇传 `--html`，多篇按序存为 `item-01/article.html` 等。已有 HTML 直接解析，缺失才用命令行拉取，`needs_chrome` 则补存同篇 HTML 后带原 `--work-dir` 重跑。

```sh
"$PYTHON" "$SKILL_DIR/scripts/weixin_collect.py" prepare '文章链接' --output-dir '正式目录' --work-dir '过程目录' [--html '单篇页面.html'] [--vault-root '授权查重根']
"$PYTHON" "$SKILL_DIR/scripts/weixin_collect.py" finish --manifest 'manifest.json' --decisions 'decisions.json'
```

`existing` 转旧稿维护。核读 `ready` 项的正文与 `risk_flags`，从已解析的正文拟标签，决策格式为 `{"items":[{"index":"01","tags":["主题"]}]}`。解析器去重复题名、编辑栏和引流尾段，保留案例、署名与勘误。保存逐篇验散列和回读，受阻项留待核实，`partial` 如实报告。
