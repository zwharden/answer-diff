# 贡献说明

欢迎提 issue 和 pull request。

## 适合贡献的方向

- 支持更多在线判题平台的页面结构
- 支持更多语言的入口检查（目前主要是 Java）
- 改进逐字符差异的可读性
- 增加更多样例输入用例
- 改进跨平台启动体验
- 补充自动化测试

## 提交前检查

```bash
py -m py_compile answer_diff.py
node --check browser-extension/content.js
node --check browser-extension/config.js
```

如果用到了浏览器扩展，请先用 `examples/demo.html` 验证抓取和发送流程。

## 报告抓取失败

请尽量提供：

1. 平台名称或页面 URL（可以去掉私有参数）
2. 页面截图
3. F12 里编辑器节点和标准答案节点的 HTML 片段
4. 扩展面板显示的提示文字

请不要包含账号、Cookie 或真实提交代码。

## 许可

提交即表示同意本项目使用 MIT 许可。
