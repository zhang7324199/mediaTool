from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from mediatool.archive import db,run_sync
from mediatool.service import enrich_issues
from mediatool.insights import analyze
from test_archive import DAY,Pages


class EnrichmentTests(unittest.TestCase):
    def test_failed_local_service_can_retry_without_losing_or_storing_text(self):
        with TemporaryDirectory() as temp:
            path=Path(temp)/"d"
            run_sync(path,DAY,pages=Pages(),analyze=analyze)
            def failed(*_): raise TimeoutError()
            with self.assertRaises(TimeoutError):
                enrich_issues(path,DAY,DAY,"test",pages=Pages(),request=failed)
            def model(item,_):
                return {"summary":"材料仅说明本次测试事件。","companies":[],"qa":[]}
            self.assertEqual(enrich_issues(path,DAY,DAY,"test",pages=Pages(),request=model),4)
            class NoFetch:
                def get(self,p): raise AssertionError("Already enriched")
            self.assertEqual(enrich_issues(path,DAY,DAY,"test",pages=NoFetch(),request=failed),0)
            with db(path) as c: rows=c.execute("SELECT body,analysis FROM stories").fetchall()
            self.assertTrue(all(r[0] is None and json.loads(r[1])["model"]=="test" and not json.loads(r[1]).get("model_error") for r in rows))
