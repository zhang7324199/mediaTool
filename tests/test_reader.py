from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import build_opener,ProxyHandler,Request
from urllib.parse import urlencode

from mediatool.archive import db,run_sync
from mediatool.insights import analyze
from mediatool.server import ReaderServer
from test_archive import DAY,Pages,HTML


class ReaderTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"r.db"
        html=HTML.replace("公司甲获投资","峰学蔚来回应教师离职：仍有员工在职").replace("公司乙澄清","乙&lt;script&gt;")
        run_sync(self.path,DAY,pages=Pages(html),analyze=analyze)
        self.server=ReaderServer(self.path,0,task=lambda *a:None)
        th=Thread(target=self.server.serve_forever,daemon=True);th.start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        self.page=f"http://127.0.0.1:{self.server.server_port}/"
        self.http=build_opener(ProxyHandler({}))
    def test_real_http_cards_date_search_and_source(self):
        text=self.http.open(self.page+"?day="+str(DAY)).read().decode()
        self.assertEqual(text.count('class="story"'),4)
        self.assertIn('class="question"><summary>在职员工',text)
        self.assertNotIn("第一段证据",text)
        self.assertIn("乙&lt;script&gt;",text)
        self.assertIn("本条暂无值得展开的问题",text)
        qs=urlencode({"day":"2026-12-04","q":"峰学蔚来","scope":"all"})
        self.assertEqual(self.http.open(self.page+"?"+qs).read().decode().count('class="story"'),2)
        empty=self.http.open(self.page+"?day=2026-12-04").read().decode()
        self.assertNotIn('class="story"',empty);self.assertIn("阅读最近一期",empty)

    def test_refresh_rejects_untrusted_requests_and_accepts_local_form(self):
        fields={"day":str(DAY),"token":self.server.token}
        for overrides,headers in [({"token":"wrong"},{}),({},{"Origin":"https://elsewhere.test"}),({},{"Host":"elsewhere.test"})]:
            req=Request(self.page+"refresh",data=urlencode(fields|overrides).encode(),headers=headers)
            with self.assertRaises(HTTPError) as err:self.http.open(req)
            self.assertEqual(err.exception.code,403)
        with self.http.open(Request(self.page+"refresh",data=urlencode(fields).encode())) as r:
            self.assertEqual(r.status,200)
            self.assertIn(str(DAY),r.geturl())
        self.assertEqual(self.http.open(self.page+"status").read(),b'{"checking":false}')
