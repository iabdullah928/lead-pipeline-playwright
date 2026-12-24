"""The lead record and duplicate merging.

Every field carries provenance: the URL it came from and when it was read.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Lead:
    name: str = ""
    name_raw: str = ""
    category: str = ""
    city: str = ""
    phone: str = ""
    phone_raw: str = ""
    address: str = ""
    website: str = ""
    domain: str = ""
    email: str = ""
    email_status: str = ""
    email_candidates: list[str] = field(default_factory=list)
    listing_urls: list[str] = field(default_factory=list)
    provenance: dict[str, dict] = field(default_factory=dict)  # field -> {"url": ..., "at": ...}

    def set(self, name: str, value, url: str) -> None:
        setattr(self, name, value)
        if value not in ("", None, []):
            self.provenance[name] = {"url": url, "at": now()}

    @property
    def keys(self) -> list[str]:
        out = []
        if self.domain:
            out.append(f"domain:{self.domain}")
        if self.phone:
            out.append(f"phone:{self.phone}")
        if not out:
            out.append(f"name:{self.name.lower()}|{self.city}")
        return out

    def merge(self, other: "Lead") -> None:
        """Fill empty fields from a duplicate listing; keep track of every listing it appeared on."""
        for f in ("name", "name_raw", "phone", "phone_raw", "address", "website", "domain", "email"):
            if not getattr(self, f) and getattr(other, f):
                setattr(self, f, getattr(other, f))
                if f in other.provenance:
                    self.provenance[f] = other.provenance[f]
        if other.category and other.category not in self.category.split("; "):
            self.category = f"{self.category}; {other.category}" if self.category else other.category
        for u in other.listing_urls:
            if u not in self.listing_urls:
                self.listing_urls.append(u)

    def to_row(self) -> dict:
        d = asdict(self)
        d["email_candidates"] = "; ".join(self.email_candidates)
        d["listing_urls"] = " | ".join(self.listing_urls)
        d["email_source_url"] = self.provenance.get("email", {}).get("url", "")
        d["scraped_at"] = self.provenance.get("name", {}).get("at", "")
        d.pop("provenance")
        return d


class Deduper:
    """Merge listings that share a website domain OR a phone number."""

    def __init__(self):
        self.leads: list[Lead] = []
        self.index: dict[str, Lead] = {}
        self.duplicates = 0

    def add(self, lead: Lead) -> Lead:
        existing = next((self.index[k] for k in lead.keys if k in self.index), None)
        if existing:
            existing.merge(lead)
            self.duplicates += 1
            target = existing
        else:
            self.leads.append(lead)
            target = lead
        for k in target.keys:
            self.index.setdefault(k, target)
        return target
