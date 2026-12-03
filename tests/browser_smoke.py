"""Optional Edge/Chrome layout test of the actual reader template using a disposable profile."""
import argparse
from pathlib import Path
from html import escape
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from mediatool.archive import run_sync
from mediatool.insights import analyze
from mediatool.reader import render
from test_archive import DAY,HTML,Pages


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("browser",type=Path)
    args=parser.parse_args()
    assets=Path(__file__).resolve().parents[1]/"mediatool"
    with TemporaryDirectory() as temp:
        root=Path(temp)
        path=root/"test.sqlite3"
        run_sync(path,DAY,pages=Pages(HTML.replace("公司甲获投资","央行开展隔夜逆回购操作")),analyze=analyze)
        for width,height in [(1280,840),(390,844)]:
            page=render(path,{"day":str(DAY)},"fixture",{})
            page=page.replace('href="/reader.css"','href="reader.css"').replace('src="/reader.js"','src="reader.js"')
            for f in ("reader.js","reader.css"): (root/f).write_bytes((assets/f).read_bytes())
            # Measure a text range: checking only the open attribute misses clipped answers.
            page=page.replace("</body>", """<output id="result"></output><script>
            window.addEventListener("load",async()=>{
              const step=()=>new Promise(r=>setTimeout(r,100));
              const tabs=document.querySelector("article").querySelectorAll("details.tab");
              const q=tabs[2].querySelector(".question"), ans=q.querySelector("p");
              function visible(el){const range=document.createRange();range.selectNodeContents(el);
                return range.getBoundingClientRect().height>0 && el.checkVisibility();}
              const checks=[!tabs[2].open,!q.open];
              tabs[2].querySelector("summary").click();await step();
              checks.push(tabs[2].open,visible(q.querySelector("summary")),!q.open);
              q.querySelector("summary").click();await step();
              checks.push(q.open,visible(ans));
              q.querySelector("summary").click();await step();
              checks.push(!q.open,tabs[2].open);
              tabs[0].querySelector("summary").click();await step();
              checks.push(!tabs[2].open,tabs[0].open,document.documentElement.scrollWidth<=innerWidth);
              checks.push(innerWidth===EXPECTED_WIDTH);
              parent.document.querySelector("#verdict").textContent=checks.every(Boolean)?"SMOKE_OK":"SMOKE_FAILED:"+checks+" width="+innerWidth;
            });
            </script></body>""")
            file=root/"reader.html"
            page=page.replace("EXPECTED_WIDTH",str(width))
            file.write_text(f'<html><meta charset="utf-8"><output id="verdict"></output><iframe style="width:{width}px;height:{height}px;border:0" srcdoc="{escape(page,quote=True)}"></iframe></html>',encoding="utf-8")
            result=subprocess.run([str(args.browser),"--headless","--disable-gpu","--disable-extensions",
                "--no-first-run",f"--user-data-dir={root/'profile'}",f"--window-size={width},{height}",
                "--virtual-time-budget=3000","--dump-dom",file.as_uri()],capture_output=True,timeout=35)
            output=result.stdout.decode("utf-8","replace")
            if '<output id="verdict">SMOKE_OK</output>' not in output:
                import re
                raise SystemExit(f"{width}px: "+str(re.findall(r'<output[^>]*>[^<]*',output))+" "+result.stderr.decode(errors="replace")[-350:])
            print(f"{width}px: four tabs fit; selected answer can be read and closed.")
if __name__=="__main__": main()
