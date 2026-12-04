"""Part C: one-click case file (JSON + PDF) for a campaign.

Page one is written for a non-technical reader: what happened, how big it is,
and the three most important actions. Everything after that is backed by
evidence IDs. The file maps infrastructure only and never names, locates or
profiles a person. Links are defanged so the PDF can be shared safely.
"""

from collections import Counter, defaultdict
from datetime import date

from pydantic import BaseModel

from scamgraph.cluster import CampaignProfile
from scamgraph.graph import RELATION_WEIGHT, EvidenceGraph
from scamgraph.models import EvidenceSource, IndicatorType, Relation
from scamgraph.pivot import Pivoter

ROLE = {
    IndicatorType.DOMAIN: "Scam website",
    IndicatorType.UPI: "Collection account (UPI)",
    IndicatorType.PHONE: "Contact number used on scam pages / in calls",
    IndicatorType.IP: "Hosting server",
    IndicatorType.NAMESERVER: "DNS provider",
    IndicatorType.CERT: "TLS certificate",
    IndicatorType.ANALYTICS: "Tracking ID (shared by the operator's sites)",
    IndicatorType.KIT: "Phishing kit fingerprint",
}

LINK_PHRASES = {
    Relation.EMBEDS_ANALYTICS: "the same tracking ID",
    Relation.SERVES_CERT: "shared TLS certificates",
    Relation.COLLECTS_TO: "the same UPI collection accounts",
    Relation.LISTS_CONTACT: "the same contact numbers",
    Relation.PHONE_LINKED_UPI: "victim reports linking phones to UPI IDs",
    Relation.USES_NAMESERVER: "dedicated nameservers",
    Relation.HOSTED_ON: "dedicated hosting servers",
    Relation.USES_KIT: "the same phishing kit",
}


def defang(value: str) -> str:
    return value.replace("http", "hxxp").replace(".", "[.]") if "." in value else value


class CaseIndicator(BaseModel):
    type: str
    value: str
    value_defanged: str
    role: str
    first_seen: date
    last_seen: date
    evidence_ids: list[str]


class TimelineEvent(BaseModel):
    date: date
    event: str
    evidence_ids: list[str]


class Action(BaseModel):
    party: str
    action: str
    indicators: list[str]
    priority: int            # 1 = do first


class TakedownDraft(BaseModel):
    to: str
    subject: str
    body: str


class EvidenceRow(BaseModel):
    id: str
    source: str
    relation: str
    subject: str
    object: str
    observed_at: date
    detail: str


class CaseFile(BaseModel):
    case_id: str
    generated_on: date
    title: str
    assessment: str
    summary: str
    key_facts: dict[str, str]
    top_actions: list[str]
    indicators: list[CaseIndicator]
    timeline: list[TimelineEvent]
    actions: list[Action]
    takedown_drafts: list[TakedownDraft]
    not_included: dict[str, int]
    not_included_examples: list[str]
    flagged_pages: list[str]
    limitations: list[str]
    evidence: list[EvidenceRow]


class CaseBuilder:
    def __init__(self, graph: EvidenceGraph):
        self.g = graph

    def build(self, campaign: CampaignProfile, generated_on: date | None = None) -> CaseFile:
        members = set(campaign.members)
        internal = [ev for ev in self.g.evidence.values()
                    if ev.subject in members and ev.object in members]
        by_indicator = defaultdict(list)
        for ev in internal:
            by_indicator[ev.subject].append(ev.id)
            by_indicator[ev.object].append(ev.id)

        indicators = self._indicators(members, by_indicator)
        timeline = self._timeline(campaign, internal)
        actions = self._actions(campaign)
        not_included, examples = self._exclusions(campaign)
        n_domains, n_upi, n_phone = (len(campaign.domains), len(campaign.upi_ids),
                                     len(campaign.phones))

        ties = Counter(ev.relation for ev in internal
                       if RELATION_WEIGHT[ev.relation] >= 0.8)
        phrases = [LINK_PHRASES[r] for r, _ in ties.most_common(3)]
        tie_text = ", ".join(phrases[:-1]) + f" and {phrases[-1]}" if len(phrases) > 1 else phrases[0]
        summary = (
            f"Between {campaign.active_from:%d %b %Y} and {campaign.active_to:%d %b %Y}, "
            f"an operation ran {n_domains} look-alike websites for a "
            f"\"{campaign.scam_type}\" scam. Victims were asked to pay into {n_upi} UPI IDs "
            f"and were contacted from {n_phone} phone numbers. {campaign.victim_reports} "
            f"victim reports tie these numbers to these accounts. The websites are linked to "
            f"each other through {tie_text}, so they are very likely run by one operation. "
            f"Shared hosting used by unrelated sites was deliberately left out."
        )
        return CaseFile(
            case_id=f"SG-{campaign.id}-{campaign.active_from:%Y%m}",
            generated_on=generated_on or date.today(),
            title=f"{campaign.scam_type}: coordinated scam infrastructure",
            assessment="Likely coordinated operation (infrastructure evidence; not a finding of guilt)",
            summary=summary,
            key_facts={
                "Scam type": campaign.scam_type,
                "Active": f"{campaign.active_from:%d %b %Y} to {campaign.active_to:%d %b %Y}",
                "Scam websites": str(n_domains),
                "UPI collection accounts": str(n_upi),
                "Phone numbers": str(n_phone),
                "Victim reports": str(campaign.victim_reports),
                "Indicators in this case": str(campaign.size),
            },
            top_actions=[a.action for a in sorted(actions, key=lambda a: a.priority)[:3]],
            indicators=indicators, timeline=timeline, actions=actions,
            takedown_drafts=self._takedowns(campaign, by_indicator),
            not_included=not_included, not_included_examples=examples,
            flagged_pages=campaign.flagged_pages,
            limitations=[
                "All data is from a synthetic test world; no real people, numbers or sites.",
                "Links show shared infrastructure and payment details, not who runs them.",
                "Confidence reflects how specific the shared evidence is. Verify each "
                "indicator with the provider before acting.",
                "Page text is treated as data. Instructions found on scam pages were ignored.",
            ],
            evidence=[EvidenceRow(id=ev.id, source=ev.source.value, relation=ev.relation.value,
                                  subject=self.g.indicators[ev.subject].value,
                                  object=self.g.indicators[ev.object].value,
                                  observed_at=ev.observed_at, detail=ev.detail)
                      for ev in sorted(internal, key=lambda e: e.id)],
        )

    # --- sections ------------------------------------------------------------

    def _indicators(self, members, by_indicator) -> list[CaseIndicator]:
        order = [IndicatorType.UPI, IndicatorType.PHONE, IndicatorType.DOMAIN, IndicatorType.IP,
                 IndicatorType.NAMESERVER, IndicatorType.ANALYTICS, IndicatorType.KIT,
                 IndicatorType.CERT]
        inds = sorted((self.g.indicators[m] for m in members),
                      key=lambda i: (order.index(i.type), i.value))
        return [CaseIndicator(type=i.type.value, value=i.value, value_defanged=defang(i.value)
                              if i.type in (IndicatorType.DOMAIN, IndicatorType.NAMESERVER)
                              else i.value,
                              role=ROLE[i.type], first_seen=i.first_seen, last_seen=i.last_seen,
                              evidence_ids=sorted(set(by_indicator[i.id]))[:4])
                for i in inds]

    def _timeline(self, campaign, internal) -> list[TimelineEvent]:
        events = []
        domains = sorted((self.g.indicators[f"domain:{d}"] for d in campaign.domains),
                         key=lambda i: i.first_seen)
        first = domains[0]
        events.append(TimelineEvent(date=first.first_seen,
                                    event=f"First scam website seen: {defang(first.value)}",
                                    evidence_ids=[]))
        by_month = defaultdict(list)
        for ev in internal:
            by_month[(ev.observed_at.year, ev.observed_at.month, ev.source)].append(ev)
        labels = {EvidenceSource.REPORT: "victim report(s) linking a phone to a UPI ID",
                  EvidenceSource.PAYMENT: "payment page(s) captured collecting to UPI IDs"}
        for (year, month, source), evs in sorted(by_month.items(), key=lambda kv: kv[0][:2]):
            if source not in labels:
                continue
            evs.sort(key=lambda e: e.observed_at)
            events.append(TimelineEvent(date=evs[0].observed_at,
                                        event=f"{len(evs)} {labels[source]} ({date(year, month, 1):%b %Y})",
                                        evidence_ids=[e.id for e in evs[:5]]))
        last = max(domains, key=lambda i: i.last_seen)
        events.append(TimelineEvent(date=last.last_seen,
                                    event=f"Last activity seen: {defang(last.value)}",
                                    evidence_ids=[]))
        return sorted(events, key=lambda e: e.date)

    def _actions(self, campaign) -> list[Action]:
        psps = sorted({u.split("@")[1] for u in campaign.upi_ids})
        dns = [v for v in campaign.key_infrastructure if v.startswith("ns")]
        return [
            Action(party="Cyber police / 1930 helpline", priority=1,
                   action=f"Ask the payment providers ({', '.join(psps)}) to place a debit freeze "
                          f"on the {len(campaign.upi_ids)} UPI IDs and preserve their records.",
                   indicators=campaign.upi_ids),
            Action(party="Domain registrars and hosting providers", priority=2,
                   action=f"Request suspension of the {len(campaign.domains)} scam websites "
                          f"(draft emails included).",
                   indicators=campaign.domains),
            Action(party="Telecom operators (via Chakshu / Sanchar Saathi)", priority=3,
                   action=f"Report the {len(campaign.phones)} phone numbers used to contact "
                          f"victims for verification and blocking.",
                   indicators=campaign.phones),
            Action(party="DNS provider", priority=4,
                   action="Ask the DNS provider to stop serving the operator's zones.",
                   indicators=dns),
            Action(party="Public awareness teams", priority=5,
                   action=f"Warn the public about \"{campaign.scam_type}\" messages, using "
                          f"defanged examples from this file.",
                   indicators=campaign.domains[:3]),
        ]

    def _takedowns(self, campaign, by_indicator) -> list[TakedownDraft]:
        drafts = []
        by_psp = defaultdict(list)
        for upi in campaign.upi_ids:
            by_psp[upi.split("@")[1]].append(upi)
        for psp, upis in sorted(by_psp.items()):
            refs = sorted({e for u in upis for e in by_indicator[f"upi:{u}"]})[:6]
            drafts.append(TakedownDraft(
                to=f"abuse@{psp}.example",
                subject=f"[{campaign.scam_type}] Request to freeze and review {len(upis)} UPI IDs",
                body=(
                    "Hello,\n\nThe following UPI IDs were captured on scam payment pages and/or "
                    "named in victim reports as part of a coordinated "
                    f"\"{campaign.scam_type}\" scam:\n\n"
                    + "\n".join(f"  - {u}" for u in upis)
                    + f"\n\nEvidence references: {', '.join(refs)}.\n\nWe request that you review "
                    "these accounts, apply your fraud controls, and preserve transaction records "
                    "for law enforcement. Please treat this as an unverified report until "
                    "you confirm it on your side.\n\nThank you."
                ),
            ))
        dns = sorted(v for v in campaign.key_infrastructure if v.startswith("ns"))
        if dns:
            provider = dns[0].split(".", 1)[1]
            refs = sorted({e for d in campaign.domains for e in by_indicator[f"domain:{d}"]})[:6]
            drafts.append(TakedownDraft(
                to=f"abuse@{provider}",
                subject=f"[{campaign.scam_type}] {len(campaign.domains)} phishing domains on your service",
                body=(
                    "Hello,\n\nThe domains below impersonate official services and collect "
                    "payments from victims. They share a tracking ID, certificates and payment "
                    "accounts, which indicates a single operation:\n\n"
                    + "\n".join(f"  - {defang(d)}" for d in campaign.domains)
                    + f"\n\nEvidence references: {', '.join(refs)}.\n\nPlease review and suspend "
                    "them under your abuse policy, and preserve logs.\n\nThank you."
                ),
            ))
        return drafts

    def _exclusions(self, campaign) -> tuple[dict[str, int], list[str]]:
        """What a pivot from this campaign touched but deliberately did not include."""
        pivoter = Pivoter(self.g)
        seen: dict[str, set[str]] = defaultdict(set)
        examples = {}
        for domain in campaign.domains[:5]:
            for rej in pivoter.run(f"domain:{domain}").rejected:
                if rej.id in campaign.members:
                    continue
                seen[rej.kind].add(rej.id)
                examples.setdefault(rej.kind, f"{defang(rej.value)}: {rej.reason}")
        counts = {kind: len(ids) for kind, ids in seen.items()}
        labels = {"shared_only": "Sites only sharing a busy hosting server or kit",
                  "time_mismatch": "Sites using the same server at a different time",
                  "warning_mention": "Awareness pages that only mention a number as a warning"}
        return ({labels.get(k, k): v for k, v in counts.items()},
                [defang_line for _, defang_line in sorted(examples.items())])
