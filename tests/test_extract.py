# -*- coding: utf-8 -*-
"""自测：不联网，直接用本地 HTML 样本验证解析引擎。

跑法：
    python tests/test_extract.py

为什么要有这个文件：
    抓取逻辑改一行，就可能静默地从"11 条通知"变成"3 条导航链接"。
    没有测试，你要等到第二天早上收邮件才发现。
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import extract          # noqa: E402
import netlib           # noqa: E402

FIX = os.path.join(HERE, "fixtures")
BASE = "https://jwc.example.edu.cn/tzgg.htm"

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (f"   {detail}" if detail and not cond else ""))


def load_bytes(name):
    with open(os.path.join(FIX, name), "rb") as f:
        return f.read()


def load(name):
    return netlib.decode(load_bytes(name))


def titles(items):
    return [i["title"] for i in items]


def test_boda():
    print("\n[1] 博达/TRS 风格：ul.news-list > li > a + span.date")
    html = load("jwc_boda.html")
    items = extract.parse(html, BASE, "教务处")
    t = titles(items)
    check("条数 >= 10", len(items) >= 10, f"实际 {len(items)}")
    check("第一条是电赛通知", "电子设计竞赛" in t[0], t[0] if t else "")
    check("日期已提取", items[0]["raw_date"] == "2026-12-10", items[0]["raw_date"])
    check("链接已绝对化", items[0]["url"].startswith("https://jwc.example.edu.cn/info/"),
          items[0]["url"])
    check("没混进导航", not any("创新创业教育" == x for x in t))
    check("没混进友情链接", not any("教育部" in x for x in t))

    root = extract.build(html)
    g = extract.best_group(root)
    sel, precision = extract.pick_selector(root, g)
    check("自动识别出的选择器可用", precision >= 0.9, f"{sel} precision={precision}")
    check("选择器指向 news-list", "news-list" in sel, sel)
    manual = extract.parse(html, BASE, "教务处", selector="ul.news-list li a")
    check("手写选择器也一致", len(manual) == len(items))


def test_table():
    print("\n[2] 表格布局：table.list > tr > td.tit > a，日期在另一个 td")
    html = load("jwc_table.html")
    items = extract.parse(html, BASE, "双创学院")
    check("条数 == 8", len(items) == 8, f"实际 {len(items)}")
    check("全部抓到日期", all(i["raw_date"] for i in items),
          str([i["raw_date"] for i in items]))
    check("日期正确", items[0]["raw_date"] == "2026-12-10", items[0]["raw_date"])


def test_dede():
    print("\n[3] 织梦风格：dl > dd > a + span.date")
    html = load("jwc_dede.html")
    items = extract.parse(html, "https://cxy.example.edu.cn/", "双创学院")
    check("条数 == 6", len(items) == 6, f"实际 {len(items)}")
    check("第一条命中蓝桥杯", "蓝桥杯" in items[0]["title"])
    check("日期已提取", items[0]["raw_date"] == "2026-12-11")


def test_divs():
    print("\n[4] 卡片布局：div.list > div.item > h3 > a，日期在兄弟节点")
    html = load("jwc_divs.html")
    items = extract.parse(html, BASE, "双创学院")
    check("条数 == 5", len(items) == 5, f"实际 {len(items)}")
    check("全部有日期", all(i["raw_date"] for i in items))
    check("没混进 footer", not any("隐私政策" in i["title"] for i in items))


def test_gbk():
    print("\n[5] GBK 编码页面")
    path = os.path.join(FIX, "jwc_gbk.html")
    raw = load_bytes("jwc_gbk.html") if os.path.exists(path) else b""
    check("样本存在", bool(raw))
    html = netlib.decode(raw, "text/html; charset=gb2312")
    items = extract.parse(html, BASE, "教务处")
    check("解码后标题正常", "电子设计竞赛" in items[0]["title"],
          items[0]["title"][:20] if items else "")
    check("条数 >= 10", len(items) >= 10, f"实际 {len(items)}")


def test_spa():
    print("\n[6] 空壳页面（L2/L3）应当识别出来，而不是硬编一个选择器")
    html = load("spa_shell.html")
    check("is_spa 判为真", netlib.is_spa(html))
    items = extract.parse(html, BASE, "未知")
    check("几乎抓不到东西", len(items) <= 2, f"实际 {len(items)}")


def test_ccufe():
    print("\n[8] 长春财经学院真实结构（日期粘在标题里 / 页面里有两组列表）")
    base_jwc = "https://jwc.ccufe.edu.cn/tzgg/"
    items = extract.parse(load("ccufe_jwc.html"), base_jwc, "教务处")
    t = titles(items)
    check("教务处：16 条", len(items) == 16, f"实际 {len(items)}")
    check("教务处：标题里的日期被切掉", not any("2026-12-08" in x for x in t), t[0] if t else "")
    check("教务处：raw_date 补上了", items[0]["raw_date"] == "2026-12-08", items[0]["raw_date"])
    check("教务处：带连字符的短标题也干净",
          items[6]["title"].endswith("26-27-1 体育网上选课通知-26级") or
          "26级" in items[6]["title"], items[6]["title"])
    check("教务处：没混进导航", not any(x == "学科竞赛管理" for x in t))

    items2 = extract.parse(load("ccufe_cxcy.html"), "https://cxcy.ccufe.edu.cn/tzgg/ggl/", "双创学院")
    check("双创：4 条", len(items2) == 4, f"实际 {len(items2)}")
    check("双创：中文日期被切掉", not any("2026年09月09日" in x for x in titles(items2)))
    check("双创：raw_date 是中文格式原样", items2[0]["raw_date"] == "2026年09月09日",
          items2[0]["raw_date"])

    root = extract.build(load("ccufe_aixy.html"))
    items3 = extract.parse(load("ccufe_aixy.html"), "https://aixy.ccufe.edu.cn/xwgg/tzgg/", "人工智能学院")
    check("AI 学院：选中主列表（9 条）而非右侧推荐（6 条）", len(items3) == 9, f"实际 {len(items3)}")
    check("AI 学院：日期从兄弟节点拿到", all(i["raw_date"] for i in items3),
          str([i["raw_date"] for i in items3]))
    check("AI 学院：日期没留在标题里", not any("2026-09-03" in i["title"] for i in items3))


def test_jingsai():
    print("\n[9] 我爱竞赛网·榜单竞赛（相对根目录的链接 + 语文英语类噪音）")
    base = "https://www.52jingsai.com/"
    items = extract.parse(load("jingsai_bangdan.html"), base, "榜单赛事")
    check("9 条全抓到", len(items) == 9, f"实际 {len(items)}")
    check("相对链接按 base_url 拼对了",
          items[0]["url"] == "https://www.52jingsai.com/article-24030-1.html",
          items[0]["url"])
    check("日期已提取", items[0]["raw_date"].startswith("2026-12-3"),
          items[0]["raw_date"])
    check("标题完整（没被截断）", "报名中" in items[0]["title"], items[0]["title"])

    import radar
    kept = [i["title"] for i in items if radar.classify(i["title"])]
    check("过滤后剩 5 条技术类", len(kept) == 5, str(len(kept)))
    check("汉语/普通话类被排除", not any("汉语" in k or "普通话" in k for k in kept))
    check("英语词汇类被排除", not any("词汇" in k for k in kept))
    check("三创赛保留", any("电子商务" in k for k in kept))
    check("华为 ICT 保留", any("ICT" in k for k in kept))
    check("计算机能力挑战赛保留", any("计算机能力" in k for k in kept))


def test_whitelist():
    print("\n[10] 校白名单（2025年度学科竞赛目录 143 项）判定")
    import radar
    check("白名单词表非空且够用", len(radar.WHITELIST) >= 50, str(len(radar.WHITELIST)))

    cases = [
        ("关于举办2027年全国大学生电子设计竞赛校内选拔赛的通知", True),
        ("关于组织参加2027年RoboMaster机甲大师高校联盟赛的通知", True),
        ("关于举办2026年睿抗机器人开发者大赛（RAICOM）的通知", True),
        ("关于吉林省赛昇腾AI创新大赛报名的通知", True),
        ("第九届吉林省高校大学生机器人大赛", True),
        ("关于组织参加2027年全国大学生数学建模竞赛的通知", True),
        ("关于举办第十八届蓝桥杯全国软件和信息技术专业人才大赛的通知", True),
        # 方向相关但不在校白名单里 → 仍然 P1，但不标星
        ("关于举办第十六届中国大学生服务外包创新创业大赛校内宣讲的通知", False),
    ]
    for title, expect in cases:
        r = radar.classify(title)
        got = bool(r and r[2])
        check(f"{'标星' if expect else '不标星'}：{title[:24]}…", got == expect,
              str(r))
        check(f"  优先级 P1：{title[:18]}…", bool(r and r[0] == "P1"), str(r))

    for noise in ("关于做好2026年下半年全国大学英语四、六级考试报名工作的通知",
                  "关于开展2026-2027学年第二学期教材选用工工作的通知",
                  "2025-2026学年优秀学生奖学金获奖名单公示"):
        check(f"丢弃：{noise[:20]}…", radar.classify(noise) is None)


def test_deadline():
    print("\n[11] 报名截止日期提取")
    cases = [
        ("主办单位：中国商业统计学会 || 报名截止时间：2026年12月18日", "2026-12-18"),
        ("[NCEVC] 报名时间：即日起至2026年12月18日", "2026-12-18"),
        ("参赛队报名时间：2026年11月1日-2027年1月20日", "2027-01-20"),
        ("报名截止时间：12月19日17点", "2026-12-19"),
        ("征稿截止日期：2027年5月31日24:00截止", "2027-05-31"),
        ("现予公布，请各单位于2026年12月18日前提交材料", "2026-12-18"),
    ]
    for text, expect in cases:
        _raw, got = extract.find_deadline(text)
        check("%s → %s" % (text[:34], expect), got == expect, got or "(无)")

    # 关键反例：学校通知的发布日期绝不能被当成报名截止日期
    for noise in ("关于举办2027年全国大学生电子设计竞赛校内选拔赛的通知2026-12-10",
                  "关于开展2026-2027学年第二学期教材选用工作的通知2026-12-08",
                  "第九届吉林省高校大学生机器人大赛在我校成功举办"):
        _raw, got = extract.find_deadline(noise)
        check("不该误判：%s" % noise[:22], got == "", got)

    check("days_left 算得对", extract.days_left("2026-12-18",
                                             __import__("datetime").date(2026, 12, 11)) == 7)
    check("days_left 已截止为负", extract.days_left("2026-12-01",
                                                __import__("datetime").date(2026, 12, 11)) == -10)
    check("days_left 空值为 None", extract.days_left("") is None)

    # 列表页里的说明文字里带截止日期（我爱竞赛网就是这样）
    items = extract.parse(load("jingsai_bangdan.html"),
                          "https://www.52jingsai.com/", "榜单赛事")
    with_dl = [i for i in items if i["deadline"]]
    check("榜单页能从上文抓到截止日期", len(with_dl) >= 3, str(len(with_dl)))
    check("三创赛取到区间结束日", any(i["deadline"] == "2027-01-20" for i in items),
          str([i["deadline"] for i in items]))


def test_history():
    print("\n[12] 从学院新闻里识别「学长战绩」（history.py）")
    import history as H

    check("喜报能认出来",
          H.looks_like_award("喜报丨我院团队荣获昇腾AI创新大赛吉林赛区银奖"))
    check("体育新闻被排除",
          not H.looks_like_award("喜报 | 我院学子闪亮省运会游泳赛场"))
    check("报名通知不是战绩",
          not H.looks_like_award("关于开展2027年蓝桥杯报名的通知"))

    cases = [
        ("喜报丨我院团队荣获昇腾AI创新大赛吉林赛区银奖", "昇腾AI创新大赛"),
        ("我校学子在国际大学生程序设计竞赛中勇夺铜奖", "国际大学生程序设计竞赛"),
        ("喜报 | 我院学子在第十六届全国大学生市场调查与分析大赛中创佳绩",
         "第十六届全国大学生市场调查与分析大赛"),
        ("喜报︱我院学子在全国大学生数学建模竞赛中荣获佳绩", "全国大学生数学建模竞赛"),
    ]
    for title, expect in cases:
        got = H.contest_name(title)
        check("%s → %s" % (title[:26], expect), got == expect, got)

    check("标题尾巴能切掉", H.clean("喜报 | xx 发布时间：2026-11-06 近日，") == "喜报 | xx")


def test_ranking():
    print("\n[13] 赛事客观排名（只用外部数据）")
    import ranking
    import ranking_data as RD

    catalog = [n for n in RD.CATALOG.values() if n]
    check("学会目录至少 80 项可用", len(catalog) >= 80, str(len(catalog)))
    check("目录里没有重复名称", len(catalog) == len(set(catalog)))

    rows = ranking.rank()
    check("赛事库至少 50 项", len(rows) >= 50, str(len(rows)))
    check("名次连续", [r["rank"] for r in rows] == list(range(1, len(rows) + 1)))
    check("分数都在 0..满分之间",
          all(0 <= r["score"] <= ranking.MAX_SCORE for r in rows))
    check("分数从高到低",
          all(rows[i]["score"] >= rows[i + 1]["score"] for i in range(len(rows) - 1)))

    top = rows[0]
    check("榜首是 ACM-ICPC（国际 + 目录内）", "ACM-ICPC" in top["name"],
          "%s %s" % (top["name"], top["score"]))
    check("榜首是 S 级", top["grade"] == "S", top["grade"])

    in_cat = [r["score"] for r in rows if r["in_catalog"]]
    out_cat = [r["score"] for r in rows if not r["in_catalog"]]
    check("榜单内的分都高于榜单外",
          min(in_cat) > max(out_cat), "%d vs %d" % (min(in_cat), max(out_cat)))

    check("每项都有层级/主办/赛道",
          all(r.get("level") and r.get("host") and r.get("cat") for r in rows))
    check("目录位次分随序号递减",
          ranking.order_points(1) > ranking.order_points(40)
          > ranking.order_points(80))
    check("分级映射正确",
          ranking.grade_of(75) == "S" and ranking.grade_of(65) == "A"
          and ranking.grade_of(55) == "B" and ranking.grade_of(30) == "C"
          and ranking.grade_of(10) == "D")

    rated = [r for r in rows if r.get("rate")]
    check("至少 4 项有官方获奖率", len(rated) >= 4, str(len(rated)))
    check("有获奖率的都带来源", all(r.get("rate_src") for r in rated),
          str([r["name"] for r in rated if not r.get("rate_src")]))
    check("来源能在 RATE_SOURCES 里查到",
          all(r["rate_src"] in RD.RATE_SOURCES for r in rated))
    check("没有获奖率的写空而不是瞎填",
          all(r.get("rate") is None or isinstance(r["rate"], str) for r in rows))

    # 难度
    check("每项都有 1–5 星难度",
          all(1 <= r["star"] <= 5 for r in rows),
          str([(r["name"], r["star"]) for r in rows if not 1 <= r["star"] <= 5]))
    check("难度星号能显示", all(r["star_text"].count("★") == r["star"] for r in rows))
    check("只有 4 项是实测难度",
          sum(1 for r in rows if r["star_measured"]) == 4,
          str(sum(1 for r in rows if r["star_measured"])))
    acm = [r for r in rows if "ACM-ICPC" in r["name"]][0]
    check("ACM 难度是 5 星（国际 + 金牌 10%）", acm["star"] == 5,
          "%s %s" % (acm["star"], acm["star_why"]))
    prov = [r for r in rows if "吉林省高校大学生机器人大赛" in r["name"]][0]
    check("省赛难度不超过 3 星", prov["star"] <= 3,
          "%s %s" % (prov["star"], prov["star_why"]))
    check("难度和含金量是两回事：省赛分低但难度也低",
          prov["score"] < 30 and prov["star"] <= 3)

    # 获奖率列不能溢出（列表单元格只有 ~200px）
    check("获奖率简写都很短", all(len(r["rate_short"]) <= 20 for r in rows),
          str([(r["name"], r["rate_short"]) for r in rows
               if len(r["rate_short"]) > 20]))
    check("有详解的赛事也给了简写",
          all(r["rate_short"] for r in rated), str([r["name"] for r in rated]))
    check("全文没丢：rate 字段仍在", all(len(r["rate"]) > len(r["rate_short"])
                                       for r in rated), "应为完整文本更长的")

    md = ranking.render_md(rows)
    check("导出的 md 有表头和首行", "| 排名 | 级 | 分数" in md and "| 1 |" in md)
    check("md 里写清了数据来源", "中国高等教育学会" in md)
    check("md 里列了获奖率来源", "获奖率" in md and "蓝桥杯官方章程" in md)


def test_helpers():
    print("\n[7] 工具函数")
    root = extract.build("<ul class='a'><li><a href='/x1.htm'>关于举办比赛的通知</a></li></ul>")
    hits = extract.mini_select(root, "ul.a li a")
    check("mini_select 能用 class", len(hits) == 1)
    root2 = extract.build("<div id='m'><a href='/info/1.htm'>关于举办比赛的通知</a></div>")
    check("mini_select 能用 #id", len(extract.mini_select(root2, "#m a")) == 1)
    root3 = extract.build("<a href='/info/2.htm'>关于举办比赛的通知</a>")
    check("mini_select 属性选择器", len(extract.mini_select(root3, "a[href*=/info/]")) == 1)
    check("clean 压缩空白", extract.clean("  a \n\t b\u3000c ") == "a b c")
    check("usable 过滤短标题", not extract.usable("首页", "/index.htm"))
    check("usable 过滤 javascript:", not extract.usable("关于举办比赛的通知", "javascript:void(0)"))


def main():
    for fn in (test_boda, test_table, test_dede, test_divs, test_gbk,
               test_spa, test_helpers, test_ccufe, test_jingsai,
               test_whitelist, test_deadline, test_history, test_ranking):
        fn()
    print("\n" + "=" * 56)
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        for f in FAIL:
            print("  - " + f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
