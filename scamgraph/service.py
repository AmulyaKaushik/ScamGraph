"""Lazily built, process-wide evidence graph and campaign profiles."""

from functools import lru_cache

from scamgraph.business import BusinessChecker, KundliReport
from scamgraph.casefile import CaseBuilder, CaseFile
from scamgraph.cluster import CampaignProfile, Clusterer
from scamgraph.graph import EvidenceGraph
from scamgraph.loader import load_world
from scamgraph.models import Evidence, Indicator, Relation
from scamgraph.pivot import Pivoter


@lru_cache(maxsize=1)
def get_graph() -> EvidenceGraph:
    return EvidenceGraph(load_world())


def get_pivoter() -> Pivoter:
    return Pivoter(get_graph())


@lru_cache(maxsize=1)
def get_campaigns() -> list[CampaignProfile]:
    return Clusterer(get_graph()).campaigns()


def campaign_of(indicator_id: str) -> str | None:
    for campaign in get_campaigns():
        if indicator_id in campaign.members:
            return campaign.id
    return None


def get_campaign(campaign_id: str) -> CampaignProfile | None:
    return next((c for c in get_campaigns() if c.id == campaign_id), None)


def build_case(campaign_id: str) -> CaseFile:
    campaign = get_campaign(campaign_id)
    if campaign is None:
        raise KeyError(f"Unknown campaign: {campaign_id}")
    return CaseBuilder(get_graph()).build(campaign)


def check_business(text: str) -> KundliReport:
    graph = get_graph()
    return BusinessChecker(graph.world.registry, graph, campaign_of).check(text)


def campaign_graph(campaign_id: str) -> dict:
    """Nodes and evidence edges inside one campaign, for the graph explorer."""
    campaign = get_campaign(campaign_id)
    if campaign is None:
        raise KeyError(f"Unknown campaign: {campaign_id}")
    graph = get_graph()
    members = set(campaign.members)
    nodes = [{"id": m, "type": graph.indicators[m].type.value, "value": graph.indicators[m].value}
             for m in sorted(members)]
    edges = [{"id": ev.id, "source": ev.subject, "target": ev.object,
              "relation": ev.relation.value, "source_type": ev.source.value,
              "observed_at": str(ev.observed_at), "detail": ev.detail}
             for ev in graph.evidence.values()
             if ev.subject in members and ev.object in members and ev.relation is not Relation.MENTIONS]
    return {"campaign": campaign_id, "nodes": nodes, "edges": edges}


def ingest(indicators: list[Indicator], evidence: list[Evidence]) -> dict:
    """Add new records to the live graph and re-run clustering, without a rebuild."""
    graph = get_graph()
    clashes = [i.id for i in indicators if i.id in graph.indicators]
    clashes += [e.id for e in evidence if e.id in graph.evidence]
    if clashes:
        raise ValueError(f"IDs already exist: {', '.join(clashes[:5])}")
    known = set(graph.indicators) | {i.id for i in indicators}
    dangling = [e.id for e in evidence if e.subject not in known or e.object not in known]
    if dangling:
        raise ValueError(f"Evidence points to unknown indicators: {', '.join(dangling[:5])}")
    graph.ingest(indicators, evidence)
    get_campaigns.cache_clear()
    placed = {i.value: campaign_of(i.id) for i in indicators}
    return {"added_indicators": len(indicators), "added_evidence": len(evidence),
            "placed": placed, "campaigns": [{"id": c.id, "size": c.size} for c in get_campaigns()]}
