"""
email_lookup.py - best-effort lookup of a professor's PUBLICLY LISTED
institutional email address.

How it works
  1. Web-searches "<name> <institution> faculty email".
  2. Opens the top few result pages.
  3. Extracts addresses (including mailto: links and "name [at] uni [dot] ac [dot] in").
  4. Keeps only academic-domain addresses that clearly belong to that person
     (name in the address, or the name sits right next to it on the page).

It never guesses or constructs addresses. Always show the source link and let the
user verify before sending.
"""
import html
import re
from urllib.parse import urlparse

import requests

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
_IMAGE_TLDS = {"png", "jpg", "jpeg", "gif", "svg", "webp", "css", "js"}
_GENERIC_LOCALS = {
    "info", "admin", "webmaster", "registrar", "office", "contact", "support",
    "noreply", "no-reply", "hod", "dean", "director", "principal", "helpdesk",
    "admission", "admissions", "exam", "examination", "library", "nodal",
    "enquiry", "inquiry", "feedback", "mail", "email", "head", "chair",
    "department", "dept", "pro", "vc", "registrar",
}
_TITLES = {"dr", "prof", "professor", "mr", "mrs", "ms", "shri", "smt", "sri"}
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; ProfessorFinder/1.0; academic outreach)"}


def _is_academic(domain: str) -> bool:
    d = domain.lower()
    return bool(
        re.search(r"(^|\.)(ac|edu)(\.|$)", d)
        or d.endswith((".res.in", ".gov.in", ".nic.in", ".ernet.in"))
    )


def _root(domain: str) -> str:
    parts = domain.lower().split(":")[0].split(".")
    return ".".join(parts[-3:]) if len(parts) >= 3 and parts[-2] in {"ac", "edu", "co"} else ".".join(parts[-2:])


def _deobfuscate(text: str) -> str:
    t = re.sub(r"\s*[\[\(\{]\s*at\s*[\]\)\}]\s*", "@", text, flags=re.I)
    t = re.sub(r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", ".", t, flags=re.I)
    t = re.sub(r"(?<=\w)\s+AT\s+(?=\w)", "@", t)
    t = re.sub(r"(?<=\w)\s+DOT\s+(?=\w)", ".", t)
    return t


def extract_emails(raw_html: str):
    """Return (set_of_emails, plain_text) found in an HTML page."""
    found = set()
    for m in re.findall(r"mailto:([^\"'?>\s]+)", raw_html, flags=re.I):
        found.add(html.unescape(m).strip().lower())
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw_html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = _deobfuscate(html.unescape(text))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    for m in _EMAIL_RE.findall(text):
        found.add(m.strip(".").lower())
    clean = set()
    for e in found:
        if not _EMAIL_RE.fullmatch(e):
            continue
        tld = e.rsplit(".", 1)[-1]
        if not tld.isalpha() or tld in _IMAGE_TLDS:
            continue
        if e.split("@")[0] in _GENERIC_LOCALS:
            continue
        clean.add(e)
    return clean, text


def _name_tokens(name: str):
    toks = [t for t in re.split(r"[^A-Za-z]+", name.lower()) if t and t not in _TITLES]
    return toks or [name.lower()]


def _near_name(text: str, email: str, tokens, window: int = 250) -> bool:
    low = text.lower()
    i = low.find(email)
    if i < 0:
        return False
    seg = low[max(0, i - window): i + len(email) + window]
    last = tokens[-1]
    return last in seg and (len(tokens) == 1 or tokens[0] in seg)


def _score(email: str, tokens, page_url: str, text: str) -> int:
    local, domain = email.split("@")
    first, last = tokens[0], tokens[-1]
    s = 0
    if len(last) > 2 and last in local:
        s += 3
    if len(first) > 2 and first in local:
        s += 2
    elif first and last and local in {first[0] + last, last + first[0], first[0] + "." + last}:
        s += 2
    if _is_academic(domain):
        s += 2
    if _root(urlparse(page_url).netloc) == _root(domain):
        s += 1
    if _near_name(text, email, tokens):
        s += 2
    return s


def _search(query: str, max_results: int = 8):
    try:
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS
    except ImportError:
        return None
    try:
        with DDGS() as d:
            return [r.get("href") or r.get("url") for r in d.text(query, max_results=max_results) if r]
    except Exception:
        return []


def find_professor_emails(name: str, institution: str, institution_domain: str = None,
                          max_pages: int = 6, min_score: int = 5):
    """
    Returns a list of {"email", "source", "score"} sorted best-first (max 5).
    Returns [] when nothing trustworthy is found. Raises RuntimeError if the
    search package is not installed.
    """
    tokens = _name_tokens(name)
    urls = _search(f'"{name}" {institution} faculty email')
    if urls is None:
        raise RuntimeError("Add `ddgs` to requirements.txt to enable email lookup.")
    urls = [u for u in urls if u and not u.lower().endswith(".pdf")]
    # official / academic pages first
    urls.sort(key=lambda u: (
        0 if institution_domain and institution_domain in u else
        1 if _is_academic(urlparse(u).netloc) else 2))

    best = {}
    for url in urls[:max_pages]:
        try:
            r = requests.get(url, headers=_HEADERS, timeout=8)
            if r.status_code != 200 or "html" not in r.headers.get("content-type", "").lower():
                continue
            emails, text = extract_emails(r.text[:400_000])
        except Exception:
            continue
        for e in emails:
            sc = _score(e, tokens, url, text)
            if sc >= min_score and (e not in best or sc > best[e]["score"]):
                best[e] = {"email": e, "source": url, "score": sc}
    return sorted(best.values(), key=lambda c: -c["score"])[:5]
