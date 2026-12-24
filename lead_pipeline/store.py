"""Storage: SQLite (upsert on domain/phone so re-runs don't duplicate) + CSV export."""

from __future__ import annotations

import csv
import json
import sqlite3
import uuid
from pathlib import Path

from .models import Lead, now
from .runstats import RunStats

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
  lead_key TEXT PRIMARY KEY,
  name TEXT, name_raw TEXT, category TEXT, city TEXT,
  phone TEXT, phone_raw TEXT, address TEXT, website TEXT, domain TEXT,
  email TEXT, email_status TEXT, email_candidates TEXT,
  listing_urls TEXT, provenance TEXT,
  first_seen TEXT, last_seen TEXT, last_run TEXT
);
CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, started_at TEXT, params TEXT, summary TEXT);
CREATE TABLE IF NOT EXISTS failures (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, stage TEXT, url TEXT,
  error TEXT, attempts INTEGER, recovered INTEGER, at TEXT
);
"""

CSV_COLUMNS = ["name", "category", "city", "phone", "address", "website", "domain", "email", "email_status",
               "email_source_url", "listing_urls", "scraped_at", "name_raw", "phone_raw", "email_candidates"]


class Store:
    def __init__(self, path: str | Path = "data/leads.sqlite"):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def save_run(self, params: dict, leads: list[Lead], stats: RunStats) -> str:
        run_id = uuid.uuid4().hex[:8]
        ts = now()
        for lead in leads:
            key = lead.keys[0]
            row = self.db.execute("SELECT first_seen FROM leads WHERE lead_key=?", (key,)).fetchone()
            self.db.execute(
                """INSERT OR REPLACE INTO leads VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (key, lead.name, lead.name_raw, lead.category, lead.city, lead.phone, lead.phone_raw, lead.address,
                 lead.website, lead.domain, lead.email, lead.email_status, json.dumps(lead.email_candidates),
                 json.dumps(lead.listing_urls), json.dumps(lead.provenance), row["first_seen"] if row else ts, ts, run_id),
            )
        for f in stats.failures:
            self.db.execute("INSERT INTO failures (run_id, stage, url, error, attempts, recovered, at) VALUES (?,?,?,?,?,?,?)",
                            (run_id, f.stage, f.url, f.error, f.attempts, int(f.recovered), f.at))
        self.db.execute("INSERT INTO runs VALUES (?,?,?,?)", (run_id, ts, json.dumps(params), json.dumps(stats.summary())))
        self.db.commit()
        return run_id

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM leads").fetchone()[0]


def write_csv(path: Path, leads: list[Lead]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for lead in leads:
            w.writerow(lead.to_row())


def write_failures_csv(path: Path, stats: RunStats) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["stage", "url", "error", "attempts", "recovered", "at"])
        for f in stats.failures:
            w.writerow([f.stage, f.url, f.error, f.attempts, f.recovered, f.at])
