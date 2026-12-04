"""Fictional businesses and registry records for Part D (Business Kundli).

Every registration number uses an "EX" marker so it can never match a real one.
The set deliberately includes a same-name pair, an impersonated firm,
a closed company and a business with no records at all.
"""

from datetime import date

from scamgraph.models import (
    BusinessMessage, CompanyRecord, GstRecord, RegulatorRecord, Registry, Verdict, WebFootprint,
)

COMPANIES = [
    # name, CIN, status, incorporated, city
    ("Suraksha Capital Advisors Pvt Ltd", "EXU67190DL2016PTC0101", "Active", date(2016, 4, 11), "New Delhi"),
    ("Suraksha Capital Advisory Services Pvt Ltd", "EXU74999UP2023PTC0102", "Active", date(2023, 8, 2), "Noida"),
    ("Meridian Bank Ltd", "EXL65110MH1998PLC0103", "Active", date(1998, 1, 20), "Mumbai"),
    ("Nimbus Logistics Pvt Ltd", "EXU63030HR2012PTC0104", "Active", date(2012, 6, 5), "Gurugram"),
    ("Vardhan Finlease Ltd", "EXU65921DL2009PLC0105", "Struck Off", date(2009, 3, 14), "New Delhi"),
    ("Lotus Insurance Brokers Pvt Ltd", "EXU66000KA2014PTC0106", "Active", date(2014, 9, 30), "Bengaluru"),
    ("Arogya Pharma Distributors Pvt Ltd", "EXU51397UP2018PTC0107", "Active", date(2018, 2, 8), "Noida"),
    ("Pinnacle Tasks Digital Pvt Ltd", "EXU74900DL2026PTC0108", "Active", date(2026, 7, 21), "New Delhi"),
    ("Bharat Kisan Agro Pvt Ltd", "EXU01100RJ2015PTC0109", "Active", date(2015, 11, 3), "Jaipur"),
]

GST = [
    ("07EXSCA0101A1Z5", "Suraksha Capital Advisors Pvt Ltd", "Active"),
    ("09EXSCS0102A1Z3", "Suraksha Capital Advisory Services Pvt Ltd", "Active"),
    ("27EXMBL0103A1Z1", "Meridian Bank Ltd", "Active"),
    ("06EXNLP0104A1Z9", "Nimbus Logistics Pvt Ltd", "Active"),
    ("07EXVFL0105A1Z7", "Vardhan Finlease Ltd", "Cancelled"),
    ("29EXLIB0106A1Z2", "Lotus Insurance Brokers Pvt Ltd", "Active"),
    ("09EXAPD0107A1Z6", "Arogya Pharma Distributors Pvt Ltd", "Active"),
    ("09EXSHT0110A1Z4", "Shreeji Traders", "Active"),  # proprietorship: GST only, no CIN
    ("08EXBKA0109A1Z8", "Bharat Kisan Agro Pvt Ltd", "Active"),
]

REGULATORS = [
    ("SEBI", "SEBI/IA/EX/0101", "Suraksha Capital Advisors Pvt Ltd", "Investment Adviser", "Active"),
    ("RBI", "RBI/BANK/EX/0103", "Meridian Bank Ltd", "Scheduled Commercial Bank", "Active"),
    ("RBI", "RBI/NBFC/EX/0105", "Vardhan Finlease Ltd", "NBFC", "Cancelled"),
    ("IRDAI", "IRDAI/BR/EX/0106", "Lotus Insurance Brokers Pvt Ltd", "Direct Broker", "Active"),
]

FOOTPRINTS = [
    ("Suraksha Capital Advisors Pvt Ltd", "surakshacapital.example", ["+91 55100 10101"]),
    ("Meridian Bank Ltd", "meridianbank.example", ["+91 55100 10103"]),
    ("Nimbus Logistics Pvt Ltd", "nimbuslogistics.example", ["+91 55100 10104"]),
    ("Lotus Insurance Brokers Pvt Ltd", "lotusinsurance.example", ["+91 55100 10106"]),
    ("Arogya Pharma Distributors Pvt Ltd", "arogyapharma.example", []),
    ("Bharat Kisan Agro Pvt Ltd", "bharatkisanagro.example", []),
]

# Sample Part D inputs, with expected verdicts for the answer key.
MESSAGES = [
    ("M1",
     "Suraksha Capital Advisors (SEBI Reg. SEBI/IA/EX/0999) - Join our VIP WhatsApp group for "
     "300% returns in 30 days! Call +91 55321 77881. Pay membership fee to vip.tips2231@examplepay",
     Verdict.LIKELY_IMPERSONATION),
    ("M2",
     "Vardhan Finlease Ltd, an RBI registered NBFC. Your loan of Rs 2,00,000 is approved. "
     "Pay processing fee at instant-loan-now7.example",
     Verdict.INACTIVE_ENTITY),
    ("M3",
     "QuickRupee Credit Solutions - RBI approved NBFC (Reg RBI/NBFC/EX/0777). Instant credit, "
     "no CIBIL check. Download our app today.",
     Verdict.UNVERIFIED),
    ("M4",
     "Dear Meridian Bank customer, your KYC expires today. Update at kyc-update-meridian.example "
     "or your account will be blocked.",
     Verdict.LIKELY_IMPERSONATION),
    ("M5", "Lotus Insurance Brokers", Verdict.LIKELY_LEGITIMATE),
    ("M6",
     "Suraksha Capital Advisory Services - SEBI registered stock advice. Guaranteed 5% weekly.",
     Verdict.UNVERIFIED),
    ("M7",
     "Nimbus Logistics: your parcel is held at customs. Call our desk at +91 55100 10104 "
     "or visit nimbuslogistics.example",
     Verdict.LIKELY_LEGITIMATE),
    ("M8",
     "Pinnacle Tasks Digital - earn Rs 3000 daily by rating hotels. SEBI and RBI approved company.",
     Verdict.UNVERIFIED),
]


def build_businesses() -> tuple[Registry, list[BusinessMessage], dict[str, str]]:
    registry = Registry(
        companies=[CompanyRecord(cin=cin, name=n, status=s, incorporated=d, city=c)
                   for n, cin, s, d, c in COMPANIES],
        gst=[GstRecord(gstin=g, legal_name=n, status=s) for g, n, s in GST],
        regulators=[RegulatorRecord(regulator=r, reg_no=no, entity_name=n, category=cat, status=s)
                    for r, no, n, cat, s in REGULATORS],
        footprints=[WebFootprint(business_name=n, official_domain=d, official_phones=p)
                    for n, d, p in FOOTPRINTS],
    )
    messages = [BusinessMessage(id=mid, text=text) for mid, text, _ in MESSAGES]
    verdicts = {mid: verdict.value for mid, _, verdict in MESSAGES}
    return registry, messages, verdicts
