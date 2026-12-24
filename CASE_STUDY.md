# Case study: Playwright lead pipeline

> Own demo project built by Muhammad Abdullah. Not client work.

One run turned 560 directory listings into 394 de-duplicated leads with a working email domain in 26 seconds, and every field records the page it came from.

▶️ [Demo video (64 s)](docs/demo.mp4)

## Problem
Bought lead lists are expensive and stale; scraping by hand is slow and messy. A useful list needs clean names and phones, no duplicates, real emails, and a way to check where each value came from.

## What I built
1. **Collect** with Playwright: selectors per directory in `sources.toml`, session saved after the cookie banner, pagination, retries with backoff and `Retry-After`
2. **Clean** names and phones (E.164)
3. **De-duplicate** by domain or phone before visiting websites
4. **Find emails** with plain HTTP first, a real browser only for JavaScript-only pages
5. **Verify** the mail server (MX), store to SQLite with an upsert, export CSV
6. **Explore** the results: funnel with drop-off reasons, leads with sources, failures, live cost calculator

## Results (synthetic test directory, scored against known answers)
| Stage | Count | Note |
|---|---:|---|
| Listings collected | 560 | 32 directory pages |
| Unique businesses | 520 | all 40 duplicates merged |
| With a website | 507 | |
| Email found | 422 | all 422 findable; 25 needed a real browser |
| Ready to contact (MX valid) | 394 | 93% of emails found |

Phones normalized correctly 520/520, names 519/520; 8/8 rate-limited pages recovered; 15 broken sites logged. Estimated cost at a $4/GB proxy: $0.59 per 1,000 leads.

![Results explorer](docs/explorer.png)
