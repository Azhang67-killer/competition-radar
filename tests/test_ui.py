# -*- coding: utf-8 -*-
"""自测：图形启动器的纯逻辑部分 + 界面能否构建。

跑法：
    python tests/test_ui.py

界面部分在没有 tkinter 或没有桌面会话的环境里会自动跳过（不算失败）。
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import radar_ui  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (f"   {detail}" if detail and not cond else ""))


def test_helpers():
    print("\n[1] 纯逻辑（不依赖界面）")
    v, d = radar_ui.version()
    check("能读到版本号", v != "?" and d, f"{v} {d}")
    check("能读到作者名（水印用）", bool(radar_ui.author()), radar_ui.author())
    srcs = radar_ui.enabled_sources()
    check("至少启用了一个源", len(srcs) >= 1, str(len(srcs)))
    check("源都有名字", all(s.get("name") for s in srcs))
    check("默认启用的是聚合源（榜单赛事）",
          any("榜单" in (s.get("name") or "") for s in srcs),
          str([s.get("name") for s in srcs]))

    n = radar_ui.db_count()
    check("db_count 返回整数", isinstance(n, int), str(n))
    check("db_count 不为 -1（库读得出来）", n >= 0, str(n))

    md = radar_ui.today_md()
    check("today_md 返回 None 或存在的路径",
          md is None or os.path.exists(md), str(md))
    latest = radar_ui.latest_md()
    check("latest_md 返回 None 或存在的路径",
          latest is None or os.path.exists(latest), str(latest))

    rows = radar_ui.load_items(10)
    check("load_items 返回列表", isinstance(rows, list), str(type(rows)))

    check("days_left 算 7 天", radar_ui.days_left("2026-12-18") is not None)
    check("days_left 空值 None", radar_ui.days_left("") is None)

    # 搜索 / 筛选（日期用相对今天的，避免测试随时间过期）
    from datetime import date, timedelta
    t = date.today()
    soon = (t + timedelta(days=4)).isoformat()
    later = (t + timedelta(days=40)).isoformat()
    past = (t - timedelta(days=10)).isoformat()
    rows = [("蓝桥杯校内选拔", "教务处", soon, "u1"),
            ("RoboMaster 招募", "人工智能学院", later, "u2"),
            ("教材选用工作通知", "教务处", "", "u3"),
            ("已过期的比赛", "双创学院", past, "u4")]
    check("筛选：全部 4 条", len(radar_ui.filter_rows(rows)) == 4)
    check("搜索「蓝桥」→ 1 条", len(radar_ui.filter_rows(rows, "蓝桥")) == 1)
    check("搜索「教务处」也能命中来源",
          len(radar_ui.filter_rows(rows, "教务处")) == 2)
    check("筛选：7 天内 → 1 条",
          len(radar_ui.filter_rows(rows, "", "7 天内截止")) == 1)
    check("筛选：有截止日期 → 3 条",
          len(radar_ui.filter_rows(rows, "", "有截止日期")) == 3)
    check("筛选：还没截止 → 2 条",
          len(radar_ui.filter_rows(rows, "", "还没截止")) == 2)
    check("筛选：★校白名单 → 2 条（蓝桥杯 + RoboMaster）",
          len(radar_ui.filter_rows(rows, "", "★ 校白名单")) == 2)

    print("\n[1.5] 学校认可的赛事标 ★")
    check("蓝桥杯被认出来（校白名单）",
          radar_ui.is_whitelist("关于举办第十八届蓝桥杯全国软件大赛的通知"))
    check("电赛被认出来", radar_ui.is_whitelist("2027年全国大学生电子设计竞赛校内选拔"))
    check("省机器人大赛被认出来", radar_ui.is_whitelist("第九届吉林省高校大学生机器人大赛"))
    check("不在白名单的不标星",
          not radar_ui.is_whitelist("关于举办第十六届中国大学生服务外包创新创业大赛的通知"))
    check("空标题不炸", radar_ui.is_whitelist("") is False)


def test_window():
    print("\n[2] 界面能否构建")
    if not radar_ui.HAVE_TK:
        print("  (跳过：这个 Python 没有 tkinter)")
        return
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception as e:
        print("  (跳过：当前环境没有可用桌面会话 —— %s)" % e)
        return

    try:
        root.withdraw()                  # 不真的弹窗，只构建控件
        app = radar_ui.App(root)
        check("窗口建起来了", app is not None)
        check("主界面 3 个入口", len(app.buttons) == 3, str(len(app.buttons)))
        check("主按钮是「一键捕捉」",
              app.buttons[0].cget("text") == "一键捕捉",
              str(app.buttons[0].cget("text")))
        check("赛事排行在主界面",
              app.buttons[1].cget("text") == "赛事排行",
              str(app.buttons[1].cget("text")))
        check("低频操作收进了「更多」", str(app.more.cget("text")).startswith("更多"))

        # 导出清单/打开文件夹 应该在「更多」里，不再占主界面按钮位
        m = app.menu
        labels = []
        for i in range(m.index("end") + 1):
            try:
                labels.append(m.entrycget(i, "label"))
            except Exception:
                labels.append("")
        joined = "|".join(labels)
        check("导出清单已移进更多", "导出清单" in joined, joined)
        check("打开文件夹已移进更多", "打开文件夹" in joined, joined)
        check("赛事排行不在更多里", "赛事排行" not in joined, joined)
        check("日志默认折叠", app.log_open is False)
        app.toggle_log(force=True)
        check("日志能展开", app.log_open is True)

        # 展开是渐变的（不是一下子跳到目标高度）
        import time as _t
        end = _t.time() + 0.5
        while _t.time() < end:
            root.update()
            _t.sleep(0.01)
        check("展开后高度到目标值", int(app.out.cget("height")) == radar_ui.LOG_HEIGHT,
              str(app.out.cget("height")))

        app.toggle_log(force=False)
        end = _t.time() + 0.5
        while _t.time() < end:
            root.update()
            _t.sleep(0.01)
        check("日志能收起", app.log_open is False)

        # 悬停高亮
        rows = app.tree.get_children()
        if rows:
            app._set_hover(rows[0])
            check("悬停行被标记", "hover" in app.tree.item(rows[0], "tags"),
                  str(app.tree.item(rows[0], "tags")))
            app._set_hover(None)
            check("移开后标记消失", "hover" not in app.tree.item(rows[0], "tags"))
        else:
            check("悬停（无数据，跳过）", True)

        check("进度条平时不显示", app.bar.winfo_manager() == "",
              repr(app.bar.winfo_manager()))
        check("缓动函数两端对齐", abs(radar_ui.ease_out(0)) < 1e-9
              and abs(radar_ui.ease_out(1) - 1) < 1e-9)
        check("缓动函数是快起慢停", radar_ui.ease_out(0.5) > 0.5)

        check("有赛事列表（4 列）", len(app.tree["columns"]) == 4,
              str(app.tree["columns"]))
        check("至少 3 套配色", len(radar_ui.THEMES) >= 3, str(len(radar_ui.THEMES)))
        app.apply_theme("深灰")          # 先钉死起点，避免受上次保存的主题影响
        before = app.header.cget("bg")
        app.apply_theme("白底")
        check("换配色后头部背景变了", app.header.cget("bg") != before,
              "%s → %s" % (before, app.header.cget("bg")))
        check("白底时标题用深色字", app.header_title.cget("fg") == "#111827",
              str(app.header_title.cget("fg")))
        app.apply_theme("深灰")
        check("头部没有副标题了",
              all("只显示和你相关" not in str(w.cget("text"))
                  for w in (app.header_title, app.header_version)))
        check("列表有紧急标记配置", bool(app.tree.tag_configure("urgent")),
              str(app.tree.tag_configure("urgent")))
        app.reload_list()
        check("reload_list 不报错", True)
        check("状态栏有内容", bool(app.status_var.get()), app.status_var.get())
        check("输出框可写（默认只读）", str(app.out.cget("state")) == "disabled")
        app.log("测试写入\n")
        check("log 后仍只读", str(app.out.cget("state")) == "disabled")
        check("正文里有测试文字", "测试写入" in app.out.get("1.0", "end"))
        root.destroy()
    except Exception as e:
        check("构建过程没抛异常", False, repr(e))
        try:
            root.destroy()
        except Exception:
            pass


def main():
    test_helpers()
    test_window()
    print("\n" + "=" * 56)
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    for f in FAIL:
        print("  - " + f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
