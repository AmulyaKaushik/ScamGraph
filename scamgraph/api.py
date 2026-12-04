"""HTTP API and static web UI."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from scamgraph import __version__
from scamgraph.config import WEB_DIR

app = FastAPI(title="ScamGraph", version=__version__)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
