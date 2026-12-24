"""Find contact emails in HTML: mailto links, plain text, and common obfuscations."""

from __future__ import annotations

import html as htmllib
import re
from urllib.parse import unquote, urljoin, urlparse

EMAIL_RE = re.compile(r"(?<![\w.+-])([a-z0-9][a-z0-9._%+-]{0,63}@[a-z0-9.-]+\.[a-z]{2,24})(?![\w-])", re.IGNORECASE)
MAILTO_RE = re.compile(r"""href\s*=\s*["']mailto:([^"'?#]+)""", re.IGNORECASE)
OBFUSCATED_RE = re.compile(
    r"([a-z0-9._%+-]+)\s*(?:\[|\(|\{)\s*at\s*(?:\]|\)|\})\s*([a-z0-9-]+(?:\s*(?:\[|\(|\{)\s*dot\s*(?:\]|\)|\})\s*[a-z0-9-]+)+)",
    re.IGNORECASE,
)
DOT_RE = re.compile(r"\s*(?:\[|\(|\{)\s*dot\s*(?:\]|\)|\})\s*", re.IGNORECASE)
LINK_RE = re.compile(r"""<a\s[^>]*href\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""", re.IGNORECASE | re.DOTALL)

JUNK_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js", ".ico")
JUNK_DOMAINS = {"example.com", "example.org", "domain.com", "email.com", "sentry.io", "wixpress.com", "sentry-next.wixpress.com", "yourdomain.com"}
JUNK_USERS = ("noreply", "no-reply", "donotreply", "do-not-reply", "postmaster", "webmaster", "abuse")
CONTACT_HINT = re.compile(r"contact|about|team|reach|get-in-touch", re.IGNORECASE)


def _valid(email: str) -> bool:
    email = email.lower()
    user, _, domain = email.partition("@")
    if email.endswith(JUNK_EXT) or domain in JUNK_DOMAINS or user.startswith(JUNK_USERS):
        return False
    if ".." in email or domain.startswith("-") or "." not in domain:
        return False
    return True


def extract_emails(page_html: str) -> list[str]:
    """All plausible emails on the page, in order of appearance, de-duplicated."""
    text = htmllib.unescape(page_html or "")
    found: list[str] = []
    found += [unquote(m).strip() for m in MAILTO_RE.findall(text)]
    found += EMAIL_RE.findall(re.sub(r"<[^>]+>", " ", text))
    for user, dom in OBFUSCATED_RE.findall(re.sub(r"<[^>]+>", " ", text)):
        found.append(f"{user}@{DOT_RE.sub('.', dom)}")
    seen, out = set(), []
    for e in found:
        e = e.lower().strip(".")
        if e not in seen and EMAIL_RE.fullmatch(e) and _valid(e):
            seen.add(e)
            out.append(e)
    return out


def rank_emails(emails: list[str], site_domain: str) -> list[str]:
    """Emails on the business's own domain first; generic free-mail last."""
    def score(e: str):
        dom = e.split("@")[1]
        own = dom == site_domain or dom.endswith("." + site_domain)
        free = dom in {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com"}
        return (0 if own else (2 if free else 1),)
    return sorted(emails, key=score)


def contact_links(page_html: str, base_url: str, limit: int = 2) -> list[str]:
    """Same-site links that look like contact/about pages."""
    host = urlparse(base_url).netloc
    out: list[str] = []
    for href, label in LINK_RE.findall(page_html or ""):
        if href.startswith(("mailto:", "tel:", "#", "javascript:")):
            continue
        if not (CONTACT_HINT.search(href) or CONTACT_HINT.search(re.sub(r"<[^>]+>", "", label))):
            continue
        url = urljoin(base_url, href)
        if urlparse(url).netloc == host and url not in out and url.rstrip("/") != base_url.rstrip("/"):
            out.append(url)
        if len(out) >= limit:
            break
    # prefer contact pages over about pages
    return sorted(out, key=lambda u: 0 if "contact" in u.lower() else 1)


def looks_js_rendered(page_html: str) -> bool:
    return "<script" in (page_html or "").lower()
