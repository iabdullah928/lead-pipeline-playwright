"""Deterministic synthetic businesses for the bundled demo directory.

Everything here is fake: names are generated, domains use the reserved
`.test` TLD, phone numbers use the fictional 555-01XX range. The data is
deliberately messy (ALL CAPS, emojis, legal suffixes, mixed phone formats,
cross-listed duplicates) so the cleaning and dedupe steps have real work to do.
"""

from __future__ import annotations

import random
import re

CITIES = {"austin": ("Austin", "TX", ["512", "737", "254"]), "dallas": ("Dallas", "TX", ["214", "469", "972"])}
CATEGORIES = {
    "dentist": (["Smile", "Bright", "Family", "Gentle", "Pearl", "Lakeside", "Summit", "Oak", "Cedar", "Riverbend"],
                ["Dental", "Dentistry", "Dental Care", "Dental Studio", "Smiles"]),
    "plumber": (["Rapid", "Lone Star", "Ace", "Blue Wave", "Reliable", "Pipeline", "Copper", "Hometown", "Trusty", "Metro"],
                ["Plumbing", "Plumbing & Drain", "Rooter", "Plumbing Services", "Pipe Works"]),
    "hvac": (["Arctic", "Comfort", "Polar", "Breeze", "AirPro", "Climate", "Frost", "Sunbelt", "Cool Air", "Precision"],
             ["Heating & Air", "HVAC", "Air Conditioning", "Mechanical", "Comfort Systems"]),
    "accountant": (["Harper", "Whitfield", "Lone Oak", "Keystone", "Ledger", "Brightline", "Granite", "Patel", "Nguyen", "Garcia"],
                   ["CPA", "Accounting", "Tax & Advisory", "Bookkeeping", "Financial"]),
}
SUFFIXES = ["", "", "", " LLC", " Inc.", ", LLC", " Co.", " PLLC", " Ltd", " Corp"]
EMOJIS = ["", "", "", "", " 🦷", " ⭐", " 🔧", " ❄️", " ✨", " 🏆"]
STREETS = ["Congress Ave", "Lamar Blvd", "Main St", "Elm St", "Commerce St", "Oak Lawn Ave", "Burnet Rd", "Ross Ave"]

# How each business publishes its email
EMAIL_STYLES = ["mailto_home"] * 40 + ["contact_text"] * 25 + ["obfuscated"] * 10 + ["js_rendered"] * 7 + ["none"] * 13 + ["broken_site"] * 3 + ["no_website"] * 2


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _phone_formats(area: str, line: str) -> list[str]:
    return [f"({area}) 555-{line}", f"{area}-555-{line}", f"{area}.555.{line}", f"+1 {area} 555 {line}", f"1{area}555{line}"]


def build(seed: int = 7, per_listing: int = 65) -> dict:
    rng = random.Random(seed)
    businesses: list[dict] = []
    used_names: set[str] = set()

    for city_key, (city, state, codes) in CITIES.items():
        phone_pool = [(a, f"01{n:02d}") for a in codes for n in range(100)]  # unique per city
        rng.shuffle(phone_pool)
        for cat, (firsts, lasts) in CATEGORIES.items():
            for _ in range(per_listing):
                while True:
                    base = f"{rng.choice(firsts)} {rng.choice(lasts)}"
                    if rng.random() < 0.35:
                        base = f"{city} {base}" if rng.random() < 0.5 else f"{base} of {city}"
                    if base not in used_names:
                        used_names.add(base)
                        break
                area, line = phone_pool.pop()
                domain = f"{_slug(base)}.test"
                style = rng.choice(EMAIL_STYLES)
                role = rng.choice(["info", "hello", "office", "contact", "frontdesk"])
                businesses.append({
                    "id": len(businesses) + 1,
                    "city": city_key,
                    "category": cat,
                    "clean_name": base,
                    "display_name": _messy(rng, base),
                    "phone_display": rng.choice(_phone_formats(area, line)),
                    "phone_e164": f"+1{area}555{line}",
                    "address": f"{rng.randint(100, 9999)} {rng.choice(STREETS)}, {city}, {state} {rng.randint(73301, 75398)}",
                    "domain": domain,
                    "email": f"{role}@{domain}",
                    "email_style": style,
                    "has_mx": rng.random() > 0.06,
                })

    # Cross-listed duplicates: the same business appearing under a second category
    # with different formatting (and sometimes a "www." website or another phone format).
    dupes = []
    for original in rng.sample(businesses, 40):
        other_cat = rng.choice([c for c in CATEGORIES if c != original["category"]])
        d = dict(original)
        d.update(id=len(businesses) + len(dupes) + 1, category=other_cat, duplicate_of=original["id"],
                 display_name=_messy(rng, original["clean_name"]),
                 phone_display=rng.choice(_phone_formats(original["phone_e164"][2:5], original["phone_e164"][-4:])),
                 www=rng.random() < 0.5)
        dupes.append(d)
    businesses.extend(dupes)
    return {"businesses": businesses}


def _messy(rng: random.Random, name: str) -> str:
    out = name + rng.choice(SUFFIXES) + rng.choice(EMOJIS)
    r = rng.random()
    if r < 0.15:
        out = out.upper()
    elif r < 0.25:
        out = out.lower()
    if rng.random() < 0.1:
        out = "  " + out.replace(" ", "  ", 1) + " "
    return out
