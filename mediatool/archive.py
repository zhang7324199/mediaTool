"""SQLite archive; each issue and its stories become visible atomically."""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
import json
import sqlite3
import time
from urllib.error import HTTPError
from uuid import uuid4

from .source import AUTHOR, BJ, PublicPages, SourceError, candidates, parse_issue

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "reader.sqlite3"


def now():
    return datetime.now(BJ)


def fingerprint(value):
    return sha256(value.encode()).hexdigest()


@contextmanager
def db(path=DEFAULT_DB):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        with conn:
            yield conn


def init(path):
    with db(path) as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS issues(id TEXT PRIMARY KEY, day TEXT NOT NULL, stamp TEXT NOT NULL,
          title TEXT NOT NULL, url TEXT NOT NULL, source TEXT NOT NULL DEFAULT '36氪');
        CREATE INDEX IF NOT EXISTS by_day ON issues(day);
        CREATE TABLE IF NOT EXISTS stories(id TEXT PRIMARY KEY, issue TEXT REFERENCES issues(id), pos INTEGER,
          section TEXT, title TEXT, bodyhash TEXT, version TEXT, body TEXT, license TEXT,
          analysis TEXT NOT NULL, UNIQUE(issue,title));
        CREATE INDEX IF NOT EXISTS by_issue ON stories(issue,pos);
        CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, day TEXT, started TEXT, ended TEXT,
          state TEXT, issues INTEGER DEFAULT 0, items INTEGER DEFAULT 0, note TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS lease(id INTEGER PRIMARY KEY CHECK(id=1), token TEXT, until REAL);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        """)


def save_issue(path, issue, analyze, license_note="", source="36氪"):
    # Compute derived data before writing. No raw HTML or unauthorized paragraphs on disk.
    prepared = []
    for i in issue.items:
        body = json.dumps(i.paragraphs, ensure_ascii=False)
        bh = fingerprint(body)
        version = fingerprint(json.dumps([i.title, i.section, bh], ensure_ascii=False))
        prepared.append((i, body, bh, version))
    with db(path) as c:
        c.execute("BEGIN IMMEDIATE")
        old = c.execute("SELECT * FROM stories WHERE issue=?", (issue.ident,)).fetchall()
        by_title = {r["title"]:r for r in old}
        c.execute("""INSERT INTO issues VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
          title=excluded.title,day=excluded.day,stamp=excluded.stamp,url=excluded.url,source=excluded.source""",
                  (issue.ident, issue.stamp.date().isoformat(), issue.stamp.isoformat(), issue.title, issue.url, source))
        used = set()
        new_titles = {i.title for i in issue.items}
        for pos, (item, body, bh, version) in enumerate(prepared):
            prev = by_title.get(item.title)
            if prev is None:
                match = [r for r in old if r["bodyhash"] == bh and r["id"] not in used and r["title"] not in new_titles]
                if len(match) > 1:
                    raise SourceError("条目修订匹配不唯一，需复核")
                prev = match[0] if match else None
            sid = prev["id"] if prev else uuid4().hex
            used.add(sid)
            analysis = (prev["analysis"] if prev and prev["version"] == version else
                        json.dumps(analyze(item), ensure_ascii=False))
            c.execute("""INSERT INTO stories VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
              pos=excluded.pos,section=excluded.section,title=excluded.title,bodyhash=excluded.bodyhash,
              version=excluded.version,body=excluded.body,license=excluded.license,analysis=excluded.analysis""",
                      (sid, issue.ident, pos, item.section, item.title, bh, version,
                       body if license_note else None, license_note, analysis))
        c.executemany("DELETE FROM stories WHERE id=?", [(r["id"],) for r in old if r["id"] not in used])


def basic(item):
    return {"summary":"", "companies":[], "qa":[], "topics":[], "state":"pending"}


def run_sync(path, day, *, days=1, pages=None, analyze=basic, licenses=None):
    if not 1 <= days <= 30:
        raise ValueError("回填窗口限 1–30 天")
    init(path)
    token, start = uuid4().hex, now().isoformat()
    with db(path) as c:
        c.execute("BEGIN IMMEDIATE")
        cooldown = c.execute("SELECT value FROM settings WHERE key='retry_after'").fetchone()
        if cooldown and time.time() < float(cooldown[0]):
            return {"state":"deferred", "note":"来源限流，等待重试时间"}
        current = c.execute("SELECT * FROM lease WHERE id=1").fetchone()
        if current and current["until"] > time.time():
            return {"state":"busy", "note":"已有检查正在进行"}
        c.execute("INSERT OR REPLACE INTO lease VALUES(1,?,?)", (token, time.time()+600))
        run = c.execute("INSERT INTO runs(day,started,state) VALUES(?,?,'running')",(str(day),start)).lastrowid
    n = total = 0
    state, note = "absent", "公开作者列表中尚未发现该日新刊"
    try:
        pages = pages if pages is not None else PublicPages()
        entries = candidates(pages.get("/user/"+AUTHOR), day-timedelta(days=days-1), day)
        found_today = False
        history_errors = []
        for ident, date_ in sorted(entries.items(), key=lambda p:p[1], reverse=True):
            with db(path) as c:
                if not c.execute("UPDATE lease SET until=? WHERE id=1 AND token=?", (time.time()+600,token)).rowcount:
                    raise SourceError("检查任务已被接替")
                if date_ < day and c.execute("SELECT 1 FROM issues WHERE id=?", (ident,)).fetchone():
                    continue
            html = pages.get("/p/"+ident)
            try:
                issue = parse_issue(html, ident, date_)
                save_issue(path, issue, analyze, (licenses or {}).get(ident, ""))
            except (SourceError, KeyError, TypeError, ValueError):
                if date_ == day:
                    raise
                history_errors.append(str(date_)+" / "+ident)
                continue
            found_today |= date_ == day
            n += 1
            total += len(issue.items)
        state = "ok" if found_today else "absent"
        if found_today:
            note = "当日刊期已核对"
        if days > 1:
            note += "；已检查作者公开列表可见的近 %d 天" % days
        if history_errors:
            note += "；以下历史期次待复核："+"、".join(history_errors)
    except HTTPError as exc:
        note, state = f"来源返回 HTTP {exc.code}，已停止本轮检查", "error"
        if exc.code in (429, 503):
            from email.utils import parsedate_to_datetime
            delay = exc.headers.get("Retry-After", "3600")
            try:
                until = time.time()+max(1,int(delay)) if delay.isdecimal() else parsedate_to_datetime(delay).timestamp()
            except (TypeError, ValueError, OverflowError):
                until = time.time()+3600
            with db(path) as c:
                c.execute("INSERT OR REPLACE INTO settings VALUES('retry_after',?)",(str(until),))
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        state, note = "error", (str(exc)[:180] if isinstance(exc, SourceError) else "网络不可用或来源结构异常："+type(exc).__name__)
    finally:
        with db(path) as c:
            c.execute("DELETE FROM lease WHERE token=?",(token,))
            c.execute("UPDATE runs SET ended=?,state=?,issues=?,items=?,note=? WHERE id=?",
                      (now().isoformat(),state,n,total,note,run))
    return {"state":state, "issues":n, "items":total, "note":note}


def permissions(path):
    """Per-issue permission records. Missing entries revoke stored text before use."""
    f = Path(path).parent / "licenses.json"
    data = json.loads(f.read_text("utf-8-sig")) if f.exists() else {}
    if not isinstance(data,dict) or not all(isinstance(k,str) and k.isdecimal() and isinstance(v,str) and v.strip() for k,v in data.items()):
        raise ValueError("licenses.json 应包含文章编号及非空授权依据")
    with db(path) as c:
        for row in c.execute("SELECT DISTINCT issue FROM stories JOIN issues ON issues.id=issue WHERE body IS NOT NULL AND source='36氪'").fetchall():
            if row[0] not in data:
                c.execute("UPDATE stories SET body=NULL,license='' WHERE issue=?",(row[0],))
    return data
