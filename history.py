# -*- coding: utf-8 -*-
"""history.py —— 从学院新闻里挖"学长实际打过哪些比赛"。

为什么需要它：
    大一最缺的不是信息量，是**渠道**。学校官网不会告诉你"我们学校打过什么"，
    但学院每发一篇获奖新闻，就等于公开了一条战绩。
    这个脚本把 AI 学院「学生竞赛」栏目 + 新闻动态里的"喜报/获奖"条目全捞出来，
    整理成"学长在打什么"的清单。

用法：
    python history.py            # 打印候选记录
    python history.py --write     # 直接更新 学长参赛记录.md
"""

import os
import re
import sys
import time

import extract
import netlib

HERE = os.path.dirname(os.path.abspath(__file__))

#: 学院「学生竞赛」栏目：几乎全是获奖/参赛新闻，是最高价值的入口
STUDENT_CONTEST = "https://aixy.ccufe.edu.cn/rcpy/xsjs/"
#: 新闻动态：里面有少量"喜报"，翻十来页能凑够
NEWS_LIST = "https://aixy.ccufe.edu.cn/xwgg/xwdt/page/%d"

#: 标题里有这些词，基本就是战绩新闻
AWARD_KEY = re.compile(
    r"喜报|荣获|获奖|夺|斩获|佳绩|优异|金奖|银奖|铜奖|"
    r"一等奖|二等奖|三等奖|特等奖|国赛|省赛|冠军|亚军|季军")
#: 纯体育/文艺/人物表彰，跟你要的比赛无关
NOISE_KEY = re.compile(
    r"游泳|跆拳道|篮球|足球|排球|田径|运动会|迎新杯|合唱|舞蹈|"
    r"辅导员|教师|职工|校友|招聘|心理健康|寝室")

#: 赛事名（"第X届…竞赛/大赛"这种）
CONTEST = re.compile(
    r"(?:第[一二三四五六七八九十百零\d]+届)?"
    r"(?:中国|全国|国际|吉林省|全省|全?校|团中央)[^，。、；：\s“”（）()]{2,30}?"
    r"(?:竞赛|大赛|挑战赛|锦标赛|联赛)")
#: 兜底：没有地域前缀的赛事名，例如「昇腾AI创新大赛」
CONTEST_FALLBACK = re.compile(
    r"[A-Za-z\u4e00-\u9fa5]{2,18}(?:竞赛|大赛|挑战赛|锦标赛|联赛)")


def looks_like_award(title):
    return bool(AWARD_KEY.search(title)) and not NOISE_KEY.search(title)


#: 赛事标题前面那些"喜报丨我院团队荣获"之类的套话，要先剥掉
PREFIX = re.compile(
    r"^(?:喜报|喜讯|祝贺|恭喜|转发|再传捷报)[\s丨|｜:：,，、]*"
    r"|^(?:我校|我院|学校|学院)(?:学子|团队|学生|代表队)?"
    r"|^(?:荣获|获得|取得|斩获|勇夺|喜获|荣膺)"
    r"|^(?:的|在|于|，|,|、| |我)")


def strip_prefix(title):
    body = title or ""
    while True:
        new = PREFIX.sub("", body).strip()
        if new == body:
            return body
        body = new


def contest_name(title):
    """从标题里抠出赛事名；抠不到就返回空串。"""
    body = strip_prefix(clean(title))
    m = CONTEST.search(body)
    if m:
        return m.group(0)
    m = CONTEST_FALLBACK.search(body)
    return m.group(0) if m else ""


def clean(title):
    """去掉标题尾巴上粘的「发布时间：…」。"""
    return re.sub(r"(发布|更新|录入)时间[：:].*$", "", title or "").strip()


def collect(news_pages=12, pause=0.7):
    """收集候选记录。返回 [{title, name, url, date}, ...]"""
    rows, seen = [], set()

    def take(url, source):
        """返回 (本页条目数, 本页新增战绩数)。"""
        try:
            html = netlib.fetch(url, timeout=15, retries=0)
        except Exception:
            return 0, 0
        items = extract.parse(html, url, source)
        n = 0
        for it in items:
            if it["url"] in seen:
                continue
            seen.add(it["url"])
            title = clean(it["title"])
            if not looks_like_award(title):
                continue
            rows.append({"title": title, "name": contest_name(title),
                         "url": it["url"], "date": it["raw_date"]})
            n += 1
        return len(items), n

    take(STUDENT_CONTEST, "学生竞赛")
    for page in range(1, news_pages + 1):
        found, _ = take(NEWS_LIST % page, "新闻动态")
        if found == 0:
            break                      # 只有"这页没东西"才停，不是"这页没喜报"就停
        time.sleep(pause)
    return rows


def render_md(rows):
    lines = ["# 学长参赛记录（从学院新闻里挖的）", "",
             "> 由 `python history.py --write` 自动生成。"
             "数据来源：人工智能学院「学生竞赛」栏目 + 新闻动态里的喜报。", "",
             "| 日期 | 赛事 | 标题 |", "|---|---|---|"]
    for r in rows:
        lines.append("| %s | %s | [%s](%s) |"
                     % (r["date"] or "?", r["name"] or "—",
                        r["title"][:40], r["url"]))
    lines += ["", "共 %d 条。" % len(rows)]
    return "\n".join(lines) + "\n"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    netlib.force_utf8_stdout()
    print("正在翻学院新闻（大约 10 页）...")
    rows = collect()
    print("\n找到 %d 条战绩新闻：\n" % len(rows))
    for r in rows:
        print("  [%s] %-34s %s" % (r["date"] or "?", r["name"] or "—",
                                   r["title"][:40]))
    if "--write" in argv:
        path = os.path.join(HERE, "学长参赛记录.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(render_md(rows))
        print("\n已更新 %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
