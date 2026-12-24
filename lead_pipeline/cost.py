"""Cost model for 1K / 50K / 250K records.

Uses what the run actually measured (pages per lead, KB per page, browser
fallback rate) plus explicit assumptions for prices and real-world speed.
Every assumption is printed next to the table so a client can challenge it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass
class Assumptions:
    proxy_usd_per_gb: float = 4.0          # residential proxy; 0 if you don't need one
    proxy_share: float = 1.0               # fraction of traffic that goes through the proxy
    server_usd_per_hour: float = 0.05      # small VPS (2 vCPU)
    seconds_per_http_page: float = 1.2     # real-world latency incl. polite delay
    seconds_per_browser_page: float = 4.0
    parallel_workers: int = 8
    verifier_usd_per_1k: float = 0.0       # e.g. 2-4 USD/1K with a paid mailbox verifier; MX check is free
    browser_page_kb: float = 900.0         # rendered page with images blocked


def estimate(n_records: int, measured: dict, a: Assumptions | None = None) -> dict:
    a = a or Assumptions()
    pages_per_lead = measured.get("pages_per_lead") or 3.0
    kb_per_page = max(measured.get("avg_kb_per_page") or 0, 60.0)  # real sites are heavier than the demo
    unique = measured.get("unique_leads") or 1
    browser_rate = (measured.get("browser_fallbacks") or 0) / unique

    http_pages = n_records * pages_per_lead
    browser_pages = n_records * browser_rate
    gb = (http_pages * kb_per_page + browser_pages * a.browser_page_kb) / 1024 / 1024
    hours = (http_pages * a.seconds_per_http_page + browser_pages * a.seconds_per_browser_page) / 3600 / a.parallel_workers
    proxy = gb * a.proxy_share * a.proxy_usd_per_gb
    server = hours * a.server_usd_per_hour
    verify = n_records * (measured.get("email_found_rate") or 0.6) / 1000 * a.verifier_usd_per_1k
    total = proxy + server + verify
    return {"records": n_records, "gb": round(gb, 2), "hours": round(hours, 1), "proxy_usd": round(proxy, 2),
            "server_usd": round(server, 2), "verify_usd": round(verify, 2), "total_usd": round(total, 2),
            "usd_per_1k": round(total / n_records * 1000, 2)}


def cost_table_md(measured: dict, sizes=(1_000, 50_000, 250_000), a: Assumptions | None = None) -> str:
    a = a or Assumptions()
    rows = [estimate(n, measured, a) for n in sizes]
    out = ["| Records | Data (GB) | Hours (8 workers) | Proxy | Server | Verifier | **Total** | **Per 1K** |",
           "|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        out.append(f"| {r['records']:,} | {r['gb']} | {r['hours']} | ${r['proxy_usd']} | ${r['server_usd']} | "
                   f"${r['verify_usd']} | **${r['total_usd']}** | **${r['usd_per_1k']}** |")
    out.append("")
    out.append("Assumptions: " + ", ".join(f"{k}={v}" for k, v in asdict(a).items())
               + f"; measured pages/lead={measured.get('pages_per_lead')}, browser fallbacks={measured.get('browser_fallbacks')}.")
    return "\n".join(out)
