(function () {
  if (window.__alphaCodeGrabberLoaded) return;
  window.__alphaCodeGrabberLoaded = true;

  const PORT = Number(window.ANSWER_DIFF_PORT || 8765);
  const ENDPOINT = `http://127.0.0.1:${PORT}/receive`;
  const PING = `http://127.0.0.1:${PORT}/ping`;

  function normalize(text) {
    return (text || "").replace(/^\n+|\n+$/g, "");
  }

  function looksLikeJava(text) {
    return /public\s+class|class\s+[A-Za-z_$][\w$]*|import\s+java|static\s+void\s+main|System\.out/.test(text || "");
  }

  function isVisible(el) {
    return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  }

  function deepQuery(root, selector, out) {
    out = out || [];
    let found = [];
    try {
      found = Array.from(root.querySelectorAll(selector));
    } catch (e) {}
    for (const el of found) out.push(el);
    for (const el of Array.from(root.querySelectorAll("*"))) {
      if (el.shadowRoot) deepQuery(el.shadowRoot, selector, out);
    }
    return out;
  }

  function linesFrom(selector) {
    const nodes = deepQuery(document, selector).filter(isVisible);
    if (!nodes.length) return "";
    return normalize(nodes.map((n) => (n.textContent || "").replace(/\u200b/g, "")).join("\n"));
  }

  function textOf(el) {
    if (!el) return "";
    if (el.value != null) return el.value;
    return el.innerText || el.textContent || "";
  }

  function getMyCode() {
    const lineSelectors = [
      ".cm-content .cm-line",
      ".CodeMirror-code .CodeMirror-line",
      ".monaco-editor .view-line",
      ".ace_line",
      ".code-editor .line",
    ];
    for (const sel of lineSelectors) {
      const text = linesFrom(sel);
      if (looksLikeJava(text)) return text;
    }

    const candidates = deepQuery(
      document,
      'textarea, [contenteditable="true"], .cm-content, .CodeMirror-code, .view-lines, .ace_content'
    );
    for (const el of candidates) {
      if (!isVisible(el)) continue;
      const text = normalize(textOf(el));
      if (looksLikeJava(text)) return text;
    }
    return "";
  }

  function getStandardCode() {
    const candidates = deepQuery(
      document,
      "pre code, code, pre, .code-container, .answer-content, .question-solution-content, [class*=answer], [class*=solution]"
    );
    let best = "";
    let bestScore = -1;

    for (const el of candidates) {
      if (!isVisible(el)) continue;
      const text = normalize(textOf(el));
      if (!looksLikeJava(text)) continue;

      const cls =
        (typeof el.className === "string" ? el.className : "") +
        " " +
        (el.parentElement ? el.parentElement.className : "");
      let score = text.length;
      if (/answer|solution|code-block|highlight|language-java|prism/i.test(String(cls))) score += 1000;
      if (score > bestScore) {
        bestScore = score;
        best = text;
      }
    }
    return best;
  }

  const host = document.createElement("div");
  host.style.cssText =
    "position:fixed;right:14px;bottom:14px;z-index:2147483647;font-family:Microsoft YaHei,Arial,sans-serif;";
  const shadow = host.attachShadow({ mode: "open" });
  shadow.innerHTML = `
    <style>
      .panel {
        width: 220px;
        background: #ffffff;
        border: 1px solid #d0d7de;
        border-radius: 10px;
        box-shadow: 0 6px 22px rgba(0,0,0,.18);
        padding: 10px;
        color: #24292f;
        font-size: 12px;
      }
      .title {
        font-weight: 700;
        font-size: 13px;
        margin-bottom: 8px;
        display: flex;
        justify-content: space-between;
        align-items: center;
      }
      .close {
        cursor: pointer;
        border: none;
        background: transparent;
        color: #8c959f;
        font-size: 15px;
        line-height: 1;
        padding: 0 2px;
      }
      button {
        width: 100%;
        border: 1px solid #d0d7de;
        background: #f6f8fa;
        border-radius: 6px;
        padding: 6px 8px;
        margin-bottom: 6px;
        cursor: pointer;
        font-size: 12px;
        color: #24292f;
      }
      button:hover { background: #eef1f4; }
      button.primary {
        background: #0969da;
        border-color: #0969da;
        color: #fff;
        font-weight: 700;
      }
      button.primary:hover { background: #0759b8; }
      .row { display: flex; gap: 6px; }
      .row button { margin-bottom: 6px; }
      .status {
        margin-top: 4px;
        padding: 6px;
        min-height: 30px;
        background: #f6f8fa;
        border-radius: 6px;
        color: #57606a;
        line-height: 1.45;
        word-break: break-all;
      }
      .status.ok { color: #1a7f37; background: #dafbe1; }
      .status.err { color: #cf222e; background: #ffebe9; }
    </style>
    <div class="panel">
      <div class="title">
        <span>代码抓取助手</span>
        <button class="close" id="close" title="收起">×</button>
      </div>
      <button class="primary" id="send">发送到比对工具</button>
      <div class="row">
        <button id="copyMy">复制我的</button>
        <button id="copyStd">复制答案</button>
      </div>
      <div class="status" id="status">先打开“查看答案”，再点发送。</div>
    </div>
  `;
  document.body.appendChild(host);

  const $ = (id) => shadow.getElementById(id);
  const statusEl = $("status");

  function setStatus(msg, kind) {
    statusEl.textContent = msg;
    statusEl.className = "status" + (kind ? " " + kind : "");
  }

  $("close").addEventListener("click", () => {
    host.style.display = "none";
  });

  async function copyText(text, label, emptyHint) {
    if (!text) {
      setStatus(emptyHint, "err");
      return;
    }
    try {
      await navigator.clipboard.writeText(text);
      setStatus(label + "已复制（" + text.length + " 字符）。", "ok");
    } catch (e) {
      setStatus("复制失败：" + e.message, "err");
    }
  }

  $("copyMy").addEventListener("click", () =>
    copyText(getMyCode(), "我的代码", "没抓到我的代码：请确认代码已显示在编辑器里。")
  );
  $("copyStd").addEventListener("click", () =>
    copyText(getStandardCode(), "标准答案", "没抓到标准答案：请先点平台上的“查看答案”。")
  );

  $("send").addEventListener("click", async () => {
    const mine = getMyCode();
    const std = getStandardCode();

    if (!mine) {
      setStatus("发送失败：没抓到我的代码。", "err");
      return;
    }
    if (!std) {
      setStatus("发送失败：没抓到标准答案，先点“查看答案”。", "err");
      return;
    }

    setStatus("正在发送...", "");
    try {
      const res = await fetch(ENDPOINT, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mine, std }),
      });
      if (!res.ok) throw new Error("HTTP " + res.status);
      setStatus("已发送！切到“答案对比”窗口看结果。", "ok");
    } catch (e) {
      setStatus("发送失败：" + e.message + "。请先启动“答案对比”。", "err");
    }
  });

  fetch(PING).then(() => setStatus("已连接“答案对比”，可以发送了。", "ok")).catch(() => {});
})();
