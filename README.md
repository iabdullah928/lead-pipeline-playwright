# Lead Pipeline with Playwright

Collect businesses from a directory by **city + industry**, clean the data, remove duplicates, find and verify contact emails on each business's website, and export to SQLite/CSV. Every field records the URL it came from and when. Each run produces a metrics report, a cost estimate for 1K, 50K and 250K records, and a **results explorer** in the browser.

> Own demo project built by Muhammad Abdullah. Not client work.

## Demo
▶️ **Loom:** _add link after recording_

🎬 **Demo video:** [docs/demo.mp4](docs/demo.mp4) · **Case study:** [CASE_STUDY.md](CASE_STUDY.md)

![Results explorer](docs/explorer.png)

![Pipeline](docs/pipeline.png)

## What it does
| Step | Details |
|---|---|
| **Collect** (Playwright) | Config-driven selectors per directory ([`sources.toml`](sources.toml)); clicks the cookie banner once and **saves the session**; follows pagination; **retries 429/403/5xx/timeouts** with exponential backoff and `Retry-After`; detects block pages; blocks images/fonts to cut bandwidth |
| **Clean** | strips emojis, fixes ALL CAPS / lowercase (`BRIGHT SMILES LLC` → `Bright Smiles`), removes suffixes (LLC, Inc, Ltd, Corp, PLLC, Co…), keeps acronyms (HVAC, CPA), normalizes phones to E.164 |
| **Dedupe** | merges listings sharing a **domain or phone** *before* visiting websites (saves requests), keeping every listing URL and filling empty fields |
| **Find emails** | plain HTTP first (homepage + contact/about pages), handles `mailto:`, `name [at] domain [dot] com` and `&#64;` encodings, filters junk (`noreply@`, `logo@2x.png`, example.com); falls back to a real browser **only** for JavaScript-rendered pages |
| **Verify** | syntax + **MX record** check (cached per domain); hook for a paid mailbox verifier for <1% bounce |
| **Store** | SQLite upsert (re-runs update, never duplicate) + `leads.csv`; **source URL + timestamp for every field**; `failures.csv` with recovered / not recovered |
| **Explorer** | `python -m lead_pipeline ui`: the funnel from listing to usable lead with the reason for every drop-off; all leads with search and filters; each lead's fields **grouped by the page they were read from**, with the raw value they were cleaned from; failures linked to their leads; a **cost calculator** you can change live. Download the CSV from the same page. Standard library only. |
| **Report** | `run_report.md`: collected, duplicates removed, email found %, MX-valid %, retries, failures, runtime, and a **cost table** built from the run's own measurements |

## Results on the bundled demo directory
The repo includes a local demo directory (`demo_site/`) so the whole pipeline can be run and tested offline. Its **560 listings are synthetic** (fake names, `.test` domains, 555-01XX phones) and deliberately messy: cookie wall, rate limiting, broken sites, cross-listed duplicates, obfuscated and JavaScript-only emails. Because the right answers are known, the output can be scored exactly:

| Metric | Result |
|---|---:|
| Listings collected | 560 |
| Duplicates merged | 40 of 40 |
| Unique leads | 520 |
| Emails found | 422 of 422 findable (83% of websites) |
| Phones normalized correctly | 520 / 520 |
| Names cleaned correctly | 519 / 520 (one name arrived all-lowercase, `airpro` → `Airpro` vs `AirPro`) |
| Rate-limit (429) pages recovered | 8 / 8 |
| Broken websites logged, run continued | 15 |
| Browser fallbacks (JS-only emails) | 25 |
| Runtime | ~26 s on localhost |

Full output: [`sample_output/`](sample_output/), which holds the 520-row CSV, the run report and the failures log. **This is synthetic data.** For client proposals, run the same pipeline on a real directory you are allowed to scrape.

### Cost estimate (from the run's measurements)
| Records | Total | Per 1K |
|---:|---:|---:|
| 1,000 | ~$0.59 | ~$0.59 |
| 50,000 | ~$29 | ~$0.59 |
| 250,000 | ~$146 | ~$0.59 |

Assumes a residential proxy at $4/GB, a $0.05/h VPS, 8 workers and real-world page latency, with no paid verifier. All assumptions are printed in the report and editable in [`lead_pipeline/cost.py`](lead_pipeline/cost.py). Adding a mailbox verifier at ~$3/1K emails adds ~$2.50 per 1K records.

## How to run
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium                            # or set BROWSER_CHANNEL=chrome to use installed Chrome

# terminal 1: the demo directory
python -m lead_pipeline demo-server

# terminal 2: the pipeline (add --headed to watch the browser)
python -m lead_pipeline run --source demo --city austin,dallas --industry dentist,plumber,hvac,accountant --max 200
# -> output/leads.csv, output/failures.csv, output/run_report.md, data/leads.sqlite

python -m lead_pipeline ui                             # results explorer on http://localhost:8600
python -m lead_pipeline cost                           # cost table from the last run
pytest                                                 # 29 tests, including a real-browser end-to-end run scored against the known answers
```

### Point it at a real directory
Copy the `[example_directory]` block in `sources.toml`, fill in the CSS selectors (right-click a listing → Inspect), set `mx_resolver = "dns"`, then run with `--source your_name`.

**Scrape responsibly:** check the site's Terms of Service and `robots.txt`, collect only public business information, keep `delay_seconds` ≥ 2, and don't use the results for unsolicited bulk email where that's illegal.

## Project layout
```
lead_pipeline/collect.py    Playwright listing collector (session, retries, block detection)
lead_pipeline/enrich.py     website visits: httpx first, browser fallback
lead_pipeline/emails.py     email extraction, obfuscation handling, junk filter, contact-page discovery
lead_pipeline/clean.py      names, capitals, suffixes, emojis, phones, domains
lead_pipeline/models.py     Lead record with per-field provenance + Deduper
lead_pipeline/verify.py     MX verification (+ paid verifier hook)
lead_pipeline/store.py      SQLite upsert + CSV
lead_pipeline/cost.py       cost model
lead_pipeline/pipeline.py   orchestration + report
lead_pipeline/ui.py         results explorer server (standard library) + JSON API
lead_pipeline/static/       explorer page and self-hosted font
demo_site/                  synthetic directory + business websites for demos and tests
sources.toml                per-directory selectors and settings
```
