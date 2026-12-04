"""Lazily built, process-wide evidence graph and campaign profiles."""

from functools import lru_cache

from scamgraph.business import BusinessChecker, KundliReport
from scamgraph.casefile import CaseBuilder, CaseFile
from scamgraph.cluster import CampaignProfile, Clusterer
from scamgraph.graph import EvidenceGraph
from scamgraph.loader import load_world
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
