"""Runs the real pipeline (real browser) against the bundled demo directory."""

import csv
import json

import pytest

from demo_site.data import build
from demo_site.server import serve
from lead_pipeline.pipeline import run


@pytest.fixture(scope="module")
def demo_url():
    server = serve(port=0)
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


async def test_pipeline_on_demo_directory(demo_url, tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_BASE_URL", demo_url)
    try:
        summary = await run("demo", ["austin"], ["dentist", "plumber"], 80, tmp_path / "out", tmp_path / "db.sqlite")
    except Exception as exc:  # pragma: no cover
        if "Executable doesn't exist" in str(exc):
            pytest.skip("Run `playwright install chromium` (or set BROWSER_CHANNEL=chrome)")
        raise

    truth = {b["domain"]: b for b in build()["businesses"] if "duplicate_of" not in b}
    rows = list(csv.DictReader(open(tmp_path / "out" / "leads.csv")))

    listed = [b for b in build()["businesses"] if b["city"] == "austin" and b["category"] in ("dentist", "plumber")]
    assert summary["listings_collected"] == len(listed)    # includes cross-listed duplicates
    assert summary["unique_leads"] == len(rows) == len(listed) - summary["duplicates_removed"]
    assert summary["duplicates_removed"] == sum("duplicate_of" in b and any(
        o["id"] == b["duplicate_of"] for o in listed) for b in listed)
    assert summary["failures_recovered"] >= 2              # the 429 on page 3 of each listing
    assert len({r["domain"] for r in rows if r["domain"]}) == sum(1 for r in rows if r["domain"])  # no duplicate domains

    findable = {"mailto_home", "contact_text", "obfuscated", "js_rendered"}
    for r in rows:
        t = truth.get(r["domain"])
        if not t:
            continue
        assert r["phone"] == t["phone_e164"]
        assert r["email"] == (t["email"] if t["email_style"] in findable else ""), (r["domain"], t["email_style"])
        if r["email"]:
            assert r["email_source_url"].startswith(demo_url)
            assert r["email_status"] == ("mx_ok" if t["has_mx"] else "no_mx")

    report = (tmp_path / "out" / "run_report.md").read_text()
    assert "Estimated cost at scale" in report and "250,000" in report
    assert json.loads((tmp_path / "out" / "run_summary.json").read_text())["run_id"]
