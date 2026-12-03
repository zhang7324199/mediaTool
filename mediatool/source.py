"""Read only public 36kr pages. Never execute JavaScript or store the HTML."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import json
import re
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

BASE = "https://36kr.com"
AUTHOR = "5652071"
BJ = timezone(timedelta(hours=8))
AGENT = "mediaTool/0.1"
SERIES = re.compile(r"^8点1氪\s*[丨|｜：:·]")
SKIP = re.compile(r"导览|导读|推广|氪大事|广告|活动推荐|热门评论|今日话题|昨日回顾|相关阅读")
SECTION = re.compile(r"TOP\s*3|[大新]公司|事件|进行时|投融资|产品|科技|AI|行业|政策|商业|财经|市场|国际|最前沿|财报|资本|创投|汽车|消费|人物|新鲜事|新动向", re.I)


class SourceError(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SourceError("来源发生重定向，未继续请求")


class PublicPages:
    def __init__(self):
        self.opener = build_opener(NoRedirect())
        self.policy = RobotFileParser()
        try:
            rules = self._read("/robots.txt")
        except HTTPError as exc:
            if exc.code != 404:
                raise
            rules = ""
        self.policy.parse(rules.splitlines())
        self.delay = max(1, self.policy.crawl_delay(AGENT) or self.policy.crawl_delay("*") or 0)
        rate = self.policy.request_rate(AGENT)
        if rate and rate.requests:
            self.delay = max(self.delay, rate.seconds / rate.requests)
        self.last = time.monotonic()

    def _read(self, path):
        with self.opener.open(Request(BASE + path, headers={"User-Agent": AGENT}), timeout=15) as response:
            raw = response.read(4_000_001)
        if len(raw) > 4_000_000:
            raise SourceError("页面超过大小限制")
        return raw.decode("utf-8")

    def get(self, path):
        if not re.fullmatch(r"/(?:user/5652071|p/\d+)", path) or not self.policy.can_fetch(AGENT, BASE + path):
            raise SourceError("站点访问规则不允许读取该页面")
        time.sleep(max(0, self.delay - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        return self._read(path)


def page_state(html):
    hit = re.search(r"window\.initialState\s*=\s*", html)
    if hit:
        try:
            return json.JSONDecoder().raw_decode(html[hit.end():])[0]
        except ValueError:
            pass
    raise SourceError("页面数据不可读，可能需要验证或版式已变更")


def published(ms):
    return datetime.fromtimestamp(int(ms) / 1000, BJ)


def candidates(html, first, last):
    author = page_state(html)["authorDetailData"]
    if author["authorInfo"]["data"]["userNick"] != "8点1氪":
        raise SourceError("作者列表身份不匹配")
    rows = author["authorFlowList"]["data"]["itemList"]
    if not isinstance(rows, list) or not rows:
        raise SourceError("作者列表为空或格式异常")
    found = {}
    for row in rows:
        meta = row["templateMaterial"]
        if not SERIES.match(meta.get("widgetTitle", "")):
            continue
        ident = str(row["itemId"])
        day = published(meta["publishTime"]).date()
        if ident.isdecimal() and first <= day <= last:
            found[ident] = day
    return found


class Blocks(HTMLParser):
    """Capture text blocks and distinguish title-only bold from inline emphasis."""
    def __init__(self):
        super().__init__()
        self.blocks = []
        self.tag = None
        self.strong = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "h2", "h3", "h4"):
            if self.tag:
                self.handle_endtag(self.tag)
            self.tag, self.text, self.plain, self.strong = tag, [], [], 0
        elif tag in ("strong", "b") and self.tag:
            self.strong += 1
        elif tag == "br" and self.tag:
            self.text.append("\n")

    def handle_endtag(self, tag):
        if self.tag and tag == self.tag:
            text = "".join(self.text).strip()
            if text:
                self.blocks.append((tag, text, not "".join(self.plain).strip()))
            self.tag = None
        elif tag in ("strong", "b") and self.tag:
            self.strong = max(0, self.strong - 1)

    def handle_data(self, data):
        if self.tag:
            self.text.append(data)
            if not self.strong:
                self.plain.append(data)


@dataclass
class Item:
    section: str
    title: str
    paragraphs: list[str]


@dataclass
class Issue:
    ident: str
    title: str
    stamp: datetime
    items: list[Item]

    @property
    def url(self):
        return BASE + "/p/" + self.ident


def parse_issue(html, ident, day):
    d = page_state(html)["articleDetail"]["articleDetailData"]["data"]
    stamp = published(d["publishTime"])
    if (str(d["itemId"]) != ident or str(d["authorId"]) != AUTHOR or stamp.date() != day
            or not SERIES.match(d["widgetTitle"])):
        raise SourceError("文章、作者或刊期校验失败")
    parser = Blocks()
    parser.feed(d["widgetContent"])
    parser.close()
    section, current, items = "", None, []
    for tag, value, bold in parser.blocks:
        if tag == "p" and re.match(r"^(?:整理|编辑|编译|文|撰文)\s*[丨｜|：:]", value):
            break
        if tag == "h2":
            current = None
            if SKIP.search(value):
                section = ""
            elif SECTION.search(value):
                section = value
            else:
                raise SourceError("发现未识别栏目，需要复核：" + value[:40])
        elif section and (tag in ("h3", "h4") or bold) and len(value) <= 180:
            current = Item(section, value, [])
            items.append(current)
        elif section and tag == "p" and current is not None:
            current.paragraphs.append(value)
        elif section and tag == "p":
            raise SourceError("栏目内正文缺少可识别的小标题")
    if not items or any(not i.paragraphs for i in items) or len({i.title for i in items}) != len(items):
        raise SourceError("新闻边界不明确，未覆盖已有刊期")
    return Issue(ident, d["widgetTitle"], stamp, items)
