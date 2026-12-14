"""CX Pulse API (FastAPI) + the built React app, on one port.

Run on EC2:  cd backend && ~/.venvs/odc-hackathon/bin/uvicorn main:app --host 0.0.0.0 --port 8000
Open:        http://localhost:8000 (VS Code forwards the port to your laptop)
"""
import os
import subprocess

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import auth
import chats
from store import ROOT, Store

app = FastAPI(title="CX Pulse API")
st = Store()
_agent = None
auth.ensure_admin()
OPEN = {"/api/login", "/api/logout", "/api/me"}


@app.middleware("http")
async def require_login(request: Request, call_next):
    """Every /api/* route needs a valid session cookie (except login/logout/me)."""
    path = request.url.path
    if path.startswith("/api/") and path not in OPEN:
        info = auth.read_token(request.cookies.get(auth.COOKIE, ""))
        if not info:
            return JSONResponse({"error": "login required"}, status_code=401)
        request.state.user = info
    return await call_next(request)


class LoginReq(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(r: LoginReq, response: Response):
    info = auth.check(r.username.strip(), r.password)
    if not info:
        return JSONResponse({"error": "identifiant ou mot de passe incorrect"}, status_code=401)
    response.set_cookie(auth.COOKIE, auth.make_token(info), max_age=auth.TTL, httponly=True, samesite="strict")
    return info


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(request: Request):
    info = auth.read_token(request.cookies.get(auth.COOKIE, ""))
    return info or JSONResponse({"error": "login required"}, status_code=401)


try:
    VERSION = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                             cwd=ROOT).stdout.strip() or "?"
except Exception:
    VERSION = "?"


@app.get("/api/meta")
def meta():
    return {**st.meta(), "version": VERSION}


@app.get("/api/geo")
def geo():
    return JSONResponse(st.geo or {"type": "FeatureCollection", "features": []})


@app.get("/api/zones")
def zones(product: str = "all", segment: str = "all", usage: str = "all"):
    return st.zones(product, segment, usage)


@app.get("/api/zone/{gov}")
def zone(gov: str, product: str = "all", segment: str = "all", usage: str = "all"):
    return st.zone(gov, product, segment, usage)


@app.get("/api/site/{code}")
def site(code: str, product: str = "all", segment: str = "all"):
    return st.site(code, product, segment)


@app.get("/api/customer/{msisdn}")
def customer(msisdn: str):
    return st.customer(msisdn)


@app.get("/api/executive")
def executive(product: str = "all", segment: str = "all"):
    return st.executive(product, segment)


@app.get("/api/irritants")
def irritants(product: str = "all", segment: str = "all", gov: str | None = None):
    return st.irritants(product, segment, gov)


@app.get("/api/actions")
def actions(product: str = "all", segment: str = "all", gov: str | None = None):
    return st.actions(product, segment, gov)


class ExportReq(BaseModel):
    product: str = "all"
    segment: str = "all"
    gov: str | None = None
    site: str | None = None


@app.post("/api/export")
def export(r: ExportReq):
    return st.export(r.product, r.segment, r.gov, r.site)


class ActionReq(BaseModel):
    zone: str
    text: str


@app.post("/api/plan")
def add_action(r: ActionReq):
    return st.add_action(r.zone, r.text)


class AskReq(BaseModel):
    question: str
    chat_id: str | None = None


@app.get("/api/chats")
def chat_list(request: Request):
    return chats.list_chats(request.state.user["user"])


@app.post("/api/chats")
def chat_new(request: Request):
    return chats.new_chat(request.state.user["user"])


@app.get("/api/chats/{cid}")
def chat_get(cid: str, request: Request):
    return chats.get_chat(request.state.user["user"], cid) or JSONResponse({"error": "not found"}, status_code=404)


class RenameReq(BaseModel):
    title: str


@app.post("/api/chats/{cid}/rename")
def chat_rename(cid: str, r: RenameReq, request: Request):
    chats.rename_chat(request.state.user["user"], cid, r.title)
    return {"ok": True}


@app.delete("/api/chats/{cid}")
def chat_delete(cid: str, request: Request):
    chats.delete_chat(request.state.user["user"], cid)
    return {"ok": True}


@app.post("/api/agent")
def agent(r: AskReq, request: Request):
    """Answers a question inside a saved conversation (created if needed): history comes from the server."""
    global _agent
    user = request.state.user["user"]
    conv = chats.get_chat(user, r.chat_id) if r.chat_id else None
    if conv is None:
        conv = chats.new_chat(user)
    history = [{"role": m["role"], "text": m["text"]} for m in conv["messages"]]
    try:
        if _agent is None:
            from agent import Agent
            _agent = Agent(st)
        out = _agent.ask(history, r.question)
    except Exception as e:  # e.g. no Bedrock access: the app keeps working
        out = {"answer": f"Agent indisponible : {e}", "tools": [], "followups": []}
    conv = chats.append(user, conv["id"], {"role": "user", "text": r.question},
                        {"role": "assistant", "text": out["answer"], "tools": out.get("tools", []),
                         "followups": out.get("followups", [])})
    return {**out, "chat_id": conv["id"], "title": conv["title"]}


DIST = ROOT + "frontend/dist/"
if os.path.isdir(DIST):
    app.mount("/assets", StaticFiles(directory=DIST + "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST + path
        if path and os.path.isfile(f):
            return FileResponse(f)  # hashed assets: cacheable
        return FileResponse(DIST + "index.html", headers={"Cache-Control": "no-store"})  # always the latest app
