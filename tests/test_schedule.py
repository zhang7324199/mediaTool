import tempfile
from datetime import date
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET
from mediatool.archive import db,init
from mediatool.schedule import scheduled,task_xml


class ScheduleTests(unittest.TestCase):
    def test_task_is_limited_to_this_user_and_project_at_beijing_times(self):
        root=Path("project with spaces")
        task=ET.fromstring(task_xml(root,Path("pythonw.exe"),date(2026,12,3)))
        bound=[e.text for e in task.findall(".//{*}StartBoundary")]
        self.assertEqual(bound,["2026-12-03T"+t+":00+08:00" for t in ("08:30","10:30","12:30")])
        self.assertEqual(task.findtext(".//{*}WorkingDirectory"),str(root))
        self.assertEqual(task.findtext(".//{*}RunLevel"),"LeastPrivilege")
        self.assertEqual(task.findtext(".//{*}LogonType"),"InteractiveToken")
    def test_catchup_after_absence_retries_until_success_then_skips(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"db"; init(path)
            day=date(2026,12,3)
            with db(path) as c:
                c.executemany("INSERT INTO runs(day,state) VALUES(?,?)",[("2026-12-01","ok"),(str(day),"absent")])
            self.assertEqual(scheduled(path,day,lambda p,d,n:n),2)
            with db(path) as c:c.execute("INSERT INTO runs(day,state) VALUES(?,'ok')",(str(day),))
            self.assertEqual(scheduled(path,day,lambda *a:self.fail())["state"],"cached")
