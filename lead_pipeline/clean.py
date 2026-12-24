"""Data cleaning: names, capitals, company suffixes, emojis, phones, domains."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse

import phonenumbers

SUFFIX_RE = re.compile(
    r"(?:[\s,]+(?:l\.?l\.?c|inc(?:orporated)?|ltd|limited|co|corp(?:oration)?|p\.?l\.?l\.?c|plc|llp|lp|gmbh|pvt\.?\s*ltd|pty\.?\s*ltd)\.?)+\s*$",
    re.IGNORECASE,
)
SMALL_WORDS = {"of", "and", "the", "in", "at", "for", "on", "by", "a", "an", "to"}
KEEP_UPPER = {"HVAC", "CPA", "AC", "USA", "TX", "LLP", "PC", "DDS", "MD", "IT", "BBQ", "AV", "HR", "ABC", "PLLC"}


def strip_emojis(text: str) -> str:
    out = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat in {"So", "Sk", "Cs", "Co"} or ch in "\u200d\ufe0f\ufe0e" or 0x1F000 <= ord(ch) <= 0x1FAFF:
            continue
        out.append(ch)
    return "".join(out)


def collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def remove_company_suffix(name: str) -> str:
    cleaned = SUFFIX_RE.sub("", name).strip()
    return cleaned.rstrip(",&-– ").strip() or name.strip()


def _cap_word(word: str, first: bool) -> str:
    if word.upper() in KEEP_UPPER:
        return word.upper()
    lower = word.lower()
    if not first and lower in SMALL_WORDS:
        return lower
    if lower.startswith("mc") and len(lower) > 2:
        return "Mc" + lower[2:].capitalize()
    if "'" in lower:  # o'brien -> O'Brien
        return "'".join(p.capitalize() for p in lower.split("'"))
    if "-" in lower:
        return "-".join(_cap_word(p, True) for p in lower.split("-"))
    return lower.capitalize()


def fix_capitals(name: str) -> str:
    """Only rewrite names that are ALL CAPS or all lowercase; keep deliberate mixed case (e.g. 'iFix', 'McAllen')."""
    letters = [c for c in name if c.isalpha()]
    if letters and not (all(c.isupper() for c in letters) or all(c.islower() for c in letters)):
        return name
    words = name.split(" ")
    return " ".join(_cap_word(w, i == 0) for i, w in enumerate(words))


def clean_company_name(raw: str) -> str:
    name = collapse_ws(strip_emojis(raw or ""))
    name = remove_company_suffix(name)
    name = fix_capitals(name)
    return collapse_ws(name)


def normalize_phone(raw: str, region: str = "US") -> str:
    """Return E.164 (+15125550123) or '' if it can't be a phone number."""
    if not raw:
        return ""
    try:
        num = phonenumbers.parse(raw, region)
    except phonenumbers.NumberParseException:
        return ""
    if not phonenumbers.is_possible_number(num):
        return ""
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


def domain_from_url(url: str, path_domain: bool = False) -> str:
    """'https://www.Example.com/contact' -> 'example.com'.
    path_domain=True is for the bundled demo site, where websites live at /site/<domain>/."""
    if not url:
        return ""
    parsed = urlparse(url if "://" in url else f"http://{url}")
    host = parsed.hostname or ""
    if path_domain:
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] == "site":
            host = parts[1]
    host = host.lower().strip(".")
    return host[4:] if host.startswith("www.") else host
