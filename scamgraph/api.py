"""HTTP API and static web UI."""

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from scamgraph import __version__
from scamgraph.config import WEB_DIR
from scamgraph.pivot import PivotResult
from scamgraph.service import get_graph, get_pivoter

app = FastAPI(title="ScamGraph", version=__version__)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.get("/api/pivot", response_model=PivotResult)
def pivot(seed: str = Query(..., description="Domain, URL, UPI ID or phone number")):
    try:
        return get_pivoter().run(seed)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc.args[0])) from exc


@app.get("/api/indicators")
def search_indicators(q: str = "", limit: int = 20) -> list[dict]:
    q = q.lower().strip()
    hits = [i for i in get_graph().indicators.values() if q in i.value.lower()]
    return [{"id": i.id, "type": i.type.value, "value": i.value} for i in hits[:limit]]


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
