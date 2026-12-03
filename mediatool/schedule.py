"""Install a per-user Windows task with explicit UTC+08:00 daily boundaries."""
from datetime import datetime, time
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from .archive import BJ, ROOT, db, init, now
from .service import sync

NS="http://schemas.microsoft.com/windows/2004/02/mit/task"
TIMES=(time(8,30),time(10,30),time(12,30))


def scheduled(path,day=None,runner=sync):
    day=day or now().date()
    init(path)
    with db(path) as c:
        done=c.execute("SELECT 1 FROM runs WHERE day=? AND state='ok' LIMIT 1",(str(day),)).fetchone()
        last=c.execute("SELECT max(day) FROM runs WHERE day<? AND state IN ('absent','ok')",(str(day),)).fetchone()[0]
    if done: return {"state":"cached","note":"当日刊期已采集"}
    from datetime import date
    days=max(1,min(30,(day-date.fromisoformat(last)).days)) if last else 30
    return runner(path,day,days)


def task_name(root=ROOT):
    suffix=sha256(str(root.resolve()).lower().encode()).hexdigest()[:10]
    return "MediaTool-36kr-"+suffix


def read_task_export(raw, console_encoding):
    # schtasks may emit OEM text with an XML declaration that still says UTF-16.
    if raw.startswith((b"\xff\xfe",b"\xfe\xff")) or b"\0" in raw[:20]:
        return ET.fromstring(raw)
    return ET.fromstring(raw.decode(console_encoding).lstrip("\ufeff"))


def task_xml(root,python,day):
    task=ET.Element("Task",version="1.2",xmlns=NS)
    def add(parent,tag,value=None,**attrs):
        el=ET.SubElement(parent,tag,attrs)
        el.text=value
        return el
    triggers=add(task,"Triggers")
    for clock in TIMES:
        tr=add(triggers,"CalendarTrigger")
        add(tr,"StartBoundary",datetime.combine(day,clock,BJ).isoformat())
        add(tr,"Enabled","true")
        add(add(tr,"ScheduleByDay"),"DaysInterval","1")
    principal=add(add(task,"Principals"),"Principal",id="Author")
    add(principal,"LogonType","InteractiveToken")
    add(principal,"RunLevel","LeastPrivilege")
    settings=add(task,"Settings")
    for tag,value in [("MultipleInstancesPolicy","IgnoreNew"),("DisallowStartIfOnBatteries","false"),
                      ("StopIfGoingOnBatteries","false"),("StartWhenAvailable","true"),("ExecutionTimeLimit","PT2H")]:
        add(settings,tag,value)
    action=add(add(task,"Actions",Context="Author"),"Exec")
    add(action,"Command",str(python))
    add(action,"Arguments","-B -m mediatool scheduled")
    add(action,"WorkingDirectory",str(root))
    return ET.tostring(task,encoding="utf-16",xml_declaration=True)


def install():
    if sys.platform!="win32": raise SystemExit("此安装命令仅适用于 Windows")
    binary=Path(sys.executable)
    windowless=binary.with_name("pythonw.exe")
    if windowless.exists(): binary=windowless
    name=task_name()
    with tempfile.TemporaryDirectory() as folder:
        target=Path(folder)/"schedule.xml"
        target.write_bytes(task_xml(ROOT,binary,now().date()))
        # Same directory yields the same task. Never replace an unrelated task at the same name.
        existing=subprocess.run(["schtasks","/Query","/TN",name,"/XML"],capture_output=True)
        if existing.returncode==0:
            raw=existing.stdout
            previous=read_task_export(raw,"oem")
            command=previous.findtext(".//{*}Exec/{*}Command","")
            wd=previous.findtext(".//{*}Exec/{*}WorkingDirectory","")
            args=previous.findtext(".//{*}Exec/{*}Arguments","")
            if Path(wd)!=ROOT or Path(command)!=binary or args!="-B -m mediatool scheduled":
                raise SystemExit("同名任务配置不属于此阅读台，未覆盖")
        subprocess.run(["schtasks","/Create","/TN",name,"/XML",str(target),"/F"],check=True)
    print(name, "08:30 / 10:30 / 12:30 Asia/Shanghai")
