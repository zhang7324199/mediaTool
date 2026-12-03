"""Loopback-only reader with guarded, nonblocking manual refresh."""
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from secrets import compare_digest, token_urlsafe
import threading
from urllib.parse import parse_qs, urlsplit

from .archive import now, init, permissions
from .reader import render, url
from .service import sync


class ReaderServer(ThreadingHTTPServer):
    daemon_threads=True

    def __init__(self,path,port,*,demo=False,task=sync):
        init(path)
        self.path,self.demo,self.task=path,demo,task
        self.token=token_urlsafe(28)
        self.gate=threading.Lock()
        super().__init__(("127.0.0.1",port),Handler)

    def refresh(self,day,days=1):
        if self.demo or not self.gate.acquire(False): return False
        def worker():
            try: self.task(self.path,day,days)
            finally: self.gate.release()
        threading.Thread(target=worker,daemon=True).start()
        return True


class Handler(BaseHTTPRequestHandler):
    def reply(self,status,mime,body):
        data=body.encode("utf-8") if isinstance(body,str) else body
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        port=self.server.server_port
        hosts=(f"127.0.0.1:{port}",f"localhost:{port}")
        return self.headers.get("Host") in hosts

    def do_GET(self):
        if not self.allowed():return self.send_error(403)
        parsed=urlsplit(self.path)
        if parsed.path=="/status":
            return self.reply(200,"application/json",b'{"checking":true}' if self.server.gate.locked() else b'{"checking":false}')
        if parsed.path=="/reader.js":
            return self.reply(200,"text/javascript; charset=utf-8",Path(__file__).with_name("reader.js").read_bytes())
        if parsed.path=="/reader.css":
            return self.reply(200,"text/css; charset=utf-8",Path(__file__).with_name("reader.css").read_bytes())
        if parsed.path!="/":return self.send_error(404)
        try:
            args={k:v[0] for k,v in parse_qs(parsed.query,max_num_fields=8).items()}
            html=render(self.server.path,args,self.server.token,permissions(self.server.path),self.server.gate.locked(),self.server.demo)
        except ValueError: return self.send_error(400)
        self.reply(200,"text/html; charset=utf-8",html)

    def do_POST(self):
        if not self.allowed():return self.send_error(403)
        if self.path!="/refresh" or self.server.demo:return self.send_error(404)
        if self.headers.get("Origin") not in (None,"http://"+self.headers["Host"]):return self.send_error(403)
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=1024:return self.send_error(400)
            fields=parse_qs(self.rfile.read(length).decode(),max_num_fields=3)
            if not compare_digest(fields.get("token",[""])[0],self.server.token):return self.send_error(403)
            day=date.fromisoformat(fields["day"][0])
            if day>now().date():return self.send_error(400)
        except (ValueError,KeyError,TypeError):return self.send_error(400)
        self.server.refresh(day)
        self.send_response(303)
        self.send_header("Location",url(day=day.isoformat()))
        self.end_headers()
