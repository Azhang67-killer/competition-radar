# -*- coding: utf-8 -*-
"""extract.py —— 把一页 HTML 变成"通知条目"。

两个能力：
  1. build(html)                    极简 DOM（只用标准库 html.parser）
  2. parse(html, base_url, ...)     自动找出列表里的链接，返回条目 dict

为什么不用 bs4 / requests：
  装了当然更爽，但"第 1 周卡在环境上"是初学者最常见的死法。
  这里全部标准库，不需要 pip install 任何东西，clone 下来就能跑。

如果你确实想手写选择器（第 2 周以后会更有掌控感）：
  sources.py 里给一个 selector，比如 "ul.news-list li a"，
  由下面的 mini_select() 精确命中。支持 tag / .class / #id / [attr*=x]。
"""

import re
from datetime import date
from html.parser import HTMLParser

# ---------------------------------------------------------------- 基础工具

_WS = re.compile(r"[\s\u3000\xa0]+")

#: 原文日期可能长这样：2026-12-10 / 2026/12/10 / 2026年12月10日 / 2026.12.10
DATE_RE = re.compile(r"(20\d{2})\s*[-/年.]\s*(\d{1,2})\s*[-/月.]\s*(\d{1,2})")

#: 很多学校站点把日期直接拼在标题文字里：'…工作的通知2026-12-08'
#: 或者带个空格：'…的通知 2026年09月09日'。这条正则负责把它切下来。
DATE_TAIL_RE = re.compile(
    r"[\s\u3000]*"
    r"\(?（?"
    r"(20\d{2})\s*[-/年.]\s*(\d{1,2})\s*[-/月.]\s*(\d{1,2})\s*日?"
    r"\)?）?"
    r"\s*$"
)

#: 导航类文字，长得够长但绝对不是通知，直接排除
NAV_WORDS = {
    "首页", "上一页", "下一页", "尾页", "末页", "更多", "联系我们", "网站地图",
    "设为首页", "加入收藏", "旧版入口", "网站首页", "返回首页", "友情链接",
    "English", "登录", "注册", "忘记密码",
}

#: 一个链接至少要这么长才算"标题"（中文标题很少短于 6 字）
MIN_TITLE_LEN = 6

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


def clean(text):
    """压缩空白：连续空格/换行/全角空格 → 一个空格。"""
    return _WS.sub(" ", text or "").strip()


def usable(title, href):
    """这个 <a> 像不像一条通知？"""
    if not title or len(title) < MIN_TITLE_LEN:
        return False
    if title in NAV_WORDS:
        return False
    if not href or href.startswith(("javascript:", "#", "mailto:", "tel:", "void(")):
        return False
    if not re.search(r"[\u4e00-\u9fffA-Za-z]", title):   # 纯数字/符号
        return False
    return True


# ---------------------------------------------------------------- 极简 DOM

class Node:
    """够用就好的 DOM 节点：标签、属性、子节点、父节点。"""

    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children = []
        self.parent = parent

    def get(self, name, default=""):
        return self.attrs.get(name, default) or default

    @property
    def classes(self):
        return [c for c in self.get("class").split() if c]

    def text(self):
        parts = []

        def rec(node):
            for ch in node.children:
                if isinstance(ch, str):
                    parts.append(ch)
                else:
                    rec(ch)

        rec(self)
        return clean("".join(parts))

    def __repr__(self):
        return f"<{self.tag} class={self.get('class')!r}>"


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: (v or "") for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and self.stack[-1].tag == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        # HTML 经常不闭合，从栈顶往下找同名标签，找到就把中间的一起关掉
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def build(html):
    """HTML 字符串 → 极简 DOM 树根节点。"""
    b = _Builder()
    b.feed(html or "")
    b.close()
    return b.root


def walk(root):
    """深度优先遍历所有节点（不含 root）。"""
    stack = list(reversed(root.children))
    while stack:
        node = stack.pop()
        if isinstance(node, str):
            continue
        yield node
        stack.extend(reversed(node.children))


# ---------------------------------------------------------------- 简易 CSS 选择器
# 只实现列表页真正用得上的那部分：后代组合 + tag/.class/#id/[attr op= value]
# 够用，而且行为可预测 —— 比引入一个残缺的选择器引擎安全。

_ATTR_RE = re.compile(r'\[([\w-]+)\s*([*^$]?=)\s*"?([^"\]]+?)"?\]')


def parse_selector(selector):
    """'ul.news-list li a' → [('ul',['news-list'],None,[]), ('li',[],None,[]), ('a',[],None,[])]"""
    parts = []
    for chunk in selector.split():
        tag = re.match(r"^[a-zA-Z][\w-]*", chunk)
        cls = re.findall(r"\.([\w-]+)", chunk)
        id_ = re.search(r"#([\w-]+)", chunk)
        attrs = [(n, op, v) for n, op, v in _ATTR_RE.findall(chunk)]
        parts.append((
            tag.group(0).lower() if tag else None,
            cls,
            id_.group(1) if id_ else None,
            attrs,
        ))
    return parts


def _match_one(node, part):
    tag, cls, id_, attrs = part
    if tag and node.tag != tag:
        return False
    if id_ and node.get("id") != id_:
        return False
    if cls:
        own = node.classes
        if any(c not in own for c in cls):
            return False
    for name, op, val in attrs:
        actual = node.get(name)
        if not actual:
            return False
        if op == "*=" and val not in actual:
            return False
        elif op == "=" and actual != val:
            return False
        elif op == "^=" and not actual.startswith(val):
            return False
        elif op == "$=" and not actual.endswith(val):
            return False
    return True


def _match_chain(node, parts):
    if not _match_one(node, parts[-1]):
        return False
    if len(parts) == 1:
        return True
    anc = node.parent
    while anc is not None:
        if _match_one(anc, parts[-2]) and _match_chain(anc, parts[:-1]):
            return True
        anc = anc.parent
    return False


def mini_select(root, selector):
    """返回所有匹配的节点（文档顺序）。"""
    parts = parse_selector(selector)
    if not parts:
        return []
    return [n for n in walk(root) if _match_chain(n, parts)]


# ---------------------------------------------------------------- 自动识别列表

#: class 名里带这些词，八成就是列表容器
HINT_RE = re.compile(
    r"(list|news|notice|notify|tzgg|ggxx|gonggao|article|content|item|"
    r"xwzx|wenzhang|main|info|lb|dt|hd)", re.I)

#: 这些标签/class 里的链接是导航，不是通知
NAVISH_RE = re.compile(r"(nav|menu|header|footer|aside|sidebar|breadcrumb|crumb|"
                       r"friend|link|banner|tab|top|foot)", re.I)

#: 随机哈希 / 纯序号 class，换一次页面就变，不能拿来做选择器
UNSTABLE_RE = re.compile(r"[0-9a-f]{8,}|(^|[-_])\d{2,}([-_]|$)", re.I)
NEVER_STABLE = {
    "js", "jquery", "hover", "active", "on", "cur", "current", "odd", "even",
    "first", "last", "clearfix", "fl", "fr", "hide", "show", "open", "selected",
}


def stable_classes(node):
    """挑出敢写进选择器的 class（过滤掉一次性的样式 class）。"""
    out = []
    for c in node.classes:
        if len(c) > 40 or c.lower() in NEVER_STABLE or UNSTABLE_RE.search(c):
            continue
        out.append(c)
    return out


def _sig(node):
    """用「父 + 祖父」的标签和稳定 class 当分组指纹。"""
    p = node.parent
    gp = p.parent if p is not None else None
    return (
        p.tag if p is not None else "",
        tuple(stable_classes(p)) if p is not None else (),
        gp.tag if gp is not None else "",
        tuple(stable_classes(gp)) if gp is not None else (),
    )


def href_skeleton(href):
    """把 'info/1023/4567.htm' 变成 'info/#/#.htm'，用来看链接是否同一批生成。"""
    path = href.split("?")[0].split("#")[0]
    return re.sub(r"\d+", "#", path)


def split_trailing_date(title):
    """把 '标题2026-12-08' 拆成 ('标题', '2026-12-08')；拆不出就原样返回。

    第 1 版没做这件事，结果在长春财经学院官网上抓出来一堆
    '关于开展教材选用工作的通知2026-12-08' —— 日期成了标题的一部分，
    邮件里看着很脏，而且 raw_date 还是空的。这是真实站点教的一课。
    """
    m = DATE_TAIL_RE.search(title or "")
    if not m:
        return title, ""
    return title[:m.start()].strip(), m.group(0).strip()


#: 标题末尾常粘着这类栏目标签（学院网站的列表把 div 文字也包进 <a> 里了）
TITLE_TAIL_JUNK = re.compile(
    r"[\s\u3000]*(?:发布|发表|更新|录入|撰写|审核|编辑)时间[：:]?\s*$"
    r"|[\s\u3000]*(?:来源|作者|浏览|点击)[：:]?\s*$")


def clean_title(title):
    """去掉标题末尾粘的「发布时间：」「来源：」之类的碎屑。"""
    out = title or ""
    while True:
        stripped = TITLE_TAIL_JUNK.sub("", out).strip()
        if stripped == out or not stripped:
            return out
        out = stripped


# ---------------------------------------------------------------- 报名截止日期
# 这是整个工具最有价值的一个字段：不知道什么时候截止，看到通知也没用。
# 各站写法五花八门，所以按"关键词 + 日期"的几种常见搭配分别匹配。

def _norm_date(y, m, d):
    try:
        y, m, d = int(y), int(m), int(d)
    except (TypeError, ValueError):
        return ""
    if not (1 <= m <= 12 and 1 <= d <= 31):
        return ""
    return "%04d-%02d-%02d" % (y, m, d)


#: 日期本体（允许 2026年12月18日 / 2026-12-18 / 12月18日）
_D = r"(?:(20\d{2})\s*[-/年.]\s*)?(\d{1,2})\s*[-/月.]\s*(\d{1,2})\s*日?"

_DATE_ANY = re.compile(_D)

#: 触发词 + 后面一小段文字。故意**不含**「竞赛 / 比赛」这类词：
#: 教务处的标题是「关于举办XX竞赛的通知」，后面紧跟发布日期，
#: 用「竞赛」当触发词会把发布日期误判成截止日期。
_KICKOFF = re.compile(
    r"(?:报名|征稿|征集|投稿|提交|报送|截止|截稿|申请)[^0-9]{0,12}")

#: 「2026年12月18日前提交」这种把截止日期写在动词前面的写法
_BEFORE_VERB = re.compile(_D + r"\s*日?\s*(?:前|之前|以前)\s*"
                          r"(?:提交|报名|上交|报送|反馈|完成|交回|截止)")

#: 三种最常见的写法，按可信度排序
DEADLINE_PATTERNS = [
    # 2026年12月18日截止 / 12月18日 24:00 截止
    re.compile(_D + r"[^0-9]{0,8}截止"),
]


def find_deadline(text, today=None):
    """从一段文字里找报名截止日期。

    返回 (原始片段, 'YYYY-MM-DD' 或 '')。
    没写年份的（'12月18日截止'）按今天推断：如果这个日期已经过去 30 天以上，
    就当成明年的（跨年赛事很常见）。
    """
    if not text:
        return "", ""
    today = today or date.today()

    # ① 触发词后面找日期
    for kick in _KICKOFF.finditer(text):
        window = text[kick.end():kick.end() + 40]
        dates = list(_DATE_ANY.finditer(window))
        if not dates:
            continue
        chosen = dates[0]
        if len(dates) >= 2:
            # 两个日期之间如果有区间词（至/到/-/—）或者"截止"，说明是区间，取结束那天；
            # 否则第二个日期多半是这行的发布日期，不能要。
            gap = window[dates[0].end():dates[1].start()]
            if re.search(r"[至到\-—~～]|截止|截稿", gap):
                chosen = dates[1]
        return _result(chosen, today)

    # ② 「X 日前提交 / X 日前报名」
    m = _BEFORE_VERB.search(text)
    if m:
        return _result(m, today)

    # ③ 「X 截止」
    for pat in DEADLINE_PATTERNS:
        m = pat.search(text)
        if m:
            return _result(m, today)
    return "", ""


def _result(match, today):
    """把正则匹配转成 (原文片段, 'YYYY-MM-DD')。"""
    y, mo, d = match.groups()
    if y:
        return match.group(0).strip(), _norm_date(y, mo, d)
    norm = _norm_date(today.year, mo, d)
    if norm:
        cand = date(int(norm[:4]), int(norm[5:7]), int(norm[8:10]))
        if (today - cand).days > 30:            # 明显是已经过去的月份 → 明年
            norm = _norm_date(today.year + 1, mo, d)
    return match.group(0).strip(), norm


def days_left(deadline, today=None):
    """离截止还有几天；已截止返回负数；没有截止日期返回 None。"""
    if not deadline:
        return None
    try:
        d = date(int(deadline[:4]), int(deadline[5:7]), int(deadline[8:10]))
    except (ValueError, IndexError):
        return None
    return (d - (today or date.today())).days


def row_text(a, max_len=400):
    """往上找 1~3 层，取「包含了日期」的最小祖先文本；找不到就取可用文本。"""
    own = a.text()
    best = ""
    node = a.parent
    depth = 0
    while node is not None and depth < 3:
        t = node.text()
        if t and len(t) <= max_len:
            if not best and len(t) >= len(own):
                best = t
            if DATE_RE.search(t):
                return t
        node = node.parent
        depth += 1
    return best or own


def _row_date(a):
    m = DATE_RE.search(row_text(a))
    return m.group(0) if m else ""


def collect_groups(root, min_count=3):
    """把所有「长得像通知列表」的链接分组，按可信度打分排序。"""
    groups = {}
    for idx, a in enumerate(walk(root)):
        if a.tag != "a":
            continue
        title = a.text()
        href = a.get("href").strip()
        if not usable(title, href):
            continue
        key = _sig(a)
        g = groups.get(key)
        if g is None:
            p = a.parent
            g = groups[key] = {
                "key": key,
                "parent": p,
                "gp": p.parent if p is not None else None,
                "links": [],
                "order": idx,          # 在文档里的先后，用来打破分数接近的平局
            }
        g["links"].append((a, title, href))

    result = []
    for g in groups.values():
        n = len(g["links"])
        if n < min_count:
            continue
        dates = sum(1 for a, _, _ in g["links"] if _row_date(a))
        skels = [href_skeleton(h) for _, _, h in g["links"]]
        top = max(set(skels), key=skels.count)
        lens = [len(t) for _, t, _ in g["links"]]
        mean = sum(lens) / len(lens)
        var = sum((x - mean) ** 2 for x in lens) / len(lens)
        cv = (var ** 0.5) / mean if mean else 1.0
        p, gp = g["parent"], g["gp"]
        classes = " ".join((p.classes if p is not None else []) +
                           (gp.classes if gp is not None else []))
        tags = " ".join(t for t in (
            p.tag if p is not None else "", gp.tag if gp is not None else ""))
        g["metrics"] = {
            "count": n,
            "date_ratio": dates / n,
            "pattern_ratio": skels.count(top) / n,
            "len_cv": cv,
            "class_hint": bool(HINT_RE.search(classes)),
            "navish": bool(NAVISH_RE.search(classes) or
                           NAVISH_RE.search(tags)),
        }
        g["score"] = _score(g["metrics"])
        result.append(g)

    result.sort(key=lambda g: (-g["score"], -g["metrics"]["count"]))
    return result


def _score(m):
    s = 0.0
    s += min(m["count"], 20) * 1.8      # 条数：列表页一屏十来条，侧栏推荐只有五六条
    s += m["date_ratio"] * 22           # 行内有日期，是最强的"这是公告列表"信号
    s += m["pattern_ratio"] * 16        # 链接同一批生成（/info/123/456.htm）
    s += (1 - min(m["len_cv"], 1.0)) * 6    # 标题长度整齐（权重别太高，正文列表本来就不齐）
    s += 8 if m["class_hint"] else 0
    s -= 18 if m["navish"] else 0
    if m["count"] < 4:
        s -= 6
    return s


def best_group(root):
    """挑出最像通知列表的那一组。

    分数接近（8% 以内）时选文档里靠前的那组：正文列表一般在侧栏推荐之前。
    这是在长春财经学院人工智能学院页面上踩出来的 —— 右侧"精彩推荐"6 条
    一度以 0.9 分的优势压过主列表 9 条。
    """
    groups = collect_groups(root)
    if not groups:
        return None
    cands = [g for g in groups if not g["metrics"]["navish"]] or groups
    top = cands[0]["score"]
    near = [g for g in cands if g["score"] >= top * 0.92]
    near.sort(key=lambda g: g["order"])
    return near[0]


# ---------------------------------------------------------------- 对外主函数

def parse(html, base_url, source="", selector=None, limit=None):
    """HTML → 条目 list。selector 为空时自动识别列表在哪。"""
    from urllib.parse import urljoin

    root = build(html)
    if selector:
        anchors = [n for n in mini_select(root, selector) if n.tag == "a"]
    else:
        g = best_group(root)
        anchors = [a for a, _, _ in g["links"]] if g else []
        if not anchors:                       # 兜底：整页找
            anchors = [n for n in walk(root)
                       if n.tag == "a" and usable(n.text(), n.get("href").strip())]

    items, seen = [], set()
    for a in anchors:
        title, tail_date = split_trailing_date(clean_title(a.text()))
        href = a.get("href").strip()
        if not usable(title, href):
            continue
        url = urljoin(base_url, href)
        if url in seen:
            continue
        seen.add(url)
        raw = tail_date or _row_date(a)
        # 截止日期常常写在标题旁边的那段说明里
        dl_raw, dl = find_deadline(row_text(a))
        items.append({
            "source": source,
            "title": title,
            "url": url,
            "raw_date": raw,
            "deadline_raw": dl_raw,
            "deadline": dl,
        })
        if limit and len(items) >= limit:
            break
    return items


def selector_candidates(group):
    """给一组链接，生成几个候选选择器（先通用、后精确）。"""
    p, gp = group["parent"], group["gp"]
    if p is None:
        return []

    def render(node, use_class):
        tag = node.tag
        cls = stable_classes(node) if use_class else []
        return tag + "".join("." + c for c in cls)

    cands = []
    # 最精确：祖父(带class) 父(带class) a
    if gp is not None and gp.tag not in ("body", "html"):
        cands.append(f"{render(gp, True)} {render(p, True)} a")
        cands.append(f"{render(gp, True)} {render(p, False)} a")
        if stable_classes(p):
            cands.append(f"{render(gp, False)} {render(p, True)} a")
    cands.append(f"{render(p, True)} a")
    cands.append(f"{render(p, False)} a")
    cands.append("a")
    # 去重 + 去空 class 的奇怪写法（如 "ul. li"）
    out = []
    for c in cands:
        c = clean(c.replace(". ", " "))
        if c and c not in out:
            out.append(c)
    return out


def validate_selector(root, group, selector):
    """用生成的组当标注集，算 precision/recall。"""
    gold = {id(a) for a, _, _ in group["links"]}
    hits = [n for n in mini_select(root, selector) if n.tag == "a"]
    if not hits:
        return 0.0, 0.0
    got = {id(n) for n in hits}
    recall = len(gold & got) / len(gold)
    precision = len(gold & got) / len(got)
    return precision, recall


def pick_selector(root, group):
    """选出「能命中全部目标、又不过度命中」的最短选择器。"""
    best = None
    for sel in selector_candidates(group):
        precision, recall = validate_selector(root, group, sel)
        if recall < 1.0:
            continue
        if best is None or precision > best[1]:
            best = (sel, precision)
        if precision >= 0.98:
            return sel, precision
    return best if best else ("", 0.0)
