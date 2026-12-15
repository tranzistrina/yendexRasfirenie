"""Time-limited, read-only browser task queue. No arbitrary code execution."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
import json, re, threading, time, uuid
from flask import request, jsonify

DURATIONS={5,15,30,60}
MAX_JOBS=500
LEASE_SECONDS=100
def public_url(v):
    if not isinstance(v,str) or len(v)>3000:return False
    try:
        u=urlsplit(v);h=(u.hostname or "").lower().rstrip(".")
        return (u.scheme in ("http","https") and bool(h) and "." in h and not u.username and not u.password and not h.endswith((".local",".localhost",".internal")) and not re.fullmatch(r"\d+(?:\.\d+){3}",h) and ":" not in h)
    except ValueError:return False

def install(app,private,clean_page,decode_shot):
    lock=threading.RLock()
    session=None
    jobs={}
    def now():return time.time()
    def expire():
        nonlocal session
        if session and session["active"] and now()>=session["expires"]:
            session["active"]=False
            session["reason"]="expired"
            for j in jobs.values():
                if j["status"] in ("queued","leased"):j.update(status="cancelled",error="session expired")
    def active(sid=None):
        expire()
        return bool(session and session["active"] and (sid is None or sid==session["id"]))
    def body():
        p=request.get_json(silent=True)
        return p if isinstance(p,dict) else {}
    def invalid(message,status=400):return jsonify(ok=False,error=message),status
    def brief():
        expire()
        if not session:return dict(ok=True,active=False,counts={})
        return dict(ok=True,id=session["id"],active=session["active"],expires_at_ms=int(session["expires"]*1000),reason=session.get("reason"),counts=dict(Counter(j["status"] for j in jobs.values())))
    def close(reason):
        if session:session.update(active=False,reason=reason)
        for j in jobs.values():
            if j["status"] in ("queued","leased"):j.update(status="cancelled",error=reason)
    def exposed(j):
        return {k:v for k,v in j.items() if k not in ("lease","lease_until")}
    @app.get("/api/session/status")
    def session_status():
        with lock:return jsonify(brief())
    @app.post("/api/session/start")
    def session_start():
        nonlocal session,jobs
        minutes=body().get("minutes")
        if type(minutes) is not int or minutes not in DURATIONS:return invalid("Duration must be 5, 15, 30 or 60 minutes")
        with lock:
            if active():return invalid("A session is already running",409)
            session=dict(id=uuid.uuid4().hex,active=True,expires=now()+minutes*60,reason=None)
            jobs={}
            return jsonify(brief())
    @app.post("/api/session/stop")
    def session_stop():
        with lock:
            sid=body().get("id")
            if sid and session and sid!=session["id"]:return invalid("Wrong session",409)
            close("stopped")
            return jsonify(brief())
    @app.post("/api/session/enqueue")
    def session_enqueue():
        p=body();urls=p.get("urls");scrolls=p.get("scrolls",0);settle=p.get("settle_ms",2000);shot=p.get("screenshot",True)
        if not isinstance(urls,list) or not 1<=len(urls)<=100 or not all(public_url(u) for u in urls):return invalid("Provide 1–100 valid public HTTP(S) URLs")
        if type(scrolls) is not int or not 0<=scrolls<=6 or type(settle) is not int or not 800<=settle<=8000 or type(shot) is not bool:return invalid("Invalid capture options")
        with lock:
            if not active():return invalid("Start the session from the extension first",409)
            if len(jobs)+len(urls)>MAX_JOBS:return invalid("Session job limit reached")
            ids=[]
            for u in urls:
                jid=uuid.uuid4().hex
                jobs[jid]=dict(id=jid,url=u,status="queued",scrolls=scrolls,settle_ms=settle,screenshot=shot,attempts=0)
                ids.append(jid)
            return jsonify(ok=True,job_ids=ids)
    @app.get("/api/session/jobs")
    def session_jobs():
        with lock:
            expire()
            return jsonify(ok=True,jobs=[exposed(j) for j in jobs.values()])
    @app.get("/api/session/jobs/<jid>")
    def session_job(jid):
        with lock:
            expire()
            if jid not in jobs:return invalid("Job not found",404)
            return jsonify(ok=True,job=exposed(jobs[jid]))
    @app.post("/api/session/claim")
    def session_claim():
        with lock:
            if not isinstance(body().get("id"),str) or not active(body().get("id")):return invalid("Session inactive",409)
            for j in jobs.values():
                if j["status"]=="leased" and j["lease_until"]<=now():
                    j.update(status="queued" if j["attempts"]<2 else "failed",error="lease expired")
            # At most one outstanding browser navigation at a time.
            if any(j["status"]=="leased" for j in jobs.values()):return jsonify(ok=True,job=None)
            j=next((x for x in jobs.values() if x["status"]=="queued"),None)
            if j is None:return jsonify(ok=True,job=None)
            j.update(status="leased",lease=uuid.uuid4().hex,lease_until=now()+LEASE_SECONDS,attempts=j["attempts"]+1)
            return jsonify(ok=True,job={k:j[k] for k in ("id","url","scrolls","settle_ms","screenshot","lease")})
    @app.post("/api/session/result")
    def session_result():
        p=body()
        with lock:
            if not isinstance(p.get("id"),str) or not active(p.get("id")):return invalid("Session inactive",409)
            j=jobs.get(p.get("job_id"))
            if not j or j["status"]!="leased" or j.get("lease")!=p.get("lease") or j["lease_until"]<=now():return invalid("Job lease invalid",409)
            if "error" in p:
                j.update(status="failed",error=str(p["error"])[:400]);return jsonify(ok=True)
            try:
                raw=p.get("page");page=clean_page(raw)
                if not public_url(page["url"]):raise ValueError("Invalid landing URL")
                # Only small allowlisted schema and visible widget fields.
                for field,fields,limit in (("products",{"name":350,"sku":100,"price":40,"currency":12,"availability":120,"rating":12,"reviews":20},10),("evidence",{"widget":80,"text":700},12)):
                    arr=raw.get(field,[])
                    if not isinstance(arr,list) or len(arr)>limit:raise ValueError("Invalid "+field)
                    page[field]=[{k:str(v[k])[:n] for k,n in fields.items() if isinstance(v.get(k),str)} for v in arr if isinstance(v,dict)]
                shot=decode_shot(p.get("screenshot")) if j["screenshot"] else None
                if not active(p.get("id")):return invalid("Session expired",409)
                cid=uuid.uuid4().hex;d=private/cid;d.mkdir(mode=0o700)
                if shot:(d/"screenshot.jpg").write_bytes(shot)
                record=dict(id=cid,created_at=datetime.now(timezone.utc).isoformat(),page=page,screenshot=bool(shot),session_id=session["id"],job_id=j["id"],requested_url=j["url"],screenshot_error=str(p.get("screenshot_error",""))[:300])
                (d/"page.json").write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding="utf-8")
                j.update(status="done",capture_id=cid,landing_url=page["url"],title=page["title"],has_screenshot=bool(shot),screenshot_error=record["screenshot_error"])
                j.pop("error",None)
                return jsonify(ok=True,capture_id=cid)
            except Exception as e:
                j.update(status="failed",error=str(e)[:250])
                return invalid("Invalid capture: "+str(e)[:150])
