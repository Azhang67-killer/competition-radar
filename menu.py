# -*- coding: utf-8 -*-
"""菜单.py —— 给"没开过命令行"的人用的入口。

双击 `双击启动.bat` 就会进到这里。它做的事只有一件：
把几条命令变成一个数字菜单，你按数字就行，别的什么都不用记。
"""

import os
import subprocess
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")


def clear():
    os.system("cls" if os.name == "nt" else "clear")


def today_md():
    p = os.path.join(OUT, "radar-%s.md" % datetime.now().strftime("%Y%m%d"))
    return p if os.path.exists(p) else None


def show_menu():
    has_db = os.path.exists(os.path.join(HERE, "radar.db"))
    md = today_md()
    if md:
        state = "今天已经跑过了，结果在 output 文件夹里"
    elif has_db:
        state = "库已经建好了，但今天还没跑"
    else:
        state = "还没跑过 —— 第一次请按 1"

    try:
        from radar import VERSION, VERSION_DATE
        version = "v%s（%s）" % (VERSION, VERSION_DATE)
    except Exception:
        version = "读不到版本号"

    print("=" * 60)
    print("            竞赛信息雷达 · 菜单")
    print("=" * 60)
    print("  版本　：%s" % version)
    print("  文件夹：%s" % HERE)
    print("  Python：%s" % sys.version.split()[0])
    print("  状态　：%s" % state)
    print("-" * 60)
    print("  1  第一次运行（建立基线，不会把历史通知全推给你）")
    print("  2  再运行一次（验证去重：应该显示「新增 0」）")
    print("  3  检查 5 个数据源现在能不能抓到")
    print("  4  看成品长什么样（用本地样本，不需要联网）")
    print("  5  打开今天的结果文件（记事本）")
    print("  6  跑一遍自测（241 项，确认代码没坏）")
    print("  0  退出")
    print("-" * 60)


def run(args, title):
    print("\n>>> %s\n" % title)
    code = subprocess.call([sys.executable] + args, cwd=HERE)
    print()
    if code != 0:
        print("[注意] 这次返回了错误码 %d。" % code)
        print("       把上面窗口里的内容拍照/复制发我，我来看。")
    return code


def open_latest():
    md = today_md()
    if not md and os.path.isdir(OUT):
        files = sorted([f for f in os.listdir(OUT) if f.endswith(".md")], reverse=True)
        if files:
            md = os.path.join(OUT, files[0])
    if not md:
        print("\n还没有结果文件。先按 1 跑一次。")
        return
    print("\n打开：%s" % md)
    try:
        subprocess.call(["notepad.exe", md])
    except OSError as e:
        print("打不开记事本（%s），你可以自己到 output 文件夹里双击那个 .md 文件。" % e)


def main():
    while True:
        clear()
        show_menu()
        try:
            choice = input("输入数字后按回车：").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if choice == "0":
            return 0
        elif choice == "1":
            run(["radar.py"], "第一次运行（基线模式）")
        elif choice == "2":
            run(["radar.py"], "再运行一次（下面应该出现「新增 0」）")
        elif choice == "3":
            run(["radar.py", "--probe"], "检查数据源")
        elif choice == "4":
            run(["radar.py", "--demo"], "本地样本演示")
        elif choice == "5":
            open_latest()
        elif choice == "6":
            run([os.path.join("tests", "test_extract.py")], "解析引擎自测")
            run([os.path.join("tests", "test_pipeline.py")], "端到端自测")
            run([os.path.join("tests", "test_files.py")], "入口文件自测")
            run([os.path.join("tests", "test_ui.py")], "窗口自测")
        else:
            print("\n没有这个选项，请输入 0 到 6 之间的数字。")

        try:
            input("\n按回车回到菜单...")
        except (EOFError, KeyboardInterrupt):
            return 0


if __name__ == "__main__":
    sys.exit(main())
