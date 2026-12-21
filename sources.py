# -*- coding: utf-8 -*-
"""sources.py —— 数据源清单。加一个源 = 往列表里加一个 dict。

源分三层，各有各的用处，**不要指望一个源干所有事**：

  第一层 · 发现比赛（聚合站）
      覆盖面最大、条条带报名截止日期。用来"看看有什么新比赛"。
      代表：我爱竞赛网 · 榜单竞赛

  第二层 · 盯住官网（权威日期）
      你确定要打的那 1~3 个比赛的官网。权威、能拿到官网原文的截止日期，
      延期了下次捕捉会自动改。缺点是**一年只更新几条**，别指望它报新闻。
      ⚠️ 大部分赛事官网是 JS 渲染（蓝桥杯、电赛、三创赛都是），抓不了。
      加官网前先跑：python probe.py <网址>

  第三层 · 校内组织（学校/学院）
      告诉你"学校什么时候组织、谁负责、怎么进队、学分怎么认"。
      它**不负责发现比赛**：学校不认可的比赛根本不会出现在这里。
      默认关掉，需要收校内选拔/集训通知时再打开。

字段：
    name      显示名
    url       列表页完整网址
    selector  留空 = 自动识别
    base_url  链接是相对"站点根目录"写的站要用它（否则拼出 404）
    enabled   False 就跳过
    referer   个别站校验来源页（可选）
"""

SOURCES = [
    # ================= 第一层：发现比赛 =================
    {
        "name": "榜单赛事",
        # 教育部认可的"榜单竞赛"栏目，一页 15 条、12 页，标题完整、带截止日期。
        # 这一页混着大量语文/英语类比赛，靠 radar.py 的 EXCLUDE 过滤。
        # 链接是相对站点根目录写的，所以 base_url 必须指到站点根。
        "url": "https://www.52jingsai.com/bisai/xkjn/bangdan/",
        "base_url": "https://www.52jingsai.com/",
        "selector": "",
        "enabled": True,
    },
    {
        "name": "榜单赛事·第2页",
        # 实测：加这一页，相关条目从 10 条涨到 19 条、白名单从 6 涨到 14。
        # 第 2 页偏旧，会进一些已截止的（它们会按规则沉到底部）。
        "url": "https://www.52jingsai.com/bisai/xkjn/bangdan/index.php?page=2",
        "base_url": "https://www.52jingsai.com/",
        "selector": "",
        "enabled": True,
    },

    # ================= 第二层：盯住官网 =================
    # "官网源"的写法示例（已实测可抓）。你确定要打数学建模就打开；打别的就换 URL。
    # 加官网源的固定套路：
    #   1. 找「通知公告 / 赛事动态 / news」这个**列表页**（不是首页）
    #   2. python probe.py <这个网址>    → 看它判 L1 还是 L3
    #   3. L1 且能抓到 ≥3 条 → 填进来，enabled 改 True
    #   4. L3（空壳）→ 放弃，别上 Selenium
    {
        "name": "数学建模官网",
        "url": "http://www.mcm.edu.cn/",
        "selector": "",
        "enabled": False,
    },

    # ================= 第三层：校内组织 =================
    # 双创学院：唯一实测有产出的校内源（创新大赛/大创，且都在校白名单里）。
    {
        "name": "双创学院",
        "url": "https://cxcy.ccufe.edu.cn/tzgg/ggl/",
        "selector": "",
        "enabled": True,
    },
    # 下面三个默认关：实测对"发现比赛"没有贡献（教务处 16 条全是教务通知，
    # 人工智能学院两栏是迎新/专业介绍/获奖新闻）。想收校内选拔再打开。
    {
        "name": "教务处",
        "url": "https://jwc.ccufe.edu.cn/tzgg/",
        "selector": "",
        "enabled": False,
    },
    {
        "name": "人工智能学院",
        "url": "https://aixy.ccufe.edu.cn/xwgg/tzgg/",
        "selector": "",
        "enabled": False,
    },
    {
        "name": "AI学院·学生竞赛",
        "url": "https://aixy.ccufe.edu.cn/rcpy/xsjs/",
        "selector": "",
        "enabled": False,
    },
]

# 加完源、想确认能不能抓到：python radar.py --probe
# 单个新网址能不能抓：          python probe.py <网址>
