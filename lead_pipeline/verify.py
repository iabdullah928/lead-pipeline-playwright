"""Email verification: syntax + MX record lookup (free), cached per domain.

An MX record means the domain can receive mail. It does not prove the
mailbox exists. For bounce rates under 1%, plug a paid verifier
(ZeroBounce, NeverBounce, MillionVerifier…) into `ApiVerifier`.
"""

from __future__ import annotations

import os
from functools import lru_cache

import dns.exception
import dns.resolver

FREE_PROVIDERS = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "icloud.com", "aol.com"}


class DnsResolver:
    def __init__(self, timeout: float = 5.0):
        self.r = dns.resolver.Resolver()
        self.r.lifetime = timeout

    @lru_cache(maxsize=50_000)
    def mx(self, domain: str) -> str:
        try:
            answers = self.r.resolve(domain, "MX")
            return "mx_ok" if len(answers) else "no_mx"
        except dns.resolver.NXDOMAIN:
            return "no_domain"
        except (dns.resolver.NoAnswer, dns.resolver.NoNameservers):
            return "no_mx"
        except dns.exception.DNSException:
            return "dns_error"


class DemoResolver:
    """For the bundled demo site: .test domains can't resolve, so MX answers come from the demo data."""

    def __init__(self):
        from demo_site.server import MX_DOMAINS

        self.ok = MX_DOMAINS

    def mx(self, domain: str) -> str:
        return "mx_ok" if domain in self.ok else "no_mx"


def get_resolver(kind: str = "dns"):
    return DemoResolver() if kind == "demo" else DnsResolver()


def verify_email(email: str, resolver) -> str:
    if not email or "@" not in email:
        return "missing"
    domain = email.rsplit("@", 1)[1].lower()
    status = resolver.mx(domain)
    if status == "mx_ok" and domain in FREE_PROVIDERS:
        return "mx_ok_free_provider"
    return status


class ApiVerifier:
    """Optional hook for a paid mailbox verifier. Not used unless VERIFIER_API_KEY is set."""

    def __init__(self):
        self.key = os.getenv("VERIFIER_API_KEY", "")

    @property
    def enabled(self) -> bool:
        return bool(self.key)

    def verify(self, email: str) -> str:  # pragma: no cover - depends on vendor
        raise NotImplementedError("Wire in your verifier's API here (one HTTP call per email).")
