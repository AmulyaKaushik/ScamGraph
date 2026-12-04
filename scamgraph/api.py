"""HTTP API and static web UI."""

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.staticfiles import StaticFiles

from pydantic import BaseModel

from scamgraph import __version__
from scamgraph.agent import InvestigationRun, Investigator
from scamgraph.business import KundliReport
from scamgraph.config import SAMPLES_DIR, WEB_DIR
from scamgraph.casefile import CaseFile
from scamgraph.casefile_pdf import render_pdf
from scamgraph.cluster import CampaignProfile
from scamgraph.pivot import PivotResult
from scamgraph.pivot import resolve_seed
from scamgraph.service import (
    build_case, campaign_of, check_business, get_campaign, get_campaigns, get_graph,
    get_pivoter,
)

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


@app.get("/api/campaigns", response_model=list[CampaignProfile])
def campaigns():
    return get_campaigns()


@app.get("/api/campaigns/{campaign_id}", response_model=CampaignProfile)
def campaign(campaign_id: str):
    profile = get_campaign(campaign_id)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"Unknown campaign: {campaign_id}")
    return profile


def _case(campaign_id: str) -> CaseFile:
    try:
        return build_case(campaign_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc.args[0])) from exc


@app.get("/api/case/{campaign_id}.json", response_model=CaseFile)
def case_json(campaign_id: str):
    return _case(campaign_id)


@app.get("/api/case/{campaign_id}.pdf")
def case_pdf(campaign_id: str):
    case = _case(campaign_id)
    return Response(render_pdf(case), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{case.case_id}.pdf"'})


@app.get("/api/case-for-seed")
def case_for_seed(seed: str) -> dict:
    """One click from any indicator: which campaign's case file covers it."""
    indicator = resolve_seed(get_graph(), seed)
    if indicator is None:
        raise HTTPException(status_code=404, detail=f"Unknown indicator: {seed}")
    cid = campaign_of(indicator)
    if cid is None:
        return {"seed": indicator, "campaign": None,
                "message": "This indicator is not part of any detected campaign."}
    return {"seed": indicator, "campaign": cid,
            "json": f"/api/case/{cid}.json", "pdf": f"/api/case/{cid}.pdf"}


class KundliRequest(BaseModel):
    text: str


@app.post("/api/kundli", response_model=KundliReport)
def kundli(request: KundliRequest):
    if not request.text.strip():
        raise HTTPException(status_code=422, detail="Enter a business name or paste a message.")
    return check_business(request.text)


@app.get("/api/kundli/samples")
def kundli_samples() -> list[dict]:
    import json
    return json.loads((SAMPLES_DIR / "business_messages.json").read_text(encoding="utf-8"))


class InvestigateRequest(BaseModel):
    seed: str


@app.post("/api/investigate", response_model=InvestigationRun)
def investigate(request: InvestigateRequest):
    if resolve_seed(get_graph(), request.seed) is None:
        raise HTTPException(status_code=404, detail=f"Unknown indicator: {request.seed}")
    return Investigator().run(request.seed)


@app.get("/api/indicators")
def search_indicators(q: str = "", limit: int = 20) -> list[dict]:
    q = q.lower().strip()
    hits = [i for i in get_graph().indicators.values() if q in i.value.lower()]
    return [{"id": i.id, "type": i.type.value, "value": i.value} for i in hits[:limit]]


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
