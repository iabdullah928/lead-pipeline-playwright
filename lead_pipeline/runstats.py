"""Counters and the failure log for one pipeline run."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .models import now


@dataclass
class Failure:
    stage: str
    url: str
    error: str
    attempts: int
    recovered: bool
    at: str = field(default_factory=now)


@dataclass
class RunStats:
    started: float = field(default_factory=time.perf_counter)
    listing_pages: int = 0
    listings_collected: int = 0
    duplicates_removed: int = 0
    unique_leads: int = 0
    with_website: int = 0
    websites_fetched: int = 0
    website_pages: int = 0
    browser_fallbacks: int = 0
    emails_found: int = 0
    emails_mx_ok: int = 0
    retries: int = 0
    bytes_downloaded: int = 0
    stage_seconds: dict[str, float] = field(default_factory=dict)
    failures: list[Failure] = field(default_factory=list)

    def fail(self, stage: str, url: str, error: str, attempts: int, recovered: bool) -> None:
        self.failures.append(Failure(stage, url, error[:300], attempts, recovered))

    def timed(self, stage: str):
        stats = self

        class _T:
            def __enter__(self):
                self.t = time.perf_counter()

            def __exit__(self, *exc):
                stats.stage_seconds[stage] = round(stats.stage_seconds.get(stage, 0) + time.perf_counter() - self.t, 2)

        return _T()

    @property
    def elapsed(self) -> float:
        return time.perf_counter() - self.started

    def summary(self) -> dict:
        recovered = sum(f.recovered for f in self.failures)
        total_pages = self.listing_pages + self.website_pages
        return {
            "listings_collected": self.listings_collected,
            "duplicates_removed": self.duplicates_removed,
            "unique_leads": self.unique_leads,
            "with_website": self.with_website,
            "emails_found": self.emails_found,
            "email_found_rate": round(self.emails_found / self.with_website, 3) if self.with_website else 0,
            "emails_mx_ok": self.emails_mx_ok,
            "mx_ok_rate": round(self.emails_mx_ok / self.emails_found, 3) if self.emails_found else 0,
            "listing_pages": self.listing_pages,
            "website_pages": self.website_pages,
            "browser_fallbacks": self.browser_fallbacks,
            "pages_per_lead": round(total_pages / self.unique_leads, 2) if self.unique_leads else 0,
            "avg_kb_per_page": round(self.bytes_downloaded / total_pages / 1024, 1) if total_pages else 0,
            "retries": self.retries,
            "failures_recovered": recovered,
            "failures_unrecovered": len(self.failures) - recovered,
            "runtime_seconds": round(self.elapsed, 1),
            "stage_seconds": self.stage_seconds,
        }
