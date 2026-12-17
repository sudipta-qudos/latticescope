"""Fetching and parsing arXiv RSS feeds and the arXiv API (Atom)."""
from __future__ import annotations

import datetime as dt
import email.utils
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .textutil import clean_display, detex, split_authors, tidy_tex

log = logging.getLogger("latticescope")

RSS_URL = "https://rss.arxiv.org/rss/{cat}"
API_URL = "https://export.arxiv.org/api/query"
USER_AGENT = "LatticeScope/1.0 (personal arXiv reading dashboard)"
POLITE_DELAY = 3.5  # seconds between requests (arXiv API terms ask for >= 3 s)

_ID_RE = re.compile(r"(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?")
_ANN_RE = re.compile(r"Announce Type:\s*([a-z\-]+)", re.I)


def http_get(url: str, retries: int = 4, timeout: int = 60) -> bytes:
    """GET with retries. When arXiv answers 429/503 ("too many requests" /
    "busy"), wait as long as it asks (Retry-After) or back off 30, 60, 120 s."""
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            wait = 5 * (attempt + 1)
            if e.code in (429, 503):
                try:
                    wait = int(e.headers.get("Retry-After", ""))
                except (TypeError, ValueError):
                    wait = 30 * 2 ** attempt
                wait = max(10, min(wait, 300))
            log.warning("GET %s failed (%s), attempt %d/%d; waiting %ds",
                        url, e, attempt + 1, retries, wait)
        except Exception as e:  # noqa: BLE001
            last = e
            wait = 5 * (attempt + 1)
            log.warning("GET %s failed (%s), attempt %d/%d; waiting %ds",
                        url, e, attempt + 1, retries, wait)
        if attempt < retries - 1:
            time.sleep(wait)
    raise RuntimeError(f"Could not fetch {url}: {last}")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(el, name) -> str | None:
    for c in el:
        if _local(c.tag) == name:
            return (c.text or "").strip()
    return None


def _children_text(el, name) -> list[str]:
    return [(c.text or "").strip() for c in el if _local(c.tag) == name]


def _parse_rfc822_date(s: str | None) -> str | None:
    if not s:
        return None
    try:
        return email.utils.parsedate_to_datetime(s).date().isoformat()
    except Exception:  # noqa: BLE001
        return None


def fetch_rss(category: str) -> bytes:
    return http_get(RSS_URL.format(cat=category))


def parse_rss(xml_bytes: bytes, category: str) -> tuple[dict, list[dict]]:
    """Parse one arXiv category RSS 2.0 feed.

    Returns (channel_meta, items). Items carry the feed category so the
    pipeline can tell which feeds a paper appeared in.
    """
    root = ET.fromstring(xml_bytes)
    channel = root.find("channel")
    if channel is None:
        channel = next((c for c in root.iter() if _local(c.tag) == "channel"), root)
    meta = {
        "category": category,
        "pub_date": _parse_rfc822_date(_child_text(channel, "pubDate")),
        "build_date": _parse_rfc822_date(_child_text(channel, "lastBuildDate")),
    }
    items = []
    for it in channel:
        if _local(it.tag) != "item":
            continue
        title = clean_display(_child_text(it, "title") or "")
        title = tidy_tex(re.sub(r"\s*\(arXiv:[^)]*\)\s*$", "", title))
        link = _child_text(it, "link") or ""
        desc = _child_text(it, "description") or ""
        m = _ID_RE.search(link) or _ID_RE.search(desc)
        if not m:
            continue
        pid, version = m.group(1), (m.group(2) or "")
        vm = re.search(re.escape(pid) + r"(v\d+)", desc)
        if vm:
            version = vm.group(1)
        announce = (_child_text(it, "announce_type") or "").lower()
        if not announce:
            am = _ANN_RE.search(desc)
            announce = am.group(1).lower() if am else "new"
        abstract = desc
        if "Abstract:" in desc:
            abstract = desc.split("Abstract:", 1)[1]
        abstract = tidy_tex(clean_display(abstract))
        items.append({
            "id": pid,
            "version": version,
            "title": title,
            "authors": split_authors(_child_text(it, "creator") or ""),
            "abstract": abstract,
            "categories": [c for c in _children_text(it, "category") if c],
            "announce": announce,
            "date": _parse_rfc822_date(_child_text(it, "pubDate")) or meta["pub_date"],
            "doi": _child_text(it, "DOI") or None,
            "journal_ref": _child_text(it, "journal_reference") or None,
            "feed": category,
        })
    return meta, items


# ---------------------------------------------------------------------------
# arXiv API (Atom) -- used for seed papers and backfilling history.

def _parse_atom(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    out = []
    for e in root:
        if _local(e.tag) != "entry":
            continue
        raw_id = _child_text(e, "id") or ""
        m = _ID_RE.search(raw_id)
        if not m:
            continue
        cats, primary = [], None
        authors = []
        for c in e:
            t = _local(c.tag)
            if t == "category" and c.get("term"):
                cats.append(c.get("term"))
            elif t == "primary_category":
                primary = c.get("term")
            elif t == "author":
                n = _child_text(c, "name")
                if n:
                    authors.append(detex(clean_display(n)))
        published = (_child_text(e, "published") or "")[:10] or None
        out.append({
            "id": m.group(1),
            "version": m.group(2) or "",
            "title": tidy_tex(clean_display(_child_text(e, "title") or "")),
            "authors": authors,
            "abstract": tidy_tex(clean_display(_child_text(e, "summary") or "")),
            "categories": ([primary] if primary else []) + [c for c in cats if c != primary],
            "primary": primary,
            "published": published,
            "doi": _child_text(e, "doi"),
            "journal_ref": _child_text(e, "journal_ref"),
        })
    return out


def fetch_by_ids(ids: list[str]) -> list[dict]:
    if not ids:
        return []
    q = urllib.parse.urlencode({"id_list": ",".join(ids), "max_results": len(ids)})
    return _parse_atom(http_get(f"{API_URL}?{q}"))


def fetch_submitted_between(category: str, first: dt.date, last: dt.date,
                            page_size: int = 1000) -> list[dict]:
    """All papers listing `category` submitted between two dates (inclusive).
    Used only for backfilling history, one request per week to stay well
    inside arXiv's rate limits."""
    a, b = first.strftime("%Y%m%d"), last.strftime("%Y%m%d")
    query = f"cat:{category} AND submittedDate:[{a}0000 TO {b}2359]"
    out, start = [], 0
    while True:
        q = urllib.parse.urlencode({
            "search_query": query, "start": start, "max_results": page_size,
            "sortBy": "submittedDate", "sortOrder": "ascending"})
        batch = _parse_atom(http_get(f"{API_URL}?{q}"))
        out.extend(batch)
        if len(batch) < page_size:
            break
        start += page_size
        time.sleep(POLITE_DELAY)
    return out
