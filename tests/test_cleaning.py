import pytest

from lead_pipeline.clean import clean_company_name, domain_from_url, fix_capitals, normalize_phone, strip_emojis
from lead_pipeline.cost import cost_table_md, estimate
from lead_pipeline.emails import contact_links, extract_emails, rank_emails
from lead_pipeline.models import Deduper, Lead
from lead_pipeline.verify import verify_email


@pytest.mark.parametrize("raw, expected", [
    ("BRIGHT SMILES LLC", "Bright Smiles"),
    ("Riverbend Dental Studio Corp ❄️", "Riverbend Dental Studio"),
    ("rapid plumbing & drain, LLC 🔧", "Rapid Plumbing & Drain"),
    ("  Lone  Star   Rooter Inc. ", "Lone Star Rooter"),
    ("ARCTIC HVAC OF AUSTIN PLLC", "Arctic HVAC of Austin"),
    ("harper cpa ltd", "Harper CPA"),
    ("o'brien & mcdonald co.", "O'Brien & McDonald"),
    ("iFix Phones", "iFix Phones"),            # deliberate mixed case is kept
    ("Smith & Co.", "Smith"),
    ("Corp", "Corp"),                          # never strip a name down to nothing
])
def test_clean_company_name(raw, expected):
    assert clean_company_name(raw) == expected


def test_emoji_and_capitals():
    assert strip_emojis("Pearl ✨ Dental 🦷").split() == ["Pearl", "Dental"]
    assert fix_capitals("THE BEST OF TEXAS") == "The Best of Texas"


@pytest.mark.parametrize("raw", ["(512) 555-0137", "512-555-0137", "512.555.0137", "+1 512 555 0137", "15125550137"])
def test_phone_formats_normalize_to_e164(raw):
    assert normalize_phone(raw) == "+15125550137"


def test_bad_phone():
    assert normalize_phone("call us") == "" and normalize_phone("12") == ""


def test_domain_from_url():
    assert domain_from_url("https://WWW.Example.com/contact") == "example.com"
    assert domain_from_url("example.com") == "example.com"
    assert domain_from_url("http://127.0.0.1:8099/site/www.acme.test/", path_domain=True) == "acme.test"


def test_extract_emails_all_styles():
    html = """
      <a href="mailto:Info@Acme.test?subject=Hi">Info@Acme.test</a>
      <p>Sales: sales@acme.test.</p>
      <p>Write to office [at] acme [dot] test</p>
      <p>Encoded: hello&#64;acme.test</p>
      <img src="/img/logo@2x.png"> noreply@acme.test  someone@example.com
    """
    assert extract_emails(html) == ["info@acme.test", "sales@acme.test", "hello@acme.test", "office@acme.test"]


def test_js_concatenated_email_is_not_matched_in_raw_html():
    assert extract_emails("""<script>x = 'info' + '@' + 'acme.test'</script>""") == []


def test_rank_and_contact_links():
    assert rank_emails(["me@gmail.com", "x@other.test", "info@acme.test"], "acme.test")[0] == "info@acme.test"
    html = '<a href="/about">About</a><a href="/contact-us">Contact us</a><a href="https://elsewhere.test/contact">x</a><a href="mailto:a@b.c">m</a>'
    assert contact_links(html, "http://acme.test/") == ["http://acme.test/contact-us", "http://acme.test/about"]


def test_dedupe_by_domain_or_phone_merges_fields():
    d = Deduper()
    a = Lead(name="Bright Smiles", domain="brightsmiles.test", phone="", category="dentist", listing_urls=["u1"])
    b = Lead(name="Bright Smiles", domain="brightsmiles.test", phone="+15125550100", category="hvac", listing_urls=["u2"])
    c = Lead(name="Other", domain="", phone="+15125550100", listing_urls=["u3"])   # same phone, no website
    e = Lead(name="Different", domain="different.test", phone="+15125550199")
    for lead in (a, b, c, e):
        d.add(lead)
    assert d.duplicates == 2 and len(d.leads) == 2
    merged = d.leads[0]
    assert merged.phone == "+15125550100" and merged.category == "dentist; hvac" and merged.listing_urls == ["u1", "u2", "u3"]


def test_provenance_is_recorded():
    lead = Lead()
    lead.set("email", "info@acme.test", "http://acme.test/contact")
    assert lead.provenance["email"]["url"] == "http://acme.test/contact" and lead.provenance["email"]["at"]
    assert lead.to_row()["email_source_url"] == "http://acme.test/contact"


class FakeResolver:
    def mx(self, domain):
        return {"acme.test": "mx_ok", "gmail.com": "mx_ok"}.get(domain, "no_mx")


def test_verify_email():
    r = FakeResolver()
    assert verify_email("info@acme.test", r) == "mx_ok"
    assert verify_email("me@gmail.com", r) == "mx_ok_free_provider"
    assert verify_email("x@dead.test", r) == "no_mx"
    assert verify_email("", r) == "missing"


def test_cost_scales_linearly_and_prints_assumptions():
    m = {"pages_per_lead": 2, "avg_kb_per_page": 100, "unique_leads": 100, "browser_fallbacks": 5, "email_found_rate": 0.8}
    small, big = estimate(1_000, m), estimate(250_000, m)
    assert abs(big["total_usd"] / small["total_usd"] - 250) < 1
    assert "Assumptions:" in cost_table_md(m)
