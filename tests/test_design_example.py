"""Check the clickable reader example in the design, without visiting any site."""

from datetime import date
from html.parser import HTMLParser
from pathlib import Path
import re
import unittest
from xml.etree.ElementTree import TreeBuilder


class ReaderExample(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tree = TreeBuilder()
        self.tree.start("example", {})
        self.anchors = []

    def handle_starttag(self, tag, attrs):
        anchor = dict(attrs).get("id")
        if anchor:
            self.anchors.append(anchor)
        if tag in {"details", "summary"}:
            self.tree.start(tag, dict(attrs))

    def handle_endtag(self, tag):
        if tag in {"details", "summary"}:
            self.tree.end(tag)

    def handle_data(self, data):
        self.tree.data(data)

    def close(self):
        super().close()
        self.tree.end("example")
        self.root = self.tree.close()


class DesignExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = (Path(__file__).resolve().parents[1] / "README.md").read_text("utf-8")
        cls.example = ReaderExample()
        cls.example.feed(cls.doc)
        cls.example.close()
        cls.panels = {el.findtext("summary"): el for el in cls.example.root.findall("details")}

    def test_four_separate_expandable_panels(self):
        self.assertCountEqual(
            [el.findtext("summary") for el in self.example.root.findall("details")],
            ["原文", "公司档案", "关键问答", "往期关联"],
        )

    def test_up_to_three_questions_or_an_empty_state(self):
        panel = self.panels["关键问答"]
        labels = [q.findtext("summary", "").strip() for q in panel.findall("details")]
        self.assertLessEqual(len(labels), 3)
        self.assertEqual(len(labels), len(set(labels)))
        if not labels:
            self.assertIn("本条暂无值得展开的问题", panel.find("summary").tail or "")
        else:
            self.assertTrue(all(label.endswith("？") for label in labels))

    def test_demo_answers_can_be_revealed_independently(self):
        panel = self.panels["关键问答"]
        questions = panel.findall("details")
        self.assertTrue(questions, "The interactive demo should include an answer to open")
        self.assertNotIn("open", panel.attrib)
        self.assertFalse((panel.find("summary").tail or "").strip())
        for question in questions:
            with self.subTest(question=question.findtext("summary")):
                self.assertNotIn("open", question.attrib)
                self.assertEqual([child.tag for child in question], ["summary"])
                self.assertFalse((question.tail or "").strip(), "Answer leaked into the question list")
                answer = (question.find("summary").tail or "").strip()
                refs = re.findall(r"\]\(#([^\s)]+)\)", answer)
                self.assertTrue(refs, "The demo answer should link to its evidence")
                for ref in refs:
                    self.assertEqual(self.example.anchors.count(ref), 1)
                prose = re.sub(r"\[([^\]]+)\]\(#[^)]+\)", r"\1", answer)
                self.assertTrue(1 <= prose.count("。") <= 2 and prose.endswith("。"))

    def test_evidence_links_resolve_to_unique_records(self):
        for label in ["公司档案", "往期关联"]:
            refs = re.findall(r"\]\(#([^\s)]+)\)", "".join(self.panels[label].itertext()))
            self.assertTrue(refs, label)
            for ref in refs:
                with self.subTest(panel=label, ref=ref):
                    self.assertEqual(self.example.anchors.count(ref), 1)

    def test_prior_news_evidence_predates_current_story(self):
        publication = re.search(r"\d{4}-\d{2}-\d{2}", "".join(self.panels["原文"].itertext()))
        self.assertIsNotNone(publication)
        published_on = date.fromisoformat(publication.group())
        refs = re.findall(r"\]\(#([^\s)]+)\)", "".join(self.panels["往期关联"].itertext()))
        self.assertTrue(1 <= len(refs) <= 3)
        self.assertEqual(len(refs), len(set(refs)))
        for ref in refs:
            with self.subTest(ref=ref):
                record = re.search(
                    rf'<a id="{re.escape(ref)}"></a>[^\n]*?(\d{{4}}-\d{{2}}-\d{{2}})',
                    self.doc,
                )
                self.assertIsNotNone(record)
                self.assertLess(date.fromisoformat(record[1]), published_on)


if __name__ == "__main__":
    unittest.main()
