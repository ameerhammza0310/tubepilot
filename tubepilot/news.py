"""Dated public reporting for normal channels. No browser, shell or model-supplied fetch URLs."""
from __future__ import annotations

import html
import json
import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urlsplit

import requests

log = logging.getLogger(__name__)
MAX_BYTES = 2_500_000
# Publication feeds provide editorial summaries in addition to news search headlines.
FEEDS = (
    (r"cricket|ipl|psl|wicket|t20", "BBC Sport", "https://feeds.bbci.co.uk/sport/cricket/rss.xml"),
    (r"chatgpt|gpt|openai|astra|\bai\b", "OpenAI", "https://openai.com/news/rss.xml"),
    (r"tech|chatgpt|claude|astra|\bai\b|cyber", "BBC News", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
    (r"bank|financ|inflation|econom|market|money|rates", "Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml"),
    (r"bank|financ|inflation|econom|market|money|rates", "BBC News", "https://feeds.bbci.co.uk/news/business/rss.xml"),
)
STOP = set("""who what when why how where will would should could which about for through and their
from your that this with have other them into over more versus the news explain explained latest
current today recent just new now affect impact does between simple really world""".split())


def terms(text):
    return list(dict.fromkeys(w for w in re.findall(r"[^\W_]+", text.casefold())
                              if len(w) >= 2 and w not in STOP and not w.isdigit()))


def _clean(value, limit=240):
    raw = html.unescape(re.sub(r"<[^>]{0,2048}>", " ", str(value or "")))
    return " ".join(raw.split())[:limit]


def _date(value):
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (ValueError, OverflowError):
            return None
    return dt.astimezone(timezone.utc) if dt and dt.tzinfo else None


def _record(title, link, publisher, published, excerpt, now, days):
    dt = _date(published)
    if not dt or not now - timedelta(days=days) <= dt <= now:
        return None
    link = str(link or "").strip()
    try:
        u = urlsplit(link)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or len(link) > 2048:
            return None
    except ValueError:
        return None
    publisher = _clean(publisher, 90) or u.hostname.removeprefix("www.")
    title = _clean(title).removesuffix(" - " + publisher)
    if not title:
        return None
    excerpt = _clean(excerpt, 1150)
    if excerpt.casefold().startswith(title.casefold()):
        excerpt = excerpt[len(title):].strip()
    return dict(title=title, url=link, publisher=publisher, date=dt.date().isoformat(),
                excerpt=excerpt if len(excerpt) >= 45 else "")


def parse_feed(raw, now, days, publisher=""):
    if re.search(br'<!\s*(?:DOCTYPE|ENTITY)', raw, re.I) or b"\x00" in raw:
        return []
    root = ET.fromstring(raw)
    out = []
    for item in root.findall(".//item")[:100]:
        link = item.findtext("link", "")
        name = publisher or item.findtext("source") or item.findtext("{*}Source")
        if urlsplit(link).hostname in ("bing.com", "www.bing.com"):
            link = parse_qs(urlsplit(link).query).get("url", [link])[0]
        # News search descriptions can be lists of other headlines. Never use them as article text.
        snippet = "" if urlsplit(link).hostname == "news.google.com" else item.findtext("description")
        record = _record(item.findtext("title"), link, name, item.findtext("pubDate") or item.findtext("{*}date"),
                         snippet, now, days)
        if record:
            out.append(record)
    return out


def _read(url, **kwargs):
    method = "POST" if "json" in kwargs else "GET"
    with requests.request(method, url, timeout=(3, 7), allow_redirects=False, stream=True, **kwargs) as r:
        if r.status_code != 200:
            raise ValueError(f"HTTP {r.status_code}")
        data = bytearray()
        for part in r.iter_content(65536):
            data.extend(part)
            if len(data) > MAX_BYTES:
                raise ValueError("feed too large")
        return bytes(data)


def _search(task, now, days, key):
    provider, q = task
    try:
        if provider == "Google":
            raw = _read("https://news.google.com/rss/search", params={
                "q": f"{q} when:{days}d", "gl": "US", "hl": "en-US", "ceid": "US:en"})
        elif provider == "Bing":
            raw = _read("https://www.bing.com/news/search", params={"q": q, "format": "rss"})
        elif provider == "Tavily":
            data = json.loads(_read("https://api.tavily.com/search", headers={"Authorization": f"Bearer {key}"},
                                    json={"topic": "news", "query": q, "days": days, "search_depth": "basic",
                                          "max_results": 6, "include_answer": False}))
            return [r for x in data["results"] if isinstance(x, dict) and
                    (r := _record(x.get("title"), x.get("url"), "", x.get("published_date"),
                                  x.get("content"), now, days))]
        else:
            return parse_feed(_read(q), now, days, provider)
        return parse_feed(raw, now, days)
    except (requests.RequestException, ValueError, ET.ParseError, TypeError, KeyError, OverflowError):
        log.info("News source unavailable: %s", provider)
        return []


def publisher_key(name):
    # Don't count BBC News and bbc.com, or the same story on two feeds, as independent signals.
    name = re.sub(r"\.(com|org|co\.uk|net|gov)$", "", name.casefold())
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\b(the|news|sport)\b", "", name)) or name


def select(rows, focus, anchors=(), limit=12):
    """Round robin over the named subjects, then fill by relevance with a publisher cap."""
    keys = set(terms(focus))
    anchors = list(dict.fromkeys(a.casefold() for a in anchors))
    ranked = []
    for row in rows:
        body = (row["title"] + " " + row["excerpt"]).casefold()
        hits = keys.intersection(terms(body))
        named = [a for a in anchors if contains(body, a)]
        if not (hits or named):
            continue
        # 'AI' alone, for instance, should not flood out the products the viewer asked about.
        if len(keys) > 3 and not named and len(hits) == 1 and len(next(iter(hits))) < 4:
            continue
        score = (bool(named), bool(row["excerpt"]), len(named), min(len(hits), 4), row["date"])
        ranked.append((score, row, named))
    ranked.sort(key=lambda x: x[0], reverse=True)
    out, used, counts = [], set(), {}
    for anchor in [*anchors, None]:
        for _, row, names in ranked:
            if anchor and anchor not in names:
                continue
            pub = publisher_key(row["publisher"])
            sig = " ".join(terms(row["title"]))[:100]
            if sig in used or row["url"] in used or counts.get(pub, 0) >= 3:
                continue
            counts[pub] = counts.get(pub, 0) + 1
            used.update([sig, row["url"]])
            out.append({**row, "id": f"S{len(out) + 1}"})
            if len(out) >= limit:
                return out
            if anchor:
                break
    return out


def contains(text, phrase):
    return bool(re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text, re.I))


def search(queries, focus, settings, *, anchors=(), days=14, now=None, follow_up=False):
    now = now or datetime.now(timezone.utc)
    # Search only short topic phrases. Don't transmit URLs, email addresses or long IDs as search terms.
    clean = [re.sub(r"https?://\S+|\S+@\S+|\b[\w-]{26,}\b|\d{7,}", "", q).strip()[:120] for q in queries]
    queries = list(dict.fromkeys(q for q in clean if q))[:4]
    if not queries:
        return []
    tasks = [(p, q) for q in queries for p in ("Google", "Bing")]
    if not follow_up:
        tasks += [(name, url) for pattern, name, url in FEEDS if re.search(pattern, focus, re.I)]
    key = getattr(settings, "tavily_api_key", "")
    if key and not follow_up:
        tasks += [("Tavily", q) for q in queries[:2]]
    with ThreadPoolExecutor(max_workers=5) as pool:
        batches = list(pool.map(lambda task: _search(task, now, days, key), tasks))
    return select([r for batch in batches for r in batch], focus, anchors)


def digest(rows):
    return json.dumps([{k: v for k, v in row.items() if k != "url"} for row in rows], ensure_ascii=False)
