# 答案对比 Answer Diff

一个本地运行的 Java 代码比对小工具。它用来解决在线判题里最常见的问题：**代码看起来和标准答案一样，但提交就是编译不过**。

它会同时做四件事：

1. 逐字符比对，找出多字、少字、拼写错误、中文标点、零宽空格等隐藏差异。
2. 检查 Java 入口、类名、`main` 方法、`package`、`Scanner` 导入等常见提交坑。
3. 调用本机 `javac` 给出真实编译错误（需要 JDK）。
4. 用同一份输入运行两份代码，对比输出（需要 JDK）。

所有处理都在本机完成，不上传代码到任何服务器。

---

## 快速开始

### Windows

1. 确认已安装 Python 3。
2. 双击 `启动答案对比.bat`（或 `start.bat`）。
3. 手动把两段代码粘贴进左右输入框，点 **开始比对**。

### macOS / Linux

```bash
chmod +x start.sh
./start.sh
```

### 启用编译检查和样例对比

工具启动后，在顶部 **javac 路径** 里选择本机 `javac`，或者安装 JDK 后让工具自动查找。

没有 JDK 也能使用：

- 逐字符差异
- 入口/类名检查
- 中文标点和隐藏字符检查

---

## 浏览器扩展：一键抓取标准答案

仓库里的 `browser-extension` 是一个 Chrome/Edge MV3 扩展，用来从判题页面抓取：

- 你在编辑器里的代码
- 页面上的标准答案

然后发送到本地工具，自动开始比对。

### 安装

1. 打开 `edge://extensions` 或 `chrome://extensions`。
2. 打开 **开发人员模式**。
3. 点击 **加载已解压的扩展程序**。
4. 选择仓库里的 `browser-extension` 文件夹。
5. 刷新判题页面。

### 使用

1. 启动 **答案对比** 小窗。
2. 在判题页面点 **查看答案**。
3. 点页面右下角扩展面板里的 **发送到比对工具**。
4. 回到小窗看结果。

扩展还提供 **复制我的** 和 **复制答案** 两个按钮，方便手动粘贴。

### 本地测试扩展

仓库里有一个模拟页面：

```text
examples/demo.html
```

用浏览器直接打开它，再点扩展面板里的按钮，就能验证抓取和发送是否正常。

---

## 配置

首次启动后，程序会在同目录生成 `config.json`。也可以先复制示例文件：

```bash
cp config.example.json config.json
```

配置项：

```json
{
  "javac_path": "",
  "receive_port": 8765,
  "expected_class_name": "Main"
}
```

| 配置项 | 说明 |
| --- | --- |
| `javac_path` | `javac` 的完整路径。留空则自动查找 PATH 和常见 JDK 目录。 |
| `receive_port` | 本地接收端口，默认 `8765`。如果修改，需要同步修改 `browser-extension/config.js`。 |
| `expected_class_name` | 平台要求的入口类名，默认 `Main`。入口检查会按这个名称给提示。 |

---

## 目录结构

```text
answer-diff/
├── answer_diff.py              本地桌面工具主程序
├── start.bat                   Windows 启动器（通用名）
├── 启动答案对比.bat             Windows 启动器（中文名）
├── start.sh                    macOS / Linux 启动器
├── config.example.json         配置示例
├── browser-extension/
│   ├── manifest.json           MV3 扩展清单
│   ├── config.js               本地接收端口配置
│   └── content.js              抓取与发送逻辑
├── examples/
│   └── demo.html               扩展测试页面
├── CONTRIBUTING.md             贡献说明
└── LICENSE                     MIT 许可
```

---

## 抓取原理

扩展使用通用选择器识别代码，不绑定某个特定平台：

- 编辑器：`CodeMirror 6`、旧版 `CodeMirror`、`Monaco`、`Ace`、`textarea`、`contenteditable`
- 标准答案：`pre code`、`code`、`pre`、带 `answer` / `solution` / `code` 类名的容器
- 递归查找 Shadow DOM
- 用 Java 代码特征（如 `public class`、`import java`、`System.out`）过滤无关文本
- 标准答案会在符合条件的候选里取更长、更像答案区的一段

如果某个平台的结构特殊，通常只需要调整 `content.js` 里的选择器数组。

---

## 安全说明

- 本地服务只监听 `127.0.0.1`，不监听外网地址。
- 代码不会被发送到外部服务器。
- 为了方便扩展从任意判题页面发送代码，本地服务目前允许跨域 POST。请不要在公网环境或共享电脑上长期开启。
- 扩展声明了较宽的 `<all_urls>` 权限，因为判题平台域名不固定；如果你只用于固定站点，可以把 `manifest.json` 里的 `matches` 和 `host_permissions` 改成具体域名。

---

## 已知限制

- 目前主要针对 Java 代码做检查和编译。
- 样例对比默认没有输入；需要输入时在 **运行样例对比** 页填写。
- 标准答案抓取依赖页面 DOM；如果平台把答案放进 iframe 或异步动态渲染，可能需要补充选择器或延迟抓取。

---

## 作者与许可

作者：zwharden

MIT。详见 `LICENSE`。
