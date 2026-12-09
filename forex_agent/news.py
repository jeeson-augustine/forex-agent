"""News collection from public RSS feeds.

Only openly published RSS/Atom feeds are read: headlines, summaries and links.
Nothing is scraped from behind a paywall. Reuters no longer publishes public RSS
feeds, so Reuters coverage comes from the agent's web-search tool, restricted to
reuters.com and the other domains in ``config.yaml`` (see agent.py).
"""

from __future__ import annotations

import calendar
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import feedparser
import requests

log = logging.getLogger(__name__)
USER_AGENT = "forex-briefing-agent/1.0 (+https://github.com/; RSS reader)"


@dataclass
class Headline:
    source: str
    title: str
    summary: str
    link: str
    published: datetime | None

    def as_line(self) -> str:
        ts = self.published.strftime("%Y-%m-%d %H:%M UTC") if self.published else "time n/a"
        return f"[{self.source} | {ts}] {self.title} — {self.summary[:280]} ({self.link})"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def _published(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        st = entry.get(key)
        if st:
            return datetime.fromtimestamp(calendar.timegm(st), tz=timezone.utc)
    return None


def fetch_feed(name: str, url: str, timeout: int = 20) -> list[Headline]:
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        resp.raise_for_status()
    except requests.RequestException as exc:
        log.warning("feed %s failed: %s", name, exc)
        return []
    parsed = feedparser.parse(resp.content)
    return [
        Headline(
            source=name,
            title=_clean(e.get("title", "")),
            summary=_clean(e.get("summary", "")),
            link=e.get("link", ""),
            published=_published(e),
        )
        for e in parsed.entries
    ]


def collect_headlines(feeds: list[dict], keywords: list[str], lookback_hours: int = 18,
                      max_items: int = 120) -> list[Headline]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
    kw = [k.lower() for k in keywords]
    seen: set[str] = set()
    out: list[Headline] = []
    for feed in feeds:
        items = fetch_feed(feed["name"], feed["url"])
        filter_kw = feed.get("filter", True)
        for h in items:
            if h.published and h.published < cutoff:
                continue
            text = f"{h.title} {h.summary}".lower()
            if filter_kw and kw and not any(k in text for k in kw):
                continue
            key = re.sub(r"\W+", "", h.title.lower())[:80]
            if key in seen:
                continue
            seen.add(key)
            out.append(h)
    out.sort(key=lambda h: h.published or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return out[:max_items]
