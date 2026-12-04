"""Part A: pivot from one seed indicator to everything connected to it.

1. Explore: best-path search from the seed. An edge's weight is the relation's
   strength times the specificity of the node we pivot through, so leaving a hub
   (shared hosting, a kit sold to many) costs a lot. Hubs are never pivoted
   through: shared infrastructure alone never links two things.
2. Combine: in discovery order, each indicator's confidence is a noisy-OR over
   its already-scored neighbours, so independent evidence adds up.
3. Hosting links only count when both domains were live at the same time.
Every link keeps its best path, and every step cites an evidence ID.
"""

import heapq
import re
import time

from pydantic import BaseModel, Field

from scamgraph.graph import RELATION_WEIGHT, TIME_BOUND, EvidenceGraph
from scamgraph.models import IndicatorType, Relation

MIN_CONFIDENCE = 0.20
MAX_HOPS = 6
EXPLORE_FLOOR = 0.05      # paths weaker than this are not explored at all
HUB_DISPLAY_CAP = 0.30

PHRASES = {  # (subject -> object, object -> subject)
    Relation.COLLECTS_TO: ("collects payments to", "receives payments from"),
    Relation.LISTS_CONTACT: ("lists contact number", "is listed on"),
    Relation.PHONE_LINKED_UPI: ("was reported with UPI ID", "was reported with phone"),
    Relation.EMBEDS_ANALYTICS: ("embeds tracking ID", "is embedded in"),
    Relation.SERVES_CERT: ("serves TLS certificate", "is served by"),
    Relation.USES_KIT: ("uses phishing kit", "is used by"),
    Relation.HOSTED_ON: ("is hosted on", "hosts"),
    Relation.USES_NAMESERVER: ("uses nameserver", "is nameserver for"),
    Relation.MENTIONS: ("mentions", "is mentioned on"),
}


class Step(BaseModel):
    source: str
    target: str
    relation: Relation
    evidence_id: str
    text: str


class Link(BaseModel):
    id: str
    type: IndicatorType
    value: str
    confidence: float
    level: str
    hops: int
    shared: bool = False           # shared infrastructure, not owned by the operation
    corroborations: int = 1        # independent connections into the result set
    reason: str
    path: list[Step]


class Rejection(BaseModel):
    id: str
    value: str
    kind: str                      # warning_mention | time_mismatch | shared_only
    reason: str
    evidence_id: str


class PivotResult(BaseModel):
    seed: str
    seed_value: str
    links: list[Link]
    rejected: list[Rejection]
    rejected_counts: dict[str, int] = Field(default_factory=dict)
    elapsed_ms: float


def level_for(confidence: float) -> str:
    if confidence >= 0.7:
        return "high"
    if confidence >= 0.4:
        return "medium"
    return "low"


# --- seed resolution ---------------------------------------------------------

def normalise(text: str) -> str:
    """Accept URLs, defanged links and loosely formatted phone numbers."""
    text = text.strip().lower()
    text = text.replace("hxxp", "http").replace("[.]", ".").replace("(.)", ".")
    text = re.sub(r"^[a-z]+://", "", text)
    text = re.sub(r"^www\.", "", text)
    return text.split("/")[0].strip()


def digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def resolve_seed(graph: EvidenceGraph, text: str) -> str | None:
    if text in graph.indicators:
        return text
    value = normalise(text)
    for ind in graph.indicators.values():
        if ind.value.lower() == value:
            return ind.id
    wanted = digits(text)
    if len(wanted) >= 10:
        for ind in graph.indicators.values():
            if ind.type is IndicatorType.PHONE and digits(ind.value).endswith(wanted[-10:]):
                return ind.id
    return None


# --- pivot -------------------------------------------------------------------

class Pivoter:
    def __init__(self, graph: EvidenceGraph):
        self.g = graph

    def step_text(self, source: str, target: str, evidence_id: str) -> str:
        ev = self.g.evidence[evidence_id]
        forward, backward = PHRASES[ev.relation]
        phrase = forward if ev.subject == source else backward
        return (f"{self.g.indicators[source].value} {phrase} "
                f"{self.g.indicators[target].value} [{evidence_id}]")

    def weight(self, source: str, relation: Relation) -> float:
        return RELATION_WEIGHT[relation] * self.g.specificity(source)

    def run(self, seed_text: str) -> PivotResult:
        started = time.perf_counter()
        seed = resolve_seed(self.g, seed_text)
        if seed is None:
            raise KeyError(f"Unknown indicator: {seed_text}")

        order, parent, hops, rejected = self._explore(seed)
        confidence = self._combine(seed, order, parent)

        links = [self._link(node, seed, confidence, parent, hops)
                 for node in order[1:] if confidence[node] >= MIN_CONFIDENCE]
        links.sort(key=lambda link: (-link.confidence, link.hops, link.value))
        kept = {link.id for link in links} | {seed}

        for node in order[1:]:
            if node in kept or node in rejected:
                continue
            via = parent[node][0]
            if self.g.is_hub(via):
                hub = self.g.indicators[via]
                rejected[node] = Rejection(
                    id=node, value=self.g.indicators[node].value, kind="shared_only",
                    reason=f"only link is shared {hub.type.value} {hub.value}, "
                           f"used by {self.g.degree(via)} others",
                    evidence_id=parent[node][1])
        for node in kept:
            rejected.pop(node, None)

        counts: dict[str, int] = {}
        for r in rejected.values():
            counts[r.kind] = counts.get(r.kind, 0) + 1

        return PivotResult(
            seed=seed, seed_value=self.g.indicators[seed].value, links=links,
            rejected=sorted(rejected.values(), key=lambda r: (r.kind, r.value)),
            rejected_counts=counts,
            elapsed_ms=round((time.perf_counter() - started) * 1000, 1),
        )

    def _explore(self, seed: str):
        """Best-path search. Returns nodes in discovery order with their best path."""
        best = {seed: 1.0}
        parent: dict[str, tuple[str, str]] = {}
        hops = {seed: 0}
        rejected: dict[str, Rejection] = {}
        order: list[str] = []
        heap = [(-1.0, seed)]

        def reject(node: str, kind: str, reason: str, evidence_id: str) -> None:
            if node not in rejected:
                rejected[node] = Rejection(id=node, value=self.g.indicators[node].value,
                                           kind=kind, reason=reason, evidence_id=evidence_id)

        while heap:
            neg, node = heapq.heappop(heap)
            if node in order:
                continue
            order.append(node)
            if hops[node] >= MAX_HOPS:
                continue
            through_hub = node != seed and self.g.is_hub(node)
            for other, ev in self.g.edges(node):
                if other in order:
                    continue
                if through_hub:
                    # Shared infrastructure alone never links two things.
                    if ev.relation is not Relation.MENTIONS:
                        hub = self.g.indicators[node]
                        reject(other, "shared_only",
                               f"only link is shared {hub.type.value} {hub.value}, "
                               f"used by {self.g.degree(node)} others", ev.id)
                    continue
                if ev.relation is Relation.MENTIONS:
                    reject(other, "warning_mention",
                           f"only names {self.g.indicators[node].value} in a warning; "
                           "mentioning is not using", ev.id)
                    continue
                if ev.relation in TIME_BOUND and not self._time_ok(node, other, parent):
                    came_from = self.g.indicators[parent[node][0]].value
                    reject(other, "time_mismatch",
                           f"used {self.g.indicators[node].value} at a different time "
                           f"than {came_from}", ev.id)
                    continue
                candidate = -neg * self.weight(node, ev.relation)
                if candidate >= EXPLORE_FLOOR and candidate > best.get(other, 0.0):
                    best[other] = candidate
                    parent[other] = (node, ev.id)
                    hops[other] = hops[node] + 1
                    heapq.heappush(heap, (-candidate, other))
        return order, parent, hops, rejected

    def _combine(self, seed: str, order: list[str], parent) -> dict[str, float]:
        """Noisy-OR over every earlier-discovered neighbour.

        Independent operator-specific evidence adds up. Hubs pass nothing on
        (except when the analyst starts from one), so weak shared links cannot
        snowball into a merged campaign.
        """
        confidence = {seed: 1.0}
        for node in order[1:]:
            miss = 1.0
            for other, ev in self.g.edges(node):
                if other not in confidence or ev.relation is Relation.MENTIONS:
                    continue
                if other != seed and self.g.is_hub(other):
                    continue
                if ev.relation in TIME_BOUND and not self._time_ok(other, node, parent):
                    continue
                miss *= 1.0 - confidence[other] * self.weight(other, ev.relation)
            confidence[node] = min(0.99, 1.0 - miss)
        return confidence

    def _link(self, node, seed, confidence, parent, hops) -> Link:
        path, cursor = [], node
        while cursor != seed:
            prev, ev_id = parent[cursor]
            path.append(Step(source=prev, target=cursor,
                             relation=self.g.evidence[ev_id].relation,
                             evidence_id=ev_id, text=self.step_text(prev, cursor, ev_id)))
            cursor = prev
        path.reverse()

        support = sum(1 for other, ev in self.g.edges(node)
                      if other in confidence and other != node
                      and confidence[other] * self.weight(other, ev.relation) >= MIN_CONFIDENCE)
        value = confidence[node]
        shared = self.g.is_hub(node)
        if shared:
            value = min(value, HUB_DISPLAY_CAP)
        reason = path[-1].text
        if len(path) > 1:
            route = " -> ".join(self.g.indicators[step.source].value for step in path[1:])
            reason += f" (reached via {route})"
        if support > 1:
            reason += f"; backed by {support} independent connections"
        if shared:
            reason = (f"Shared infrastructure used by {self.g.degree(node)} others; "
                      f"not attributed to this operation. {reason}")
        ind = self.g.indicators[node]
        return Link(id=node, type=ind.type, value=ind.value, confidence=round(value, 2),
                    level="shared" if shared else level_for(value), hops=hops[node],
                    shared=shared, corroborations=max(1, support), reason=reason, path=path)

    def _time_ok(self, source: str, target: str, parent) -> bool:
        """Crossing shared infrastructure only counts if both domains were live together."""
        if self.g.indicators[source].type is IndicatorType.DOMAIN:
            return True
        came_from = parent.get(source, (None,))[0]
        return came_from is None or self.g.overlaps(came_from, target)
