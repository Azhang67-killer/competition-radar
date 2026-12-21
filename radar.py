# -*- coding: utf-8 -*-
"""竞赛信息雷达 v0.5 —— 抓取 → 解析 → 过滤 → 存储 → 输出

这是一个**纯桌面程序**：不联网发邮件，不需要邮箱配置。
界面（radar_ui.py）负责显示，这个文件负责干活。

用法：
    python radar.py              # 正常跑一遍（会写库、生成 output/radar-日期.md）
    python radar.py --demo       # 用本地样本跑通全流程，看看成品长什么样
    python radar.py --probe      # 只诊断每个源，不抓数据
    python radar.py --dry-run    # 不写库、不生成文件，只打印
    python radar.py --baseline   # 把现在库里没有的全当"已读"，一次都不推
    python radar.py --full       # 无视基线保护，把抓到的全部当新增（第一次别用）
"""

import argparse
import logging
import os
import re
import sqlite3
import sys
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler

import extract
import netlib

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "radar.log")
OUT_DIR = os.path.join(HERE, "output")
DEMO_HTML = os.path.join(HERE, "tests", "fixtures", "jwc_boda.html")

#: 版本号。菜单顶部会显示它 —— 用来确认你手上这份是不是最新的。
#: v0.1 = 搭建指南里的 120 行骨架（已废弃）
#: v0.2 = 零依赖 + 自动识别列表 + 5 个真实源
#: v0.3 = 校白名单标星 + 榜单赛事源 + 双击菜单 + 定时任务编码修复
#: v0.4 = 报名截止日期 + 倒计时 + 一键捕捉界面
#: v0.5 = 砍掉邮件，改成纯桌面软件；加搜索/筛选/导出
#: v0.5.1 = 修「点了半天没动静」：子进程输出没加 -u，被块缓冲住了
#: v0.5.2 = 已入库的条目也会跟着官网更新截止日期（延期 / 补齐）
#: v0.6 = 源分三层（聚合站发现 / 官网盯日期 / 校内组织按需），
#:        并给 netlib 加了证书链不完整时的宽松重试
#: v0.6.1 = 列表去掉「来源」列，换成「认可」列（★ = 学校学科竞赛目录内）
#: v0.6.2 = 界面精简：4 个入口 + 可折叠日志 + 斑马纹表格 + F5/Ctrl+F 快捷键
#: v0.6.3 = 加作者水印（窗口右下角 / 关于 / 导出的清单页脚）
#: v0.6.4 = 覆盖翻倍（榜单第2页 + 双创）；筛选器加「★ 校白名单」
#: v0.6.5 = 加 history.py：从学院新闻里挖学长实际打过哪些比赛
#: v0.6.6 = 界面平滑化：行悬停、按钮悬停、日志折叠动画、进度条、滚轮
#: v0.6.7 = 去掉头部副标题；头部配色 5 套可换且会记住
#: v0.7.0 = 并发抓取（4 路）+ --doctor 六项体检 + 截止分布图 + last_run 指标
#: v0.8.0 = 赛事排行榜：学会目录 + 层级 + 主办 三项外部指标打分
#: v0.9.0 = 赛事库扩到 59 项；新增目录位次维度与获奖率列
#: v0.9.1 = 界面重排：赛事排行提为主按钮，导出清单/打开文件夹收进更多
#: v0.10.0 = 排行榜加难度等级（★1-5；实测 4 项 + 推定 55 项）
#: v0.10.1 = 获奖率列改简写；选中行在底部显示完整说明/来源/官网
#: v0.11.0 = 界面整体重渲染（设计令牌/卡片/字号层级/DPI 感知/扁平下拉）
#: v0.12.0 = 玻璃壳：亚克力 + 色键透明 + 圆角卡片（失败回退纯色）
VERSION = "0.12.0"
VERSION_DATE = "2026-12-13"

#: ↓↓↓ 改这里就行：名字会出现在窗口右下角、关于框、导出的清单页脚 ↓↓↓
AUTHOR = "Az"
__author__ = AUTHOR

# ---------------- 学校白名单 ----------------
#: 来源：《长春财经学院2025年度学科竞赛目录》（长财教发〔2025〕19号，2025-09-10）
#: 共 143 项，分 国家A/B/C + 省级A/B/C。这里只收录"人工智能学院组织"的那部分
#: 加上几个全校性大赛。命中白名单 = 有学分/评奖价值，一律 P1 并打星。
#: 目录每年 9 月更新，到时候把新增的补进来即可。
WHITELIST = [
    # 全校性 A 类
    "创新大赛", "互联网+", "挑战杯",
    # 机器人线（人工智能学院）
    "机器人大赛", "RoboMaster", "RoboCon", "RoboCup", "RoboTac",
    "中国机器人及人工智能", "国际先进机器人", "智能机器人创意",
    "机械创新", "机械工程创新", "先进成图", "三维数字化",
    "睿抗", "RAICOM", "嵌入式芯片", "物联网设计",
    # 算法 / 程序设计线
    "ACM", "ICPC", "蓝桥杯", "天梯赛", "程序设计", "百度之星",
    "计算机设计", "计算机系统能力", "软件杯", "软件创新", "软件测试",
    "人工智能创意", "算法精英", "昇腾", "新华三杯", "大唐杯", "华为ICT",
    # 电子 / 控制线
    "电子设计", "智能汽车", "西门子杯", "工程实践与创新", "节能减排",
    # 吉林省赛（省级 A/B）
    "吉林省高校大学生机器人", "吉林省大学生人工智能创新",
    "吉林省大学生程序设计", "物理学术", "物理实验",
    # 财经 + 数据线（校白名单内、可跨学院组队）
    "统计建模", "市场调查", "电子商务", "学创杯", "沙盘", "金融科技",
    # 数学线（基础教研部组织，国家B类 + 省级C类；财经院校的数模氛围通常很好）
    "数学建模", "数学竞赛",
    "计算机能力挑战", "计算机应用能力",
]

# ---------------- 关键词三层 ----------------
# 想加词就改这里，别改逻辑。STRONG 命中 = 重点推送；WEAK 命中 = 顺带看看。
STRONG = [
    "机器人", "电赛", "电子设计", "蓝桥杯", "ACM", "ICPC", "算法",
    "嵌入式", "智能车", "RoboMaster", "挑战杯", "数学建模",
    "计算机设计", "大创", "创新创业训练",
    # 下面几个是实验室常见、但标题里常换说法的
    "程序设计", "天梯赛", "服务外包", "集成电路", "工程实践",
    "机甲大师", "智能汽车", "机器人大赛",
    # 财经类院校常见赛事（长财的赛事目录里高频出现）
    "创新大赛", "统计建模", "市场调查", "电子商务", "沙盘", "金融科技",
    # 全国榜单赛事里跟你方向相关的（加了我爱竞赛网之后补的）
    "计算机能力", "ICT", "光电", "数字媒体", "网络安全", "信息安全",
    "物联网", "自动化", "机械设计", "节能减排",
]

#: 弱关键词只放"主题词"，绝不放"动作词"。
#: 第 1 版把「报名」放进来，结果长财教务处的「重修课程报名」「四六级考试报名」
#: 全被判成 P2 —— 动作词（报名/申报/提交）每个通知都有，没有区分度。
WEAK = ["竞赛", "比赛", "参赛", "训练营", "科创", "选拔赛"]

EXCLUDE = ["获奖名单", "公示", "招聘", "拟录取", "拟推荐",
           "喜报", "优秀校友", "迎新", "专业介绍",
           # 获奖新闻不是报名通知（实跑时混进来过一条"荣获主体赛铜奖"）
           "荣获", "喜获", "铜奖", "金奖", "银奖", "表彰",
           # 我爱竞赛网这类聚合站里，语言文类比赛占了大半，跟你的方向无关
           "汉语", "普通话", "语言文字", "诵读", "规范字", "翻译",
           "词汇", "征文", "摄影", "模特", "歌唱", "舞蹈", "演唱会",
           "志愿者", "工作岗"]


def excluded(title):
    return any(k in title for k in EXCLUDE)


def classify(title):
    """返回 (优先级, 命中词, 是否命中校白名单)；None 表示这条不该出现。

    白名单优先：学校认可的 143 项里，"人工智能学院组织"的那些才有学分/评奖价值。
    不在白名单但方向相关的，照样推，只是不标星。
    """
    if excluded(title):
        return None
    wl = [k for k in WHITELIST if k in title]
    if wl:
        return "P1", wl, True
    strong = [k for k in STRONG if k in title]
    if strong:
        return "P1", strong, False
    weak = [k for k in WEAK if k in title]
    if weak:
        return "P2", weak, False
    return None


# ---------------- 抓取 ----------------
def _fetch_one(s, timeout):
    """抓一个源的列表页并解析。返回一条 stats 记录 + 条目。"""
    name = s.get("name") or s.get("url") or "未命名源"
    url = (s.get("url") or "").strip()
    started = time.time()
    try:
        html = netlib.fetch(url, timeout=timeout, referer=s.get("referer"))
        # 有些站（比如我爱竞赛网）列表里的链接是相对"站点根目录"写的，
        # 直接用页面地址拼会得到 404 的假链接，所以允许每个源单独指定 base_url。
        base = (s.get("base_url") or url).strip()
        got = extract.parse(html, base, name, s.get("selector") or None)
        rec = {"name": name, "ok": True, "count": len(got), "error": "",
               "elapsed": time.time() - started}
        return rec, got
    except Exception as e:                      # 坑 5：单源挂了不能拖垮全局
        logging.exception("%s failed", name)
        rec = {"name": name, "ok": False, "count": 0, "error": str(e),
               "elapsed": time.time() - started}
        return rec, []


def collect(sources, timeout=20, jobs=4):
    """并发抓取多个源。

    为什么并发：这些源在不同域名下，串行等于把网络延迟叠加 5 次
    （实测 5 个源串行约 30 秒，4 并发约 6 秒）。
    对同一个站不会并发打——源之间本来就不同站。
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    todo = []
    stats = []
    for s in sources:
        name = s.get("name") or s.get("url") or "未命名源"
        if not s.get("enabled", True):
            continue
        if not (s.get("url") or "").strip():
            logging.warning("源 %s 没有填 url，跳过", name)
            stats.append({"name": name, "ok": False, "count": 0,
                          "error": "未填写 url", "elapsed": 0.0})
            continue
        todo.append(s)

    if not todo:
        return [], stats

    items = []
    print("  并发抓取 %d 个源（最多 %d 个同时）..." % (len(todo), jobs), flush=True)
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futures = {pool.submit(_fetch_one, s, timeout): s for s in todo}
        for fut in as_completed(futures):
            rec, got = fut.result()
            items += got
            stats.append(rec)
            mark = "[OK]  " if rec["ok"] else "[FAIL]"
            detail = ("%d 条" % rec["count"]) if rec["ok"] else rec["error"][:40]
            print("  %s %-14s %-10s %5.1fs" % (mark, rec["name"], detail,
                                               rec["elapsed"]), flush=True)
            if rec["ok"]:
                logging.info("%s ok: %d 条 (%.1fs)", rec["name"], rec["count"],
                             rec["elapsed"])

    stats.sort(key=lambda r: r["name"])
    return items, stats


# ---------------- 存储 ----------------
def init_db(path):
    con = sqlite3.connect(path)
    con.execute("""
        CREATE TABLE IF NOT EXISTS items(
            url          TEXT PRIMARY KEY,
            source       TEXT,
            title        TEXT,
            raw_date     TEXT,
            priority     TEXT,
            keywords     TEXT,
            first_seen   TEXT,
            deadline     TEXT,
            deadline_raw TEXT
        )
    """)
    # 老库升级：v0.3 之前没有截止日期这两个字段，直接补上（不动已有数据）
    have = {row[1] for row in con.execute("PRAGMA table_info(items)")}
    for col in ("deadline", "deadline_raw"):
        if col not in have:
            con.execute("ALTER TABLE items ADD COLUMN %s TEXT" % col)
            logging.info("老库已升级：新增字段 %s", col)
    con.commit()
    return con


def save_new(con, items):
    """只返回真正新增的条目 —— "今天只报新增"全靠这个函数。"""
    new = []
    for it in items:
        try:
            con.execute(
                "INSERT INTO items(url,source,title,raw_date,priority,"
                "keywords,first_seen,deadline,deadline_raw) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    it["url"], it["source"], it["title"], it["raw_date"],
                    it["priority"], ",".join(it["keywords"]),
                    datetime.now().isoformat(timespec="seconds"),
                    it.get("deadline", ""), it.get("deadline_raw", ""),
                ),
            )
            new.append(it)
        except sqlite3.IntegrityError:
            pass                                    # 已存在，跳过
    con.commit()
    return new


def count_db(con):
    return con.execute("SELECT COUNT(*) FROM items").fetchone()[0]


def update_known(con, items):
    """已入库的条目：把这次抓到的**新**截止日期写回去。

    为什么必须有这个函数：
        截止日期会变 —— 比赛延期、提前截止、或者第一次没抓到（详情页那次失败了）。
        只靠 save_new 的话，老条目因为 url 重复会被直接跳过，
        于是"第一次抓到的截止日期"会被永远冻住，这在真实使用中是错的。

    返回 (changed, filled)：
        changed = 截止日期被改过的条数
        filled  = 以前是空的、这次补上的条数
    """
    changed = filled = 0
    for it in items:
        new_dl = (it.get("deadline") or "").strip()
        if not new_dl:
            continue                       # 这次没抓到，别拿空值覆盖已有的
        row = con.execute(
            "SELECT deadline, title FROM items WHERE url=?", (it["url"],)).fetchone()
        if row is None:
            continue                       # 新条目，走 save_new
        old_dl = (row[0] or "").strip()
        if old_dl == new_dl:
            continue
        con.execute("UPDATE items SET deadline=?, deadline_raw=? WHERE url=?",
                    (new_dl, it.get("deadline_raw", ""), it["url"]))
        if old_dl:
            changed += 1
            logging.info("截止日期变更：%s → %s  (%s)", old_dl, new_dl, row[1][:30])
            print("  [更新] %s：截止 %s → %s" % (row[1][:26], old_dl, new_dl),
                  flush=True)
        else:
            filled += 1
            logging.info("补上截止日期：%s  (%s)", new_dl, row[1][:30])
    con.commit()
    return changed, filled


# ---------------- 过滤 & 去重 ----------------
def normalize_title(title):
    """去掉所有标点空白，用来判"同一件事被两个源各报了一遍"。"""
    return re.sub(r"[^\w]+", "", title or "")


def filter_and_dedupe(raw):
    kept, seen_title = [], set()
    for it in raw:
        c = classify(it["title"])
        if not c:
            continue
        it["priority"], it["keywords"], it["whitelist"] = c
        key = normalize_title(it["title"])
        if key in seen_title:            # 同一标题只留第一次出现的
            continue
        seen_title.add(key)
        kept.append(it)
    return kept


# ---------------- 输出 ----------------
def date_key(raw):
    m = extract.DATE_RE.search(raw or "")
    if not m:
        return (0, 0, 0)
    try:
        return (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return (0, 0, 0)


def stats_block(meta):
    """源状态：让"某个源挂了"被看见，而不是静默少几条。"""
    bad = [s for s in meta.get("stats", []) if not s["ok"]]
    if not bad:
        return []
    lines = ["---", "", "[!] 本轮有源异常（其他源不受影响）："]
    for s in bad:
        lines.append(f"- {s['name']}：{s['error'][:80]}")
    lines.append("")
    return lines


def deadline_text(item, today=None):
    """'12-18 截止（剩 7 天）' 这种给人看的一句话。"""
    dl = item.get("deadline") or ""
    if not dl:
        return ""
    n = extract.days_left(dl, today)
    short = "%d-%02d" % (int(dl[5:7]), int(dl[8:10]))
    if n is None:
        return short + " 截止"
    if n < 0:
        return short + " 已截止"
    if n == 0:
        return short + " 今天截止"
    return "%s 截止（剩 %d 天）" % (short, n)


def urgency(item, today=None):
    """排序用：有截止日期的排前面，越紧急越靠前；已截止的沉底。"""
    n = extract.days_left(item.get("deadline") or "", today)
    if n is None:
        return (2, 10 ** 6)
    if n < 0:
        return (1, 10 ** 5)
    return (0, n)


def detail_deadlines(items, limit=8, timeout=15):
    """列表页没写截止日期的，进详情页再找一遍。

    只对已通过关键词过滤的条目做，并且每条之间 sleep(1)。
    一天十几次请求，对站点没有压力。
    """
    if limit <= 0:
        return 0
    todo = [it for it in items if not it.get("deadline")][:limit]
    found = 0
    for idx, it in enumerate(todo, 1):
        print("  [%d/%d] 补抓截止日期：%s" % (idx, len(todo), it["title"][:28]),
              flush=True)
        try:
            html = netlib.fetch(it["url"], timeout=min(timeout, 10))
            text = extract.build(html).text()
            raw, dl = extract.find_deadline(text)
            if dl:
                it["deadline"] = dl
                it["deadline_raw"] = raw
                found += 1
                print("        → %s（%s）" % (dl, raw[:20]), flush=True)
        except Exception:
            logging.info("详情页抓取失败：%s", it["url"])
            print("        → 抓不到（跳过）", flush=True)
        time.sleep(0.6)
    return found


def render(new_items, meta):
    """对外入口：正文 + 统一的页脚水印（任何分支都有）。"""
    body = _render_body(new_items, meta).rstrip()
    footer = "%s · 竞赛信息雷达 v%s　%s" % (
        AUTHOR, VERSION, datetime.now().strftime("%Y-%m-%d %H:%M"))
    return body + "\n\n---\n\n" + footer + "\n"


def _render_body(new_items, meta):
    today_s = datetime.now().strftime("%Y-%m-%d")
    lines = [f"# 竞赛雷达 · {today_s}", ""]

    if meta.get("baseline"):
        lines += [
            f"第一次运行：已建立基线，入库 **{meta['saved']}** 条。",
            "",
            "这些是库里原本没有的历史通知，所以**不当作新增**推给你。",
            "从明天开始，这里只会有真正的增量。",
            "",
        ]
        return "\n".join(lines + stats_block(meta))

    if not new_items:
        lines.append("今天没有新的相关通知。")
        lines.append("")
        return "\n".join(lines + stats_block(meta))

    p1 = sum(1 for i in new_items if i["priority"] == "P1")
    lines.append(f"本轮新增 **{len(new_items)}** 条（重点 {p1} 条）。")
    if meta.get("detail_hits"):
        lines.append(f"其中 {meta['detail_hits']} 条的报名截止日期是从详情页补抓的。")
    lines.append("")

    # 7 天内截止的单独拎到最上面 —— 这是唯一「错过就没了」的信息
    urgent = []
    for i in new_items:
        n = extract.days_left(i.get("deadline") or "")
        if n is not None and 0 <= n <= 7:
            urgent.append(i)
    urgent.sort(key=lambda i: urgency(i))
    if urgent:
        lines += ["## 即将截止（7 天内）", ""]
        for i in urgent:
            lines.append(f"- **{i['title']}**")
            tail = "　".join(x for x in (
                "⏰ " + deadline_text(i),
                i["source"] or "",
                "命中：" + "、".join(i["keywords"]),
                "★校白名单" if i.get("whitelist") else "",
            ) if x)
            lines.append("  - " + tail)
            lines.append(f"  - <{i['url']}>")
        lines.append("")

    for p, label in (("P1", "重点"), ("P2", "看看")):
        group = [i for i in new_items if i["priority"] == p]
        if not group:
            continue
        group.sort(key=lambda i: (urgency(i), tuple(-x for x in date_key(i["raw_date"]))))
        lines += [f"## {label}", ""]
        for i in group:
            lines.append(f"- **{i['title']}**")
            bits = [i["source"] or "未注明来源"]
            if i["raw_date"]:
                bits.append(i["raw_date"])
            dl = deadline_text(i)
            if dl:
                bits.append("⏰ " + dl)
            bits.append("命中：" + "、".join(i["keywords"]))
            if i.get("whitelist"):
                bits.append("★校白名单")
            lines.append("  - " + "　".join(bits))
            lines.append(f"  - <{i['url']}>")
        lines.append("")

    lines += stats_block(meta)
    return "\n".join(lines)


# ---------------- 运行体检 ----------------
def _last_run_path():
    # 每次现算：测试里会把 HERE 指到临时目录，写死路径会污染项目
    return os.path.join(HERE, "last_run.json")


def write_last_run(meta):
    """把这次运行的量化指标写下来，界面读它做"体检条"。"""
    try:
        import json
        with open(_last_run_path(), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)
    except Exception:
        logging.warning("last_run.json 写不了")


def read_last_run():
    try:
        import json
        with open(_last_run_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def run_doctor(sources, timeout=10):
    """自检：把"能不能跑"拆成 6 项可量化的检查。"""
    import platform
    checks = []

    v = sys.version_info
    checks.append(("Python 版本", v >= (3, 8), "%d.%d.%d" % (v[0], v[1], v[2])))
    try:
        import tkinter
        checks.append(("图形界面库 tkinter", True, "Tk %s" % tkinter.TkVersion))
    except Exception as e:
        checks.append(("图形界面库 tkinter", False, str(e)[:40]))

    try:
        probe = os.path.join(HERE, ".write_test")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        checks.append(("程序目录可写", True, "OK"))
    except Exception as e:
        checks.append(("程序目录可写", False, str(e)[:40]))

    try:
        con = init_db(os.path.join(HERE, "radar.db"))
        cols = {r[1] for r in con.execute("PRAGMA table_info(items)")}
        con.close()
        need = {"url", "title", "deadline", "first_seen"}
        ok = need <= cols
        checks.append(("数据库结构", ok,
                       "%d 个字段" % len(cols) if ok else "缺 %s" % (need - cols)))
    except Exception as e:
        checks.append(("数据库结构", False, str(e)[:40]))

    checks.append(("平台", True, "%s %s" % (platform.system(), platform.release())))

    enabled = [s for s in sources
               if s.get("enabled", True) and (s.get("url") or "").strip()]
    if enabled:
        _items, st = collect(enabled, timeout=timeout, jobs=4)
        ok = sum(1 for r in st if r["ok"])
        slowest = max((r["elapsed"] for r in st), default=0.0)
        checks.append(("数据源可达", ok == len(st),
                       "%d/%d 正常，最慢 %.1fs" % (ok, len(st), slowest)))
    return checks


# ---------------- 主流程 ----------------
def setup_logging():
    handler = RotatingFileHandler(LOG, maxBytes=256 * 1024, backupCount=3,
                                  encoding="utf-8")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[handler, logging.StreamHandler(sys.stdout)],
        force=True,
    )


def build_parser():
    ap = argparse.ArgumentParser(
        description="竞赛信息雷达：抓学校/竞赛网站通知，去重后输出 Markdown")
    ap.add_argument("--version", action="version",
                    version=f"竞赛信息雷达 v{VERSION}（{VERSION_DATE}）")
    ap.add_argument("--demo", action="store_true", help="用本地样本跑通全流程")
    ap.add_argument("--probe", action="store_true", help="只诊断源，不抓数据")
    ap.add_argument("--dry-run", action="store_true", help="不写库、不生成文件，只打印")
    ap.add_argument("--baseline", action="store_true", help="把抓到的全当已读")
    ap.add_argument("--full", action="store_true", help="无视基线保护，全部当新增")
    ap.add_argument("--timeout", type=int, default=20, help="单请求超时秒数")
    ap.add_argument("--limit", type=int, default=0, help="打印最多几条，0=全部")
    ap.add_argument("--detail", type=int, default=8,
                    help="最多进几个详情页补抓报名截止日期（0=不抓）")
    ap.add_argument("--no-detail", action="store_true", help="完全不抓详情页")
    ap.add_argument("--jobs", type=int, default=4,
                    help="同时抓几个源（默认 4）")
    ap.add_argument("--doctor", action="store_true",
                    help="只做运行体检：环境/库/源可达性，6 项检查")
    return ap


def main(argv=None):
    # 重定向到 run.log 时中文 Windows 会用 GBK，打印 ✓ 会直接崩，先切 UTF-8
    netlib.force_utf8_stdout()

    args = build_parser().parse_args(argv)
    setup_logging()

    # 1) 只诊断
    if args.probe:
        import probe
        return probe.main(["--all"])

    # 2) 准备源
    if args.demo:
        sources = [{"name": "教务处（演示）", "url": "", "selector": "",
                    "enabled": True}]
    else:
        from sources import SOURCES
        sources = SOURCES

    # 2.5) 运行体检
    if args.doctor:
        print("运行体检（%d 项）" % 6)
        print("-" * 62)
        bad = 0
        for name, ok, detail in run_doctor(sources):
            print("  %s %-18s %s" % ("[OK]  " if ok else "[FAIL]", name, detail))
            bad += 0 if ok else 1
        print("-" * 62)
        print("结论：%s" % ("全部正常，可以放心用" if bad == 0
                          else "%d 项需要处理（见上面 [FAIL]）" % bad))
        return 0 if bad == 0 else 2

    if not args.demo and not any((s.get("url") or "").strip()
                                 for s in sources if s.get("enabled", True)):
        print("还没有可用的源。\n")
        print("下一步二选一：")
        print("  1. python radar.py --demo     先看成品长什么样（立刻有输出）")
        print("  2. 编辑 sources.py，把你们学校教务处通知列表页的网址填进去，")
        print("     然后 python probe.py <那个网址>")
        return 1

    # 3) 抓取
    if args.demo:
        with open(DEMO_HTML, "rb") as f:
            html = netlib.decode(f.read())
        raw = extract.parse(html, "https://jwc.example.edu.cn/tzgg.htm",
                            "教务处（演示）", None)
        stats = [{"name": "教务处（演示）", "ok": True, "count": len(raw), "error": ""}]
        logging.info("demo: %d 条", len(raw))
    else:
        started_at = time.time()
        raw, stats = collect(sources, timeout=args.timeout, jobs=args.jobs)

    kept = filter_and_dedupe(raw)
    logging.info("抓取 %d → 相关 %d", len(raw), len(kept))

    # 3.5) 列表页没写截止日期的，进详情页补一遍
    detail_hits = 0
    if not args.no_detail and kept:
        print("正在补抓报名截止日期（最多 %d 个详情页，稍等）..." % args.detail)
        detail_hits = detail_deadlines(kept, limit=args.detail,
                                       timeout=args.timeout)
        logging.info("详情页补抓到截止日期 %d 条", detail_hits)

    # 4) 存储
    db = os.path.join(HERE, "radar-demo.db" if args.demo else "radar.db")
    con = init_db(db)
    first_run = count_db(con) == 0
    baseline = args.baseline or (first_run and not args.full)

    if args.dry_run:
        new = kept
        changed = filled = 0
    else:
        new = save_new(con, kept)
        # 已入库的老条目也要更新截止日期（比赛延期 / 以前没抓到）
        changed, filled = update_known(con, kept)

    # 5) 输出
    os.makedirs(OUT_DIR, exist_ok=True)
    md = render([] if baseline and not args.demo else new,
                {"baseline": baseline and not args.demo,
                 "saved": len(kept), "stats": stats,
                 "detail_hits": detail_hits})

    path = os.path.join(OUT_DIR, f"radar-{datetime.now():%Y%m%d}.md")
    if not args.dry_run:
        with open(path, "w", encoding="utf-8") as f:
            f.write(md)

    print()
    print(md if not args.limit else "\n".join(md.splitlines()[:args.limit]))
    print()
    print("-" * 62)
    for s in stats:
        print(f"  {'[OK]  ' if s['ok'] else '[FAIL]'} {s['name']}: {s['count']} 条"
              + ("" if s["ok"] else f"（{s['error'][:60]}）"))
    with_dl = sum(1 for i in kept if i.get("deadline"))
    print(f"  抓取 {len(raw)} → 相关 {len(kept)} → 新增 {len(new)}"
          + ("（基线模式，不推送）" if baseline and not args.demo else ""))
    print(f"  有截止日期的 {with_dl} 条" +
          ("（其中 %d 条来自详情页）" % detail_hits if detail_hits else ""))
    if changed or filled:
        print(f"  截止日期更新：{changed} 条改动，{filled} 条补齐")
    elapsed = time.time() - started_at
    print(f"  本轮耗时 {elapsed:.1f}s（{args.jobs} 并发）")
    if not args.dry_run:
        print(f"  已保存 {path}")
        print(f"  历史库 {db}（累计 {count_db(con)} 条）")

    # 把量化指标留给界面做"体检条"
    if not args.dry_run and not args.demo:
        write_last_run({
            "time": datetime.now().isoformat(timespec="seconds"),
            "elapsed": round(elapsed, 1),
            "sources_ok": sum(1 for s in stats if s["ok"]),
            "sources_total": len(stats),
            "raw": len(raw), "relevant": len(kept),
            "with_deadline": with_dl, "new": len(new),
            "detail_hits": detail_hits,
            "slowest": round(max((s.get("elapsed", 0) for s in stats), default=0), 1),
        })

    con.close()
    ok_any = any(s["ok"] for s in stats)
    return 0 if ok_any else 1


if __name__ == "__main__":
    sys.exit(main())
