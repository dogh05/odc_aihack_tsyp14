"""CX Pulse API (FastAPI) + the built React app, on one port.

Run on EC2:  cd backend && ~/.venvs/odc-hackathon/bin/uvicorn main:app --host 0.0.0.0 --port 8000
Open:        http://localhost:8000 (VS Code forwards the port to your laptop)
"""
import os

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from store import ROOT, Store

app = FastAPI(title="CX Pulse API")
st = Store()
_agent = None


@app.get("/api/meta")
def meta():
    return st.meta()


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
    history: list = []


@app.post("/api/agent")
def agent(r: AskReq):
    global _agent
    try:
        if _agent is None:
            from agent import Agent
            _agent = Agent(st)
        return _agent.ask(r.history, r.question)
    except Exception as e:  # e.g. no Bedrock access: the app keeps working
        return {"answer": f"Agent indisponible : {e}", "tools": []}


DIST = ROOT + "frontend/dist/"
if os.path.isdir(DIST):
    app.mount("/assets", StaticFiles(directory=DIST + "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST + path
        return FileResponse(f if path and os.path.isfile(f) else DIST + "index.html")
