"""Local read-only task queue client. Start the session using the extension."""
import argparse,json,sys
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
ROOT=Path(__file__).resolve().parent
BASE="http://127.0.0.1:59924"
def call(path,body=None):
    key=(ROOT/"local_data"/"key").read_text().strip()
    req=Request(BASE+path,data=None if body is None else json.dumps(body).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    with urlopen(req,timeout=15) as r:return json.loads(r.read())
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    for name in ("status","jobs","stop"):sub.add_parser(name)
    p=sub.add_parser("enqueue");p.add_argument("urls",nargs="*");p.add_argument("--file",type=Path);p.add_argument("--scrolls",type=int,default=0);p.add_argument("--settle-ms",type=int,default=2000);p.add_argument("--no-screenshot",action="store_true")
    p=sub.add_parser("job");p.add_argument("id")
    a=parser.parse_args()
    if a.command=="enqueue":
        urls=a.urls+(a.file.read_text().splitlines() if a.file else [])
        urls=[u.strip() for u in urls if u.strip()]
        out=call("/api/session/enqueue",dict(urls=urls,scrolls=a.scrolls,settle_ms=a.settle_ms,screenshot=not a.no_screenshot))
    elif a.command=="stop":out=call("/api/session/stop",{})
    elif a.command=="job":out=call("/api/session/jobs/"+a.id)
    else:out=call("/api/session/"+a.command)
    print(json.dumps(out,ensure_ascii=False,indent=2))
if __name__=="__main__":
    try:main()
    except HTTPError as e:sys.exit(e.read().decode(errors="replace"))
    except (URLError,OSError,ValueError) as e:sys.exit(str(e))
