"""Step 1: collect business listings from a directory with Playwright.

- Config-driven selectors (sources.toml), so a new directory is a config change
- Accepts the cookie banner once and saves the session (storage state) for later runs
- Blocks images/fonts/media to cut bandwidth (and proxy cost)
- Retries 429/403/5xx/timeouts with exponential backoff (honours Retry-After)
- Detects block pages ("captcha", "unusual traffic") and treats them as failures
"""

from __future__ import annotations

import asyncio
import random
from pathlib import Path
from typing import AsyncIterator

from playwright.async_api import Browser, BrowserContext, Page
from playwright.async_api import TimeoutError as PWTimeout

from .runstats import RunStats

BLOCK_MARKERS = ("captcha", "unusual traffic", "are you a robot", "access denied")
SKIP_RESOURCES = {"image", "font", "media"}

EXTRACT_JS = """
(cards, spec) => cards.map(card => {
  const out = {};
  for (const [key, sel] of Object.entries(spec)) {
    const [css, attr] = sel.split('@');
    const el = css ? card.querySelector(css) : card;
    out[key] = el ? (attr ? (el.getAttribute(attr) || '') : el.textContent.trim()) : '';
  }
  return out;
})
"""


class BlockedError(Exception):
    pass


async def new_context(browser: Browser, state_path: Path) -> BrowserContext:
    ctx = await browser.new_context(
        storage_state=str(state_path) if state_path.exists() else None,
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
        viewport={"width": 1280, "height": 900},
    )

    async def route(r):
        if r.request.resource_type in SKIP_RESOURCES:
            await r.abort()
        else:
            await r.continue_()

    await ctx.route("**/*", route)
    return ctx


async def goto_with_retry(page: Page, url: str, stats: RunStats, stage: str, attempts: int = 4, base_delay: float = 1.0):
    last_error = ""
    for attempt in range(1, attempts + 1):
        try:
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            status = resp.status if resp else 0
            if status in (403, 429) or status >= 500:
                retry_after = (resp.headers.get("retry-after") if resp else None) or ""
                raise BlockedError(f"HTTP {status}" + (f" (Retry-After {retry_after}s)" if retry_after else ""))
            body = (await page.content()).lower()
            if any(m in body for m in BLOCK_MARKERS):
                raise BlockedError("block page detected")
            if resp:
                stats.bytes_downloaded += len(await resp.body())
            if attempt > 1:
                stats.fail(stage, url, last_error, attempt, recovered=True)
            return resp
        except (BlockedError, PWTimeout) as exc:
            last_error = str(exc)
            if attempt == attempts:
                stats.fail(stage, url, last_error, attempt, recovered=False)
                raise
            stats.retries += 1
            wait = base_delay * (2 ** (attempt - 1)) + random.uniform(0, 0.5)
            if "Retry-After" in last_error:
                try:
                    wait = max(wait, float(last_error.split("Retry-After ")[1].rstrip("s)")))
                except ValueError:
                    pass
            print(f"   ↻ {url} -> {last_error}; retry {attempt}/{attempts - 1} in {wait:.1f}s")
            await asyncio.sleep(wait)


async def collect_listings(ctx: BrowserContext, src: dict, city: str, industry: str, limit: int,
                           stats: RunStats, state_path: Path) -> AsyncIterator[dict]:
    page = await ctx.new_page()
    url = src["start_url"].format(city=city, industry=industry)
    spec = dict(src["fields"])
    spec["website"] = src["website"]
    seen = 0
    try:
        while url and seen < limit:
            try:
                await goto_with_retry(page, url, stats, "listing", base_delay=src.get("retry_base_seconds", 1.0))
            except (BlockedError, PWTimeout):
                print(f"   ✗ giving up on {url}")
                break
            stats.listing_pages += 1

            consent = src.get("consent_button")
            if consent and await page.locator(consent).count():
                await page.locator(consent).first.click()
                await page.wait_for_load_state("domcontentloaded")
                await page.wait_for_selector(src["card"], timeout=15_000)
                await ctx.storage_state(path=str(state_path))  # next runs skip the banner
                print("   ✓ accepted cookie banner, session saved")

            rows = await page.eval_on_selector_all(src["card"], EXTRACT_JS, spec)
            for row in rows:
                if seen >= limit:
                    break
                row["website"] = await page.evaluate("(h) => h ? new URL(h, location.href).href : ''", row.get("website") or "")
                row["listing_url"] = page.url
                seen += 1
                stats.listings_collected += 1
                yield row

            nxt = ""
            if src.get("next"):
                css, _, attr = src["next"].partition("@")
                loc = page.locator(css)
                if await loc.count():
                    href = await loc.first.get_attribute(attr or "href")
                    nxt = await page.evaluate("(h) => new URL(h, location.href).href", href) if href else ""
            url = nxt
            await asyncio.sleep(src.get("delay_seconds", 1.0))  # be polite
    finally:
        await page.close()
