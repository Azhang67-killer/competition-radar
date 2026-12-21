# -*- coding: utf-8 -*-
"""probe.py —— 给一个网址，告诉你：这页能不能抓、选择器该写什么。

这是整个项目里最该先跑的一个文件。它的作用是把你卡住的那一步自动化：

    原来：F12 → Network → 刷新 → 看响应 → 右键检查 → 抄 class → 试错 20 次
    现在：python probe.py <网址> → 它告诉你答案

用法：
    python probe.py https://jwc.xxx.edu.cn/tzgg.htm
    python probe.py page.html        # 也可以诊断你"另存为"下来的页面
    python probe.py --demo           # 看一个"标准好源"长什么样
    python probe.py --all            # 诊断 sources.py 里所有启用的源
"""

import os
import sys
import time

import extract
import netlib

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.join(HERE, "tests", "fixtures", "jwc_boda.html")


def judge_level(html, usable_links, best):
    """粗判这个源属于哪一级，以及能不能今晚就抓下来。"""
    if best is not None:
        n = best["metrics"]["count"]
        if n >= 5:
            return "L1", "标题直接写在 HTML 里、成组出现 —— 今晚就能抓"
    if usable_links >= 5:
        return "L1?", "能抓到标题链接，但不像一个整齐的列表，需要看一眼再定"
    if netlib.is_spa(html):
        return "L3", "空壳页面：内容由 JS 渲染，静态抓取拿不到 → 换源"
    if "api" in html.lower() or ".json" in html.lower():
        return "L2", "疑似接口驱动：HTML 里只有壳，数据走 JSON 接口 → 看 F12 的 Network/XHR"
    return "L2", "页面里几乎没有可用的标题链接 → 要么源选错了，要么得换页面"


def diagnose(target, name="", timeout=20):
    """诊断一个源。返回 dict，不打印（方便 radar.py --probe 直接调用）。"""
    rep = {"target": target, "name": name or target}
    t0 = time.time()

    if os.path.exists(target):
        with open(target, "rb") as f:
            html = netlib.decode(f.read())
        rep["how"] = "本地文件"
        base = "https://example.edu.cn/"
    else:
        html = netlib.fetch(target, timeout=timeout)
        rep["how"] = "网络"
        base = target

    rep["elapsed"] = time.time() - t0
    rep["size"] = len(html)

    root = extract.build(html)
    links = [n for n in extract.walk(root) if n.tag == "a"]
    rep["total_links"] = len(links)
    rep["usable_links"] = sum(
        1 for n in links if extract.usable(n.text(), n.get("href").strip()))

    groups = extract.collect_groups(root)
    for g in groups[:5]:
        g["selector"], g["precision"] = extract.pick_selector(root, g)

    best = None
    for g in groups:
        if not g["metrics"]["navish"]:
            best = g
            break
    if best is None and groups:
        best = groups[0]
    rep["groups"] = groups[:5]
    rep["level"], rep["verdict"] = judge_level(html, rep["usable_links"], best)

    if best is not None:
        rep["selector"] = best.get("selector", "")
        rep["precision"] = best.get("precision", 0.0)
        rep["items"] = extract.parse(html, base, name or "源")
    else:
        rep["selector"], rep["precision"], rep["items"] = "", 0.0, []

    rep["ok"] = rep["level"].startswith("L1") and bool(rep["items"])
    return rep


def print_report(rep):
    print()
    print("=" * 62)
    print(f"源：{rep['name']}")
    if rep["target"] != rep["name"]:
        print(f"    {rep['target']}")
    print("=" * 62)

    print(f"[1] 抓取   {rep['how']}，{rep['size'] / 1024:.1f} KB，"
          f"耗时 {rep['elapsed']:.1f}s")
    print(f"[2] 链接   全页 {rep['total_links']} 个 <a>，其中 {rep['usable_links']} "
          f"个像通知标题（≥6 字、非导航）")
    print(f"[3] 判定   {rep['level']} —— {rep['verdict']}")

    if not rep["groups"]:
        print("[4] 候选   没找到任何成组的链接列表")
        print("\n结论：这个源不适合做第 1 周的源，换一个（学院官网通常更简单）。")
        return

    print(f"[4] 候选   找到 {len(rep['groups'])} 组，按可信度排序：")
    for i, g in enumerate(rep["groups"], 1):
        m = g["metrics"]
        print(f"\n    #{i}  {m['count']} 条 | 带日期 {m['date_ratio'] * 100:.0f}% | "
              f"链接同构 {m['pattern_ratio'] * 100:.0f}% | "
              f"class 像列表 {'是' if m['class_hint'] else '否'} | "
              f"像导航 {'是' if m['navish'] else '否'}")
        for _, title, href in g["links"][:3]:
            print(f"         · {title[:40]}")
            print(f"           {href[:58]}")
        if g.get("selector"):
            print(f"         → 选择器：{g['selector']}"
                  f"（命中准确率 {g['precision'] * 100:.0f}%）")

    if rep["items"]:
        print(f"\n[5] 结论   能拿到 {len(rep['items'])} 条。把这段贴进 sources.py：")
        print()
        print('    {"name": "%s",' % rep["name"])
        url = "https://换成真实网址/" if os.path.exists(rep["target"]) else rep["target"]
        print('     "url": "%s",' % url)
        print('     "selector": "",  # 留空=自动识别；想固定就填 "%s"'
              % (rep["selector"] or ""))
        print('     "enabled": True},')
        print()
        print("    然后：python radar.py --demo   # 先看效果")
        print("          python radar.py          # 真抓")
    else:
        print("\n[5] 结论   自动识别没拿到条目 —— 别硬写选择器，先换源。")


def main(argv=None):
    netlib.force_utf8_stdout()
    argv = list(sys.argv[1:] if argv is None else argv)

    if "--demo" in argv:
        print_report(diagnose(DEMO, "教务处（本地演示样本）"))
        print("\n提示：这是本地样本。真实源要用你自己的网址跑一遍。")
        return 0

    if "--all" in argv:
        from sources import SOURCES
        todo = [s for s in SOURCES if s.get("enabled") and s.get("url")]
        if not todo:
            print("sources.py 里还没有填好 url 的源。先填一个，再跑 --all。")
            return 1
        bad = 0
        for s in todo:
            try:
                rep = diagnose(s["url"], s.get("name", ""))
                print_report(rep)
                bad += 0 if rep["ok"] else 1
            except Exception as e:
                print(f"\n[X] {s.get('name')} 诊断失败：{e}")
                bad += 1
        return 0 if not bad else 2

    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 1

    print_report(diagnose(argv[0], ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
