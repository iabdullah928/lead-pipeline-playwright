import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from lead_pipeline.models import Lead
from lead_pipeline.runstats import RunStats
from lead_pipeline.store import Store
from lead_pipeline.ui import STATIC, App, make_handler


@pytest.fixture
def explorer(tmp_path):
    db = tmp_path / "leads.sqlite"
    a = Lead(category="dentist", city="austin", name_raw="BRIGHT SMILES LLC", phone_raw="512-555-0177", email_status="mx_ok")
    a.set("name", "Bright Smiles", "https://dir.example/d?page=1")
    a.set("phone", "+15125550177", "https://dir.example/d?page=1")
    a.set("domain", "bright-smiles.example", "https://dir.example/d?page=1")
    a.set("email", "hi@bright-smiles.example", "https://bright-smiles.example/contact")
    a.listing_urls = ["https://dir.example/d?page=1", "https://dir.example/p?page=2"]
    b = Lead(category="plumber", city="dallas", email_status="no_website")
    b.set("name", "Pipe Pros", "https://dir.example/p?page=1")
    stats = RunStats(listings_collected=3, duplicates_removed=1, unique_leads=2, with_website=1, emails_found=1, emails_mx_ok=1)
    stats.fail("website", "https://pipe-pros.example/", "HTTP 500", 3, False)
    Store(db).save_run({"source": "demo", "cities": ["austin", "dallas"], "industries": ["dentist", "plumber"]}, [a, b], stats)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(db)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def get(url):
    with urllib.request.urlopen(url) as r:
        return r.headers.get("content-type"), r.read()


def test_run_summary_failures_and_cost(explorer):
    run = json.loads(get(explorer + "/api/run")[1])
    assert run["summary"]["unique_leads"] == 2 and run["synthetic"] is True
    assert run["failures"] == [{"stage": "website", "url": "https://pipe-pros.example/", "error": "HTTP 500", "attempts": 3, "recovered": False, "at": run["failures"][0]["at"]}]
    assert [r["records"] for r in run["cost"]["rows"]] == [1000, 50000, 250000]


def test_leads_carry_provenance(explorer):
    leads = json.loads(get(explorer + "/api/leads")[1])["leads"]
    bright = next(l for l in leads if l["name"] == "Bright Smiles")
    assert bright["provenance"]["email"]["url"] == "https://bright-smiles.example/contact"
    assert bright["name_raw"] == "BRIGHT SMILES LLC" and len(bright["listing_urls"]) == 2


def test_csv_download_and_page(explorer):
    ctype, body = get(explorer + "/leads.csv")
    assert "text/csv" in ctype and body.decode("utf-8-sig").splitlines()[0].startswith("name,category,city")
    assert b"Lead pipeline" in get(explorer + "/")[1]
    font = next(STATIC.glob("fonts/*.woff2")).name
    assert get(f"{explorer}/static/fonts/{font}")[0] == "font/woff2"
