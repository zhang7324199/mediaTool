import json
import unittest
from mediatool.source import Item
from mediatool.insights import analyze, related
from mediatool.model import enriched


class InsightsTests(unittest.TestCase):
    def test_brand_aliases_reuse_one_company_profile(self):
        from mediatool.insights import CATALOG
        info=analyze(Item("科技","杜比实验室公布新技术",["Dolby 将该技术用于影像。"]))
        self.assertEqual(info["companies"],["杜比"])
        self.assertTrue(CATALOG["杜比"][4].startswith("https://www.dolby.com/"))

    def test_no_filler_and_relevant_grounded_answer(self):
        self.assertEqual(analyze(Item("动态","更正昨日活动日期",[]))["qa"],[])
        a=analyze(Item("动态","峰学蔚来回应教师离职，披露在职员工人数",[]))
        self.assertNotIn("蔚来",a["companies"])
        self.assertEqual(len(a["qa"]),1)
        self.assertIn("分母",a["qa"][0]["a"])

    def test_untrusted_or_overlong_model_output_and_sparse_qa(self):
        item=Item("融资","苹果与新公司蓝屿开展合作",["客户试用了仓储服务。"])
        valid=lambda n:{"q":f"第{n}种解释有依据吗？","a":"试用还不足以证明已经续约。","evidence":"试用了仓储服务"}
        fake={"summary":"", "companies":[{"name":"不存在公司","evidence":"仓储服务"}],"qa":[dict(valid(0),evidence="编造"),valid(1),valid(1),valid(2),valid(3),valid(4)]}
        a=enriched(item,"test",lambda i,m:fake)
        self.assertEqual([q["q"] for q in a["qa"]],[valid(n)["q"] for n in (1,2,3)])
        self.assertNotIn("不存在公司",a["companies"])
        fake["qa"]=[]
        self.assertEqual(enriched(item,"test",lambda i,m:fake)["qa"],[])

    def test_association_needs_more_than_a_name_and_excludes_future(self):
        def row(i,t,title):
            return dict(id=i,title=title,stamp=t,source="36氪",analysis=json.dumps(analyze(Item("",title,[]))))
        current=row("a","2026-12-02","SpaceX恢复星链发射")
        rows=[row("b","2026-12-01","SpaceX暂停星链发射"),row("c","2026-12-01","SpaceX讨论办公室搬迁"),row("d","2026-12-03","SpaceX再次发射星链")]
        hits,conclusion=related(current,rows)
        self.assertEqual([r["id"] for r,_ in hits],["b"])
        self.assertIn("星链",conclusion)
        self.assertIn("恢复",conclusion)
        planned=row("next","2026-12-02","SpaceX计划恢复星链发射")
        self.assertNotIn("本条记录恢复发射",related(planned,rows)[1])
