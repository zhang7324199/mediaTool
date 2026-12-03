import argparse
from datetime import date
import json
import sys

from .archive import DEFAULT_DB, db, init, now
from .server import ReaderServer
from .service import sync


def main():
    from pathlib import Path
    parser=argparse.ArgumentParser(description="氪读 · 8点1氪本地新闻阅读台")
    parser.add_argument("--db",type=Path,default=DEFAULT_DB,help="数据库位置")
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("install-schedule",help="为当前 Windows 用户安装每日采集任务")
    sub.add_parser("scheduled",help="定时运行：已采集当日刊期则跳过")
    grab=sub.add_parser("sync",help="检查当天或指定日期并归档")
    grab.add_argument("--date",type=date.fromisoformat,default=None)
    grab.add_argument("--days",type=int,choices=range(1,31),default=1,metavar="1..30")
    serve=sub.add_parser("serve",help="启动本地阅读页")
    serve.add_argument("--port",type=int,default=8765)
    serve.add_argument("--offline",action="store_true",help="启动时不联网检查")
    args=parser.parse_args()
    if args.command=="install-schedule":
        from .schedule import install
        install()
        return 0
    if args.command=="scheduled":
        from .schedule import scheduled
        result=scheduled(args.db)
        print(json.dumps(result,ensure_ascii=False))
        return int(result["state"]=="error")
    if args.command=="sync":
        result=sync(args.db,args.date or now().date(),args.days)
        print(json.dumps(result,ensure_ascii=False))
        return int(result["state"]=="error")
    init(args.db)
    with ReaderServer(args.db,args.port) as server:
        print(f"氪读：http://127.0.0.1:{server.server_port}/",flush=True)
        if not args.offline:
            with db(args.db) as c:
                last=c.execute("SELECT max(day) FROM runs WHERE state IN ('ok','absent')").fetchone()[0]
            gap=30 if not last else max(1,min(30,(now().date()-date.fromisoformat(last)).days+1))
            server.refresh(now().date(),gap)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
    return 0

if __name__=="__main__":
    sys.exit(main())
