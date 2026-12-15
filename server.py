from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlsplit
import argparse, base64, binascii, hmac, io, json, os, re, secrets, tempfile, uuid
from flask import Flask, abort, jsonify, render_template_string, request, send_file
from PIL import Image, UnidentifiedImageError

ROOT=Path(__file__).resolve().parent
PORT=59924
Image.MAX_IMAGE_PIXELS=12_000_000
ID=re.compile(r"^[0-9a-f]{32}$")

def configure(root=ROOT):
    root=Path(root)
    private=root/"local_data"
    private.mkdir(mode=0o700,parents=True,exist_ok=True)
    private.chmod(0o700)
    key=private/"key"
    if not key.exists():
        try:
            with os.fdopen(os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as f:f.write(secrets.token_urlsafe(32))
        except FileExistsError:pass
    token=key.read_text().strip()
    if len(token)<32:raise RuntimeError("Invalid local key")
    ext=root/"extension"
    ext.mkdir(exist_ok=True)
    cfg=ext/"config.js"
    cfg.write_text("const BRIDGE_URL="+json.dumps(f"http://127.0.0.1:{PORT}")+";\nconst BRIDGE_KEY="+json.dumps(token)+";\n",encoding="utf-8")
    cfg.chmod(0o600)
    return private,token

def valid_url(value):
    if not isinstance(value,str) or len(value)>2000:return False
    try:
        u=urlsplit(value)
        return bool(u.scheme in ("https","http") and u.hostname and not u.username and not u.password and not u.query and not u.fragment and u.hostname not in ("localhost","127.0.0.1","::1"))
    except ValueError:return False

def bounded(value,n):
    if not isinstance(value,str) or len(value)>n:raise ValueError("Invalid text field")
    return value

def clean_page(p):
    if not isinstance(p,dict) or not valid_url(p.get("url")):raise ValueError("Expected HTTP(S) page URL without query or fragment")
    result={"url":p["url"],"title":bounded(p.get("title"),400),"text":bounded(p.get("text"),60000)}
    if "headings" in p:
        h=p["headings"]
        if not isinstance(h,list) or len(h)>80:raise ValueError("Invalid headings")
        result["headings"]=[{"level":bounded(x["level"],3),"text":bounded(x["text"],300)} for x in h if isinstance(x,dict) and x.get("level") in ("H1","H2","H3","H4")]
    if "links" in p:
        links=p["links"]
        if not isinstance(links,list) or len(links)>200:raise ValueError("Invalid links")
        result["links"]=[{"url":x["url"],"text":bounded(x["text"],250)} for x in links if isinstance(x,dict) and valid_url(x.get("url"))]
    if "tables" in p:
        tables=p["tables"]
        if not isinstance(tables,list) or len(tables)>12:raise ValueError("Invalid tables")
        out=[]
        for t in tables:
            if not isinstance(t,list) or len(t)>80:raise ValueError("Invalid rows")
            table=[]
            for row in t:
                if not isinstance(row,list) or len(row)>20:raise ValueError("Invalid cells")
                table.append([bounded(c,300) for c in row])
            out.append(table)
        result["tables"]=out
    return result

def decode_shot(value):
    if value is None:return None
    if not isinstance(value,str) or len(value)>12_000_000 or not value.startswith("data:image/jpeg;base64,"):raise ValueError("Invalid screenshot")
    raw=base64.b64decode(value.split(",",1)[1],validate=True)
    with Image.open(io.BytesIO(raw)) as im:
        if im.format!="JPEG" or im.width<60 or im.height<60 or im.width*im.height>12_000_000:raise ValueError("Invalid screenshot dimensions")
        im.load()
        # Re-encode to discard any embedded metadata.
        out=io.BytesIO()
        im.convert("RGB").save(out,format="JPEG",quality=90)
        return out.getvalue()

def create_app(root=ROOT):
    private,key=configure(root)
    app=Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"]=18*1024*1024
    def allowed():
        return hmac.compare_digest(request.headers.get("Authorization",""),"Bearer "+key)
    def lookup(cid):
        if not ID.fullmatch(cid):abort(404)
        d=private/cid
        if not (d/"page.json").is_file():abort(404)
        return d
    def records():
        out=[]
        for d in private.iterdir():
            if not d.is_dir() or not ID.fullmatch(d.name):continue
            try:
                p=json.loads((d/"page.json").read_text())
                out.append({"id":d.name,"title":p["page"]["title"],"url":p["page"]["url"],"created_at":p["created_at"],"screenshot":(d/"screenshot.jpg").exists()})
            except (OSError,ValueError,KeyError):continue
        return sorted(out,key=lambda x:x["created_at"],reverse=True)
    @app.before_request
    def restrict():
        if request.host not in (f"127.0.0.1:{PORT}",f"localhost:{PORT}"):abort(403)
        if request.path.startswith("/api/") and not allowed():return jsonify(ok=False,error="Unauthorized"),401
    @app.after_request
    def headers(r):
        r.headers["Cache-Control"]="no-store"
        r.headers["X-Content-Type-Options"]="nosniff"
        r.headers["Referrer-Policy"]="no-referrer"
        r.headers["Content-Security-Policy"]="default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        return r
    @app.get("/")
    def dashboard():
        rows=records()
        # Only metadata on this dashboard. Full captures require the local API key.
        return render_template_string("""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Local Browser Bridge</title><style>*{box-sizing:border-box}body{background:#f3f5f4;color:#263c39;font:16px system-ui;margin:0}main{max-width:980px;padding:24px;margin:auto}header{background:#17383b;color:#fff;padding:30px;border-radius:20px}h1{font-size:38px;margin:6px 0}article{background:white;border:1px solid #dfe5e1;border-radius:12px;padding:16px;margin:12px 0;overflow-wrap:anywhere}small,p{line-height:1.55}small{color:#60746e}code{background:#e8eeeb;padding:3px}a{color:#175b61}</style><main><header><small style="color:#a8d7ce">LOCAL • USER APPROVED</small><h1>Browser Bridge</h1><p>Временная сессия и пакетный сбор данных</p></header><p>Сохранено: <b>{{rows|length}}</b>. Нажми значок расширения, выбери срок и начни сессию. Очередь: session_cli.py enqueue URL.</p><p>Для чтения полных данных и снимков используй <code>python3 bridge_cli.py list</code> и <code>python3 bridge_cli.py get ID</code>. Данные не покидают компьютер.</p>{% for x in rows %}<article><b>{{x.title}}</b><p>{{x.url}}</p><small>{{x.created_at}} · {{'со снимком' if x.screenshot else 'без снимка'}} · {{x.id}}</small></article>{% else %}<article>Пока нет сохранённых страниц.</article>{% endfor %}</main></html>""",rows=rows)
    @app.get("/health")
    def health():return jsonify(ok=True,service="local-browser-bridge",version=2)
    @app.get("/api/captures")
    def listing():return jsonify(records())
    @app.get("/api/captures/<cid>")
    def get_capture(cid):return jsonify(json.loads((lookup(cid)/"page.json").read_text()))
    @app.get("/api/captures/<cid>/screenshot")
    def get_screenshot(cid):
        path=lookup(cid)/"screenshot.jpg"
        if not path.is_file():abort(404)
        return send_file(path,mimetype="image/jpeg")
    @app.post("/api/captures")
    def capture():
        try:
            p=request.get_json()
            if not isinstance(p,dict):raise ValueError("Expected JSON object")
            page=clean_page(p.get("page"))
            shot=decode_shot(p.get("screenshot"))
            cid=uuid.uuid4().hex
            d=private/cid
            d.mkdir(mode=0o700)
            obj={"id":cid,"created_at":datetime.now(timezone.utc).isoformat(),"page":page,"screenshot":bool(shot)}
            if shot is not None:(d/"screenshot.jpg").write_bytes(shot)
            (d/"page.json").write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
            return jsonify(ok=True,id=cid,screenshot=bool(shot)),201
        except (ValueError,TypeError,KeyError,binascii.Error,OSError,UnidentifiedImageError,Image.DecompressionBombError) as e:
            return jsonify(ok=False,error=str(e)[:160]),400
    from session_api import install
    install(app,private,clean_page,decode_shot)
    return app

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--setup",action="store_true")
    args=parser.parse_args()
    if args.setup:
        configure()
        print("Local configuration created; load the extension directory in the browser.")
    else:
        create_app().run(host="127.0.0.1",port=PORT,debug=False)
