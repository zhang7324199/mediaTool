"""Fetch first, then optionally enrich locally. Never keep a DB write lock during inference."""
import json
import logging
import os
from datetime import date

from .archive import db, fingerprint, init, permissions, run_sync
from .insights import analyze
from .model import enriched
from .source import PublicPages, parse_issue


def enrich_issues(path, first, last, model, pages=None, request=None):
    with db(path) as c:
        targets=c.execute("""SELECT DISTINCT i.id,i.day FROM issues i JOIN stories s ON s.issue=i.id
            WHERE source='36氪' AND day BETWEEN ? AND ? AND
            COALESCE(json_extract(analysis,'$.model'),'')!=? ORDER BY day DESC""",(str(first),str(last),model)).fetchall()
    if not targets: return 0
    pages=pages or PublicPages()
    count=0
    for row in targets:
        issue=parse_issue(pages.get("/p/"+row["id"]),row["id"],date.fromisoformat(row["day"]))
        for item in issue.items:
            bh=fingerprint(json.dumps(item.paragraphs,ensure_ascii=False))
            with db(path) as c:
                rec=c.execute("SELECT id,analysis,version FROM stories WHERE issue=? AND title=? AND bodyhash=?",(row["id"],item.title,bh)).fetchone()
            if rec is None: continue
            old=json.loads(rec["analysis"])
            if old.get("model")==model: continue
            try:
                new=enriched(item,model,request) if request else enriched(item,model)
            except (OSError,ValueError,KeyError,TypeError) as exc:
                # A dead local service shouldn't generate a timeout for every subsequent story.
                new=dict(old,model_error=type(exc).__name__)
                with db(path) as c:
                    c.execute("UPDATE stories SET analysis=? WHERE id=? AND version=?",(json.dumps(new,ensure_ascii=False),rec["id"],rec["version"]))
                raise
            new["model"]=model
            with db(path) as c:
                count+=c.execute("UPDATE stories SET analysis=? WHERE id=? AND version=?",
                    (json.dumps(new,ensure_ascii=False),rec["id"],rec["version"])).rowcount
    return count


def sync(path,day,days=1):
    init(path)
    result=run_sync(path,day,days=days,analyze=analyze,licenses=permissions(path))
    model=os.environ.get("MEDIATOOL_MODEL","").strip()
    if model and result["state"] in ("ok","absent"):
        from datetime import timedelta
        try:
            result["enriched"]=enrich_issues(path,day-timedelta(days=days-1),day,model)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            result["model_warning"]="模型补充未完成："+type(exc).__name__+"；基础卡片已保留"
            logging.warning(result["model_warning"])
    return result
