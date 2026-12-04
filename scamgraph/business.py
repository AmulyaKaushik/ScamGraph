"""Part D: Business Kundli. Verify a business name or a pasted message.

Every field is Found, Not found or Not checked, and cites the record it came
from. Registration numbers are only ever quoted from a record or from the
message itself (labelled "claimed"); nothing is invented. Verdicts are honest
labels ("Likely impersonation", "Unverified"), never "fraud".
"""

import re
from difflib import SequenceMatcher

from pydantic import BaseModel

from scamgraph.graph import EvidenceGraph
from scamgraph.models import IndicatorType, Registry, Verdict

FOUND, NOT_FOUND, NOT_CHECKED = "Found", "Not found", "Not checked"

LEGAL_SUFFIXES = r"\b(pvt|private|ltd|limited|llp|inc|co)\b\.?"
REGULATORS = {"SEBI": r"\bsebi\b", "RBI": r"\brbi\b", "IRDAI": r"\birdai?\b"}
REG_NUMBER = re.compile(r"\b(?:SEBI|RBI|IRDAI)/[A-Z]+/[A-Z]+/\d{3,6}\b", re.I)
DOMAIN = re.compile(r"\b[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.example\b", re.I)
PHONE = re.compile(r"\+?91[\s-]?\d{5}[\s-]?\d{5}")
UPI = re.compile(r"\b[\w.]+@[a-z]+\b(?!\.)", re.I)
RISKY = {
    "promises guaranteed or very high returns":
        r"guarantee|sure-shot|double your money|\d{2,3}\s*% (returns|weekly|monthly)|% weekly",
    "asks for an upfront fee": r"processing fee|membership fee|verification fee|pay .*fee",
    "pushes urgency or threats": r"expires today|will be blocked|within 24 hours",
    "moves the conversation to private groups or apps": r"whatsapp group|vip group|download our app",
    "claims to skip normal checks": r"no cibil|no documents",
}


class Finding(BaseModel):
    field: str
    status: str            # Found | Not found | Not checked
    detail: str
    source: str = ""       # record or evidence the detail comes from
    effect: int = 0        # contribution to the trust score


class KundliReport(BaseModel):
    query: str
    matched_name: str | None
    similar_names: list[str]
    claims: list[str]
    findings: list[Finding]
    trust_score: int
    verdict: Verdict
    explanation: str


def normalise_name(name: str) -> str:
    name = re.sub(LEGAL_SUFFIXES, " ", name.lower())
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", name).split())


def digits(text: str) -> str:
    return re.sub(r"\D", "", text)[-10:]


class BusinessChecker:
    def __init__(self, registry: Registry, graph: EvidenceGraph | None = None,
                 campaign_lookup=None):
        self.r = registry
        self.graph = graph
        self.campaign_of = campaign_lookup or (lambda _id: None)
        names = {c.name for c in registry.companies} | {g.legal_name for g in registry.gst}
        self.names = {normalise_name(n): n for n in names}

    # --- extraction ----------------------------------------------------------

    def match_name(self, text: str) -> tuple[str | None, list[str]]:
        """Longest registered name contained in the text, plus look-alikes."""
        norm = normalise_name(text)
        contained = [n for n in self.names if re.search(rf"\b{re.escape(n)}\b", norm)]
        match = self.names[max(contained, key=len)] if contained else None
        head = normalise_name(re.split(r"[-,:(|!]", text, maxsplit=1)[0])
        similar = sorted(
            real for n, real in self.names.items()
            if real != match and (SequenceMatcher(None, n, head).ratio() >= 0.75
                                  or (match and n.split()[:2] == normalise_name(match).split()[:2])))
        return match, similar

    @staticmethod
    def claims(text: str) -> dict:
        lower = text.lower()
        return {
            "regulators": [r for r, pat in REGULATORS.items() if re.search(pat, lower)],
            "reg_numbers": [m.upper() for m in REG_NUMBER.findall(text)],
            "domains": sorted({d.lower() for d in DOMAIN.findall(text)}),
            "phones": sorted({digits(p) for p in PHONE.findall(text)}),
            "upis": sorted({u.lower() for u in UPI.findall(text) if "." not in u.split("@")[1]}),
            "risky": [label for label, pat in RISKY.items() if re.search(pat, lower)],
        }

    # --- checks --------------------------------------------------------------

    def check(self, text: str) -> KundliReport:
        name, similar = self.match_name(text)
        c = self.claims(text)
        findings: list[Finding] = []
        add = findings.append

        company = next((x for x in self.r.companies if x.name == name), None)
        gst = next((x for x in self.r.gst if x.legal_name == name), None)
        regs = [x for x in self.r.regulators if x.entity_name == name]
        footprint = next((x for x in self.r.footprints if x.business_name == name), None)

        # Company registry
        if company:
            active = company.status == "Active"
            add(Finding(field="Company registry", status=FOUND,
                        detail=f"{company.name}, {company.status}, incorporated "
                               f"{company.incorporated:%d %b %Y}, {company.city}",
                        source=f"registry/companies/{company.cin}", effect=15 if active else -30))
        elif name:
            add(Finding(field="Company registry", status=NOT_FOUND,
                        detail=f"{name} has no company record (may be a proprietorship)"))
        else:
            add(Finding(field="Company registry", status=NOT_FOUND,
                        detail="No registered company matches the name in this message",
                        effect=-20))

        # GST
        if gst:
            add(Finding(field="GST registration", status=FOUND,
                        detail=f"GSTIN {gst.gstin}, {gst.status}",
                        source=f"registry/gst/{gst.gstin}",
                        effect=10 if gst.status == "Active" else -10))
        else:
            add(Finding(field="GST registration", status=NOT_FOUND,
                        detail="No GST record under this name", effect=-5 if name else 0))

        # Regulator claims
        for regulator in c["regulators"]:
            rec = next((x for x in regs if x.regulator == regulator), None)
            if rec and rec.status == "Active":
                add(Finding(field=f"{regulator} registration (claimed)", status=FOUND,
                            detail=f"{rec.reg_no}, {rec.category}, {rec.status}",
                            source=f"registry/{regulator}/{rec.reg_no}", effect=20))
            elif rec:
                add(Finding(field=f"{regulator} registration (claimed)", status=FOUND,
                            detail=f"{rec.reg_no}, {rec.category}, status {rec.status}",
                            source=f"registry/{regulator}/{rec.reg_no}", effect=-25))
            else:
                add(Finding(field=f"{regulator} registration (claimed)", status=NOT_FOUND,
                            detail=f"The message claims {regulator} registration, but no "
                                   f"{regulator} record exists for this business", effect=-30))
        if not c["regulators"]:
            add(Finding(field="Regulator registration", status=NOT_CHECKED,
                        detail="The message makes no regulator claim"))

        # Registration numbers quoted in the message
        for number in c["reg_numbers"]:
            rec = next((x for x in self.r.regulators if x.reg_no.upper() == number), None)
            if rec and rec.entity_name == name:
                add(Finding(field=f"Quoted number {number}", status=FOUND,
                            detail="Matches this business's record",
                            source=f"registry/{rec.regulator}/{rec.reg_no}", effect=5))
            elif rec:
                add(Finding(field=f"Quoted number {number}", status=FOUND,
                            detail=f"Belongs to a different entity ({rec.entity_name})",
                            source=f"registry/{rec.regulator}/{rec.reg_no}", effect=-30))
            else:
                add(Finding(field=f"Quoted number {number}", status=NOT_FOUND,
                            detail="Claimed in message; no such registration exists", effect=-30))

        # Contact details vs official footprint
        contacts = c["domains"] + c["phones"]
        if not contacts:
            add(Finding(field="Contact details", status=NOT_CHECKED,
                        detail="No website or phone number in the message"))
        elif footprint:
            official_phones = {digits(p) for p in footprint.official_phones}
            for d in c["domains"]:
                ok = d == footprint.official_domain
                add(Finding(field=f"Website {d.replace('.', '[.]')}", status=FOUND,
                            detail="Matches the official website" if ok else
                            f"Differs from the official website "
                            f"({(footprint.official_domain or 'none').replace('.', '[.]')})",
                            source=f"registry/footprint/{footprint.business_name}",
                            effect=10 if ok else -25))
            for p in c["phones"]:
                ok = p in official_phones
                add(Finding(field=f"Phone ...{p[-5:]}", status=FOUND,
                            detail="Matches an official number" if ok else
                            "Not one of the official numbers",
                            source=f"registry/footprint/{footprint.business_name}",
                            effect=10 if ok else -20))
        else:
            add(Finding(field="Contact details", status=NOT_CHECKED,
                        detail="No official website or numbers on record to compare against"))

        # Cross-check against the scam graph
        for finding in self._graph_hits(c):
            add(finding)

        # Risky claims
        for label in c["risky"]:
            add(Finding(field="Message pattern", status=FOUND, detail=f"Message {label}",
                        effect=-10))

        return self._verdict(text, name, similar, c, findings, company, gst)

    def _graph_hits(self, c) -> list[Finding]:
        if self.graph is None:
            return []
        hits = []
        candidates = ([f"domain:{d}" for d in c["domains"]] + [f"upi:{u}" for u in c["upis"]]
                      + [i.id for i in self.graph.indicators.values()
                         if i.type is IndicatorType.PHONE and digits(i.value) in c["phones"]])
        for ind_id in candidates:
            if ind_id not in self.graph.indicators:
                continue
            value = self.graph.indicators[ind_id].value.replace(".example", "[.]example")
            campaign = self.campaign_of(ind_id)
            if campaign:
                hits.append(Finding(field=f"Scam graph: {value}", status=FOUND,
                                    detail=f"Part of detected scam campaign {campaign}",
                                    source=f"campaign/{campaign}", effect=-40))
            else:
                hits.append(Finding(field=f"Scam graph: {value}", status=FOUND,
                                    detail="Known indicator, not linked to any campaign",
                                    source=ind_id))
        return hits

    def _verdict(self, text, name, similar, c, findings, company, gst) -> KundliReport:
        score = 50 + sum(f.effect for f in findings)
        contradicted = any(f.effect <= -20 and (f.field.startswith(("Website", "Phone",
                           "Quoted number", "Scam graph"))) for f in findings)
        unsupported = any(f.field.endswith("(claimed)") and f.status == NOT_FOUND
                          for f in findings)
        inactive = (company and company.status != "Active") or (
            not company and gst and gst.status != "Active")

        if not name:
            verdict = Verdict.UNVERIFIED
            why = "No registry record matches this business, so none of its claims can be verified."
            score = min(score, 25)
        elif inactive:
            verdict = Verdict.INACTIVE_ENTITY
            why = f"{name} exists in the registry but is no longer active."
            score = min(score, 20)
        elif contradicted:
            verdict = Verdict.LIKELY_IMPERSONATION
            why = (f"{name} is a real, registered business, but the contact details or numbers "
                   f"in this message do not match its records.")
            score = min(score, 20)
        elif unsupported:
            verdict = Verdict.UNVERIFIED
            why = f"{name} exists, but the regulator registration it claims is not on record."
            score = min(score, 40)
        else:
            verdict = Verdict.LIKELY_LEGITIMATE
            why = f"{name} is registered and active, and nothing in the message contradicts its records."
        if similar:
            why += f" Similar names exist ({', '.join(similar)}); check you have the right one."

        claims = ([f"Regulated by {r}" for r in c["regulators"]]
                  + [f"Registration number {n}" for n in c["reg_numbers"]]
                  + [f"Message {r}" for r in c["risky"]])
        return KundliReport(query=text, matched_name=name, similar_names=similar, claims=claims,
                            findings=findings, trust_score=max(0, min(100, score)),
                            verdict=verdict, explanation=why)
