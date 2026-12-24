"""Orchestrates: collect -> clean -> dedupe -> enrich -> verify -> store -> report."""

from __future__ import annotations

import json
import os
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from playwright.async_api import async_playwright

from .clean import clean_company_name, collapse_ws, domain_from_url, normalize_phone
from .collect import collect_listings, new_context
from .cost import cost_table_md
from .enrich import enrich_all
from .models import Deduper, Lead
from .runstats import RunStats
from .store import Store, write_csv, write_failures_csv
from .verify import get_resolver, verify_email

ROOT = Path(__file__).resolve().parent.parent


def load_source(name: str, path: Path | None = None) -> dict:
    with open(path or ROOT / "sources.toml", "rb") as fh:
        sources = tomllib.load(fh)
    if name not in sources:
        raise SystemExit(f"Unknown source '{name}'. Available: {', '.join(sources)}")
    src = sources[name]
    if os.getenv("DEMO_BASE_URL") and name == "demo":
        src["start_url"] = src["start_url"].replace("http://127.0.0.1:8099", os.environ["DEMO_BASE_URL"])
    return src


def to_lead(row: dict, src: dict, city: str) -> Lead:
    lead = Lead(city=city, listing_urls=[row["listing_url"]])
    url = row["listing_url"]
    lead.set("name_raw", row.get("name", ""), url)
    lead.set("name", clean_company_name(row.get("name", "")), url)
    lead.set("category", collapse_ws(row.get("category", "")).lower(), url)
    lead.set("phone_raw", collapse_ws(row.get("phone", "")), url)
    lead.set("phone", normalize_phone(row.get("phone", ""), src.get("phone_region", "US")), url)
    lead.set("address", collapse_ws(row.get("address", "")), url)
    lead.set("website", row.get("website", ""), url)
    lead.set("domain", domain_from_url(row.get("website", ""), src.get("domain_from_path", False)), url)
    return lead


async def run(source: str, cities: list[str], industries: list[str], max_per_search: int, out_dir: Path,
              db_path: Path, headless: bool = True) -> dict:
    src = load_source(source)
    stats = RunStats()
    dedupe = Deduper()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    state_path = db_path.parent / f"session_{source}.json"
    out_dir.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as pw:
        channel = os.getenv("BROWSER_CHANNEL") or None  # e.g. "chrome" to use installed Google Chrome
        browser = await pw.chromium.launch(headless=headless, channel=channel)
        ctx = await new_context(browser, state_path)

        print(f"1/4 Collecting listings ({source})")
        with stats.timed("collect"):
            for city in cities:
                for industry in industries:
                    print(f" - {industry} in {city}")
                    async for row in collect_listings(ctx, src, city, industry, max_per_search, stats, state_path):
                        dedupe.add(to_lead(row, src, city))
        stats.duplicates_removed = dedupe.duplicates
        leads = dedupe.leads
        stats.unique_leads = len(leads)
        stats.with_website = sum(bool(l.website) for l in leads)
        print(f"   {stats.listings_collected} listings -> {len(leads)} unique ({dedupe.duplicates} duplicates merged)")

        print(f"2/4 Finding emails on {stats.with_website} websites")
        with stats.timed("enrich"):
            await enrich_all(leads, ctx, stats, concurrency=src.get("website_concurrency", 8))
        await browser.close()

    print("3/4 Verifying emails (MX)")
    resolver = get_resolver(src.get("mx_resolver", "dns"))
    with stats.timed("verify"):
        for lead in leads:
            if lead.email:
                lead.email_status = verify_email(lead.email, resolver)
                stats.emails_mx_ok += lead.email_status.startswith("mx_ok")
            else:
                lead.email_status = "not_found" if lead.website else "no_website"

    print("4/4 Saving")
    params = {"source": source, "cities": cities, "industries": industries, "max_per_search": max_per_search}
    run_id = Store(db_path).save_run(params, leads, stats)
    write_csv(out_dir / "leads.csv", leads)
    write_failures_csv(out_dir / "failures.csv", stats)
    summary = {"run_id": run_id, **stats.summary()}
    (out_dir / "run_summary.json").write_text(json.dumps(summary, indent=2))
    (out_dir / "run_report.md").write_text(report_md(summary, params, stats))
    return summary


def report_md(s: dict, params: dict, stats: RunStats) -> str:
    fails = "\n".join(f"| {f.stage} | {f.url} | {f.error} | {f.attempts} | {'yes' if f.recovered else 'no'} |" for f in stats.failures) or "| – | – | – | – | – |"
    return f"""# Lead pipeline run `{s['run_id']}`
Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')} · source `{params['source']}` · {', '.join(params['industries'])} in {', '.join(params['cities'])}

## Metrics
| Metric | Value |
|---|---:|
| Listings collected | {s['listings_collected']} |
| Duplicates merged (same domain or phone) | {s['duplicates_removed']} |
| Unique leads | {s['unique_leads']} |
| Leads with a website | {s['with_website']} |
| Emails found | {s['emails_found']} ({s['email_found_rate']:.0%} of websites) |
| Emails with valid MX | {s['emails_mx_ok']} ({s['mx_ok_rate']:.0%}) |
| Pages fetched (listing + website) | {s['listing_pages']} + {s['website_pages']} |
| Browser (JS) fallbacks | {s['browser_fallbacks']} |
| Retries | {s['retries']} |
| Failures recovered / not recovered | {s['failures_recovered']} / {s['failures_unrecovered']} |
| Runtime | {s['runtime_seconds']} s (collect {s['stage_seconds'].get('collect')} s, enrich {s['stage_seconds'].get('enrich')} s) |

## Estimated cost at scale
{cost_table_md(s)}

## Failures
| Stage | URL | Error | Attempts | Recovered |
|---|---|---|---:|---|
{fails}
"""
