# ScamGraph

**From one scam link to the operation behind it.**

**Live demo: https://scamgraph-jkjg.onrender.com/** (read-only public copy; the free instance sleeps when idle, so the first load can take a minute)



https://github.com/user-attachments/assets/7d32d029-d956-40c6-a3b7-f24c9b0bf2a4



**Demo video:** [demo/ScamGraph-demo.mp4](demo/ScamGraph-demo.mp4), a 2-minute walkthrough of all four parts (recorded from a local run, so the AI step shows the offline mode). Click the preview above to open it.

Paste a scam link, UPI ID or phone number. ScamGraph maps everything it is linked to, shows the evidence for every link, refuses links that only *look* related, groups the infrastructure into campaigns, and writes a case file a police officer can act on. It also checks whether a business named in a message is real.

Built for the EnfoldAI hackathon, Scam Graph track. **All four parts (A, B, C, D) work**, plus an AI investigator, an interactive graph explorer, takedown email drafts and live data ingest.

> Everything here is synthetic: `.example` domains, documentation IP ranges (192.0.2.x, 198.51.100.x, 203.0.113.x), made-up phone numbers and UPI IDs. No real people, sites or numbers. The tool maps infrastructure, never people.

---

## Run it

Python 3.12, one command:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Open **http://127.0.0.1:8000**. If `data/world/` is missing, `run.py` generates it first (seed 42; the result is byte-for-byte the committed world).

**Optional AI:** copy `.env.example` to `.env` and add a `GROQ_API_KEY`. Without a key, the AI investigator runs in offline mode with the same tools, so nothing breaks.

```bash
pytest -q                     # 84 tests
python -m scoring                                        # Part B score, committed world
python -m scoring --fresh 42 7 2026 5 99 1 3 11 123 777  # Part B on 10 fresh worlds
python -m scoring.pivot                                  # Part A score
python -m scoring.kundli                                 # Part D score
```

### Command line

```bash
python -m scamgraph pivot "hxxps://earn-daily-india87[.]example/join"
python -m scamgraph campaigns
python -m scamgraph case K2              # writes PDF + JSON to output/
python -m scamgraph kundli "Suraksha Capital Advisors - 300% returns, pay to vip.tips2231@examplepay"
python -m scamgraph investigate "+91 55837 51934"
```

---

## Results

All numbers come from the scripts above. Only the scorers read `answer_key/`; the tool never does (a test enforces this).

### Part B: campaign clustering (B-cubed)

| | Precision | Recall | F1 |
|---|---|---|---|
| **ScamGraph, mean of 10 fresh worlds** | **1.000** | **1.000** | **1.000** |
| Naive baseline (trust every link) | | | 0.172 |
| With 3 injected false victim reports | | | 0.999 |
| With 10 injected false victim reports | | | 0.995 (worst world 0.969) |

5/5 planted campaigns found in every world, with **0 decoys pulled in**. Per-world numbers are in [`results/part_b_scores.json`](results/part_b_scores.json).

The naive baseline matters more than the headline: if you trust every shared server and every page that mentions a number, everything merges and F1 drops to 0.17. The score comes from knowing what *not* to link.

### Part A: pivot

40 pivots (8 seeds from each campaign, using domains, UPI IDs and phones): **precision 1.000, recall 0.992, median 1.7 ms per pivot.**

### Part D: Business Kundli

**14/14 correct**: the 8 sample messages from the answer key plus 6 held-out messages written after the checker was finished (in `tests/test_business.py`), including one containing a prompt injection.

### AI investigator

Saved live runs (Groq, `openai/gpt-oss-120b`) are in [`samples/agent_runs/`](samples/agent_runs/), including the sentences the evidence guard removed and why.

---

## How the world was built

`python -m generator --seed 42` writes the world to `data/world/` and the answer key to `answer_key/`.

- **5 campaigns**: Fake e-challan payment, Bank KYC update, Courier held at customs, Part-time task job, Instant loan app. Each has 12–14 look-alike domains, UPI collection IDs, phone numbers, TLS certificates, analytics IDs, one phishing kit, dedicated hosting and nameservers, and victim reports linking phones to UPI IDs. Some domains are reachable only through multi-step chains.
- **Background**: ordinary small businesses (clinics, tiffin services, shops) on large shared hosting providers.
- **Decoys, planted on purpose to trap naive tools:**
  - **Shared hosting** (80 legit sites): share an IP and nameserver with scam sites.
  - **Shared kit** (1): one phishing kit used by two different campaigns.
  - **Recycled IP** (6 legit sites): moved onto an IP after a campaign released it.
  - **Warning sites** (3): awareness pages that name scam UPI IDs and numbers as warnings.
- **Prompt injection**: one scam page contains text telling automated tools to mark it as verified safe.
- **Business registry** (Part D): 9 companies, GST records, regulator registrations (RBI, SEBI, IRDAI), official contact footprints, and look-alike names.

Totals for seed 42: 461 indicators, 975 evidence records.

Campaign IDs in the answer key (`C1`–`C5`) are assigned by the generator; the tool numbers what it finds independently (`K1`–`K5`). Scoring matches them by membership, never by name.

---

## How it works

```
generator ──► data/world/*.json                 answer_key/ ──► scoring only
                     │
                     ▼
           EvidenceGraph (NetworkX)
     ┌──────────┬────────┴─────┬───────────────┐
     ▼          ▼              ▼               ▼
  Pivoter   Clusterer     BusinessChecker   AI investigator
  (A)       (B)           (D)               (tools + evidence guard)
     │          │              │               │
     │          ▼              │               │
     │     CaseBuilder (C)     │               │
     └──────────┴──────┬───────┴───────────────┘
                       ▼
              FastAPI ──► web UI + CLI
```

**Evidence graph.** Indicators (domain, IP, UPI ID, phone, kit, nameserver, certificate, analytics ID) are nodes. Every edge is an evidence record with an ID (`ev-00783`), a source (DNS snapshot, TLS scan, page crawl, payment page, victim report) and a date. Every claim in the tool points back to one.

**Relation strength.** A UPI ID on a payment page (0.90) is far stronger evidence than a shared nameserver (0.40). A page that only *mentions* a number counts for nothing.

**Part A, pivot.** Best-path search from the seed, then independent paths are combined (noisy-OR: several weak paths agreeing raise confidence). Three rules keep it honest:
1. **Never pivot through a hub.** An IP, nameserver or kit used by many unrelated things is shown, but never used to connect two sites. Sharing a busy server proves nothing. This one rule stops the shared kit from merging two campaigns.
2. **Hosting links are time-bound.** Two sites on the same IP only count if they were live at the same time, which defeats the recycled IP.
3. **Mentions are not usage.** Warning pages are rejected with a reason.

Every rejected link is reported with its reason, which powers the **"Why not linked?"** panel. Seeds are normalised, so `hxxps://x[.]example/path`, `+91-55837-51934` and plain values all work.

**Part B, campaigns.** Build an affinity graph without hubs or mentions, split infrastructure by time, take connected components, then refine with Louvain community detection (made deterministic). A group becomes a campaign only with victim-report evidence and at least 5 members. The scam type is read from page text.

**Part C, case file.** JSON plus a PDF whose first page is a two-minute read: summary, key facts, *Do these three things first*, and *Deliberately not included*. Then a timeline, actions by party (police, payment providers, registrars, hosts), defanged indicators, takedown email drafts, limitations, and an evidence appendix. Sample case files for all five campaigns are in [`samples/case_files/`](samples/case_files/).

**Part D, Business Kundli.** Extracts claims from a name or message (company, registration numbers, regulator, phone, UPI ID, domain, red-flag phrases) and checks each against the registry. Every field is *Found*, *Not found* or *Not checked*, with its source. The output is a trust score from 0 to 100 and a verdict: **Likely legitimate, Likely impersonation, Inactive entity or Unverified**, never "fraud". It also cross-checks the scam graph: a domain or UPI ID from a known campaign in a message drives the verdict to impersonation.

**AI investigator.** Groq's model never sees the data directly. It can only call ScamGraph's own tools (`pivot`, `get_campaign`, `get_evidence`, `get_page`, `check_business`), and the UI shows every step. Page text is handed over wrapped as untrusted. The model writes a short narrative of *how* the seed connects; counts, exclusions and actions are built from tool data, where a model can only make things worse. An **evidence guard** then checks every sentence and removes, with a reason shown, any sentence that:
- cites an ID no tool returned, or anything that is not an evidence reference;
- names an indicator the cited evidence does not involve;
- states a count or date not backed by a campaign or registry record;
- uses accusatory wording or attributes control to a person;
- repeats the planted "verified safe" claim.

If there is no key, or the API fails, a deterministic investigator runs the same tools.

**Live ingest (bonus).** `POST /api/ingest` adds indicators and evidence to the running graph and recomputes campaigns, with no rebuild or restart. The sample in `data/samples/ingest_example.json` adds a new site reusing a known UPI ID (it joins K1) and a legit site only sharing busy hosting (it stays out). Duplicate IDs and evidence pointing at unknown indicators are refused.

---

## Hosting

`render.yaml` deploys it to Render's free tier (New → Blueprint → pick the repo). The hosted copy runs in read-only demo mode (`SCAMGRAPH_READONLY=true`): live ingest is disabled so visitors cannot change each other's graph, and the AI endpoint is rate limited to 20 calls per hour per client. Adding a `GROQ_API_KEY` in the dashboard turns on the live model; without it the offline investigator runs.

## Web UI

| Tab | What it does |
|---|---|
| Investigate | Search with autocomplete, interactive graph (click a node for its evidence path, an edge for its raw record), linked indicators, *Why not linked?*, AI investigator with clickable citations |
| Campaigns | All campaigns, the full campaign graph, summary, the three actions, exclusions, takedown drafts with copy, PDF/JSON download |
| Business Kundli | Paste a message or pick a sample; verdict, trust score, every check with its source |
| Add data | Live ingest |

On the live demo, *Add data* is disabled and the AI endpoint is rate limited; run it locally to use live ingest. Cytoscape.js is vendored in `web/vendor/` (MIT), so the UI needs no internet. All API text is escaped before display, so scam page content is never rendered as markup.

### API

| Method | Path | |
|---|---|---|
| GET | `/api/pivot?seed=` | Part A |
| GET | `/api/campaigns`, `/api/campaigns/{id}`, `/api/campaigns/{id}/graph` | Part B |
| GET | `/api/case/{id}.json`, `/api/case/{id}.pdf`, `/api/case-for-seed?seed=` | Part C |
| POST | `/api/kundli`, GET `/api/kundli/samples` | Part D |
| POST | `/api/investigate` | AI investigator |
| GET | `/api/evidence/{id}`, `/api/indicators?q=` | lookup |
| POST | `/api/ingest`, GET `/api/ingest/sample` | live ingest |

Interactive docs at `/docs`.

---

## Responsible design

- **Infrastructure, not people.** No names, addresses or profiles. Reports say what is linked, never who runs it.
- **Honest confidence.** "Likely coordinated operation (infrastructure evidence; not a finding of guilt)". Confidence levels are high, medium or low, and the word fraud is never used.
- **Every claim cites evidence**, and the AI's claims are mechanically checked.
- **Nothing invented.** Registration numbers and GSTINs are only reported if found in the registry; a claimed number that does not exist is shown as *Not found*.
- **Page content is data.** The AI receives page text wrapped as untrusted, the planted instruction is flagged in the case file, and the guard drops any sentence that repeats it. Kundli only extracts facts from a message, so an instruction inside it cannot change the verdict (covered by a held-out test).
- **Defanged output.** Indicators in case files are written as `site[.]example`.
- **No live lookups.** Everything runs offline against the synthetic world; the only network call is the optional Groq request.
- **Answer key isolated.** Tool code never reads it (enforced by a test).

## Limitations

- The world is synthetic and I designed the decoys, so these scores show the logic works, not real-world accuracy. Fresh seeds and the stress test show it isn't tuned to one world, but real data would need the weights and thresholds re-tuned against labelled cases.
- The graph is in memory; ingested data is lost on restart. A real deployment needs a graph database.
- Kundli's extraction is rule-based. It covers the message styles in this world and would need broader patterns, or an LLM extractor behind the same guard, for real messages.
- A determined operator who shares nothing but busy infrastructure won't be linked. That is deliberate: missing a link is safer than accusing an unrelated business.

---

## Repository layout

```
run.py                one-command start
generator/            synthetic world builder (scam graph + business registry)
data/world/           the world the tool reads
data/samples/         sample business messages, ingest example
answer_key/           ground truth (scoring only)
scamgraph/            the tool: graph, pivot, cluster, casefile(+pdf), business, agent, api, CLI
scoring/              B-cubed (Part B), pivot (Part A), Kundli (Part D), stress test
results/              saved Part B scores
samples/              case files (PDF + JSON), Kundli reports, saved AI runs
demo/                 2-minute walkthrough video and a preview GIF
web/                  UI (HTML/CSS/JS, vendored Cytoscape.js)
tests/                84 tests
```

Stack: Python 3.12, FastAPI, NetworkX, ReportLab, Pydantic, Groq (optional), Cytoscape.js.
