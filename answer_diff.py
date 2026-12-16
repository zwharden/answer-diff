import os
import re
import json
import shutil
import difflib
import tempfile
import subprocess
import threading
import queue
import tkinter as tk
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tkinter import ttk, filedialog, messagebox

APP_TITLE = "答案对比 Answer Diff"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")

JAVAC_NAME = "javac.exe" if os.name == "nt" else "javac"
JAVA_NAME = "java.exe" if os.name == "nt" else "java"

SUSPICIOUS_CHARS = {
    "\u200b": "零宽空格",
    "\u200c": "零宽不连字",
    "\u200d": "零宽连字",
    "\ufeff": "BOM/零宽不换行空格",
    "\u00a0": "不换行空格",
    "\u3000": "全角空格",
}
CN_PUNCT = set("；，（）“”、。：？！【】｛｝｜＜＞")

TYPO_MAP = {
    "Scanneer": "Scanner",
    "Scannner": "Scanner",
    "Scaneer": "Scanner",
    "System.ou": "System.out",
    "printin": "println",
    "pubic": "public",
    "statc": "static",
    "voaid": "void",
    "mian": "main",
}


# ------------------------- 基础工具 -------------------------

def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def get_text_exact(widget):
    s = widget.get("1.0", tk.END)
    if s.endswith("\n"):
        s = s[:-1]
    return s


def set_text(widget, text):
    widget.delete("1.0", tk.END)
    if text:
        widget.insert("1.0", text)


def line_col(text, idx):
    line = text.count("\n", 0, idx) + 1
    last_nl = text.rfind("\n", 0, idx)
    col = idx - last_nl
    return line, col


def strip_strings_comments(code):
    """把字符串和注释内容替换成空格，保留长度和换行，便于定位。"""
    out = []
    i = 0
    n = len(code)
    state = "code"
    while i < n:
        c = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        if state == "code":
            if c == "/" and nxt == "/":
                out.append("  ")
                i += 2
                state = "line_comment"
            elif c == "/" and nxt == "*":
                out.append("  ")
                i += 2
                state = "block_comment"
            elif c == '"':
                out.append('"')
                i += 1
                state = "string"
            elif c == "'":
                out.append("'")
                i += 1
                state = "char"
            else:
                out.append(c)
                i += 1

        elif state == "line_comment":
            if c == "\n":
                out.append("\n")
                state = "code"
            else:
                out.append(" ")
            i += 1

        elif state == "block_comment":
            if c == "*" and nxt == "/":
                out.append("  ")
                i += 2
                state = "code"
            else:
                out.append("\n" if c == "\n" else " ")
                i += 1

        elif state in ("string", "char"):
            quote = '"' if state == "string" else "'"
            if c == "\\":
                out.append("  ")
                i += 2
            elif c == quote:
                out.append(c)
                i += 1
                state = "code"
            else:
                out.append("\n" if c == "\n" else " ")
                i += 1

    return "".join(out)


# ------------------------- 检查逻辑 -------------------------

def build_diff_marks(a, b):
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    marks_a = ["equal"] * len(a)
    marks_b = ["equal"] * len(b)
    opcodes = sm.get_opcodes()
    first = None

    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            continue
        if tag == "delete":
            for i in range(i1, i2):
                marks_a[i] = "del"
        elif tag == "insert":
            for j in range(j1, j2):
                marks_b[j] = "ins"
        else:
            for i in range(i1, i2):
                marks_a[i] = "del"
            for j in range(j1, j2):
                marks_b[j] = "ins"
        if first is None:
            first = (i1, j1, i2, j2)

    return marks_a, marks_b, opcodes, first


def diff_summary(a, b, opcodes, first):
    changes = [op for op in opcodes if op[0] != "equal"]
    del_count = sum(i2 - i1 for tag, i1, i2, _, _ in opcodes if tag in ("delete", "replace"))
    ins_count = sum(j2 - j1 for tag, _, _, j1, j2 in opcodes if tag in ("insert", "replace"))

    lines = [
        f"差异片段：{len(changes)} 处",
        f"我的代码独有字符：{del_count} 个（左侧红色）",
        f"标准答案独有字符：{ins_count} 个（右侧绿色）",
    ]

    if not changes:
        lines.append("结论：两份代码逐字符完全一致。")
        return "\n".join(lines)

    lines.append("结论：两份代码不完全一致。")
    if first:
        i1, j1, i2, j2 = first
        la, ca = line_col(a, i1)
        lb, cb = line_col(b, j1)
        lines.append(f"首个差异：我的代码 第{la}行第{ca}列  ↔  标准答案 第{lb}行第{cb}列")
        sa = a[max(0, i1 - 25):min(len(a), i2 + 25)].replace("\n", "↵")
        sb = b[max(0, j1 - 25):min(len(b), j2 + 25)].replace("\n", "↵")
        lines.append(f"我的附近：...{sa}...")
        lines.append(f"标准附近：...{sb}...")
    return "\n".join(lines)


def brace_check(code):
    clean = strip_strings_comments(code)
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    for idx, ch in enumerate(clean):
        if ch in "([{":
            stack.append((ch, idx))
        elif ch in ")]}":
            if not stack or stack[-1][0] != pairs[ch]:
                line, col = line_col(code, idx)
                return False, f"第{line}行第{col}列：多余的 {ch}"
            stack.pop()
    if stack:
        ch, idx = stack[-1]
        line, col = line_col(code, idx)
        return False, f"第{line}行第{col}列：{ch} 没有闭合"
    return True, "括号配对正常"


def suspicious_check(code):
    issues = []
    clean = strip_strings_comments(code)

    for idx, ch in enumerate(code):
        if ch in SUSPICIOUS_CHARS:
            line, col = line_col(code, idx)
            issues.append(f"第{line}行第{col}列：{SUSPICIOUS_CHARS[ch]} U+{ord(ch):04X}")

    for idx, ch in enumerate(clean):
        if ch in CN_PUNCT:
            line, col = line_col(code, idx)
            issues.append(f"第{line}行第{col}列：中文标点 {ch}，应改成英文半角")

    for lineno, line_text in enumerate(code.split("\n"), 1):
        if line_text.rstrip(" \t") != line_text:
            issues.append(f"第{lineno}行：行尾有多余空格或制表符")
    return issues


def entry_check(code):
    issues = []
    infos = []
    clean = strip_strings_comments(code)

    m = re.search(r"\bpublic\s+class\s+([A-Za-z_$][\w$]*)", clean)
    if m:
        class_name = m.group(1)
        infos.append(f"public class 名称：{class_name}")
        if class_name != EXPECTED_CLASS_NAME:
            infos.append(
                f"平台规则未确认：若平台要求固定 {EXPECTED_CLASS_NAME} 类，请改成 {EXPECTED_CLASS_NAME}；"
                "若按文件名编译则可不改。"
            )
    else:
        m2 = re.search(r"\bclass\s+([A-Za-z_$][\w$]*)", clean)
        if m2:
            class_name = m2.group(1)
            issues.append(
                f"找到 class {class_name}，但它不是 public class；多数平台要求 public class {EXPECTED_CLASS_NAME}。"
            )
        else:
            class_name = EXPECTED_CLASS_NAME
            issues.append("没有找到 class 声明。")

    main_pattern = (
        r"\bpublic\s+static\s+void\s+main\s*\("
        r"\s*String\s*(?:\.\.\.|\[\s*\]\s*\w+|\w+\s*\[\s*\])\s*\)"
    )
    if re.search(main_pattern, clean):
        infos.append("main 方法签名看起来正确。")
    else:
        issues.append("没有找到标准 main 方法：public static void main(String[] args)")

    if re.search(r"^\s*package\s+", clean, re.M):
        issues.append("检测到 package 声明；多数在线判题平台不允许，建议删除。")

    if re.search(r"\bScanner\b", clean):
        if not re.search(r"import\s+java\.util\.Scanner\s*;", clean) and "java.util.Scanner" not in clean:
            issues.append("使用了 Scanner，但没有 import java.util.Scanner;")

    for wrong, right in TYPO_MAP.items():
        if wrong == "System.ou":
            m_typo = re.search(r"System\.ou(?!t)", clean)
        else:
            m_typo = re.search(re.escape(wrong), clean)
        if m_typo:
            idx = m_typo.start()
            line, col = line_col(code, idx)
            issues.append(f"第{line}行第{col}列：疑似拼写错误 {wrong}，应为 {right}")

    ok, msg = brace_check(code)
    if ok:
        infos.append(msg)
    else:
        issues.append(msg)

    issues.extend(suspicious_check(code))
    return class_name, issues, infos


def format_report(name, issues, infos):
    lines = [f"【{name}】"]
    if infos:
        lines.append("信息：")
        lines.extend(f"  • {x}" for x in infos)
    if issues:
        lines.append("问题：")
        lines.extend(f"  ✗ {x}" for x in issues)
    else:
        lines.append("问题：未发现明显入口/类名/标点问题。")
    return "\n".join(lines)


# ------------------------- JDK 查找与编译运行 -------------------------

def find_javac(configured=""):
    candidates = []
    if configured and os.path.isfile(configured):
        candidates.append(configured)
    p = shutil.which("javac")
    if p:
        candidates.append(p)

    if os.name == "nt":
        bases = [
            r"C:\Program Files\Java",
            r"C:\Program Files\Eclipse Adoptium",
            r"C:\Program Files\Microsoft",
            os.path.expanduser(r"~\.jdks"),
        ]
    else:
        bases = [
            "/usr/lib/jvm",
            "/Library/Java/JavaVirtualMachines",
            os.path.expanduser("~/.sdkman/candidates/java"),
        ]
    for base in bases:
        if not os.path.isdir(base):
            continue
        for root, dirs, files in os.walk(base):
            depth = root[len(base):].count(os.sep)
            if depth >= 4:
                dirs[:] = []
                continue
            if JAVAC_NAME in files:
                candidates.append(os.path.join(root, JAVAC_NAME))

    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return ""


def find_java(javac_path):
    try:
        jdk_home = os.path.dirname(os.path.dirname(javac_path))
        p = os.path.join(jdk_home, "bin", JAVA_NAME)
        if os.path.isfile(p):
            return p
    except Exception:
        pass
    return shutil.which("java") or ""


def compile_code(code, class_hint, javac_path, workdir, tag):
    folder = os.path.join(workdir, tag)
    os.makedirs(folder, exist_ok=True)

    clean = strip_strings_comments(code)
    m = re.search(r"\bpublic\s+class\s+([A-Za-z_$][\w$]*)", clean)
    if m:
        class_name = m.group(1)
    elif class_hint and re.match(r"^[A-Za-z_$][\w$]*$", class_hint):
        class_name = class_hint
    else:
        class_name = "Main"

    src = os.path.join(folder, class_name + ".java")
    with open(src, "w", encoding="utf-8", newline="\n") as f:
        f.write(code)

    out_dir = os.path.join(folder, "out")
    os.makedirs(out_dir, exist_ok=True)

    proc = subprocess.run(
        [javac_path, "-encoding", "UTF-8", "-d", out_dir, src],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    msg = (proc.stdout or "") + (proc.stderr or "")
    return class_name, out_dir, proc.returncode, msg.strip()


def run_code(class_name, out_dir, java_path, sample, timeout=5):
    proc = subprocess.run(
        [java_path, "-cp", out_dir, class_name],
        input=sample,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return proc.stdout, proc.stderr, proc.returncode


# ------------------------- 界面 -------------------------

cfg = load_config()
ui_queue = queue.Queue()

EXPECTED_CLASS_NAME = cfg.get("expected_class_name", "Main") or "Main"
try:
    RECEIVE_PORT = int(cfg.get("receive_port", 8765))
except (TypeError, ValueError):
    RECEIVE_PORT = 8765


def create_text_area(parent, height=10):
    frame = ttk.Frame(parent)
    text = tk.Text(
        frame,
        height=height,
        wrap=tk.NONE,
        font=("Consolas", 10),
        undo=True,
    )
    yscroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=text.yview)
    xscroll = ttk.Scrollbar(frame, orient=tk.HORIZONTAL, command=text.xview)
    text.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)

    text.grid(row=0, column=0, sticky="nsew")
    yscroll.grid(row=0, column=1, sticky="ns")
    xscroll.grid(row=1, column=0, sticky="ew")
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    return frame, text


def create_readonly_text(parent, height=10):
    frame, text = create_text_area(parent, height=height)
    text.configure(state=tk.DISABLED)
    return frame, text


def writable(widget, fn):
    widget.configure(state=tk.NORMAL)
    fn()
    widget.configure(state=tk.DISABLED)


root = tk.Tk()
root.title(APP_TITLE)
root.geometry("1180x780")
root.minsize(960, 620)

main = ttk.Frame(root, padding=8)
main.pack(fill=tk.BOTH, expand=True)

# 顶部：JDK 配置
config_frame = ttk.LabelFrame(main, text="JDK 配置（编译检查/运行样例需要）", padding=6)
config_frame.pack(fill=tk.X, pady=(0, 6))

javac_var = tk.StringVar(value=cfg.get("javac_path", "") or find_javac(""))
ttk.Label(config_frame, text="javac 路径：").pack(side=tk.LEFT)
javac_entry = ttk.Entry(config_frame, textvariable=javac_var, width=85)
javac_entry.pack(side=tk.LEFT, padx=(4, 6), fill=tk.X, expand=True)


def browse_javac():
    path = filedialog.askopenfilename(
        title="选择 javac",
        filetypes=[("javac", JAVAC_NAME), ("全部文件", "*.*")],
    )
    if path:
        javac_var.set(path)
        cfg["javac_path"] = path
        save_config(cfg)


ttk.Button(config_frame, text="浏览...", command=browse_javac).pack(side=tk.LEFT)


# 输入区
input_paned = ttk.PanedWindow(main, orient=tk.HORIZONTAL)
input_paned.pack(fill=tk.BOTH, expand=True)

my_frame = ttk.Frame(input_paned)
std_frame = ttk.Frame(input_paned)
input_paned.add(my_frame, weight=1)
input_paned.add(std_frame, weight=1)

my_header = ttk.Frame(my_frame)
my_header.pack(fill=tk.X)
ttk.Label(my_header, text="我的代码（复制后点按钮读取）").pack(side=tk.LEFT)


def read_my_clipboard():
    try:
        set_text(my_text, root.clipboard_get())
    except tk.TclError:
        messagebox.showwarning("剪贴板", "剪贴板里没有可读取的文本。")


ttk.Button(my_header, text="读取剪贴板", command=read_my_clipboard).pack(side=tk.RIGHT)
my_text_box, my_text = create_text_area(my_frame, height=11)
my_text_box.pack(fill=tk.BOTH, expand=True)

std_header = ttk.Frame(std_frame)
std_header.pack(fill=tk.X)
ttk.Label(std_header, text="标准答案（从 F12 复制后点按钮读取）").pack(side=tk.LEFT)


def read_std_clipboard():
    try:
        set_text(std_text, root.clipboard_get())
    except tk.TclError:
        messagebox.showwarning("剪贴板", "剪贴板里没有可读取的文本。")


ttt = ttk.Button(std_header, text="读取剪贴板", command=read_std_clipboard)
ttt.pack(side=tk.RIGHT)
std_text_box, std_text = create_text_area(std_frame, height=11)
std_text_box.pack(fill=tk.BOTH, expand=True)


# 操作按钮
btn_frame = ttk.Frame(main)
btn_frame.pack(fill=tk.X, pady=6)
ttk.Button(btn_frame, text="开始比对", command=lambda: start_compare(), width=16).pack(side=tk.LEFT, padx=(0, 6))


def clear_all():
    for w in (my_text, std_text):
        set_text(w, "")
    for w in all_result_widgets:
        writable(w, lambda w=w: set_text(w, ""))
    set_text(sample_input, "")


ttk.Button(btn_frame, text="清空", command=clear_all, width=10).pack(side=tk.LEFT)
ttk.Label(btn_frame, text="提示：差异页左侧红色=你独有，右侧绿色=标准答案独有").pack(side=tk.LEFT, padx=12)


# 结果区
notebook = ttk.Notebook(main)
notebook.pack(fill=tk.BOTH, expand=True)

# 1. 逐字符差异
diff_tab = ttk.Frame(notebook)
notebook.add(diff_tab, text="逐字符差异")

diff_top = ttk.Frame(diff_tab)
diff_top.pack(fill=tk.BOTH, expand=True)

diff_my_box, diff_my_text = create_readonly_text(diff_top, height=14)
diff_std_box, diff_std_text = create_readonly_text(diff_top, height=14)
diff_my_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 3))
diff_std_box.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(3, 0))

for w in (diff_my_text, diff_std_text):
    w.tag_configure("del", background="#ffd6d6", foreground="#8b0000")
    w.tag_configure("ins", background="#d8f5d8", foreground="#006400")

diff_summary_box, diff_summary_text = create_readonly_text(diff_tab, height=6)
diff_summary_box.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

# 2. 入口/类名检查
entry_tab = ttk.Frame(notebook)
notebook.add(entry_tab, text="入口/类名检查")
entry_box, entry_text = create_readonly_text(entry_tab, height=18)
entry_box.pack(fill=tk.BOTH, expand=True)

# 3. 编译检查
compile_tab = ttk.Frame(notebook)
notebook.add(compile_tab, text="编译检查")
compile_box, compile_text = create_readonly_text(compile_tab, height=18)
compile_box.pack(fill=tk.BOTH, expand=True)

# 4. 样例对比
sample_tab = ttk.Frame(notebook)
notebook.add(sample_tab, text="运行样例对比")

sample_top = ttk.Frame(sample_tab)
sample_top.pack(fill=tk.X)
ttk.Label(sample_top, text="样例输入（留空表示无输入）：").pack(side=tk.LEFT)
sample_input = tk.Text(sample_top, height=4, font=("Consolas", 10), wrap=tk.NONE)
sample_input.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)

sample_mid = ttk.Frame(sample_tab)
sample_mid.pack(fill=tk.BOTH, expand=True, pady=6)
sample_my_box, sample_my_text = create_readonly_text(sample_mid, height=10)
sample_std_box, sample_std_text = create_readonly_text(sample_mid, height=10)
sample_my_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 3))
sample_std_box.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(3, 0))

sample_summary_box, sample_summary_text = create_readonly_text(sample_tab, height=5)
sample_summary_box.pack(fill=tk.BOTH, expand=True)

all_result_widgets = [
    diff_my_text,
    diff_std_text,
    diff_summary_text,
    entry_text,
    compile_text,
    sample_my_text,
    sample_std_text,
    sample_summary_text,
]


# ------------------------- 比对流程 -------------------------

def insert_marked(widget, text, marks):
    if not text:
        return
    chunks = []
    current = marks[0] if marks else "equal"
    start = 0
    for i, mark in enumerate(marks):
        if mark != current:
            chunks.append((text[start:i], current))
            start = i
            current = mark
    chunks.append((text[start:], current))
    for chunk, tag in chunks:
        if chunk:
            widget.insert(tk.END, chunk, tag)


def clear_results():
    for w in all_result_widgets:
        writable(w, lambda w=w: set_text(w, ""))


def set_result(widget, text):
    writable(widget, lambda: (widget.delete("1.0", tk.END), widget.insert("1.0", text or "")))


def compile_and_run(mine, std, my_class, std_class, javac_path):
    java_path = find_java(javac_path)
    if not java_path:
        set_result(
            compile_text,
            "已找到 javac，但没有找到 java，无法运行样例。\n请检查 JDK 安装是否完整。",
        )
        return

    sample = sample_input.get("1.0", tk.END)
    if sample.endswith("\n"):
        sample = sample[:-1]

    results = {}
    try:
        with tempfile.TemporaryDirectory(prefix="code_diff_") as workdir:
            for tag, code, hint in (("mine", mine, my_class), ("std", std, std_class)):
                try:
                    class_name, out_dir, rc, msg = compile_code(code, hint, javac_path, workdir, tag)
                    results[tag] = {"cls": class_name, "out": out_dir, "rc": rc, "msg": msg}
                except subprocess.TimeoutExpired:
                    results[tag] = {"rc": -1, "msg": "编译超时（超过 20 秒）"}
                except Exception as e:
                    results[tag] = {"rc": -1, "msg": f"编译过程异常：{e}"}

            compile_lines = []
            for tag, name in (("mine", "我的代码"), ("std", "标准答案")):
                r = results[tag]
                if r.get("rc") == 0:
                    compile_lines.append(f"【{name}】编译通过，类名：{r.get('cls')}")
                else:
                    compile_lines.append(f"【{name}】编译失败：\n{r.get('msg', '')}")
            ui_queue.put((set_result, (compile_text, "\n\n".join(compile_lines))))

            sample_lines = []
            for tag in ("mine", "std"):
                r = results[tag]
                if r.get("rc") != 0:
                    r["run_out"] = None
                    continue
                try:
                    out, err, rc = run_code(r["cls"], r["out"], java_path, sample)
                    text = out
                    if err:
                        text += "\n[stderr]\n" + err
                    if rc != 0:
                        text += f"\n[退出码 {rc}]"
                    r["run_out"] = text
                except subprocess.TimeoutExpired:
                    r["run_out"] = f"[运行超时，超过 5 秒]"
                except Exception as e:
                    r["run_out"] = f"[运行异常：{e}]"

            ui_queue.put((set_result, (sample_my_text, results["mine"].get("run_out") or "（未运行）")))
            ui_queue.put((set_result, (sample_std_text, results["std"].get("run_out") or "（未运行）")))

            a = results["mine"].get("run_out")
            b = results["std"].get("run_out")
            if a is None or b is None:
                sample_lines.append("至少一份代码编译失败，无法比较样例输出。")
            elif a == b:
                sample_lines.append("样例输出一致。")
            else:
                sample_lines.append("样例输出不一致：")
                diff = difflib.unified_diff(
                    (b or "").splitlines(),
                    (a or "").splitlines(),
                    fromfile="标准答案",
                    tofile="我的代码",
                    lineterm="",
                )
                sample_lines.extend(diff)
            ui_queue.put((set_result, (sample_summary_text, "\n".join(sample_lines))))
    except Exception as e:
        ui_queue.put((set_result, (compile_text, f"编译检查过程出错：{e}")))


def start_compare():
    mine = get_text_exact(my_text)
    std = get_text_exact(std_text)

    if not mine.strip() or not std.strip():
        messagebox.showwarning("缺少内容", "请先填入/读取两份代码。")
        return

    clear_results()

    # 逐字符差异
    marks_a, marks_b, opcodes, first = build_diff_marks(mine, std)
    writable(diff_my_text, lambda: insert_marked(diff_my_text, mine, marks_a))
    writable(diff_std_text, lambda: insert_marked(diff_std_text, std, marks_b))
    set_result(diff_summary_text, diff_summary(mine, std, opcodes, first))

    # 入口/类名检查
    my_class, my_issues, my_infos = entry_check(mine)
    std_class, std_issues, std_infos = entry_check(std)
    entry_report = "\n\n".join(
        [
            format_report("我的代码", my_issues, my_infos),
            format_report("标准答案", std_issues, std_infos),
        ]
    )
    set_result(entry_text, entry_report)

    # 编译与样例
    javac_path = find_javac(javac_var.get().strip())
    if not javac_path:
        set_result(
            compile_text,
            "没有找到 javac。\n\n"
            "逐字符差异和入口检查仍然可用。\n"
            "若要启用编译检查/运行样例：\n"
            "  1. 安装 JDK；\n"
            "  2. 在上面的输入框选择 javac 路径。",
        )
        set_result(sample_summary_text, "未找到 JDK，无法运行样例。")
        return

    javac_var.set(javac_path)
    cfg["javac_path"] = javac_path
    save_config(cfg)

    set_result(compile_text, "正在编译，请稍候...")
    set_result(sample_summary_text, "编译完成后会自动运行样例...")
    t = threading.Thread(
        target=compile_and_run,
        args=(mine, std, my_class, std_class, javac_path),
        daemon=True,
    )
    t.start()


# ------------------------- 浏览器扩展接收服务 -------------------------


def apply_received_code(mine, std):
    set_text(my_text, mine or "")
    set_text(std_text, std or "")

    try:
        root.deiconify()
        root.lift()
        root.attributes("-topmost", True)
        root.after(800, lambda: root.attributes("-topmost", False))
    except Exception:
        pass

    if (mine or "").strip() and (std or "").strip():
        set_result(diff_summary_text, "已收到浏览器发送的代码，正在自动比对...")
        start_compare()
    else:
        set_result(
            diff_summary_text,
            "收到数据不完整：请先打开平台『查看答案』，再点扩展的发送按钮。",
        )


class ReceiveHandler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if self.path == "/ping":
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
        else:
            self.send_response(404)
            self._cors()
            self.end_headers()

    def do_POST(self):
        if self.path != "/receive":
            self.send_response(404)
            self._cors()
            self.end_headers()
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            self.send_response(400)
            self._cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(b'{"ok":false,"error":"bad json"}')
            return

        mine = data.get("mine", "")
        std = data.get("std", "")
        ui_queue.put((apply_received_code, (mine, std)))

        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, fmt, *args):
        pass


def start_receive_server():
    try:
        server = ThreadingHTTPServer(("127.0.0.1", RECEIVE_PORT), ReceiveHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server
    except OSError as e:
        root.after(
            0,
            set_result,
            diff_summary_text,
            f"本地接收端口 {RECEIVE_PORT} 启动失败：{e}\n"
            "如果工具已经开着，直接用已打开的那个窗口即可；\n"
            "也可以继续用剪贴板方式。",
        )
        return None


# 初始提示
set_result(
    diff_summary_text,
    "两种用法：\n"
    "A. 浏览器扩展：装好扩展后，打开题目并点『查看答案』，\n"
    "   再点扩展面板的『发送到比对工具』，这里会自动比对。\n\n"
    "B. 手动：复制代码 → 点『读取剪贴板』 → 点『开始比对』。\n\n"
    f"如果平台规则未确认，入口检查里关于 {EXPECTED_CLASS_NAME} 类的提示仅供参考。",
)
set_result(
    compile_text,
    "未开始检查。\n\n"
    "如果本机没装 JDK，可以在上方选择 javac；\n"
    "不选也能使用『逐字符差异』和『入口/类名检查』。",
)

def poll_ui_queue():
    while True:
        try:
            fn, args = ui_queue.get_nowait()
        except queue.Empty:
            break
        try:
            fn(*args)
        except Exception:
            pass
    root.after(60, poll_ui_queue)


if __name__ == "__main__":
    start_receive_server()
    poll_ui_queue()
    root.mainloop()
