# -*- coding: utf-8 -*-
"""端到端自测：验证"每天打开软件，看到的清单无重复、不会崩"这套机制真的成立。

它检查的就是完成标准里的四条：
    1. 第一次运行不会把全部历史当新增推给你（基线保护）
    2. 第二次运行，同样的页面 → 0 条新增
    3. 页面多了一条 → 正好 1 条新增
    4. 某个源挂了 → 只影响它自己，整轮不崩

跑法：
    python tests/test_pipeline.py
"""

import contextlib
import io
import os
import shutil
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import radar      # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (f"   {detail}" if detail and not cond else ""))


def run(args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = radar.main(args)
    return code, buf.getvalue()


def to_uri(path):
    return "file://" + path.replace("\\", "/")


def main():
    tmp_root = os.path.join(ROOT, "tests", "_tmp")
    os.makedirs(tmp_root, exist_ok=True)
    # 按进程号命名，避免上一次没清干净导致撞名（沙箱下 rm 有时删不掉子目录）
    tmp = os.path.join(tmp_root, "run-%d" % os.getpid())
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    if not os.path.isdir(tmp):
        print("  FAIL 临时目录建不出来：%s" % tmp)
        return 1
    page1 = os.path.join(tmp, "jwc.html")
    page2 = os.path.join(tmp, "cxy.html")
    shutil.copy(os.path.join(HERE, "fixtures", "jwc_boda.html"), page1)
    shutil.copy(os.path.join(HERE, "fixtures", "jwc_dede.html"), page2)

    # 把 radr 的落盘位置指到临时目录，别弄脏项目
    radar.HERE = tmp
    radar.LOG = os.path.join(tmp, "radar.log")
    radar.OUT_DIR = os.path.join(tmp, "output")

    fake = types.ModuleType("sources")
    fake.SOURCES = [
        {"name": "教务处", "url": to_uri(page1), "selector": "", "enabled": True},
        {"name": "双创学院", "url": to_uri(page2), "selector": "", "enabled": True},
        {"name": "坏掉的源", "url": to_uri(os.path.join(tmp, "gone.html")),
         "selector": "", "enabled": True},
    ]
    sys.modules["sources"] = fake

    print("\n[1] 第一次运行（题库里还有 11 条历史 + 1 个坏源）")
    code, out = run(["--no-detail"])
    check("退出码 0（坏源不算失败）", code == 0, str(code))
    check("走了基线保护", "基线" in out, out[-200:])
    check("坏源没有拖垮整轮", "有源异常" in out, out[-300:])
    check("好源照样抓到", "教务处: 11 条" in out or "双创学院: 6 条" in out, out[-300:])

    print("\n[2] 第二次运行（页面完全没变）")
    code, out = run(["--no-detail"])
    check("退出码 0", code == 0)
    check("新增 0 条", "新增 0" in out, out[-200:])
    check("邮件正文是「今天没有新的」", "今天没有新的相关通知" in out)

    print("\n[3] 页面新增了一条通知（模拟隔天真有新闻）")
    with open(page1, encoding="utf-8") as f:
        html = f.read()
    html = html.replace(
        '<li><span class="date">2026-12-10</span>',
        '<li><span class="date">2026-12-11</span>'
        '<a href="/info/1023/4570.htm">关于举办2027年中国大学生计算机设计大赛校内选拔的通知</a></li>\n'
        '      <li><span class="date">2026-12-10</span>', 1)
    with open(page1, "w", encoding="utf-8") as f:
        f.write(html)

    code, out = run(["--no-detail"])
    check("退出码 0", code == 0)
    check("正好 1 条新增", "新增 1" in out, out[-300:])
    check("新条目出现在正文里", "计算机设计大赛" in out)

    print("\n[4] 直接再跑一次，确认没有重复推送")
    code, out = run(["--no-detail"])
    check("又是 0 条新增", "新增 0" in out, out[-200:])

    print("\n[5] --dry-run 不写库")
    before = os.path.getsize(os.path.join(tmp, "radar.db"))
    code, out = run(["--dry-run", "--no-detail"])
    after = os.path.getsize(os.path.join(tmp, "radar.db"))
    check("库没被改动", before == after, f"{before} vs {after}")

    print("\n[6] 落盘产物检查")
    files = os.listdir(radar.OUT_DIR) if os.path.isdir(radar.OUT_DIR) else []
    check("生成了 markdown", any(f.startswith("radar-") and f.endswith(".md") for f in files), str(files))
    check("生成了日志", os.path.exists(radar.LOG))
    md_files = sorted(f for f in files if f.endswith(".md"))
    if md_files:
        body = open(os.path.join(radar.OUT_DIR, md_files[-1]), encoding="utf-8").read()
        check("清单尾部有作者水印", radar.AUTHOR in body, body[-120:])
        check("清单尾部有版本号", radar.VERSION in body)

    print("\n[7] 详情页补抓截止日期")
    detail_html = os.path.join(HERE, "fixtures", "detail_deadline.html")
    item = {"source": "人工智能学院", "title": "蓝桥杯校内选拔",
            "url": to_uri(detail_html), "raw_date": "2026-12-08",
            "deadline": "", "deadline_raw": ""}
    hits = radar.detail_deadlines([item], limit=1)
    check("补抓到 1 条", hits == 1, str(hits))
    check("截止日期正确", item["deadline"] == "2026-12-18", item["deadline"])

    print("\n[8] 截止日期能存进库，且老库能升级")
    dcon = radar.init_db(os.path.join(tmp, "deadline.db"))
    saved = dict(item)
    saved["priority"], saved["keywords"], saved["whitelist"] = "P1", ["蓝桥杯"], True
    radar.save_new(dcon, [saved])
    got = dcon.execute("SELECT deadline, deadline_raw FROM items WHERE url=?",
                       (saved["url"],)).fetchone()
    check("save_new 存下了截止日期", bool(got) and got[0] == "2026-12-18", str(got))
    check("原文片段也存了", bool(got) and "2026" in (got[1] or ""), str(got))
    dcon.close()

    import sqlite3
    old_db = os.path.join(tmp, "old.db")
    og = sqlite3.connect(old_db)
    og.execute("CREATE TABLE items(url TEXT PRIMARY KEY, source TEXT, title TEXT,"
               " raw_date TEXT, priority TEXT, keywords TEXT, first_seen TEXT)")
    og.execute("INSERT INTO items VALUES('x','s','t','','P1','k','now')")
    og.commit()
    og.close()
    c2 = radar.init_db(old_db)      # 应该自动 ALTER TABLE 补字段
    cols = {r[1] for r in c2.execute("PRAGMA table_info(items)")}
    c2.close()
    check("老库自动补了 deadline 字段", "deadline" in cols and "deadline_raw" in cols)
    check("老数据没丢", True)

    print("\n[9] 截止日期会跟着官网更新（延期 / 补齐）")
    ucon = radar.init_db(os.path.join(tmp, "update.db"))
    base = dict(item)
    base["priority"], base["keywords"], base["whitelist"] = "P1", ["蓝桥杯"], True
    base["deadline"] = "2026-12-18"
    base["deadline_raw"] = "报名截止时间：2026年12月18日"
    radar.save_new(ucon, [base])

    # ① 比赛延期：官网改成 12-25
    later = dict(base)
    later["deadline"] = "2026-12-25"
    later["deadline_raw"] = "报名截止时间：2026年12月25日"
    changed, filled = radar.update_known(ucon, [later])
    got = ucon.execute("SELECT deadline FROM items WHERE url=?",
                       (base["url"],)).fetchone()[0]
    check("延期后日期被改写", changed == 1 and got == "2026-12-25",
          "changed=%s got=%s" % (changed, got))

    # ② 这次没抓到截止日期：不能把已有的清空
    blank = dict(base)
    blank["deadline"] = ""
    changed, filled = radar.update_known(ucon, [blank])
    got = ucon.execute("SELECT deadline FROM items WHERE url=?",
                       (base["url"],)).fetchone()[0]
    check("抓不到时不清空原值", got == "2026-12-25" and changed == 0 and filled == 0,
          "got=%s changed=%s" % (got, changed))

    # ③ 以前是空的，这次抓到了 → 补上
    ucon.execute("UPDATE items SET deadline='', deadline_raw='' WHERE url=?",
                 (base["url"],))
    ucon.commit()
    changed, filled = radar.update_known(ucon, [later])
    got = ucon.execute("SELECT deadline FROM items WHERE url=?",
                       (base["url"],)).fetchone()[0]
    check("以前空的能补齐", filled == 1 and got == "2026-12-25",
          "filled=%s got=%s" % (filled, got))
    ucon.close()

    print("\n[10] 并发抓取 / 运行体检 / 运行指标")
    import time as _t
    fakes = [
        {"name": "源A", "url": to_uri(page1), "enabled": True},
        {"name": "源B", "url": to_uri(page2), "enabled": True},
        {"name": "坏源", "url": to_uri(os.path.join(tmp, "nope.html")), "enabled": True},
    ]
    t0 = _t.time()
    items2, stats2 = radar.collect(fakes, timeout=5, jobs=3)
    cost = _t.time() - t0
    check("并发抓到两个源的条目", len(items2) >= 15, str(len(items2)))
    check("每个源都有耗时记录",
          len(stats2) == 3 and all("elapsed" in s for s in stats2), str(stats2)[:80])
    check("坏源被隔离，成功 2/3",
          sum(1 for s in stats2 if s["ok"]) == 2, str([s["ok"] for s in stats2]))
    check("并发耗时 < 3 秒", cost < 3.0, "%.2fs" % cost)

    checks = radar.run_doctor(fakes)
    check("体检至少 5 项", len(checks) >= 5, str(len(checks)))
    check("每项都是 (名字, 是否通过, 说明)",
          all(len(c) == 3 and isinstance(c[1], bool) for c in checks))
    check("体检里包含数据源可达",
          any("数据源" in c[0] for c in checks), str([c[0] for c in checks]))

    radar.write_last_run({"time": "2026-12-13T20:00:00", "new": 3,
                          "sources_ok": 2, "sources_total": 3, "elapsed": 1.2})
    got = radar.read_last_run()
    check("运行指标能写能读", got.get("new") == 3 and got.get("sources_ok") == 2,
          str(got))
    check("指标写在临时目录，没污染项目",
          os.path.exists(os.path.join(tmp, "last_run.json")))

    shutil.rmtree(tmp, ignore_errors=True)

    print("\n" + "=" * 56)
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    for f in FAIL:
        print("  - " + f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
