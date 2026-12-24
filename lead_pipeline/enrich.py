"""Step 2: visit each business website to find a contact email.

Cheap first: plain HTTP (httpx) for the homepage and up to 2 contact/about
pages. Only if nothing is found and the page relies on JavaScript do we
render it in the browser (Playwright). That keeps cost per 1K records low.
"""

from __future__ import annotations

import asyncio

import httpx
from playwright.async_api import BrowserContext

from .emails import contact_links, extract_emails, looks_js_rendered, rank_emails
from .models import Lead
from .runstats import RunStats

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; LeadPipelineDemo/1.0; +https://github.com/)"}


async def fetch(client: httpx.AsyncClient, url: str, stats: RunStats, attempts: int = 3) -> str | None:
    last = ""
    for attempt in range(1, attempts + 1):
        try:
            res = await client.get(url)
            stats.website_pages += 1
            stats.bytes_downloaded += len(res.content)
            if res.status_code == 404:
                return None
            if res.status_code in (429, 503) or res.status_code >= 500:
                raise httpx.HTTPStatusError(f"HTTP {res.status_code}", request=res.request, response=res)
            if attempt > 1:
                stats.fail("website", url, last, attempt, recovered=True)
            return res.text
        except (httpx.HTTPError, httpx.HTTPStatusError) as exc:
            last = str(exc) or exc.__class__.__name__
            if attempt == attempts:
                stats.fail("website", url, last, attempt, recovered=False)
                return None
            stats.retries += 1
            await asyncio.sleep(0.5 * 2 ** (attempt - 1))
    return None


async def rendered_emails(ctx: BrowserContext, url: str, stats: RunStats) -> list[str]:
    page = await ctx.new_page()
    try:
        await page.goto(url, wait_until="networkidle", timeout=20_000)
        stats.browser_fallbacks += 1
        return extract_emails(await page.content())
    except Exception as exc:  # noqa: BLE001 - any browser failure is logged, not fatal
        stats.fail("website_render", url, str(exc), 1, recovered=False)
        return []
    finally:
        await page.close()


async def enrich_lead(lead: Lead, client: httpx.AsyncClient, ctx: BrowserContext, stats: RunStats) -> None:
    if not lead.website:
        return
    stats.websites_fetched += 1
    home = await fetch(client, lead.website, stats)
    if home is None:
        return
    pages = [(lead.website, home)]
    emails = extract_emails(home)
    links = contact_links(home, lead.website)
    if not emails:
        for link in links:
            html = await fetch(client, link, stats)
            if html:
                pages.append((link, html))
                emails += [e for e in extract_emails(html) if e not in emails]
            if emails:
                break
    if not emails and any(looks_js_rendered(h) for _, h in pages):
        for link in links[:1] or [lead.website]:
            emails = await rendered_emails(ctx, link, stats)
            if emails:
                pages.append((link, ""))
                break

    if emails:
        ranked = rank_emails(emails, lead.domain)
        source = next((u for u, h in pages if h and ranked[0] in extract_emails(h)), pages[-1][0])
        lead.email_candidates = ranked
        lead.set("email", ranked[0], source)
        stats.emails_found += 1


async def enrich_all(leads: list[Lead], ctx: BrowserContext, stats: RunStats, concurrency: int = 8) -> None:
    sem = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(timeout=15, follow_redirects=True, headers=HEADERS) as client:
        async def one(lead: Lead):
            async with sem:
                await enrich_lead(lead, client, ctx, stats)

        await asyncio.gather(*(one(l) for l in leads))
