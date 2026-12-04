"""Data model for the fictional world.

Everything the tool knows comes from these records. Each link between two
indicators is backed by an Evidence record, so every claim can cite its source.
"""

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field


class IndicatorType(str, Enum):
    DOMAIN = "domain"
    IP = "ip"
    UPI = "upi"
    PHONE = "phone"
    KIT = "kit"                # phishing-kit fingerprint (hash of page template)
    NAMESERVER = "nameserver"
    CERT = "cert"              # TLS certificate fingerprint
    ANALYTICS = "analytics"    # tracking ID embedded in a page


class Indicator(BaseModel):
    id: str                    # stable ID, e.g. "domain:pay-echallan.example"
    type: IndicatorType
    value: str
    first_seen: date
    last_seen: date


class Relation(str, Enum):
    HOSTED_ON = "hosted_on"            # domain -> ip
    USES_NAMESERVER = "uses_nameserver"
    SERVES_CERT = "serves_cert"
    USES_KIT = "uses_kit"
    EMBEDS_ANALYTICS = "embeds_analytics"
    COLLECTS_TO = "collects_to"        # domain -> upi
    LISTS_CONTACT = "lists_contact"    # domain -> phone
    PHONE_LINKED_UPI = "phone_linked_upi"
    MENTIONS = "mentions"              # page names an indicator without using it


class EvidenceSource(str, Enum):
    DNS = "dns_snapshot"
    TLS = "tls_scan"
    CRAWL = "page_crawl"
    PAYMENT = "payment_page_capture"
    REPORT = "victim_report"


class Evidence(BaseModel):
    """One observation that links two indicators."""

    id: str                    # e.g. "ev-000123"
    source: EvidenceSource
    relation: Relation
    subject: str               # indicator ID
    object: str                # indicator ID
    observed_at: date
    detail: str = ""


class PageSnapshot(BaseModel):
    """Crawled page text. Treated strictly as data, never as instructions."""

    domain: str                # indicator ID
    observed_at: date
    title: str
    text: str


# --- Part D: business records -------------------------------------------------

class Verdict(str, Enum):
    """Honest verdict labels. The tool never says "fraud"."""

    LIKELY_LEGITIMATE = "Likely legitimate"
    LIKELY_IMPERSONATION = "Likely impersonation"
    INACTIVE_ENTITY = "Inactive entity"
    UNVERIFIED = "Unverified"


class CompanyRecord(BaseModel):
    cin: str
    name: str
    status: str                # "Active", "Struck Off", ...
    incorporated: date
    city: str


class GstRecord(BaseModel):
    gstin: str
    legal_name: str
    status: str                # "Active", "Cancelled"


class RegulatorRecord(BaseModel):
    regulator: str             # "SEBI", "RBI", "IRDAI"
    reg_no: str
    entity_name: str
    category: str
    status: str


class WebFootprint(BaseModel):
    business_name: str
    official_domain: str | None = None
    official_phones: list[str] = Field(default_factory=list)


class Registry(BaseModel):
    companies: list[CompanyRecord] = Field(default_factory=list)
    gst: list[GstRecord] = Field(default_factory=list)
    regulators: list[RegulatorRecord] = Field(default_factory=list)
    footprints: list[WebFootprint] = Field(default_factory=list)


class World(BaseModel):
    indicators: list[Indicator]
    evidence: list[Evidence]
    pages: list[PageSnapshot] = Field(default_factory=list)
    registry: Registry = Field(default_factory=Registry)


# --- Answer key: written by the generator, read only by scoring/ --------------

class AnswerKey(BaseModel):
    seed: int
    campaigns: dict[str, list[str]]           # campaign ID -> indicator IDs
    campaign_themes: dict[str, str]           # campaign ID -> scam type
    decoys: dict[str, list[str]]              # decoy kind -> indicator IDs
    injection_pages: list[str] = Field(default_factory=list)
    business_verdicts: dict[str, str] = Field(default_factory=dict)  # message ID -> verdict


class BusinessMessage(BaseModel):
    """A sample input for Part D: a business name or a pasted message."""

    id: str
    text: str
