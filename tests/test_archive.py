import json
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from mediatool.archive import db, init, permissions, run_sync
from mediatool.source import BJ

DAY=date(2026,12,3)
STAMP=int(datetime(2026,12,3,0,5,tzinfo=BJ).timestamp()*1000)
TITLE="8点1氪丨自建测试合集"
HTML='<h2>今日热点导览</h2><p>不拆条</p><h2>投融资</h2><p><strong>公司甲获投资</strong></p><p>第一段证据。</p><p>第二段有<b>强调</b>。</p><h2>投融资</h2><p><strong>公司乙澄清</strong></p><p>独立正文。</p><h2>氪大事</h2><p><b>广告</b></p>'


def state(value):
    return "<script>window.initialState="+json.dumps(value,ensure_ascii=False)+";</script>"


class Pages:
    def __init__(self, html=HTML, author=5652071):
        self.html, self.author, self.calls = html, author, []
    def get(self,path):
        self.calls.append(path)
        if path.startswith("/user"):
            rows=[{"itemId":i,"templateMaterial":{"widgetTitle":TITLE,"publishTime":ts}} for i,ts in [(10,STAMP-86400000),(11,STAMP),(12,STAMP),(11,STAMP)]]
            return state({"authorDetailData":{"authorInfo":{"data":{"userNick":"8点1氪"}},"authorFlowList":{"data":{"itemList":rows}}}})
        return state({"articleDetail":{"articleDetailData":{"data":{"itemId":int(path[3:]),"widgetTitle":TITLE,"publishTime":STAMP,"authorId":self.author,"widgetContent":self.html}}}})


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"reader.db"
        init(self.path)
    def collect(self,p=None, **kw):
        return run_sync(self.path, DAY,pages=p or Pages(),**kw)

    def test_date_duplicates_multiple_issues_and_licensed_paragraphs(self):
        p=Pages()
        self.assertEqual(self.collect(p, licenses={"11":"测试许可"})["items"],4)
        self.assertEqual(p.calls,["/user/5652071","/p/11","/p/12"])
        with db(self.path) as c:
            r=c.execute("SELECT title,body FROM stories ORDER BY issue,pos").fetchall()
        self.assertEqual(json.loads(r[0][1]),["第一段证据。","第二段有强调。"])
        self.assertIsNone(r[2][1])
        self.assertNotIn("广告",[row[0] for row in r])
        permissions(self.path)
        with db(self.path) as c: self.assertEqual(c.execute("SELECT count(body) FROM stories").fetchone()[0],0)

    def test_repeat_revision_stable_and_failures_do_not_replace(self):
        self.collect()
        with db(self.path) as c: before=dict(c.execute("SELECT title,id FROM stories WHERE issue='11'"))
        def unexpected(item): raise AssertionError("unchanged article reanalyzed")
        self.collect(analyze=unexpected)
        self.collect(Pages(HTML.replace("公司甲获投资","公司甲融资").replace("独立正文。","修订后的正文。")))
        self.assertEqual(self.collect(Pages(author=1))["state"],"error")
        self.assertEqual(self.collect(Pages(HTML.replace("投融资","未知栏目")))["state"],"error")
        with db(self.path) as c: after=dict(c.execute("SELECT title,id FROM stories WHERE issue='11'"))
        self.assertEqual(after["公司甲融资"],before["公司甲获投资"])
        self.assertEqual(after["公司乙澄清"],before["公司乙澄清"])

    def test_editor_credit_is_not_a_headline(self):
        html = HTML.split("<h2>氪大事")[0] + "<p><b>整理丨测试编辑</b></p>"
        self.assertEqual(self.collect(Pages(html))["items"],4)

    def test_no_news_network_error_and_busy(self):
        self.assertEqual(run_sync(self.path,date(2026,12,4),pages=Pages())["state"],"absent")
        class Offline:
            def get(self,path): raise TimeoutError()
        self.assertEqual(self.collect(Offline())["state"],"error")
        with db(self.path) as c: c.execute("INSERT INTO lease VALUES(1,'worker',9999999999)")
        self.assertEqual(self.collect()["state"],"busy")

    def test_historical_issue_with_wrong_date_does_not_hide_today(self):
        result=self.collect(days=2)
        self.assertEqual(result["state"],"ok")
        self.assertEqual(result["items"],4)
        self.assertIn("历史期次待复核",result["note"])
