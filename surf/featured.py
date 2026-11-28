"""Daily featured post: one public Instagram/Facebook post of a Maui surfer or windsurfer.

Shown via Meta's official oEmbed (tokenless). We store the permalink, author name and
embed markup; the image itself is never downloaded or re-hosted.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import http

GRAPH = "https://graph.facebook.com/v25.0"
HST = timezone(timedelta(hours=-10))
IG_POST = re.compile(r"^https://(www\.)?instagram\.com/(p|reel|tv)/[A-Za-z0-9_-]+/?")
FB_POST = re.compile(r"^https://(www\.|m\.)?facebook\.com/.+/(posts|videos|photos)/|^https://(www\.)?facebook\.com/(watch|reel|permalink\.php|share/)")

SCHEMA = """CREATE TABLE IF NOT EXISTS featured(
  day TEXT PRIMARY KEY, url TEXT UNIQUE, provider TEXT, author TEXT, html TEXT,
  source TEXT, spot TEXT, caption TEXT, picked TEXT);"""


def oembed(url: str) -> dict | None:
    """Embed markup for one public post. Tokenless; uses a token if META_OEMBED_TOKEN is set."""
    if IG_POST.match(url):
        ep = "instagram_oembed"
    elif FB_POST.match(url):
        ep = "oembed_post"
    else:
        return None
    params = {"url": url, "omitscript": "true", "maxwidth": 540}
    tok = os.environ.get("META_OEMBED_TOKEN")
    if tok:
        params["access_token"] = tok
    j = http.get_json(f"{GRAPH}/{ep}", params=params, ttl=6 * 3600)
    if not j or "html" not in j:
        return None
    return {"html": j["html"], "author": j.get("author_name") or "", "provider": j.get("provider_name") or ep.split("_")[0].title()}


def sanitize(html: str) -> str:
    """Keep Meta's blockquote markup; drop scripts and inline handlers (we load embed.js ourselves)."""
    html = re.sub(r"<script\b[^>]*>.*?</script>|<script\b[^>]*/?>", "", html, flags=re.S | re.I)
    html = re.sub(r"\s+on\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", html, flags=re.I)
    return re.sub(r"javascript:", "", html, flags=re.I)


def _ig_candidates(cfg, now):
    """Instagram hashtag search. Returns [] unless IG_USER_ID and IG_TOKEN are configured."""
    uid, tok = os.environ.get("IG_USER_ID"), os.environ.get("IG_TOKEN")
    if not (uid and tok):
        return [], "Instagram hashtag search not configured (IG_USER_ID / IG_TOKEN)"
    words = [w.lower() for w in cfg.get("must_mention", [])]
    out = []
    for tag in cfg.get("hashtags", [])[:10]:
        h = http.get_json(f"{GRAPH}/ig_hashtag_search", params={"user_id": uid, "q": tag, "access_token": tok}, ttl=7 * 86400)
        if not h or not h.get("data"):
            continue
        hid = h["data"][0]["id"]
        for edge in ("top_media", "recent_media"):
            r = http.get_json(f"{GRAPH}/{hid}/{edge}", ttl=3 * 3600, params={
                "user_id": uid, "access_token": tok, "limit": 30,
                "fields": "id,caption,media_type,permalink,timestamp,like_count,comments_count"})
            for m in (r or {}).get("data", []):
                cap = (m.get("caption") or "").lower()
                if not m.get("permalink") or not any(w in cap for w in words):
                    continue
                try:
                    ts = datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00"))
                except (KeyError, ValueError):
                    continue
                if now - ts > timedelta(days=cfg.get("max_age_days", 3)):
                    continue
                score = (m.get("like_count") or 0) + 3 * (m.get("comments_count") or 0)
                out.append({"url": m["permalink"], "score": score, "caption": m.get("caption", "")[:300],
                            "source": f"#{tag} ({edge.replace('_media', '')})"})
    out.sort(key=lambda c: -c["score"])
    return out, f"{len(out)} hashtag candidates"


def _spot_for(caption, spots):
    c = (caption or "").lower()
    for s in spots:
        keys = [s["slug"].split("-")[0], s["name"].lower().split(" ")[0].replace("'", "")]
        if any(k and k in c.replace("'", "") for k in keys):
            return s["slug"]
    return None


def pick_today(db, spots, cfg_path="config/featured.yaml", now=None):
    """Pick (at most) one post per Hawaii day. Returns (today's row or None, status message)."""
    db.execute(SCHEMA)
    now = now or datetime.now(timezone.utc)
    day = now.astimezone(HST).strftime("%Y-%m-%d")
    row = db.execute("SELECT day,url,provider,author,html,source,spot,caption FROM featured WHERE day=?", (day,)).fetchone()
    if row:
        return _row(row), "already picked today"
    cfg = yaml.safe_load(Path(cfg_path).read_text()) or {}
    used = {u for (u,) in db.execute("SELECT url FROM featured")}
    block = {b.lower().lstrip("@") for b in cfg.get("blocklist", [])}
    cands = [{"url": q["url"], "spot": q.get("spot"), "caption": q.get("note", ""), "source": "queue"}
             for q in cfg.get("queue", []) if q.get("url")]
    ig, status = _ig_candidates(cfg, now)
    cands += ig
    for c in cands:
        url = c["url"].split("?")[0]
        if url in used:
            continue
        e = oembed(url)
        if not e:
            continue
        e["html"] = sanitize(e["html"])
        if e["author"].lower().lstrip("@") in block:
            continue
        spot = c.get("spot") or _spot_for(c.get("caption"), spots)
        db.execute("INSERT INTO featured VALUES(?,?,?,?,?,?,?,?,?)",
                   (day, url, e["provider"], e["author"], e["html"], c["source"], spot, (c.get("caption") or "")[:300],
                    now.isoformat()))
        db.commit()
        return _row((day, url, e["provider"], e["author"], e["html"], c["source"], spot, c.get("caption"))), f"picked from {c['source']}"
    return None, f"no eligible post today ({status}; queue {len(cfg.get('queue', []))})"


def _row(r):
    return dict(zip(("day", "url", "provider", "author", "html", "source", "spot", "caption"), r))


def history(db, n=30):
    db.execute(SCHEMA)
    return [_row(r) for r in db.execute(
        "SELECT day,url,provider,author,html,source,spot,caption FROM featured ORDER BY day DESC LIMIT ?", (n,))]
