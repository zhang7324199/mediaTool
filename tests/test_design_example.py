"""Check the clickable reader example in the design, without visiting any site."""

from datetime import date
from html.parser import HTMLParser
from pathlib import Path
import re
import unittest


class ReaderExample(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cards = []
        self.anchors = []
        self.in_details = self.in_summary = False

    def handle_starttag(self, tag, attrs):
        anchor = dict(attrs).get("id")
        if anchor:
            self.anchors.append(anchor)
        if tag == "details":
            if self.in_details:
                raise ValueError("Nested example panels")
            self.cards.append(["", ""])
            self.in_details = True
        if tag == "summary":
            self.in_summary = True

    def handle_endtag(self, tag):
        if tag == "details":
            self.in_details = False
        elif tag == "summary":
            self.in_summary = False

    def handle_data(self, data):
        if self.in_details:
            self.cards[-1][0 if self.in_summary else 1] += data


class DesignExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = (Path(__file__).resolve().parents[1] / "README.md").read_text("utf-8")
        cls.example = ReaderExample()
        cls.example.feed(cls.doc)
        cls.example.close()
        cls.panels = dict(cls.example.cards)

    def test_four_separate_expandable_panels(self):
        self.assertFalse(self.example.in_details or self.example.in_summary)
        self.assertCountEqual(
            [label for label, body in self.example.cards if body.strip()],
            ["原文", "公司档案", "三个问题", "往期关联"],
        )

    def test_three_distinct_numbered_questions(self):
        items = re.findall(r"^(\d+)\. (.+)$", self.panels["三个问题"], re.MULTILINE)
        self.assertEqual([n for n, _ in items], ["1", "2", "3"])
        self.assertEqual(len({q for _, q in items}), 3)
        self.assertTrue(all(q.endswith("？") for _, q in items))

    def test_evidence_links_resolve_to_unique_records(self):
        for label in ["公司档案", "往期关联"]:
            refs = re.findall(r"\]\(#([^\s)]+)\)", self.panels[label])
            self.assertTrue(refs, label)
            for ref in refs:
                with self.subTest(panel=label, ref=ref):
                    self.assertEqual(self.example.anchors.count(ref), 1)

    def test_prior_news_evidence_predates_current_story(self):
        publication = re.search(r"\d{4}-\d{2}-\d{2}", self.panels["原文"])
        self.assertIsNotNone(publication)
        published_on = date.fromisoformat(publication.group())
        refs = re.findall(r"\]\(#([^\s)]+)\)", self.panels["往期关联"])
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
