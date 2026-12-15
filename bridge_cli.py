"""Read the local Browser Bridge API without printing its key."""
import argparse, json, sys
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
ROOT=Path(__file__).resolve().parent
BASE="http://127.0.0.1:59924"
def get(path):
    key=(ROOT/"local_data"/"key").read_text().strip()
    with urlopen(Request(BASE+path,headers={"Authorization":"Bearer "+key}),timeout=10) as r:return r.read()
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("list")
    p=sub.add_parser("get");p.add_argument("id")
    p=sub.add_parser("screenshot");p.add_argument("id");p.add_argument("output",type=Path)
    args=parser.parse_args()
    if args.command=="list":raw=get("/api/captures")
    elif args.command=="get":raw=get("/api/captures/"+args.id)
    else:
        args.output.write_bytes(get("/api/captures/"+args.id+"/screenshot"))
        print(args.output);return
    print(json.dumps(json.loads(raw),ensure_ascii=False,indent=2))
if __name__=="__main__":
    try:main()
    except (HTTPError,URLError,OSError) as exc:sys.exit(str(exc))
