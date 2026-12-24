"""Local demo business directory + business websites, for offline demos and tests.

    python -m demo_site.server            # http://127.0.0.1:8099

Behaves like a real target on purpose:
- cookie-consent overlay you must click before listings show (saved sessions skip it)
- paginated listings, 20 per page
- page 3 of each listing answers 429 Too Many Requests the first time (recovery demo)
- every listing page has a small random delay
- business websites with emails in different places: mailto links, contact pages,
  "info [at] domain [dot] test" obfuscation, and JavaScript-rendered emails
- a few websites that always return 500
"""

from __future__ import annotations

import argparse
import html
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .data import build

PER_PAGE = 20
DATA = build()["businesses"]
BY_DOMAIN = {b["domain"]: b for b in DATA if "duplicate_of" not in b}
MX_DOMAINS = {b["domain"] for b in DATA if b["has_mx"]}


def page(title: str, body: str, extra_head: str = "") -> bytes:
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>{extra_head}
<style>body{{font-family:system-ui;max-width:900px;margin:30px auto;padding:0 16px}}
.listing-card{{border:1px solid #ddd;border-radius:8px;padding:12px;margin:10px 0}}
#cookie-banner{{position:fixed;inset:0;background:rgba(0,0,0,.6);display:flex;align-items:center;justify-content:center}}
#cookie-banner div{{background:#fff;padding:24px;border-radius:8px}}</style></head>
<body>{body}</body></html>""".encode()


class State:
    lock = threading.Lock()
    rate_limited: set[str] = set()
    requests = 0


class Handler(BaseHTTPRequestHandler):
    server_version = "DemoDirectory/1.0"

    def log_message(self, *args):  # quiet
        pass

    def send(self, status: int, body: bytes, ctype: str = "text/html; charset=utf-8", headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        with State.lock:
            State.requests += 1
        url = urlparse(self.path)
        parts = [p for p in url.path.split("/") if p]
        if url.path == "/":
            return self.send(200, page("Demo Business Directory", "<h1>Demo Business Directory</h1><p>Synthetic data for scraper demos.</p>"))
        if url.path == "/robots.txt":
            return self.send(200, b"User-agent: *\nAllow: /\nCrawl-delay: 1\n", "text/plain")
        if url.path == "/directory":
            return self.directory(parse_qs(url.query))
        if parts and parts[0] == "site" and len(parts) >= 2:
            return self.website(parts[1], parts[2] if len(parts) > 2 else "")
        return self.send(404, page("Not found", "<h1>404</h1>"))

    # ------------------------------------------------------------- listings
    def directory(self, q: dict):
        city = q.get("city", [""])[0].lower()
        cat = q.get("category", [""])[0].lower()
        n = int(q.get("page", ["1"])[0] or 1)
        time.sleep(0.02)

        key = f"{city}/{cat}/{n}"
        if n == 3:
            with State.lock:
                if key not in State.rate_limited:
                    State.rate_limited.add(key)
                    return self.send(429, page("Too Many Requests", "<h1>429 Too Many Requests</h1><p>Slow down.</p>"), headers={"Retry-After": "1"})

        if "consent=yes" not in (self.headers.get("Cookie") or ""):
            banner = """<div id="cookie-banner"><div><p>We use cookies.</p>
<button id="accept-cookies" onclick="document.cookie='consent=yes; path=/; max-age=31536000'; location.reload()">Accept</button></div></div>"""
            return self.send(200, page("Directory", "<h1>Directory</h1>" + banner))

        rows = [b for b in DATA if b["city"] == city and b["category"] == cat]
        chunk = rows[(n - 1) * PER_PAGE : n * PER_PAGE]
        cards = []
        for b in chunk:
            site = ""
            if b["email_style"] != "no_website":
                host = ("www." if b.get("www") else "") + b["domain"]
                site = f'<a class="website" href="/site/{host}/">Website</a>'
            cards.append(
                f"""<div class="listing-card" data-id="{b['id']}">
  <h3 class="name">{html.escape(b['display_name'])}</h3>
  <div class="category">{html.escape(cat.title())}</div>
  <div class="phone">{html.escape(b['phone_display'])}</div>
  <div class="address">{html.escape(b['address'])}</div>
  {site}
</div>"""
            )
        nxt = f'<a class="next" href="/directory?city={city}&category={cat}&page={n + 1}">Next ›</a>' if n * PER_PAGE < len(rows) else ""
        body = f"<h1>{cat.title()} in {city.title()}</h1><p>Page {n}</p>{''.join(cards)}<nav>{nxt}</nav>"
        self.send(200, page(f"{cat} in {city}", body))

    # ------------------------------------------------------------- websites
    def website(self, host: str, sub: str):
        b = BY_DOMAIN.get(host.removeprefix("www."))
        if not b:
            return self.send(404, page("Not found", "<h1>Site not found</h1>"))
        style, name, email = b["email_style"], html.escape(b["clean_name"]), b["email"]
        if style == "broken_site":
            return self.send(500, page("Error", "<h1>500 Internal Server Error</h1>"))
        nav = f'<nav><a href="/site/{host}/">Home</a> · <a href="/site/{host}/contact-us">Contact us</a> · <a href="/site/{host}/about">About</a></nav>'
        footer_img = '<img src="/static/logo@2x.png" alt="">'  # contains an @ but is not an email
        if sub == "":
            extra = ""
            if style == "mailto_home":
                extra = f'<p>Email us: <a href="mailto:{email}?subject=Hello">{email}</a></p>'
            body = f"<h1>{name}</h1>{nav}<p>Serving {b['city'].title()} since {1990 + b['id'] % 30}.</p>{extra}{footer_img}"
            return self.send(200, page(name, body))
        if sub == "contact-us":
            if style == "contact_text":
                extra = f"<p>Office: {email}</p>"
            elif style == "obfuscated":
                user, dom = email.split("@")
                extra = f"<p>Write to {user} [at] {dom.replace('.', ' [dot] ')}</p>"
            elif style == "js_rendered":
                user, dom = email.split("@")
                extra = f"""<p id="em">Loading…</p><script>document.getElementById('em').innerHTML =
'<a href="mailto:' + '{user}' + '@' + '{dom}' + '">' + '{user}' + '&#64;' + '{dom}' + '</a>';</script>"""
            else:
                extra = "<p>Use the form below.</p><form><input name='msg'></form>"
            return self.send(200, page(f"Contact {name}", f"<h1>Contact</h1>{nav}{extra}<p>Phone {html.escape(b['phone_display'])}</p>"))
        if sub == "about":
            return self.send(200, page(f"About {name}", f"<h1>About</h1>{nav}<p>Family owned. Questions? noreply@example.com</p>"))
        return self.send(404, page("Not found", "<h1>404</h1>"))


def serve(port: int = 8099, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8099)
    args = ap.parse_args()
    serve(args.port)
    print(f"Demo directory on http://127.0.0.1:{args.port}/directory?city=austin&category=dentist  ({len(DATA)} listings)")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
