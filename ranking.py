# -*- coding: utf-8 -*-
"""ranking.py —— 给 AI 学院那批赛事做客观排名。

排名**只用外部来源**，不碰本校任何数据（没有获奖率、没有参与率）：

  A. 是否进入《全国普通高校大学生竞赛分析报告》竞赛目录（学会榜单，84 项）
     —— 第三方权威认定，30 分。这是硬指标，查得到。
  B. 赛事层级：国际（有国际总决赛通道）20 / 国家（全国决赛）12 / 省级 2
  C. 主办方类型：国家部委 12 / 全国学会 9 / 企业 4 / 省级 2 / 未核 0

满分 62。得分相同按榜单序号排（序号靠前说明纳入评估更早、更成熟）。

用法：
    python ranking.py            # 打印榜单
    python ranking.py --md       # 同时写入 赛事客观排名.md
"""

import os
import sys

import ranking_data

HERE = os.path.dirname(os.path.abspath(__file__))

LEVEL_SCORE = {"国际": 20, "国家": 12, "省": 2}
HOST_SCORE = {"教育部": 12, "部委": 10, "学会": 9, "企业": 4, "省": 2, "未核": 0}
CATALOG_SCORE = 30
ORDER_SCORE = 15          # 目录位次最高给到 15 分
CATALOG_SIZE = 84
MAX_SCORE = CATALOG_SCORE + max(LEVEL_SCORE.values()) + max(HOST_SCORE.values()) + ORDER_SCORE


def order_points(no):
    """目录位次分：序号越靠前越高。

    为什么可以这么算：学会目录不是按拼音排的 —— 1 创新大赛、2/3 挑战杯、4 ACM、
    5 数模、6 电赛…… 大体是按影响面和评估先后排。用它做连续分，
    才能把「都在目录里的 40 多项」拉开差距。
    """
    if not no:
        return 0
    span = max(1, CATALOG_SIZE - 1)
    ratio = 1 - (no - 1) / span
    return max(0, round(ORDER_SCORE * ratio))


# ---------------------------------------------------------------- 难度
#: 需要硬件/场地/团队的赛道，入门门槛确实更高
HARDWARE_CATS = {"机器人", "电子", "机电", "物联网", "物理"}
STAR = {1: "★☆☆☆☆", 2: "★★☆☆☆", 3: "★★★☆☆", 4: "★★★★☆", 5: "★★★★★"}


def _clamp(n, low=1, high=5):
    return max(low, min(high, n))


def difficulty(project):
    """难度 = 拿「最高级别奖项」的难度。返回 (星数, 依据, 是否实测)。

    两条路各算一遍，**取较大值**：
      A 有官方获奖比例 → 按比例映射
      B 按 层级 + 目录位次 + 是否需要硬件 推定
    只走一条会出现矛盾（比如 ACM 金牌 10% 只算出 3 星，
    比「机械创新」的 5 星还低 —— 但它显然更难），所以取 max。
    """
    reasons = []

    est = {"国际": 4, "国家": 3, "省": 1}.get(project.get("level"), 3)
    if project.get("no") and project["no"] <= 20:
        est += 1                       # 目录前 20 = 最主流的那批国家赛
    hw = project.get("cat") in HARDWARE_CATS
    if hw:
        est += 1                       # 要板子、要场地、要队
    est = _clamp(est)

    pct = project.get("rate_pct")
    if pct is None:
        return est, "%s赛%s" % (project.get("level", "国家"),
                                " + 需硬件" if hw else ""), False

    if pct < 1:
        by_rate = 5
    elif pct < 10:
        by_rate = 4
    elif pct < 25:
        by_rate = 3
    elif pct < 50:
        by_rate = 2
    else:
        by_rate = 1

    reasons.append("官方最高奖 %.2g%%" % pct)
    if hw:
        reasons.append("需硬件")
    return max(by_rate, est), " · ".join(reasons), True


def score(project):
    """算一项赛事的分，返回 (总分, 各维度明细)。"""
    detail = {}
    total = 0

    no = project.get("no")
    if no and ranking_data.CATALOG.get(no):
        detail["榜单"] = CATALOG_SCORE
        detail["位次"] = order_points(no)
    else:
        detail["榜单"] = 0
        detail["位次"] = 0
    total += detail["榜单"] + detail["位次"]

    lv = project.get("level", "国家")
    detail["层级"] = LEVEL_SCORE.get(lv, 0)
    total += detail["层级"]

    host = project.get("host", "未核")
    detail["主办"] = HOST_SCORE.get(host, 0)
    total += detail["主办"]

    return total, detail


def rank(projects=None):
    """返回排好序的列表，每项带 score / detail / grade。"""
    projects = projects or ranking_data.PROJECTS
    rows = []
    for p in projects:
        total, detail = score(p)
        star, why, measured = difficulty(p)
        rows.append(dict(p, score=total, detail=detail,
                         in_catalog=bool(p.get("no") and
                                         ranking_data.CATALOG.get(p["no"])),
                         star=star, star_text=STAR[star], star_why=why,
                         star_measured=measured,
                         rate_short=(p.get("rate_short") or
                                     ("已公布" if p.get("rate") else "未公布")),
                         grade=grade_of(total)))
    rows.sort(key=lambda r: (-r["score"],
                             r["no"] if r["no"] else 999,
                             r["name"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def grade_of(total):
    if total >= 70:
        return "S"
    if total >= 60:
        return "A"
    if total >= 50:
        return "B"
    if total >= 20:
        return "C"
    return "D"


def render_text(rows):
    lines = []
    lines.append("%-4s %-3s %-4s %-8s %-18s %-4s %-5s  %s"
                 % ("排名", "级", "分", "难度", "获奖率", "层级", "主办", "赛事"))
    lines.append("-" * 112)
    for r in rows:
        lines.append("%-4d %-3s %-4d %-8s %-18s %-4s %-5s  %s"
                     % (r["rank"], r["grade"], r["score"], r["star_text"],
                        (r["rate"] or "未公布")[:16], r["level"], r["host"],
                        r["name"]))
    return "\n".join(lines)


def render_md(rows, max_score=MAX_SCORE):
    head = """# 赛事客观排名（%d 项，算法/编程/机器人/电子/AI 方向）

> 只用外部来源打分，**不含本校任何获奖率、参与率**。
> 生成：`python ranking.py --md`　满分 %d 分。

## 一、为什么这么排

学校目录告诉你"学校认什么"，但它回答不了"哪个比赛更值得打"。
所以我绕开学校，用四件**外部可查**的事实打分：

| 维度 | 分值 | 依据 | 怎么查 |
|---|---|---|---|
| **① 学会榜单** | 30 | 是否进中国高等教育学会《全国普通高校大学生竞赛分析报告》目录（84 项） | 报告本体及高校转载页 |
| **② 目录位次** | 0–15 | 目录里的序号越靠前，影响面越大、纳入评估越早 | 同上，按序号换算 |
| **③ 赛事层级** | 国际 20 / 国家 12 / 省 2 | 有没有国际总决赛通道 | 赛事官网 |
| **④ 主办方** | 教育部 12 / 部委 10 / 学会 9 / 企业 4 / 省 2 | 谁在主办 | 官网"主办单位"一行 |

**为什么 ① 占 30 分**：这是国内高校推免、综测加分最常引用的第三方评价，
由学会专家工作组评定，跟"你们学校"完全无关。

**为什么加 ② 目录位次**：只有"进没进目录"会把 40 多项全挤在同一个分上（全是 54 分），
加上位次才能拉开差距。目录顺序不是拼音序 —— 1 创新大赛、2/3 挑战杯、4 ACM、
5 数模、6 电赛……大体按影响面排。

## 二、分级

| 级 | 分数 | 含义 | 对你的建议 |
|---|---|---|---|
| **S** | ≥70 | 国际通道 + 目录前段 + 学会主办 | 大二以后冲，含金量最高 |
| **A** | 60–69 | 目录内 + 国家层级 + 教育部/部委 | **大一首选**，能出成绩 |
| **B** | 50–59 | 目录内，主办或层级略弱 | 值得打，看兴趣 |
| **C** | 20–49 | 目录外（企业赛/新赛事） | 练手可以，看行业认可度 |
| **D** | <20 | 省级 / 目录外 + 弱主办 | 只当熟悉流程 |

---

"""
    out = [head % (len(rows), max_score),
           "| 排名 | 级 | 分数 | 难度 | 学会榜单 | 层级 | 主办 | 获奖率 | 赛事 |",
           "|---|---|---|---|---|---|---|---|---|"]
    rated = [r for r in rows if r.get("rate")]
    for r in rows:
        out.append("| %d | %s | %d | %s | %s | %s | %s | %s | %s |"
                   % (r["rank"], r["grade"], r["score"], r["star_text"],
                      ("第 %d 项" % r["no"]) if r["in_catalog"] else "—",
                      r["level"], r["host"],
                      r["rate"] or "未公布", r["name"]))
    out += [
        "",
        "## 三、难度怎么来的",
        "",
        "难度 = **拿最高级别奖项**的难度（不是「能不能参赛」）。两条路各算一遍取较大值：",
        "",
        "| 路 | 依据 | 覆盖 |",
        "|---|---|---|",
        "| A 官方获奖率 | 比例 <1% → 5★，<10% → 4★，<25% → 3★，<50% → 2★ | 只有 4 项有数据 |",
        "| B 层级推定 | 国际 4★ / 国家 3★ / 省 1★；目录前 20 名 +1★；需硬件 +1★ | 其余 %d 项 |"
        % (len(rows) - len(rated)),
        "",
        "**为什么取 max**：单看获奖率会失真 —— ACM 金牌按 10% 只算出 3★，"
        "但它显然比「机械创新」难；单看层级也会失真 —— 电赛只是「国家赛」，"
        "可全国奖只给 8%。取较大值这两头都能兜住。",
        "",
        "**必须说清的**：只有 4 项是实测（ACM / 电赛 / 数模 / 蓝桥杯），"
        "其余 %d 项是**推定**，`star_measured=False`。别把它当权威分级，当参考。" % (len(rows) - len(rated)),
        "",
        "## 四、获奖率：只有 %d 项敢写数字" % len(rated),
        "",
        "**没有官方公布的一律写「未公布」，没有估算、没有网传数字。**",
        "已核到的这几项（附原文来源）：",
        "",
    ]
    for r in rated:
        out.append("- **%s**：%s" % (r["name"], r["rate"]))
        src = r.get("rate_src")
        if src:
            url = ranking_data.RATE_SOURCES.get(src, "")
            out.append("  - 来源：%s%s" % (src, (" " + url) if url else ""))
    out += [
        "",
        "## 五、局限（必须知道）",
        "",
        "- 「层级」和「主办」是我按公开资料填的，**个别可能不准**。想核对就看赛事官网的主办单位那一行。",
        "- **榜单外 ≠ 没价值**：CCPC、天池、Kaggle 这类没进学会目录，但在圈内认可度不低。",
        "- 获奖率**不参与打分**：公布比例的赛事太少，算进去会让「查得到的」压过「没公布的」。",
        "- 学会目录每年更新，这份对应 2026 年 12 月版。",
        "",
        "## 六、数据来源",
        "",
        "- 中国高等教育学会《全国普通高校大学生竞赛分析报告》目录（84 项）：",
        "  <https://www.qdhhc.edu.cn/cxcy/p_detail.aspx?id=57745>（转载页，2026-12 抓取）",
        "- 官方渠道：中国高等教育学会 <https://www.cahe.edu.cn>",
        "",
        "> 重跑：`python ranking.py` / `python ranking.py --md`",
    ]
    return "\n".join(out) + "\n"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    rows = rank()
    print(render_text(rows))
    print()
    for g in ("S", "A", "B", "C", "D"):
        group = [r for r in rows if r["grade"] == g]
        if group:
            print("%s 级 %d 项：%s" % (g, len(group),
                                     "、".join(r["name"][:14] for r in group[:6])))
    if "--md" in argv:
        path = os.path.join(HERE, "赛事客观排名.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(render_md(rows))
        print("\n已写入 %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
