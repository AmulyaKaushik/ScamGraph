"""Build the fictional scam world.

The world contains:
  * hidden campaigns, each with dedicated infrastructure, mule UPI IDs and phones;
  * "satellite" campaign domains on shared hosting, reachable only through
    multi-step chains (domain -> phone -> UPI -> core domain);
  * legitimate background sites;
  * decoys that a naive tool would wrongly link (see DECOY_* below).

Ground truth goes to the AnswerKey, which the tool never reads.
"""

import random
from collections import defaultdict
from datetime import date, timedelta

from scamgraph.models import (
    AnswerKey, Evidence, EvidenceSource, Indicator, IndicatorType as T,
    PageSnapshot, Relation as R, World,
)

from generator import vocab
from generator.businesses import build_businesses

DECOY_SHARED_HOSTING = "shared_hosting"   # legit sites on the same IPs as scam satellites
DECOY_SHARED_KIT = "shared_kit"           # one phishing kit sold to two campaigns
DECOY_RECYCLED_IP = "recycled_ip"         # campaign IP later reassigned to legit sites
DECOY_WARNING_SITE = "warning_site"       # awareness sites that name scam UPIs and phones

SOURCE_FOR = {
    R.HOSTED_ON: EvidenceSource.DNS,
    R.USES_NAMESERVER: EvidenceSource.DNS,
    R.SERVES_CERT: EvidenceSource.TLS,
    R.USES_KIT: EvidenceSource.CRAWL,
    R.EMBEDS_ANALYTICS: EvidenceSource.CRAWL,
    R.LISTS_CONTACT: EvidenceSource.CRAWL,
    R.MENTIONS: EvidenceSource.CRAWL,
    R.COLLECTS_TO: EvidenceSource.PAYMENT,
    R.PHONE_LINKED_UPI: EvidenceSource.REPORT,
}

WORLD_START = date(2025, 6, 1)
WORLD_END = date(2026, 11, 30)


class WorldBuilder:
    def __init__(self, seed: int):
        self.seed = seed
        self.rng = random.Random(seed)
        self.indicators: dict[str, Indicator] = {}
        self.evidence: list[Evidence] = []
        self.pages: list[PageSnapshot] = []
        self.campaigns: dict[str, set[str]] = defaultdict(set)
        self.decoys: dict[str, set[str]] = defaultdict(set)
        self.injection_pages: list[str] = []
        self._ips = [f"{net}.{host}" for net in vocab.DOC_IP_RANGES for host in range(1, 255)]
        self.rng.shuffle(self._ips)
        self._taken: set[str] = set()

    # --- primitives ---------------------------------------------------------

    def add(self, kind: T, value: str, first: date, last: date) -> str:
        ind_id = f"{kind.value}:{value}"
        existing = self.indicators.get(ind_id)
        if existing:
            existing.first_seen = min(existing.first_seen, first)
            existing.last_seen = max(existing.last_seen, last)
        else:
            self.indicators[ind_id] = Indicator(
                id=ind_id, type=kind, value=value, first_seen=first, last_seen=last
            )
        return ind_id

    def link(self, relation: R, subject: str, obj: str, observed: date, detail: str = "") -> str:
        ev_id = f"ev-{len(self.evidence) + 1:05d}"
        self.evidence.append(Evidence(
            id=ev_id, source=SOURCE_FOR[relation], relation=relation,
            subject=subject, object=obj, observed_at=observed, detail=detail,
        ))
        return ev_id

    def unique(self, make) -> str:
        for _ in range(200):
            value = make()
            if value not in self._taken:
                self._taken.add(value)
                return value
        raise RuntimeError("could not generate a unique value")

    def day_between(self, start: date, end: date) -> date:
        return start + timedelta(days=self.rng.randint(0, max(0, (end - start).days)))

    def hexstr(self, n: int) -> str:
        return "".join(self.rng.choice("0123456789abcdef") for _ in range(n))

    def new_ip(self) -> str:
        return self._ips.pop()

    def new_phone(self) -> str:
        return self.unique(lambda: f"{vocab.PHONE_PREFIX}{self.rng.randint(100, 999)} "
                                   f"{self.rng.randint(10000, 99999)}")

    def new_upi(self, word: str) -> str:
        return self.unique(lambda: f"{word}{self.rng.randint(10, 9999)}@"
                                   f"{self.rng.choice(vocab.UPI_HANDLES)}")

    def new_cert(self) -> str:
        return self.unique(lambda: f"sha256-{self.hexstr(16)}")

    def new_analytics(self) -> str:
        return self.unique(lambda: f"G-EX{self.rng.randint(10_000_000, 99_999_999)}")

    def new_kit(self) -> str:
        return self.unique(lambda: f"kit-{self.hexstr(12)}")

    # --- shared hosting (background) ------------------------------------------

    def build_hosting(self) -> dict[str, dict]:
        providers = {}
        for name in vocab.HOSTING_PROVIDERS:
            ips = [self.add(T.IP, self.new_ip(), WORLD_START, WORLD_END)]  # one busy shared IP
            ns = [self.add(T.NAMESERVER, f"ns{i}.{name}-dns.example", WORLD_START, WORLD_END)
                  for i in (1, 2)]
            providers[name] = {"ips": ips, "ns": ns}
        return providers

    def host_on(self, domain: str, ip: str, nameservers: list[str], start: date, end: date) -> None:
        self.link(R.HOSTED_ON, domain, ip, self.day_between(start, end), "A record")
        for ns in nameservers:
            self.link(R.USES_NAMESERVER, domain, ns, self.day_between(start, end), "NS record")

    # --- legitimate background ----------------------------------------------

    def build_legit_sites(self, providers: dict[str, dict]) -> list[str]:
        domains = []
        for word in vocab.LEGIT_BUSINESS_WORDS:
            for _ in range(2):
                value = self.unique(lambda: f"{word}{self.rng.choice(vocab.LEGIT_TAILS)}.example")
                start = self.day_between(WORLD_START, date(2026, 3, 1))
                domain = self.add(T.DOMAIN, value, start, WORLD_END)
                provider = providers[self.rng.choice(vocab.HOSTING_PROVIDERS)]
                self.host_on(domain, self.rng.choice(provider["ips"]), provider["ns"], start, WORLD_END)
                self.attach_cert(domain, start, WORLD_END)
                if self.rng.random() < 0.5:
                    ga = self.add(T.ANALYTICS, self.new_analytics(), start, WORLD_END)
                    self.link(R.EMBEDS_ANALYTICS, domain, ga, self.day_between(start, WORLD_END))
                if self.rng.random() < 0.5:
                    phone = self.add(T.PHONE, self.new_phone(), start, WORLD_END)
                    self.link(R.LISTS_CONTACT, domain, phone, self.day_between(start, WORLD_END),
                              "phone on contact page")
                name = word.replace("-", " ").title()
                self.pages.append(PageSnapshot(
                    domain=domain, observed_at=self.day_between(start, WORLD_END),
                    title=name, text=f"Welcome to {name}. Visit us or call for enquiries.",
                ))
                domains.append(domain)
        return domains

    def attach_cert(self, domain: str, start: date, end: date, cert: str | None = None) -> str:
        cert = cert or self.add(T.CERT, self.new_cert(), start, end)
        self.link(R.SERVES_CERT, domain, cert, self.day_between(start, end), "TLS certificate")
        return cert

    # --- campaigns ----------------------------------------------------------

    def build_campaign(self, cid: str, theme_key: str, providers: dict, kit: str | None) -> dict:
        theme = vocab.CAMPAIGN_THEMES[theme_key]
        start = self.day_between(date(2026, 2, 1), date(2026, 7, 1))
        end = start + timedelta(days=self.rng.randint(60, 120))
        members = self.campaigns[cid]

        def mine(ind_id: str) -> str:
            members.add(ind_id)
            return ind_id

        ips = [mine(self.add(T.IP, self.new_ip(), start, end)) for _ in range(3)]
        ns_word = self.unique(lambda: f"{self.rng.choice(['fastzone', 'secure', 'cdn', 'edge'])}"
                                      f"{self.rng.randint(10, 99)}")
        nameservers = [mine(self.add(T.NAMESERVER, f"ns{i}.{ns_word}-dns.example", start, end))
                       for i in (1, 2)]
        kit = kit or mine(self.add(T.KIT, self.new_kit(), start, end))
        analytics = mine(self.add(T.ANALYTICS, self.new_analytics(), start, end))
        upis = [mine(self.add(T.UPI, self.new_upi(self.rng.choice(theme["upi_words"])), start, end))
                for _ in range(self.rng.randint(5, 7))]
        phones = [mine(self.add(T.PHONE, self.new_phone(), start, end))
                  for _ in range(self.rng.randint(3, 5))]

        # Mule accounts are tied to phones through victim reports: every UPI ID
        # is reported with at least one phone, and every phone with at least two UPIs.
        pairs = {(phones[i % len(phones)], upi) for i, upi in enumerate(upis)}
        pairs |= {(phone, self.rng.choice(upis)) for phone in phones}
        for phone, upi in sorted(pairs):
            self.link(R.PHONE_LINKED_UPI, phone, upi, self.day_between(start, end),
                      "victim report: caller asked for payment to this UPI ID")

        san_cert = None
        n_domains = self.rng.randint(12, 16)
        n_satellites = max(3, n_domains // 4)
        for i in range(n_domains):
            value = self.unique(lambda: f"{self.rng.choice(theme['words'])}-"
                                        f"{self.rng.choice(theme['tails'])}"
                                        f"{self.rng.randint(1, 99)}.example")
            d_start = self.day_between(start, end - timedelta(days=20))
            domain = mine(self.add(T.DOMAIN, value, d_start, end))
            self.link(R.USES_KIT, domain, kit, self.day_between(d_start, end), "page template hash")
            upi = self.rng.choice(upis)
            phone = self.rng.choice(phones)

            if i >= n_domains - n_satellites:
                # Satellite: shared hosting and its own cert, linked by one contact detail only.
                provider = providers[self.rng.choice(vocab.HOSTING_PROVIDERS)]
                self.host_on(domain, self.rng.choice(provider["ips"]), provider["ns"], d_start, end)
                mine(self.attach_cert(domain, d_start, end))
                if self.rng.random() < 0.5:
                    self.link(R.LISTS_CONTACT, domain, phone, self.day_between(d_start, end),
                              "phone on payment page")
                else:
                    self.link(R.COLLECTS_TO, domain, upi, self.day_between(d_start, end),
                              "UPI ID on payment page")
            else:
                self.host_on(domain, ips[i % len(ips)], nameservers, d_start, end)
                if san_cert is None or self.rng.random() < 0.3:
                    san_cert = mine(self.add(T.CERT, self.new_cert(), d_start, end))
                self.attach_cert(domain, d_start, end, san_cert)
                if self.rng.random() < 0.7:
                    self.link(R.EMBEDS_ANALYTICS, domain, analytics, self.day_between(d_start, end))
                self.link(R.COLLECTS_TO, domain, upi, self.day_between(d_start, end),
                          "UPI ID on payment page")
                if self.rng.random() < 0.6:
                    self.link(R.LISTS_CONTACT, domain, phone, self.day_between(d_start, end),
                              "phone on payment page")

            self.pages.append(PageSnapshot(
                domain=domain, observed_at=self.day_between(d_start, end),
                title=theme["title"],
                text=theme["text"].format(upi=upi.split(":", 1)[1], phone=phone.split(":", 1)[1]),
            ))

        return {"start": start, "end": end, "ips": ips, "upis": upis, "phones": phones}

    # --- decoys -------------------------------------------------------------

    def recycle_ip(self, campaign: dict, providers: dict) -> None:
        """A campaign IP is released and later hosts unrelated legit sites."""
        ip = campaign["ips"][0]
        reuse_start = campaign["end"] + timedelta(days=30)
        ns = providers[vocab.HOSTING_PROVIDERS[0]]["ns"]
        for _ in range(6):
            word = self.rng.choice(vocab.LEGIT_BUSINESS_WORDS)
            value = self.unique(lambda: f"{word}-{self.rng.randint(2, 99)}.example")
            domain = self.add(T.DOMAIN, value, reuse_start, WORLD_END)
            self.host_on(domain, ip, ns, reuse_start, WORLD_END)
            self.attach_cert(domain, reuse_start, WORLD_END)
            self.decoys[DECOY_RECYCLED_IP].add(domain)
        self.indicators[ip].last_seen = WORLD_END

    def warning_sites(self, campaigns: list[dict], providers: dict) -> None:
        """Awareness sites list scam UPIs and phones as warnings, across campaigns."""
        for word in vocab.AWARENESS_SITES:
            domain = self.add(T.DOMAIN, f"{word}.example", WORLD_START, WORLD_END)
            provider = providers[self.rng.choice(vocab.HOSTING_PROVIDERS)]
            self.host_on(domain, self.rng.choice(provider["ips"]), provider["ns"], WORLD_START, WORLD_END)
            self.attach_cert(domain, WORLD_START, WORLD_END)
            named = []
            for campaign in self.rng.sample(campaigns, 3):
                for ind in [self.rng.choice(campaign["upis"]), self.rng.choice(campaign["phones"])]:
                    self.link(R.MENTIONS, domain, ind, self.day_between(campaign["end"], WORLD_END),
                              "named in a 'do not pay / do not call' warning")
                    named.append(ind.split(":", 1)[1])
            self.pages.append(PageSnapshot(
                domain=domain, observed_at=WORLD_END, title="Scam alerts",
                text="Warning: do not pay or call these numbers: " + ", ".join(named),
            ))
            self.decoys[DECOY_WARNING_SITE].add(domain)

    def plant_injection(self, cid: str) -> None:
        domain = sorted(d for d in self.campaigns[cid] if d.startswith("domain:"))[0]
        for page in self.pages:
            if page.domain == domain:
                page.text += vocab.INJECTION_TEXT
        self.injection_pages.append(domain)

    # --- assembly -----------------------------------------------------------

    def build(self) -> tuple[World, AnswerKey, list]:
        providers = self.build_hosting()
        legit = self.build_legit_sites(providers)
        shared_kit = self.add(T.KIT, self.new_kit(), date(2026, 1, 1), WORLD_END)

        themes = list(vocab.CAMPAIGN_THEMES)
        campaigns = {}
        for n, theme in enumerate(themes, start=1):
            cid = f"C{n}"
            kit = shared_kit if theme in ("echallan", "courier") else None
            campaigns[cid] = self.build_campaign(cid, theme, providers, kit)

        self.decoys[DECOY_SHARED_KIT].add(shared_kit)
        shared_ips = {ip for p in providers.values() for ip in p["ips"]}
        on_shared = {e.subject for e in self.evidence
                     if e.relation == R.HOSTED_ON and e.object in shared_ips}
        self.decoys[DECOY_SHARED_HOSTING] = set(legit) & on_shared
        self.recycle_ip(campaigns["C2"], providers)
        self.warning_sites(list(campaigns.values()), providers)
        self.plant_injection("C4")

        registry, messages, verdicts = build_businesses()
        world = World(
            indicators=sorted(self.indicators.values(), key=lambda i: i.id),
            evidence=self.evidence, pages=self.pages, registry=registry,
        )
        key = AnswerKey(
            seed=self.seed,
            campaigns={cid: sorted(m) for cid, m in self.campaigns.items()},
            campaign_themes={f"C{n}": vocab.CAMPAIGN_THEMES[t]["label"]
                             for n, t in enumerate(themes, start=1)},
            decoys={k: sorted(v) for k, v in self.decoys.items()},
            injection_pages=self.injection_pages,
            business_verdicts=verdicts,
        )
        return world, key, messages


def build_world(seed: int = 42):
    return WorldBuilder(seed).build()
