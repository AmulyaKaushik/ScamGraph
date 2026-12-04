"""Evidence graph: indicators are nodes, every Evidence record is an edge."""

import math
from functools import cached_property

import networkx as nx

from scamgraph.models import Evidence, Indicator, IndicatorType, Relation, World

# How strongly one shared observation suggests "same operation".
# Payment and contact details are operator-specific; hosting is not.
RELATION_WEIGHT = {
    Relation.COLLECTS_TO: 0.90,
    Relation.EMBEDS_ANALYTICS: 0.90,
    Relation.PHONE_LINKED_UPI: 0.85,
    Relation.LISTS_CONTACT: 0.85,
    Relation.SERVES_CERT: 0.85,
    Relation.USES_KIT: 0.55,
    Relation.HOSTED_ON: 0.50,
    Relation.USES_NAMESERVER: 0.40,
    Relation.MENTIONS: 0.0,          # naming something is not using it
}

# Relations that only make sense if both sides were active at the same time.
TIME_BOUND = {Relation.HOSTED_ON, Relation.USES_NAMESERVER}

HUB_SCALE = 8   # an indicator shared by more domains than this starts losing weight


class EvidenceGraph:
    def __init__(self, world: World):
        self.world = world
        self.indicators: dict[str, Indicator] = {}
        self.evidence: dict[str, Evidence] = {}
        self.pages = {p.domain: p for p in world.pages}
        self.graph = nx.MultiGraph()
        self.ingest(world.indicators, world.evidence)

    def ingest(self, indicators: list[Indicator], evidence: list[Evidence]) -> None:
        """Add new records without rebuilding."""
        for ind in indicators:
            self.indicators[ind.id] = ind
            self.graph.add_node(ind.id)
        for ev in evidence:
            self.evidence[ev.id] = ev
            self.graph.add_edge(ev.subject, ev.object, key=ev.id, relation=ev.relation)
        self.__dict__.pop("_degree_cache", None)

    @cached_property
    def _degree_cache(self) -> dict[str, int]:
        return {node: len(set(self.graph.neighbors(node))) for node in self.graph.nodes}

    def degree(self, node: str) -> int:
        return self._degree_cache.get(node, 0)

    def specificity(self, node: str) -> float:
        """1.0 for rare indicators, shrinking as more domains share it."""
        if self.indicators[node].type is IndicatorType.DOMAIN:
            return 1.0
        ratio = self.degree(node) / HUB_SCALE
        return 1.0 if ratio <= 1 else 1.0 / (1.0 + math.log2(ratio))

    def is_hub(self, node: str) -> bool:
        return self.specificity(node) < 0.5

    def edges(self, node: str):
        """Yield (neighbour, evidence) pairs for a node."""
        for _, other, key in self.graph.edges(node, keys=True):
            yield other, self.evidence[key]

    def overlaps(self, a: str, b: str) -> bool:
        ia, ib = self.indicators[a], self.indicators[b]
        return ia.first_seen <= ib.last_seen and ib.first_seen <= ia.last_seen
