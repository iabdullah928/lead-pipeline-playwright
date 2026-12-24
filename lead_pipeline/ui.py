"""Results explorer: the funnel, every lead with where each field came from, failures and cost.

    python -m lead_pipeline ui              # http://localhost:8600

Standard library only, so it runs wherever the pipeline runs.
"""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .cost import Assumptions, estimate
from .store import CSV_COLUMNS

STATIC = Path(__file__).parent / "static"
TYPES = {".html": "text/html; charset=utf-8", ".woff2": "font/woff2", ".svg": "image/svg+xml"}


class App:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)

    def _db(self) -> sqlite3.Connection:
        db = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        return db

    def runs(self) -> list[dict]:
        with closing(self._db()) as db:
            rows = db.execute("SELECT * FROM runs ORDER BY started_at DESC").fetchall()
        return [{"id": r["id"], "started_at": r["started_at"], "params": json.loads(r["params"]),
                 "summary": json.loads(r["summary"])} for r in rows]

    def run(self, run_id: str | None = None) -> dict | None:
        runs = self.runs()
        if not runs:
            return None
        run = next((r for r in runs if r["id"] == run_id), runs[0])
        with closing(self._db()) as db:
            fails = [dict(f) for f in db.execute("SELECT stage, url, error, attempts, recovered, at FROM failures WHERE run_id=? ORDER BY id", (run["id"],))]
        for f in fails:
            f["recovered"] = bool(f["recovered"])
        a = Assumptions()
        return {**run, "runs": [{"id": r["id"], "started_at": r["started_at"]} for r in runs], "failures": fails,
                "synthetic": run["params"].get("source") == "demo",
                "cost": {"assumptions": asdict(a), "rows": [estimate(n, run["summary"], a) for n in (1_000, 50_000, 250_000)]}}

    def leads(self) -> list[dict]:
        with closing(self._db()) as db:
            rows = db.execute("SELECT * FROM leads ORDER BY city, name").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for k in ("email_candidates", "listing_urls", "provenance"):
                d[k] = json.loads(d[k] or ("{}" if k == "provenance" else "[]"))
            out.append(d)
        return out

    def leads_csv(self) -> bytes:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for d in self.leads():
            w.writerow({**d, "email_source_url": d["provenance"].get("email", {}).get("url", ""),
                        "scraped_at": d["provenance"].get("name", {}).get("at", ""),
                        "listing_urls": " ".join(d["listing_urls"]), "email_candidates": " ".join(d["email_candidates"])})
        return buf.getvalue().encode("utf-8-sig")  # BOM so Excel opens it as UTF-8


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(body)))
            self.send_header("cache-control", "no-store" if "json" in ctype or "html" in ctype else "max-age=86400")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data):
            self._send(code, json.dumps(data).encode(), "application/json")

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/api/run":
                run = app.run((q.get("id") or [None])[0])
                return self._json(200, run) if run else self._json(404, {"error": "No runs yet. Run the pipeline first: python -m lead_pipeline run ..."})
            if u.path == "/api/leads":
                return self._json(200, {"leads": app.leads()})
            if u.path == "/leads.csv":
                return self._send(200, app.leads_csv(), "text/csv; charset=utf-8", {"content-disposition": 'attachment; filename="leads.csv"'})
            m = re.fullmatch(r"/static/([\w./-]+)", u.path)
            if m and ".." not in m.group(1):
                f = STATIC / m.group(1)
                if f.is_file():
                    return self._send(200, f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream"))
                return self._send(404, b"not found", "text/plain")
            if u.path in ("/", "/index.html"):
                return self._send(200, (STATIC / "explorer.html").read_bytes(), TYPES[".html"])
            self._send(404, b"not found", "text/plain")

    return Handler


def serve(db: str | Path = "data/leads.sqlite", port: int = 8600, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    if not Path(db).exists():
        raise SystemExit(f"{db} not found. Run the pipeline first, e.g.\n  python -m lead_pipeline run --source demo --city austin --industry dentist")
    return ThreadingHTTPServer((host, port), make_handler(App(db)))


def main(db: str = "data/leads.sqlite", port: int = 8600) -> None:
    server = serve(db, port)
    print(f"Results explorer on http://localhost:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
