"""Offline, evidence-bound reading notes; uncertainty is an allowed result."""
import json
import re
from pathlib import Path

CATALOG = {row[0]:row for row in json.loads(Path(__file__).with_name("profiles.json").read_text("utf-8"))}
# Distinct legal entities and commonly named companies not yet in the verified catalog.
WATCH = ("峰学蔚来","三星显示","SpaceX","OpenAI","AWS","亚马逊","瑞银","长鑫科技","小鹏汽车","豆瓣","魅族",
         "软银","SB Energy","镭神技术","碧澄能源","快手","杜比","小米","微软","伯克希尔","台积电","特斯拉","谷歌")
OBJECTS = ("剪映","PICO","Seed3D","Claude Managed Agents","Claude","Apple Watch","折叠屏","OLED","星链",
           "猎鹰9号","逆回购","国补","反垄断","隔夜逆回购","数据中心","辅导验收","冷库","商标","出口管制","实名制","巴菲特")
EVENTS = {"融资":r"融资|领投|跟投","上市":r"IPO|上市辅导|辅导验收","供应":r"供应|供货|短缺",
          "人事":r"换帅|卸任|出任|接任","试用":r"预览|公测|内测","政策":r"国补|补贴政策|出口管制",
          "发射":r"发射|停飞","合作":r"合作|携手|洽谈","投资":r"投资|持股","产品":r"推出|发布|上线|首发"}


def mentions(alias, text):
    if alias.isascii():
        return re.search(r"(?<![a-zA-Z0-9])"+re.escape(alias)+r"(?![a-zA-Z0-9])",text,re.I) is not None
    return alias in text


def entities(text):
    names = [name for name in WATCH if mentions(name,text)]
    if "小鹏" in text and "小鹏汽车" not in names:
        names.append("小鹏汽车")
    for name, (_, aliases, *_) in CATALOG.items():
        scan = text.replace("峰学蔚来","") if name=="蔚来" else text
        if any(mentions(alias,scan) for alias in aliases):
            names.append(name)
    for name in re.findall(r"[「“]([^”」\s，。]{2,18})[」”](?:宣布)?(?:完成|获得|获投)",text):
        if name not in names:
            names.append(name)
    return list(dict.fromkeys(names))


def analyze(item):
    t, body = item.title, "\n".join(item.paragraphs)
    cs = entities(t+" "+body)
    subjects = entities(t)
    who = subjects[0] if subjects else ""
    obj = [w for w in OBJECTS if mentions(w,t)]
    events = [k for k,pat in EVENTS.items() if re.search(pat,t,re.I)]
    qa, brief = [], ""
    def add(q, a):
        qa.append({"q":q, "a":a, "source":"issue"})

    if re.search(r"融资|获投",t) and re.search(r"完成|获投|获得",t):
        m = re.search(r"(?i)(?:Pre[\s‑-]?)?[A-F]\d*轮|天使轮|种子轮",t)
        amount = re.search(r"(?:数十|数|近|超|约)?(?:\d+(?:\.\d+)?)?[千百十]?[亿万]元",t)
        name = who or (re.search(r"[“「](.+?)[”」]",t)[1] if re.search(r"[“「](.+?)[”」]",t) else "")
        if name:
            round_ = m[0] if m else "本轮"
            brief=f"{name}披露了{round_}资金进展；融资额和来自客户的收入要分开看。"
            add(f"{name}拿到{amount[0] if amount else '这笔融资'}，能说明它已经赚钱吗？",
                f"不能。{round_}融资反映投资方愿意出资，判断经营是否赚钱还要看客户收入能否覆盖成本。")
    if "辅导验收" in t:
        brief="上市辅导进入验收环节，距离获准发行仍有后续程序。"
        add(f"{who or '这家企业'}的辅导进入验收，意味着可以发行股票了吗？",
            "还不能。辅导验收检查的是上市准备情况，发行仍取决于后续申报、审核和注册结果。")
    if "暂未接到" in t and ("国补" in t or "补贴" in t):
        brief="目前披露的是客服收到通知的情况，并非下一年度的补贴决定。"
        add("客服没收到通知，能据此判断明年还有补贴吗？",
            "不能。客服知道的是平台收到的通知；能确定补贴范围和期限的是主管部门发布的正式文件。")
    if "目标价" in t and ("黄金" in t or who):
        obj_="黄金" if "黄金" in t else "该资产"
        brief=f"{who or '机构'}调整了对{obj_}的价格预期，这不是已经发生的价格变化。"
        add(f"{who or '机构'}下调目标价，等于{obj_}已经跌到这个价位吗？",
            "不等于。目标价是特定时间和假设下的预测，现价和预测所依赖的利率等条件需要分开核对。")
    if "逆回购" in t:
        brief="这是一笔有到期日的流动性操作，操作额不能直接当作净投放额。"
        add("这笔逆回购的操作额就是当天银行体系多出来的钱吗？",
            "不是。要计算该工具的净投放，需要从当日投放额中扣除到期回笼额，隔夜资金也不会永久留在市场。")
    if "预览版" in t and obj:
        product = max(obj,key=len)
        brief=f"{product}已进入可试用阶段，生产可用性需要另看服务承诺。"
        add(f"{product}有了预览版，企业就能把关键流程交给它吗？",
            "预览开放只说明可以试用。生产部署还需要核对可用性承诺、访问权限和失败后的人工接管方式。")
    if re.search("考虑|拟.*洽谈|开始洽谈",t) and re.search("裁员|数据中心|收购",t):
        stage = "裁员" if "裁员" in t else "建设" if "数据中心" in t else "收购"
        brief=f"报道所述的{stage}还在讨论阶段，不能作为已执行的决定。"
        add(f"{who or '相关公司'}的{stage}计划，哪一步才算真正落地？",
            "讨论或磋商还不能确认执行。需看到正式决定和实施时间；涉及项目投资时，还要区分签约与实际投入。")
    if "峰学蔚来" in t and "离职" in t and "在职" in t:
        brief="在职人数是一个时点的存量，无法单独反映教师流失的速度。"
        add("在职员工总数能否回应教师流失的问题？","不能直接回应。分母包含非教师岗位，还需要同一时期的教师人数、离职人数及补员情况。")
    if "投资" in t and "蔚来" in subjects and "长鑫" in t and ("赚" in t or "收益" in t):
        brief="对外投资的收益与卖车产生的经营利润是两种不同来源。"
        add("蔚来在芯片投资上取得收益，能否说明整车业务赚钱了？","不能。判断卖车是否赚钱要单独看整车毛利和经营费用，投资收益还需区分估值变动与已经收到的现金。")
    return {"state":"ready","mode":"本地规则","summary":brief,"companies":cs,"subjects":subjects,
            "topics":obj,"events":events,"qa":qa[:3]}


def related(current, older):
    """Older rows must have a verified earlier timestamp; require a shared event object."""
    a = json.loads(current["analysis"])
    hits=[]
    for row in older:
        if row["stamp"] >= current["stamp"] or row["source"] != current["source"]:
            continue
        b=row.get("decoded") if isinstance(row,dict) else None
        if b is None:
            b=json.loads(row["analysis"])
        names=set(a.get("subjects",[])) & set(b.get("subjects",[]))
        objs=set(a.get("topics",[])) & set(b.get("topics",[]))
        common_events=set(a.get("events",[])) & set(b.get("events",[]))
        policy=objs & {"隔夜逆回购","国补","实名制","出口管制"}
        if (not names or not objs) and not (policy and common_events):
            continue
        key=max(policy or objs,key=lambda v:(len(v),v))
        reason=("同一主体（"+"、".join(sorted(names))+"），" if names else "")+"两条都涉及「"+key+"」"
        hits.append((len(objs)*2+len(names)+len(common_events),row["stamp"],row["id"],dict(row),reason,key))
    hits.sort(key=lambda h:h[:3],reverse=True)
    results=[(x[3],x[4]) for x in hits[:3]]
    if not results:
        return [],""
    key=hits[0][5]
    for _,_,_,prior,_,obj in hits[:3]:
        before,after=prior["title"],current["title"]
        if re.search(r"计划|预计|尚未|拟|否认|传闻|有望|将|[?？]",after):
            continue
        if obj in ("猎鹰9号","星链") and re.search("暂停|停飞|未发射",before) and re.search("恢复.*发射|复飞",after):
            return results,f"前一期报道了「{obj}」发射中断，本条记录恢复发射。恢复一次说明停顿已有变化，能否回到原有节奏还要看随后多次发射的间隔。"
        if re.search("预览版|内测|公测",before) and re.search("正式版|全面开放|正式上线",after):
            return results,f"「{obj}」从测试走到正式开放，变化的是可用范围。是否有更多用户持续付费，需要后续的使用和续费数据。"
        if obj=="国补" and re.search("网传|传闻|拟",before) and re.search("正式发布|印发|正式公布",after):
            return results,"对补贴的讨论从消息流传进入文件发布阶段。具体人群、品类和执行日期仍应以正式文件为准，不能沿用旧闻里的猜测。"
    return results,f"围绕「{key}」已有前后两次报道。可以确认该议题持续受到关注；仅凭报道次数，还不能判断业务增长或政策已经落地。"
