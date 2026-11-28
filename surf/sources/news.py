"""News built only from primary sources.

kind = advisory | notice | contest  -> primary agency/organiser items. We keep their
           title, date, link and at most a 240-character excerpt of their own text.
kind = headline                    -> another outlet's story: title + link + outlet
           + date only. Never summarised, never rewritten, no body text stored.

Feed URLs are checked at runtime; data/news_sources.json records which answered.
"""
from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import yaml

from .. import http
from .met import nws_alerts_maui

OCEAN = re.compile(r"\b(surf|swell|ocean|beach|shore|harbor|harbour|reef|brown water|sewage|bacteria|"
                   r"jellyfish|box jelly|shark|lifeguard|drown|rip current|boat|small craft|marine|"
                   r"coastal|tsunami|hookipa|ho.okipa|honolua|pe.ahi|jaws|kanaha|lahaina|ma.alaea|kihei|makena)\b", re.I)
MAUI = re.compile(r"\b(maui|kahului|kihei|lahaina|paia|pa.ia|hana|wailea|makena|napili|kapalua|haiku|ha.iku)\b", re.I)


def _rss(url, ttl=1800):
    t = http.get(url, ttl=ttl)
    if not t:
        return None
    try:
        root = ET.fromstring(t.encode("utf-8", "replace"))
    except ET.ParseError:
        return None
    items = []
    for it in root.iter("item"):
        g = lambda k: (it.findtext(k) or "").strip()
        pub = g("pubDate")
        try:
            dt = parsedate_to_datetime(pub).astimezone(timezone.utc).isoformat() if pub else None
        except (TypeError, ValueError):
            dt = None
        desc = re.sub(r"<[^>]+>", " ", g("description"))
        items.append({"title": g("title"), "url": g("link"), "published": dt, "text": re.sub(r"\s+", " ", desc).strip()})
    return items


def _id(*a):
    return hashlib.sha1("|".join(map(str, a)).encode()).hexdigest()[:12]


def _excerpt(s, n=240):
    s = (s or "").strip()
    return s if len(s) <= n else s[: s.rfind(" ", 0, n)] + "…"


def collect(cfg_path="config/news.yaml"):
    cfg = yaml.safe_load(Path(cfg_path).read_text())
    items, status = [], []
    # 1. NWS alerts (API, public domain)
    for a in nws_alerts_maui():
        items.append({"id": _id(a["id"]), "kind": "advisory", "source": "NWS Honolulu", "title": a["headline"] or a["event"],
                      "event": a["event"], "url": a["url"], "published": a["onset"], "ends": a["ends"],
                      "excerpt": _excerpt(a["description"]), "primary": True})
    status.append({"name": "NWS alerts (api.weather.gov)", "ok": True})
    # 2. agency feeds
    for f in cfg["primary_feeds"]:
        got = _rss(f["url"])
        status.append({"name": f["name"], "url": f["url"], "ok": got is not None, "items": len(got or [])})
        for it in got or []:
            blob = it["title"] + " " + it["text"]
            if f.get("require_ocean", True) and not OCEAN.search(blob):
                continue
            if f.get("require_maui", False) and not MAUI.search(blob):
                continue
            items.append({"id": _id(it["url"]), "kind": f.get("kind", "notice"), "source": f["name"], "title": it["title"],
                          "url": it["url"], "published": it["published"], "excerpt": _excerpt(it["text"]), "primary": True})
    # 3. contests: organiser pages, maintained by hand in config
    for c in cfg.get("contests", []):
        items.append({"id": _id(c["name"], c.get("window_start")), "kind": "contest", "source": c["organiser"],
                      "title": c["name"], "url": c["url"], "published": c.get("window_start"),
                      "window": [c.get("window_start"), c.get("window_end")], "spot": c.get("spot"),
                      "excerpt": c.get("note", ""), "primary": True})
    # 4. other outlets: headline + link only
    for f in cfg["headline_feeds"]:
        got = _rss(f["url"])
        status.append({"name": f["name"], "url": f["url"], "ok": got is not None, "items": len(got or [])})
        for it in got or []:
            if not (OCEAN.search(it["title"]) and (MAUI.search(it["title"]) or f.get("maui_outlet"))):
                continue
            items.append({"id": _id(it["url"]), "kind": "headline", "source": f["name"], "title": it["title"],
                          "url": it["url"], "published": it["published"], "primary": False})
    seen, out = set(), []
    for it in sorted(items, key=lambda x: x.get("published") or "", reverse=True):
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        out.append(it)
    return out[:80], status
