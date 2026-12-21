# -*- coding: utf-8 -*-
"""radar_ui.py —— 竞赛信息雷达的启动器（图形界面）

双击「双击启动.bat」就会弹出这个窗口。
它自己不做抓取，只是替你按按钮：调用 radar.py，把输出实时显示在窗口里。

设计上只依赖标准库的 tkinter，不需要 pip install 任何东西。
如果哪天换了个没有 tkinter 的 Python，它会自动退回命令行菜单（menu.py）。
"""

import ctypes
import os
import queue
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

try:
    import tkinter as tk
    from tkinter import ttk, messagebox
    HAVE_TK = True
except Exception:                       # 没有 tkinter 的环境
    tk = None
    HAVE_TK = False

FONT = "Microsoft YaHei UI"
MONO = "Consolas"

# ---- 设计令牌：间距 / 字号 / 颜色，改样式只动这一段 ----
BG = "#f4f5f7"            # 页面底色
SURFACE = "#ffffff"       # 卡片面
BORDER = "#e6e8ec"        # 1px 描边
TEXT = "#1f2430"          # 主文字
MUTED = "#767f8f"         # 次要文字
FAINT = "#a4abb8"         # 更弱（版本号、水印）
PRIMARY = "#2f6bd8"       # 主色（比原来的 #2563eb 暗一点，更稳重）
PRIMARY_HOVER = "#2559b8"
ACCENT_BG = "#eef3fe"     # 滑动/悬停底色

TINY, SMALL, BODY, HEAD, TITLE = 8, 9, 10, 11, 20
PAD, PAD_S = 24, 14       # 页面外边距 / 段落间距（加大，缝隙才看得见玻璃）
ROW_H = 32                # 表格行高
FROST = "#f7fafd"         # 磨砂面板的冷色底（比纯白更像玻璃）

# 兼容旧名字（别处还在用）
DARK = TEXT
GRAY = BORDER
GRAY_HOVER = ACCENT_BG
LOG_HEIGHT = 10           # 日志展开后的行数

#: 头部配色方案：(背景, 标题字色, 次要字色)
#: 顺带加了个"长财红"，是学校官网的主题色
THEMES = {
    "深灰": ("#1f2937", "#ffffff", "#9ca3af"),
    "纯黑": ("#000000", "#ffffff", "#8b8b8b"),
    "白底": ("#ffffff", "#111827", "#6b7280"),
    "墨绿": ("#123a2e", "#eaf7f1", "#8fc2ad"),
    "长财红": ("#7a1f1f", "#fff5f5", "#d8a7a7"),
}
DEFAULT_THEME = "深灰"
SETTINGS = "settings.json"


def load_theme():
    """读上次选的主题；文件坏了就当默认。"""
    try:
        import json
        with open(os.path.join(HERE, SETTINGS), encoding="utf-8") as f:
            name = json.load(f).get("theme")
        return name if name in THEMES else DEFAULT_THEME
    except Exception:
        return DEFAULT_THEME


def save_theme(name):
    try:
        import json
        with open(os.path.join(HERE, SETTINGS), "w", encoding="utf-8") as f:
            json.dump({"theme": name}, f, ensure_ascii=False)
    except Exception:
        pass


# ---- 玻璃：色键透明 + 亚克力 ----
GLASS_KEY = "#fe01fe"     # 魔数色：Windows 会把它当全透明，别的地方不许用
GLASS_TINT = 0x4DFFFFFF   # 0xAABBGGRR —— AA 是不透明度，这里约 30% 白
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
WCA_ACCENT_POLICY = 19
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2


class _ACCENT_POLICY(ctypes.Structure):
    _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]


class _WCADATA(ctypes.Structure):
    _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.c_void_p),
                ("SizeOfData", ctypes.c_size_t)]


def enable_acrylic(hwnd, tint=GLASS_TINT):
    """让窗口背后变成实时模糊的玻璃。返回是否成功。"""
    try:
        policy = _ACCENT_POLICY()
        policy.AccentState = ACCENT_ENABLE_ACRYLICBLURBEHIND
        policy.AccentFlags = 0
        policy.GradientColor = tint
        data = _WCADATA()
        data.Attribute = WCA_ACCENT_POLICY
        data.SizeOfData = ctypes.sizeof(policy)
        data.Data = ctypes.cast(ctypes.pointer(policy), ctypes.c_void_p)
        return bool(ctypes.windll.user32.SetWindowCompositionAttribute(
            hwnd, ctypes.byref(data)))
    except Exception:
        return False


def set_color_key(hwnd, color=GLASS_KEY):
    """把 color 画到的像素变成全透明（色键抠像）。"""
    try:
        r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
        GWL_EXSTYLE, WS_EX_LAYERED, LWA_COLORKEY = -20, 0x00080000, 0x1
        u = ctypes.windll.user32
        ex = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
        u.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED)
        return bool(u.SetLayeredWindowAttributes(
            hwnd, (b << 16) | (g << 8) | r, 0, LWA_COLORKEY))
    except Exception:
        return False


def round_window(hwnd):
    """Win11 的圆角窗口（老系统上静默失败）。"""
    try:
        pref = ctypes.c_int(DWMWCP_ROUND)
        return ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref),
            ctypes.sizeof(pref)) == 0
    except Exception:
        return False


class Card(tk.Canvas):
    """圆角卡片：Canvas 画底，内部再放一个 Frame 装控件。"""

    def __init__(self, parent, height=None, radius=16, fill=SURFACE,
                 border=BORDER, pad=10):
        kw = {"height": height} if height else {}
        tk.Canvas.__init__(self, parent, bg=GLASS_KEY, highlightthickness=0,
                           bd=0, **kw)
        self.radius = radius
        self.fill = fill
        self.border = border
        self.pad = pad
        self.inner = tk.Frame(self, bg=fill)
        self.bind("<Configure>", lambda _e: self.redraw())

    def redraw(self):
        self.delete("bg")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 12 or h < 12:
            return
        r = self.radius
        m = 3
        pts = [m + r, m, w - m - r, m, w - m, m, w - m, m + r,
               w - m, h - m - r, w - m, h - m, w - m - r, h - m,
               m + r, h - m, m, h - m, m, h - m - r, m, m + r, m, m]
        self.create_polygon(pts, smooth=True, fill=self.fill,
                            outline=self.border, width=1, tags="bg")
        self.tag_lower("bg")
        p = self.pad + 2
        self.inner.place(x=p, y=p, relwidth=1, relheight=1,
                         width=-2 * p, height=-2 * p)

    def set_fill(self, color):
        self.fill = color
        self.inner.configure(bg=color)
        self.redraw()


def card(parent, fill=SURFACE, height=None, **kw):
    """兼容旧调用：返回一张圆角卡片。"""
    return Card(parent, height=height, fill=fill, **kw)


def enable_dpi_awareness():
    """让 Windows 按真实像素渲染 —— 高分屏下发虚是"廉价感"的头号来源。"""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def ease_out(t):
    """缓动：一开始快、最后慢慢停住，比线性自然。"""
    return 1 - (1 - t) ** 3


# ---------------------------------------------------------------- 纯逻辑
# 下面这些不依赖界面，所以能被 tests/test_ui.py 直接测。

def db_count():
    """历史库里有几条；没建库返回 0；读不出来返回 -1。"""
    path = os.path.join(HERE, "radar.db")
    if not os.path.exists(path):
        return 0
    try:
        con = sqlite3.connect(path)
        n = con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        con.close()
        return n
    except Exception:
        return -1


def today_md():
    path = os.path.join(HERE, "output",
                        "radar-%s.md" % datetime.now().strftime("%Y%m%d"))
    return path if os.path.exists(path) else None


def latest_md():
    folder = os.path.join(HERE, "output")
    if not os.path.isdir(folder):
        return None
    files = sorted((f for f in os.listdir(folder) if f.endswith(".md")), reverse=True)
    return os.path.join(folder, files[0]) if files else None


def enabled_sources():
    """sources.py 里启用了并且填了网址的源。每次刷新都重新导入，改完立刻生效。"""
    try:
        import importlib
        import sources
        importlib.reload(sources)
        return [s for s in sources.SOURCES
                if s.get("enabled") and (s.get("url") or "").strip()]
    except Exception:
        return []


def version():
    try:
        import radar
        return radar.VERSION, radar.VERSION_DATE
    except Exception:
        return "?", ""


def author():
    try:
        import radar
        return radar.AUTHOR
    except Exception:
        return ""


def load_items(limit=300):
    """从历史库读出赛事，并按"最该看的排最前"排序：

        还没截止的（越近越前） → 没有截止日期的 → 已经截止的（沉底）
    """
    path = os.path.join(HERE, "radar.db")
    if not os.path.exists(path):
        return []
    rows = []
    try:
        con = sqlite3.connect(path)
        cur = con.execute(
            "SELECT title, source, COALESCE(deadline,''), COALESCE(url,'') "
            "FROM items ORDER BY first_seen DESC LIMIT ?", (limit,))
        rows = cur.fetchall()
        con.close()
    except Exception:
        return []

    def sort_key(row):
        n = days_left(row[2])
        if n is None:
            return (1, 0)          # 没有截止日期
        if n < 0:
            return (2, -n)         # 已截止，沉底
        return (0, n)              # 还没截止，越近越前

    rows.sort(key=sort_key)
    return rows


def days_left(deadline):
    """离截止还有几天；没有或解析不了返回 None。"""
    if not deadline or len(deadline) < 10:
        return None
    try:
        from datetime import date
        d = date(int(deadline[:4]), int(deadline[5:7]), int(deadline[8:10]))
    except (ValueError, TypeError):
        return None
    return (d - datetime.now().date()).days


def is_whitelist(title):
    """这条是不是《学校学科竞赛目录》里认可的赛事（决定要不要标★）。

    直接查 radar.WHITELIST：已经在库里的条目不可能是被 EXCLUDE 过的，
    所以不用跑完整个 classify。
    """
    try:
        import radar
        return any(k in (title or "") for k in radar.WHITELIST)
    except Exception:
        return False


FILTER_MODES = ["全部", "★ 校白名单", "7 天内截止", "有截止日期", "还没截止"]


def filter_rows(rows, keyword="", mode="全部"):
    """按关键词和模式筛赛事。纯函数，方便自测。"""
    kw = (keyword or "").strip().lower()
    out = []
    for row in rows:
        title, source, deadline, _url = row
        n = days_left(deadline)
        if kw and kw not in (title or "").lower() \
                and kw not in (source or "").lower():
            continue
        if mode == "★ 校白名单" and not is_whitelist(title):
            continue
        if mode == "7 天内截止" and (n is None or n < 0 or n > 7):
            continue
        if mode == "有截止日期" and n is None:
            continue
        if mode == "还没截止" and (n is None or n < 0):
            continue
        out.append(row)
    return out


# ---------------------------------------------------------------- 界面

class App:
    def __init__(self, root):
        self.root = root
        self.queue = queue.Queue()
        self.busy = False
        self.status_var = tk.StringVar()

        root.title("竞赛信息雷达")
        root.configure(bg=BG)
        root.minsize(880, 640)
        try:
            root.tk.call("tk", "scaling", root.winfo_fpixels("1i") / 72.0)
        except Exception:
            pass
        self.apply_icon(root)
        self.center(root, 1040, 820)

        self.build_header()
        self.build_status()
        self.build_buttons()
        self.build_filter()
        self.build_list()
        self.build_chart()
        self.build_output()
        self.refresh()

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.cards = [w for w in self._walk(root) if isinstance(w, Card)]
        root.after(80, self.apply_glass)
        root.after(120, self.pump)

        # 快捷键：F5 捕捉、Ctrl+F 搜索、Esc 清空搜索
        root.bind("<F5>", lambda _e: self.on_run())
        root.bind("<Control-f>", lambda _e: self.focus_search())
        root.bind("<Escape>", lambda _e: self.clear_search())

    def focus_search(self):
        try:
            self.search_entry.focus_set()
            self.search_entry.select_range(0, "end")
        except Exception:
            pass

    def clear_search(self):
        self.kw_var.set("")
        self.reload_list()

    # -- 布局 --
    def _walk(self, w):
        yield w
        for ch in w.winfo_children():
            for x in self._walk(ch):
                yield x

    def apply_glass(self):
        """窗口级亚克力 + 色键透明。失败就退回纯色，不留品红。"""
        ok = False
        try:
            u = ctypes.windll.user32
            hwnd = u.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            ok = enable_acrylic(hwnd)
            if ok:
                ok = set_color_key(hwnd)
                round_window(hwnd)
        except Exception:
            ok = False
        self.glass_on = bool(ok)
        if ok:
            self.root.configure(bg=GLASS_KEY)
        else:
            self.root.configure(bg=BG)
            for c in self.cards:
                c.configure(bg=BG)
                c.inner.configure(bg=c.fill if c.fill != SURFACE else SURFACE)
            self.log("提示：这个系统不支持玻璃效果，已用纯色背景。\n")

    def apply_icon(self, root):
        """用自带的 icon.ico，别让标题栏顶着 Python 的羽毛图标。"""
        ico = os.path.join(HERE, "icon.ico")
        if not os.path.exists(ico):
            return
        try:
            root.iconbitmap(default=ico)
        except Exception:
            pass

    def center(self, win, w, h):
        win.update_idletasks()
        x = (win.winfo_screenwidth() - w) // 2
        y = max(0, (win.winfo_screenheight() - h) // 2 - 40)
        win.geometry("%dx%d+%d+%d" % (w, h, x, y))

    def build_header(self):
        """标题不再是一整块深色，而是顶部一张圆角卡片（跟着配色变）。"""
        self.theme_name = load_theme()
        page = tk.Frame(self.root, bg=GLASS_KEY)
        page.pack(fill="x", padx=PAD, pady=(PAD, 0))

        self.header_card = Card(page, height=96, radius=18,
                                fill=THEMES[self.theme_name][0],
                                border=THEMES[self.theme_name][0], pad=8)
        self.header_card.pack(fill="x")
        self.header = self.header_card.inner

        v, d = version()
        self.header_title = tk.Label(self.header, text="竞赛信息雷达",
                                     font=(FONT, TITLE, "bold"), anchor="w")
        self.header_title.pack(side="left", padx=(8, 0), pady=8)
        self.header_version = tk.Label(self.header,
                                       text="v%s · %s" % (v, d),
                                       font=(FONT, SMALL))
        self.header_version.pack(side="right", padx=(0, 10),
                                 pady=(int(TITLE * 1.2), 0))
        self.apply_theme(self.theme_name)
    def apply_theme(self, name):
        """换头部配色（标题/版本号/卡片底色一起变）。"""
        if name not in THEMES:
            return
        bg, title_fg, muted = THEMES[name]
        self.theme_name = name
        if getattr(self, "header_card", None) is not None:
            self.header_card.border = bg
            self.header_card.set_fill(bg)
        self.header.configure(bg=bg)
        self.header_title.configure(bg=bg, fg=title_fg)
        self.header_version.configure(bg=bg, fg=muted)
        if hasattr(self, "theme_var"):
            self.theme_var.set(name)
        save_theme(name)
    def build_status(self):
        """左：历史库概况；右：上次运行的量化指标。两边分开，别挤成一长串。"""
        row = tk.Frame(self.root, bg=BG)
        row.pack(fill="x", padx=PAD, pady=(PAD_S, 0))
        self.metrics_var = tk.StringVar()
        tk.Label(row, textvariable=self.metrics_var, bg=BG, fg=FAINT,
                 font=(FONT, TINY)).pack(side="right")
        tk.Label(row, textvariable=self.status_var, bg=BG, fg=TEXT,
                 font=(FONT, SMALL), anchor="w").pack(side="left")
    def build_buttons(self):
        box = tk.Frame(self.root, bg=BG)
        box.pack(fill="x", padx=PAD, pady=(PAD_S, 0))

        self.buttons = []
        self.run_btn = self.add_button(box, "一键捕捉", self.on_run, primary=True)
        self.add_button(box, "赛事排行", self.on_ranking)

        # 低频操作都收进「更多」，主界面只留三个东西
        self.more = tk.Menubutton(box, text="更多 ▾", bg=SURFACE, fg=TEXT,
                                  font=(FONT, BODY), relief="flat", bd=0,
                                  padx=16, pady=9, cursor="hand2",
                                  activebackground=ACCENT_BG, activeforeground=TEXT,
                                  highlightthickness=1, highlightbackground=BORDER)
        menu = tk.Menu(self.more, tearoff=0, font=(FONT, SMALL))
        theme_menu = tk.Menu(menu, tearoff=0, font=(FONT, SMALL))
        self.theme_var = tk.StringVar(value=self.theme_name)
        for name in THEMES:
            theme_menu.add_radiobutton(label=name, variable=self.theme_var,
                                       value=name,
                                       command=lambda n=name: self.apply_theme(n))
        menu.add_command(label="导出清单", command=self.on_open_result)
        menu.add_command(label="打开文件夹", command=self.on_open_folder)
        menu.add_separator()
        menu.add_cascade(label="头部配色", menu=theme_menu)
        menu.add_command(label="检查数据源能不能抓到", command=self.on_probe)
        menu.add_command(label="跑一遍自测（241 项）", command=self.on_selftest)
        menu.add_separator()
        menu.add_command(label="关于", command=self.on_about)
        menu.add_command(label="打开日志文件", command=self.on_open_log)
        menu.add_command(label="退出", command=self.on_close)
        self.menu = menu
        self.more.configure(menu=menu)
        self.more.pack(side="left", padx=(0, 8))
        self.buttons.append(self.more)

        # 运行中计时器 + 流动进度条：点了按钮之后立刻有反馈，不至于以为它死了
        self.run_var = tk.StringVar()
        tk.Label(box, textvariable=self.run_var, bg=BG, fg=PRIMARY,
                 font=(FONT, SMALL, "bold")).pack(side="right")

        style = ttk.Style()
        style.configure("Radar.Horizontal.TProgressbar", thickness=4,
                        background=PRIMARY, troughcolor=BORDER, borderwidth=0)
        self.bar = ttk.Progressbar(box, mode="indeterminate", length=110,
                                   style="Radar.Horizontal.TProgressbar")
    def animate(self, ms, on_frame, on_done=None, interval=16):
        """简单的补间动画：16ms 一帧，用缓动函数让收尾更自然。"""
        started = time.time()

        def step():
            if not self.root.winfo_exists():
                return
            t = min(1.0, (time.time() - started) * 1000.0 / max(1, ms))
            on_frame(ease_out(t))
            if t < 1.0:
                self.root.after(interval, step)
            elif on_done:
                on_done()

        step()

    def add_button(self, parent, text, cmd, primary=False):
        if primary:
            bg, fg, hover, border = PRIMARY, "#ffffff", PRIMARY_HOVER, PRIMARY
        else:
            bg, fg, hover, border = SURFACE, TEXT, ACCENT_BG, BORDER
        b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg,
                      font=(FONT, BODY, "bold" if primary else "normal"),
                      relief="flat", bd=0, padx=18, pady=9, cursor="hand2",
                      activebackground=hover, activeforeground=fg,
                      highlightthickness=1, highlightbackground=border,
                      highlightcolor=border)
        b.pack(side="left", padx=(0, 8))
        b.bind("<Enter>", lambda _e: b.configure(bg=hover))
        b.bind("<Leave>", lambda _e: b.configure(bg=bg))
        self.buttons.append(b)
        return b
    def build_filter(self):
        box_card = Card(self.root, height=64, radius=14, fill=FROST, pad=6)
        box_card.pack(fill="x", padx=PAD, pady=(PAD_S, 0))
        box = box_card.inner

        tk.Label(box, text="搜索", bg=SURFACE, fg=MUTED,
                 font=(FONT, SMALL)).pack(side="left", padx=(0, 8))
        self.kw_var = tk.StringVar()
        entry = tk.Entry(box, textvariable=self.kw_var, font=(FONT, BODY),
                         width=26, relief="flat", bd=0, bg="#f7f8fa", fg=TEXT,
                         insertbackground=TEXT, highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=PRIMARY)
        self.search_entry = entry
        entry.pack(side="left", ipady=5, padx=(0, 20))
        entry.bind("<KeyRelease>", lambda _e: self.reload_list())

        style = ttk.Style()          # 只留 Treeview 相关样式；下拉自己画
        tk.Label(box, text="只看", bg=SURFACE, fg=MUTED,
                 font=(FONT, SMALL)).pack(side="left", padx=(0, 8))
        self.mode_var = tk.StringVar(value=FILTER_MODES[0])
        mode_btn = tk.Menubutton(box, textvariable=self.mode_var, bg="#f7f8fa",
                                 fg=TEXT, font=(FONT, BODY), relief="flat", bd=0,
                                 padx=12, pady=5, cursor="hand2",
                                 activebackground=ACCENT_BG,
                                 activeforeground=TEXT, highlightthickness=1,
                                 highlightbackground=BORDER)
        mode_menu = tk.Menu(mode_btn, tearoff=0, font=(FONT, SMALL))
        for mode in FILTER_MODES:
            mode_menu.add_radiobutton(label=mode, variable=self.mode_var,
                                      value=mode, command=self.reload_list)
        mode_btn.configure(menu=mode_menu)
        mode_btn.pack(side="left", padx=(0, 8))
        self.mode_btn = mode_btn

        self.count_var = tk.StringVar()
        tk.Label(box, textvariable=self.count_var, bg=SURFACE, fg=FAINT,
                 font=(FONT, TINY)).pack(side="right")
    def build_list(self):
        """赛事列表：有截止日期的排前面，7 天内标红。"""
        list_card = Card(self.root, radius=16, pad=8)
        list_card.pack(fill="both", expand=True, padx=PAD, pady=(PAD_S, 0))
        wrap = list_card.inner

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        # 去掉 Treeview 自带的外框和格线，只靠留白和底色分层
        style.layout("Radar.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure("Radar.Treeview", font=(FONT, BODY), rowheight=ROW_H,
                        background=SURFACE, fieldbackground=SURFACE,
                        borderwidth=0, relief="flat")
        style.configure("Radar.Treeview.Heading", font=(FONT, SMALL, "bold"),
                        background="#fafbfc", foreground=MUTED,
                        relief="flat", borderwidth=0, padding=(12, 9))
        style.map("Radar.Treeview.Heading",
                  background=[("active", "#fafbfc")])
        style.map("Radar.Treeview",
                  background=[("selected", ACCENT_BG)],
                  foreground=[("selected", TEXT)])

        self.tree = ttk.Treeview(
            wrap, columns=("left", "due", "star", "title"), show="headings",
            height=8, selectmode="browse", style="Radar.Treeview")
        for col, text, width, anchor in (
                ("left", "剩余", 92, "center"),
                ("due", "截止", 84, "center"),
                ("star", "认可", 56, "center"),
                ("title", "赛事 / 通知", 640, "w")):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor=anchor,
                             stretch=(col == "title"), minwidth=width)

        style.configure("Radar.Vertical.TScrollbar", background="#cfd5dd",
                        troughcolor=SURFACE, bordercolor=SURFACE,
                        arrowcolor=MUTED, borderwidth=0, arrowsize=10,
                        width=10)
        bar = ttk.Scrollbar(wrap, command=self.tree.yview, orient="vertical",
                            style="Radar.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y", padx=(0, 2), pady=2)
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.tag_configure("even", background=SURFACE)
        self.tree.tag_configure("odd", background="#fafbfc")
        self.tree.tag_configure("urgent", foreground="#c02b2b",
                                background="#fdf3f3")
        self.tree.tag_configure("soon", foreground="#a1601a",
                                background="#fffaef")
        self.tree.tag_configure("over", foreground=FAINT)
        self.tree.tag_configure("empty", foreground=FAINT)
        self.tree.tag_configure("hover", background="#eaf0fd")
        self.urls = {}
        self._hover_row = None
        self.tree.bind("<Double-1>", self.on_open_item)
        self.tree.bind("<Motion>", self.on_row_motion)
        self.tree.bind("<Leave>", lambda _e: self._set_hover(None))
        self.tree.bind("<MouseWheel>",
                       lambda e: self.tree.yview_scroll(int(-e.delta / 120), "units"))
    def reload_list(self):
        for row in self.tree.get_children():
            self.tree.delete(row)
        self.urls.clear()
        all_rows = load_items(300)
        rows = filter_rows(all_rows, self.kw_var.get(), self.mode_var.get())
        if getattr(self, "count_var", None) is not None:
            if len(rows) == len(all_rows):
                self.count_var.set("共 %d 条" % len(all_rows))
            else:
                self.count_var.set("显示 %d / 共 %d 条" % (len(rows), len(all_rows)))
        if not rows:
            self.tree.insert("", "end", tags=("empty",),
                             values=("", "", "",
                                     "还没有数据 —— 点「一键捕捉」开始抓取"))
            return
        for i, (title, source, deadline, url) in enumerate(rows):
            n = days_left(deadline)
            if n is None:
                left, tag = "—", ""
                due = ""
            elif n < 0:
                left, tag = "已截止", "over"
                due = deadline[5:]
            elif n == 0:
                left, tag = "今天截止", "urgent"
                due = deadline[5:]
            else:
                left, tag = "剩 %d 天" % n, ("urgent" if n <= 7 else
                                           "soon" if n <= 30 else "")
                due = deadline[5:]
            star = "★" if is_whitelist(title) else ""
            tags = ("odd" if i % 2 else "even",) + ((tag,) if tag else ())
            iid = self.tree.insert("", "end", values=(left, due, star, title),
                                   tags=tags)
            self.urls[iid] = url
        if getattr(self, "chart", None) is not None:
            self.draw_chart()

    def on_row_motion(self, event):
        """鼠标划过哪一行，哪一行就淡淡亮一下 —— 这是"跟手"的感觉来源。"""
        self._set_hover(self.tree.identify_row(event.y) or None)

    def _set_hover(self, iid):
        if iid == self._hover_row:
            return
        if self._hover_row and self.tree.exists(self._hover_row):
            tags = tuple(t for t in self.tree.item(self._hover_row, "tags")
                         if t != "hover")
            self.tree.item(self._hover_row, tags=tags)
        self._hover_row = iid
        if iid:
            tags = tuple(self.tree.item(iid, "tags"))
            if "hover" not in tags:
                self.tree.item(iid, tags=tags + ("hover",))

    def on_open_item(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        url = self.urls.get(sel[0])
        if url:
            try:
                os.startfile(url)
                self.log("\n已在浏览器打开：%s\n" % url)
            except Exception as e:
                self.log("\n打开链接失败：%s\n" % e)

    def build_chart(self):
        """未来 8 周的截止分布 —— 一眼看出哪几周要忙。"""
        chart_card = Card(self.root, height=144, radius=14, fill=FROST, pad=6)
        chart_card.pack(fill="x", padx=PAD, pady=(PAD_S, 0))
        self.chart = tk.Canvas(chart_card.inner, height=104, bg=FROST,
                               highlightthickness=0, bd=0)
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", lambda _e: self.draw_chart())
    def draw_chart(self):
        c = self.chart
        c.delete("all")
        w = max(c.winfo_width(), 240)
        h = max(c.winfo_height(), 80)

        rows = load_items(300)
        today = datetime.now().date()
        weeks = 8
        buckets = [0] * weeks
        for _t, _s, dl, _u in rows:
            n = days_left(dl)
            if n is None or n < 0 or n >= weeks * 7:
                continue
            buckets[n // 7] += 1

        total_future = sum(buckets)
        bad = sum(1 for _t, _s, dl, _u in rows
                  if (days_left(dl) is not None and days_left(dl) < 0))
        star = sum(1 for t, _s, _d, _u in rows if is_whitelist(t))

        c.create_text(16, 14, anchor="nw", text="未来 %d 周的截止分布" % weeks,
                      fill=TEXT, font=(FONT, SMALL, "bold"))
        c.create_text(w - 16, 14, anchor="ne",
                      text="本周 %d　未来 %d　已截止 %d　★ %d"
                           % (buckets[0], total_future, bad, star),
                      fill=MUTED, font=(FONT, TINY))

        pad_l, pad_r, pad_b, pad_t = 16, 16, 26, 34
        plot_w = max(40, w - pad_l - pad_r)
        plot_h = max(20, h - pad_t - pad_b)
        base_y = pad_t + plot_h

        if total_future == 0:
            c.create_line(pad_l, base_y, w - pad_r, base_y, fill="#eef0f4")
            c.create_text(pad_l + plot_w / 2, pad_t + plot_h / 2 - 4,
                          text="未来 8 周没有截止安排",
                          fill=FAINT, font=(FONT, BODY))
            c.create_text(pad_l + plot_w / 2, pad_t + plot_h / 2 + 14,
                          text="这段时间适合备赛，而不是赶截止",
                          fill=FAINT, font=(FONT, TINY))
            return

        slot = plot_w / weeks
        bw = min(34, slot * 0.44)
        peak = max(buckets) or 1

        # 网格线（3 档）
        for k in (0.33, 0.66):
            y = base_y - plot_h * k
            c.create_line(pad_l, y, w - pad_r, y, fill="#f2f4f7", dash=(2, 4))
        c.create_line(pad_l, base_y, w - pad_r, base_y, fill="#e6e8ec")

        # 本周底色
        c.create_rectangle(pad_l, pad_t, pad_l + slot, base_y,
                           fill="#fafbfd", outline="")

        for i, n in enumerate(buckets):
            x = pad_l + slot * (i + 0.5)
            start = today + timedelta(days=i * 7)
            if n:
                bh = max(4, plot_h * n / peak)
                y0 = base_y - bh
                color = "#d9534f" if i == 0 else ("#e0a03c" if i <= 2 else "#6f9fe0")
                c.create_rectangle(x - bw / 2, y0, x + bw / 2, base_y,
                                   fill=color, outline="")
                c.create_text(x, y0 - 9, text=str(n), fill=TEXT,
                              font=(FONT, TINY, "bold"))
            c.create_text(x, base_y + 12, text=start.strftime("%m-%d"),
                          fill=FAINT, font=(FONT, TINY))
    def build_output(self):
        """日志区默认折叠 —— 平时它占的地方应该留给表格。"""
        self.log_open = False
        head = tk.Frame(self.root, bg=BG)
        head.pack(fill="x", padx=PAD, pady=(PAD_S, 6))

        self.log_btn = tk.Label(head, text="▸ 运行日志", bg=BG, fg=MUTED,
                                font=(FONT, SMALL), cursor="hand2")
        self.log_btn.pack(side="left")
        self.log_btn.bind("<Button-1>", lambda _e: self.toggle_log())
        self.log_btn.bind("<Enter>", lambda _e: self.log_btn.configure(fg=TEXT))
        self.log_btn.bind("<Leave>", lambda _e: self.log_btn.configure(fg=MUTED))

        self.log_hint = tk.StringVar(value="")
        tk.Label(head, textvariable=self.log_hint, bg=BG, fg=FAINT,
                 font=(FONT, TINY)).pack(side="left", padx=(10, 0))

        # 作者水印：跟版权声明一样，放右下角、淡灰、不抢眼
        who = author()
        if who:
            tk.Label(head, text="© %s %s" % (datetime.now().year, who),
                     bg=BG, fg="#c3c8d1", font=(FONT, TINY)).pack(side="right")

        self.log_wrap = Card(self.root, radius=14, fill="#0f172a",
                             border="#1e293b", pad=6)
        self.log_wrap_inner = self.log_wrap.inner
        self.out = tk.Text(self.log_wrap_inner, bg="#0f172a", fg="#cbd5e1",
                           font=(MONO, SMALL), relief="flat", bd=0,
                           padx=14, pady=10, wrap="word", state="disabled",
                           insertbackground="white", selectbackground="#2f6bd8",
                           height=LOG_HEIGHT)
        bar = tk.Scrollbar(self.log_wrap_inner, command=self.out.yview, width=10,
                           bg="#1e293b", troughcolor="#0f172a",
                           activebackground="#334155", relief="flat",
                           borderwidth=0, highlightthickness=0)
        self.out.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.out.pack(side="left", fill="both", expand=True, padx=1, pady=1)
        self.out.bind("<MouseWheel>",
                      lambda e: self.out.yview_scroll(int(-e.delta / 120), "units"))

        self.log("欢迎。双击列表里的任意一条，直接在浏览器打开原文。\n"
                 "F5 = 一键捕捉，Ctrl+F = 搜索。\n")
    def toggle_log(self, force=None):
        """展开/收起日志，带高度补间（不是一下子跳出来）。"""
        open_now = (not self.log_open) if force is None else force
        if open_now and not self.log_open:
            self.out.configure(height=1)
            self.log_wrap.pack(fill="both", expand=False, padx=PAD, pady=(0, PAD))
            self.log_open = True
            self.log_btn.configure(text="▾ 运行日志")
            self.animate_log(1, LOG_HEIGHT)
        elif not open_now and self.log_open:
            self.log_open = False
            self.log_btn.configure(text="▸ 运行日志")
            self.animate_log(self.out.cget("height"), 1,
                             on_done=self._collapse_done)

    def animate_log(self, start_h, end_h, on_done=None):
        def frame(k):
            self.out.configure(height=max(1, int(round(start_h + (end_h - start_h) * k))))
        self.animate(150, frame, on_done)

    def _collapse_done(self):
        try:
            self.log_wrap.pack_forget()
            self.out.configure(height=LOG_HEIGHT)
        except Exception:
            pass

    # -- 状态 --
    def refresh(self):
        n = db_count()
        md = today_md()
        srcs = enabled_sources()
        bits = []

        rows = load_items(300)
        open_now = sum(1 for r in rows if (days_left(r[2]) or -1) >= 0)
        if n < 0:
            bits.append("历史库读不出来")
        else:
            bits.append("历史库 %d 条" % n)
            bits.append("未截止 %d" % open_now)

        if md:
            try:
                stamp = datetime.fromtimestamp(os.path.getmtime(md))
                bits.append("今天 %s 捕捉过" % stamp.strftime("%H:%M"))
            except OSError:
                bits.append("今天已捕捉")
        else:
            bits.append("今天还没捕捉")
        bits.append("%d 个源已启用" % len(srcs))

        nearest = None
        for _t, _s, deadline, _u in load_items(200):
            if not deadline:
                continue
            d = days_left(deadline)
            if d is not None and d >= 0:
                nearest = (deadline, d)
                break
        if nearest:
            bits.append("最近截止 %s（剩 %d 天）" % (nearest[0][5:], nearest[1]))

        # 上一次运行的量化指标（体检条）
        try:
            import radar as _r
            last = _r.read_last_run()
        except Exception:
            last = {}
        if last:
            t = (last.get("time") or "")[11:16]
            bits.append("上次 %s · 源 %d/%d · %.1fs · 新增 %s" % (
                t or "?", last.get("sources_ok", 0), last.get("sources_total", 0),
                last.get("elapsed", 0.0), last.get("new", 0)))

        self.status_var.set("　·　".join(bits[:-1]) if len(bits) > 1 else
                            "　·　".join(bits))
        if len(bits) > 1:
            self.metrics_var.set(bits[-1])
        self.reload_list()

    def log(self, text):
        self.out.configure(state="normal")
        self.out.insert("end", text)
        self.out.see("end")
        self.out.configure(state="disabled")

    def set_busy(self, busy):
        self.busy = busy
        for b in self.buttons:
            b.configure(state="disabled" if busy else "normal")

    # -- 跑子进程 --
    def start(self, jobs, title):
        """jobs 是 [(脚本, [参数...]), ...]，按顺序跑。"""
        if self.busy:
            return
        self.set_busy(True)
        self.proc = None
        self.run_started = time.time()
        self.run_var.set("运行中 0s…")
        try:
            self.bar.pack(side="right", padx=(0, 12))
            self.bar.start(15)           # 流动的进度条，比干瞪眼强
        except Exception:
            pass
        self.toggle_log(force=True)      # 开跑就把日志展开，让人看得见进度
        self.tick()
        self.log("\n" + "=" * 66 + "\n")
        self.log("▶ %s\n" % title)
        threading.Thread(target=self.worker, args=(jobs,), daemon=True).start()

    def tick(self):
        """每秒刷新"运行中 Ns"，并防止卡死一直跑下去。"""
        if not self.busy:
            return
        elapsed = time.time() - self.run_started
        self.run_var.set("运行中 %ds…" % int(elapsed))
        if elapsed > 300 and self.proc is not None:
            self.log("\n[超时] 已经跑了 5 分钟，自动停掉。检查网络后再试一次。\n")
            try:
                self.proc.kill()
            except Exception:
                pass
        self.root.after(500, self.tick)

    def worker(self, jobs):
        code = 0
        # -u = 不缓冲。不加这个，radar.py 的输出会被攒住，
        # 窗口里就表现为"点了半天什么也不显示"。
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        for script, args in jobs:
            cmd = [sys.executable, "-u", os.path.join(HERE, script)] + list(args)
            self.queue.put("$ python %s %s\n\n" % (script, " ".join(args)))
            try:
                proc = subprocess.Popen(
                    cmd, cwd=HERE, env=env, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW)
                self.proc = proc
                for raw in iter(proc.stdout.readline, b""):
                    self.queue.put(raw.decode("utf-8", "replace"))
                code = proc.wait() or code
                self.proc = None
            except Exception as e:
                self.queue.put("启动失败：%s\n" % e)
                code = code or -1
        self.queue.put(("done", code))

    def pump(self):
        try:
            while True:
                item = self.queue.get_nowait()
                if isinstance(item, tuple):
                    self.finish(item[1])
                else:
                    self.log(item)
        except queue.Empty:
            pass
        self.root.after(120, self.pump)

    def finish(self, code):
        self.set_busy(False)
        self.run_var.set("")
        try:
            self.bar.stop()
            self.bar.pack_forget()
        except Exception:
            pass
        self.proc = None
        self.refresh()
        if code == 0:
            n = len(self.tree.get_children())
            self.log_hint.set("上次：成功 · %d 条 · %s" % (
                n, datetime.now().strftime("%H:%M")))
            self.log("\n✔ 完成。上面的列表已更新。\n")
        else:
            self.log_hint.set("上次：出错（返回码 %d）" % code)
            self.log("\n✘ 出错了（返回码 %d）。把上面的内容截图发我。\n" % code)

    def on_ranking(self):
        """赛事排行榜：只按外部权威数据打分，不含本校任何数据。"""
        try:
            import ranking
        except Exception as e:
            messagebox.showerror("打不开排行榜", "缺少 ranking.py / ranking_data.py：\n%s" % e)
            return

        rows = ranking.rank()
        win = tk.Toplevel(self.root)
        win.title("赛事排行榜 · 只按外部权威数据打分")
        win.configure(bg=BG)
        win.geometry("1000x640")
        win.transient(self.root)

        tk.Label(win, text="赛事客观排名（%d 项）" % len(rows), bg=BG, fg="#111827",
                 font=(FONT, 13, "bold")).pack(anchor="w", padx=16, pady=(12, 0))
        tk.Label(win,
                 text="打分只用外部来源：① 是否进中国高等教育学会《全国普通高校"
                      "大学生竞赛分析报告》目录（30 分）② 目录位次（0–15）"
                      "③ 国际/国家/省层级 ④ 主办方层级。不含本校获奖率或参与率。",
                 bg=BG, fg="#6b7280", font=(FONT, 8), justify="left",
                 wraplength=950).pack(anchor="w", padx=16, pady=(2, 8))

        wrap = tk.Frame(win, bg=BG)
        wrap.pack(fill="both", expand=True, padx=16, pady=(0, 6))
        cols = ("rank", "grade", "score", "star", "catalog", "level", "host",
                "rate", "name")
        tree = ttk.Treeview(wrap, columns=cols, show="headings", style="Radar.Treeview")
        for col, text, width, anchor in (
                ("rank", "排名", 48, "center"), ("grade", "级", 32, "center"),
                ("score", "分", 40, "center"), ("star", "难度", 76, "center"),
                ("catalog", "学会榜单", 76, "center"),
                ("level", "层级", 52, "center"), ("host", "主办", 58, "center"),
                ("rate", "获奖率（官方公布）", 200, "w"),
                ("name", "赛事", 372, "w")):
            tree.heading(col, text=text)
            tree.column(col, width=width, anchor=anchor, stretch=(col == "name"))
        bar = tk.Scrollbar(wrap, command=tree.yview, width=10, bg="#e5e7eb",
                           relief="flat", borderwidth=0, highlightthickness=0)
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)

        tree.tag_configure("S", background="#dcfce7", foreground="#14532d")
        tree.tag_configure("A", background="#eff6ff")
        tree.tag_configure("B", background="#ffffff")
        tree.tag_configure("C", background="#f9fafb", foreground="#4b5563")
        tree.tag_configure("D", background="#f3f4f6", foreground="#9ca3af")

        for r in rows:
            tree.insert("", "end", tags=(r["grade"],),
                        values=(r["rank"], r["grade"], r["score"], r["star_text"],
                                ("第 %d 项" % r["no"]) if r["in_catalog"] else "—",
                                r["level"], r["host"],
                                r["rate_short"], r["name"]))

        # 选中一行 → 底部显示完整说明（获奖率的全文、来源、难度依据、官网）
        self.rank_info = tk.StringVar(value="　选中任意一行，这里显示完整说明（获奖率全文 / 来源 / 难度依据）")
        info = tk.Label(win, textvariable=self.rank_info, bg="#f9fafb", fg="#374151",
                        font=(FONT, 9), justify="left", anchor="w",
                        wraplength=950, padx=10, pady=6)
        info.pack(fill="x", padx=16, pady=(0, 4))

        def on_pick(_e=None):
            sel = tree.selection()
            if not sel:
                return
            r = rows[tree.index(sel[0])]
            bits = [r["name"]]
            bits.append("难度 %s（%s）" % (r["star_text"], r["star_why"]))
            if r.get("rate"):
                bits.append("获奖率：%s" % r["rate"])
                if r.get("rate_src"):
                    bits.append("来源：%s" % r["rate_src"])
            else:
                bits.append("获奖率：官方未公布")
            if r.get("site"):
                bits.append(r["site"])
            self.rank_info.set("　·　".join(bits))

        tree.bind("<<TreeviewSelect>>", on_pick)

        tk.Label(win,
                 text="满分 %d 分　·　难度=拿最高级别奖的难度（%d 项实测，其余按层级/门槛推定）"
                      "　·　获奖率只写官方公布的（%d/%d 项）"
                      % (ranking.MAX_SCORE,
                         sum(1 for r in rows if r["star_measured"]),
                         sum(1 for r in rows if r.get("rate")), len(rows)),
                 bg=BG, fg="#9ca3af", font=(FONT, 8)).pack(anchor="w", padx=16,
                                                           pady=(0, 10))

    def on_about(self):
        v, d = version()
        messagebox.showinfo(
            "关于",
            "竞赛信息雷达 v%s（%s）\n\n作者：%s\n\n"
            "只抓公开页面，不做登录抓取。\n程序目录：\n%s"
            % (v, d, author() or "（未填写）", HERE))

    def on_open_log(self):
        path = os.path.join(HERE, "radar.log")
        if not os.path.exists(path):
            messagebox.showinfo("还没有日志", "还没跑过，跑一次就有日志了。")
            return
        try:
            os.startfile(path)
        except Exception as e:
            self.log("\n打开日志失败：%s\n" % e)

    # -- 按钮 --
    def on_run(self):
        self.start([("radar.py", [])], "一键捕捉：抓取 5 个源 + 补抓截止日期")

    def on_probe(self):
        self.start([("radar.py", ["--probe"])], "检查 5 个数据源能不能抓到")

    def on_open_result(self):
        path = today_md() or latest_md()
        if not path:
            messagebox.showinfo("还没有清单", "先点「一键捕捉」，跑完就会生成今天的清单。")
            return
        try:
            os.startfile(path)
            self.log("\n已导出（用记事本打开）：%s\n" % os.path.basename(path))
        except Exception as e:
            self.log("\n打开失败：%s\n" % e)

    def on_open_folder(self):
        try:
            os.startfile(HERE)
        except Exception as e:
            self.log("\n打开失败：%s\n" % e)

    def on_selftest(self):
        self.start([("tests/test_extract.py", []),
                    ("tests/test_pipeline.py", []),
                    ("tests/test_files.py", [])],
                   "跑 104 项自测")

    def on_close(self):
        if self.busy:
            if not messagebox.askyesno("还在运行", "抓取还没结束，确定要关闭吗？"):
                return
        self.root.destroy()


# ---------------------------------------------------------------- 启动

def relaunch_without_console():
    """用 python.exe 启动时，改成 pythonw.exe 重开——这样不会有个黑窗口挂在后面。

    返回 True 表示已经重开，本进程可以直接退出。
    """
    if os.name != "nt":
        return False
    try:
        import ctypes
        if not ctypes.windll.kernel32.GetConsoleWindow():
            return False        # 本来就没有控制台（已经是 pythonw 启动的）
    except Exception:
        return False
    exe = sys.executable
    if not exe.lower().endswith("python.exe"):
        return False
    pyw = exe[: -len("python.exe")] + "pythonw.exe"
    if not os.path.exists(pyw):
        return False
    try:
        subprocess.Popen([pyw, os.path.join(HERE, "radar_ui.py")])
    except Exception:
        return False
    return True


def set_taskbar_id():
    """让任务栏把它当成独立程序（否则会归到 python.exe 下面，图标也不对）。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "CCUFE.CompetitionRadar.UI")
    except Exception:
        pass


def main():
    enable_dpi_awareness()          # 必须在建窗口之前，否则高分屏全程发虚
    set_taskbar_id()
    if relaunch_without_console():
        return 0
    if not HAVE_TK:
        print("这个 Python 没有 tkinter，改用命令行菜单。")
        import menu
        return menu.main()
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        detail = traceback.format_exc()
        try:
            if HAVE_TK:
                r = tk.Tk()
                r.withdraw()
                messagebox.showerror("启动器出错", detail[-1800:])
                r.destroy()
        except Exception:
            pass
        sys.exit(1)
