"""Server-rendered reader; links and native disclosure controls also work without JS."""
from datetime import date
from html import escape
from urllib.parse import urlencode
import json

from .archive import db, now
from .insights import CATALOG, related

def e(text):
    return escape(str(text or ""),quote=True)

def url(**params):
    return "/?"+urlencode({k:v for k,v in params.items() if v})

def external(href, label):
    return f'<a class="out" target="_blank" rel="noopener noreferrer" href="{e(href)}">{e(label)} ↗</a>'

def details(label,body,group):
    return f'<details class="tab" name="tab-{e(group)}"><summary>{label}</summary><div class="content">{body}</div></details>'

JOIN = """SELECT s.*,i.stamp,i.day,i.url,i.source,i.title AS issue_title FROM stories s JOIN issues i ON i.id=s.issue """

def card(r,previous,index,license_map):
    info=json.loads(r["analysis"])
    sid=r["id"]
    real=r["source"]=="36氪"
    link=external(r["url"],"阅读本期原文") if real else '<span class="hint">本地原创样例</span>'
    raw=f'<p class="hint">{e(r["source"])} · {e(r["day"])} · 在该期内查找「{e(r["title"])}」</p>'
    if r["body"] and (not real or license_map.get(r["issue"]) == r["license"]):
        raw+="".join("<p>"+e(p)+"</p>" for p in json.loads(r["body"]))
        raw+=f'<p class="hint">全文依据：{e(r["license"])}</p>'
    else:
        raw+="<p>本地未保存本条全文，可前往来源页阅读。</p>"
    raw+=link
    companies=[]
    for name in info["companies"]:
        cat=CATALOG.get(name)
        if cat:
            body=f'<p>{e(cat[2])}</p><p><b>沿革与转折</b>　{e(cat[3])}</p>'+external(cat[4],"公司资料")
        else:
            business,history=info.get("profiles",{}).get(name,["",""])
            body=f'<p>{e(business or "主营业务待核实。")}</p><p>{e(history or "暂无已核实的历史与转折资料。")}</p>'
            if business or history: body+=link
        companies.append(f'<section class="profile"><strong>{e(name)}</strong>{body}</section>')
    profile="".join(companies) or "<p>本条暂未识别出可核实的公司。</p>"
    qtiles=[]
    for qa in info["qa"][:3]:
        qtiles.append(f'<details class="question"><summary>{e(qa["q"])}</summary><p>{e(qa["a"])}</p>{link}</details>')
    qs="".join(qtiles) or "<p>本条暂无值得展开的问题。</p>"
    if info.get("model_error"):
        qs+="<p class='hint'>模型补充失败，现显示本地结果；可在设置好模型后重试分析。</p>"
    hits,conclusion=related(r,previous)
    hx=[]
    for old,reason in hits:
        hx.append(f'<li><a href="{e(url(day=old["day"]))}#n-{e(old["id"])}">{e(old["day"])} · {e(old["title"])}</a><small>{e(reason)}</small></li>')
    history=("<ul>"+"".join(hx)+"</ul><p><b>判断</b>　"+e(conclusion)+"</p>" if hx else
             "<p>在已收录的历史范围内，未找到有足够依据的关联新闻。</p>")
    summary=info.get("summary","")
    panels="".join(details(l,b,sid) for l,b in [("原文",raw),("公司档案",profile),("关键问答",qs),("往期关联",history)])
    return (f'<article class="story" id="n-{sid}"><div class="number">{index:02}</div><div class="storyinner">'
            f'<div class="eyebrow">{e(r["section"])} <span>／</span> {e(r["day"])}</div><h3>{e(r["title"])}</h3>'
            +(f'<p class="lead">{e(summary)}</p>' if summary else "")+
            f'<div class="panels">{panels}</div></div></article>')


def render(path,params,nonce,license_map,busy=False,demo=False):
    today=now().date().isoformat()
    selected=params.get("day") or today
    date.fromisoformat(selected)
    q=params.get("q","").strip()[:80]
    section=params.get("section","")
    all_dates=params.get("scope")=="all" and bool(q)
    with db(path) as c:
        days=[r[0] for r in c.execute("SELECT DISTINCT day FROM issues ORDER BY day DESC LIMIT 90")]
        run=c.execute("SELECT * FROM runs WHERE day=? ORDER BY id DESC LIMIT 1",(selected,)).fetchone()
        rows=c.execute(JOIN+("" if all_dates else "WHERE day=? ")+"ORDER BY stamp DESC,issue,pos",
                       () if all_dates else (selected,)).fetchall()
        sections=list(dict.fromkeys(r["section"] for r in rows))
        filtered=[]
        for r in rows:
            names=json.loads(r["analysis"]).get("companies",[])
            if section and r["section"]!=section:continue
            if q and q.casefold() not in (" ".join([r["title"],*names])).casefold():continue
            filtered.append(r)
        previous=c.execute(JOIN+"ORDER BY stamp DESC,issue,pos").fetchall() if filtered else []
    state = "检查中" if busy else ({"ok":"已更新","absent":"尚未发现新刊","error":"检查失败","running":"检查中"}.get(run["state"],"未检查") if run else ("已归档" if rows else "未检查"))
    label = "跨期搜索" if all_dates else "今日早报" if selected==today else "往期早报"
    issues=len({r["issue"] for r in rows})
    def ap(d):
        return f'<a class="dateitem {"sel" if d==selected else ""}" href="{e(url(day=d))}">{e(d[5:].replace("-"," / "))}<span>{("今天" if d==today else "往期")}</span></a>'
    dates="".join(ap(d) for d in dict.fromkeys([today,*days]) ) or ap(today)
    def chip(s):
        return f'<a class="chip {"on" if s==section else ""}" href="{e(url(day=selected,q=q,scope="all" if all_dates else "",section=s))}">{e(s or "全部栏目")}</a>'
    chips="".join(chip(s) for s in ["",*sections])
    # Compute each candidate's analysis once per render instead of reparsing for every card.
    for_card=[dict(p) for p in previous]
    for p in for_card: p["decoded"]=json.loads(p["analysis"])
    # Cap cross-date results per page but make the remainder reachable.
    size=40
    page=max(1,min(int(params.get("page","1")),max(1,(len(filtered)+size-1)//size)))
    offset=(page-1)*size
    cards="".join(card(row,for_card,i,license_map) for i,row in enumerate(filtered[offset:offset+size],offset+1))
    pagelinks=""
    if len(filtered)>size:
        for n in range(1,(len(filtered)+size-1)//size+1):
            pagelinks+=f'<a class="chip {"on" if n==page else ""}" href="{e(url(day=selected,q=q,scope="all" if all_dates else "",section=section,page=n))}">{n}</a>'
    if not cards:
        msg="试试其他关键词或栏目。" if rows or all_dates else ("本次检查没有成功，可以稍后重试。" if state=="检查失败" else "这个日期还没有已收录的新闻。")
        recent=f'<a class="out" href="{e(url(day=days[0]))}">阅读最近一期 · {e(days[0])} →</a>' if days and days[0]!=selected else ""
        cards=f'<div class="empty"><strong>{e("没有匹配的新闻" if q or section else "本日暂无内容")}</strong><p>{msg}</p>{recent}</div>'
    origin_line="作者：8点1氪 · 36氪公开合集" if not demo else "本地原创演示 · 不混入真实归档"
    checked=("上次检查 "+e((run["ended"] or run["started"])[11:16])+" · "+e(run["note"]) if run else "按北京时间归档")
    submit=(f'<form method="post" action="/refresh"><input type="hidden" name="token" value="{e(nonce)}"><input type="hidden" name="day" value="{e(selected)}"><button {"disabled" if busy else ""}>{"检查中…" if busy else "检查更新 ↻"}</button></form>' if not demo else '<span class="status">演示模式</span>')
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(label)} · 氪读</title><link rel="stylesheet" href="/reader.css"><script defer src="/reader.js"></script></head><body>
<header><div class="mast"><a class="brand" href="/"><i>氪</i><b>氪读</b></a><span class="mastline">每日新闻阅读台</span><span class="right">私人阅读室 <em>●</em></span></div></header>
<div class="layout"><aside><div class="minor">ARCHIVE &nbsp; / &nbsp; 刊期</div><h2>阅读日历</h2>
<form class="calendar"><input type="date" aria-label="选择刊期" name="day" value="{e(selected)}" required><button>前往</button></form>
<nav class="dates">{dates}</nav><div class="railnote">来源档案<br><b>{e(origin_line)}</b></div></aside>
<main><div class="kicker"><span></span> DAILY BRIEFING &nbsp; / &nbsp; 8点1氪</div>
<div class="top"><div><h1>{label}</h1><p class="dateline">{e(selected.replace("-"," / "))}　·　{issues} 期　·　{len(rows)} 条</p></div>{submit}</div>
<div class="state" {"data-checking" if busy else ""}><b>{e(state)}</b> {checked}</div>
<form class="search"><input type="hidden" name="day" value="{e(selected)}"><input name="q" type="search" value="{e(q)}" aria-label="搜索标题或公司" placeholder="搜索标题或公司…"><select name="scope" aria-label="搜索范围"><option value="day">本期</option><option value="all" {"selected" if all_dates else ""}>全部刊期</option></select><button>搜索</button></form>
<nav class="filters">{chips}</nav><div class="listhead"><span>新闻条目</span><small>{len(filtered)} 条结果</small></div>
{cards}<nav class="filters">{pagelinks}</nav><footer>氪读 · 本地阅读档案</footer></main></div></body></html>"""
