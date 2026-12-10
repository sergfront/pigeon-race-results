"""HTTP API. Contract from the brief: POST /events, GET /races/{race_id}/results."""
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

import db
from results import EventError, compute_results, diagnostics


@asynccontextmanager
async def lifespan(_app):
    db.init()
    yield


app = FastAPI(title="Pigeon club results", lifespan=lifespan)


@app.post("/events")
async def post_event(request: Request):
    try:
        ev = await request.json()
    except Exception:
        raise HTTPException(400, "body must be JSON")
    try:
        status = db.store(ev)
    except EventError as e:
        raise HTTPException(422, str(e))
    if status == "conflict":
        return JSONResponse({"status": "conflict",
                             "detail": "race already registered with different data"}, status_code=409)
    return {"status": status}


@app.get("/races/{race_id}/results")
def results(race_id: str):
    rows = compute_results(db.load_log(), race_id)
    if rows is None:
        raise HTTPException(404, "unknown race")
    return rows


@app.get("/races/{race_id}/diagnostics")
def race_diagnostics(race_id: str):
    """Not in the brief: what the judges need for disputes (pending clocks, unknown rings, suspicious timers)."""
    d = diagnostics(db.load_log(), race_id)
    if d is None:
        raise HTTPException(404, "unknown race")
    return d


@app.get("/races")
def races():
    return db.race_ids()


@app.get("/health")
def health():
    with db.connect(retries=1) as c:
        c.execute("SELECT 1")
    return {"ok": True}
