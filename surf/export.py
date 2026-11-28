"""Write the JSON the static site is built from (site/src/data/*.json)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .geometry import exposure_table, window_summary, blocker_name
from .pipeline import ROOT, _iso, cfg
from .transform import wind_quality

OUT = ROOT / "site/src/data"
HST = timezone(timedelta(hours=-10))


def exposure_json(spots):
    out = {}
    for s in spots:
        brks = [dict(name=s["name"], sea_point=s["sea_point"], facing=s["facing"])] + s.get("breaks", [])
        rows = []
        for b in brks:
            la, lo = b["sea_point"]
            tbl = exposure_table(la, lo, b["facing"])
            for r in tbl:
                r["blocker"] = blocker_name(la, lo, r["dir"], r["land_km"]) if r["open"] < 1 else None
            rows.append({"break": b["name"], "facing": b["facing"], "sea_point": b["sea_point"],
                         "arcs": window_summary(la, lo, b["facing"]), "table": tbl,
                         "offshore": b.get("offshore", s.get("offshore"))})
        out[s["slug"]] = rows
    return out


def latest_forecast(db, slug):
    row = db.execute("SELECT MAX(issued) FROM spot_forecast WHERE spot=?", (slug,)).fetchone()
    if not row or not row[0]:
        return None, []
    issued = row[0]
    hours = []
    for valid, lead, payload in db.execute(
            "SELECT valid, lead_h, payload FROM spot_forecast WHERE spot=? AND issued=? ORDER BY valid", (slug, issued)):
        p = json.loads(payload)
        r = p["res"]
        hours.append({"valid": valid, "lead_h": lead, "face_ft": r["face_ft"], "haw_ft": r["haw_ft"], "primary": r["primary"],
                      "breaks": [{"break": b["break"], "face_ft": b["face_ft"], "haw_ft": b["haw_ft"],
                                  "trains": b["trains"][:4]} for b in r["breaks"]],
                      "conf": p["conf"]})
    return issued, hours


def daily(hours):
    days = {}
    for h in hours:
        t = datetime.fromisoformat(h["valid"].replace("Z", "+00:00")).astimezone(HST)
        if not 6 <= t.hour <= 18:
            continue
        d = t.strftime("%Y-%m-%d")
        cur = days.setdefault(d, {"date": d, "label": t.strftime("%a %b %-d"), "face_ft": [0, 0], "haw_ft": [0, 0],
                                  "primary": None, "level": h["conf"]["level"], "score": h["conf"]["score"]})
        if h["face_ft"][1] >= cur["face_ft"][1]:
            cur.update(face_ft=h["face_ft"], haw_ft=h["haw_ft"], primary=h["primary"], level=h["conf"]["level"],
                       score=h["conf"]["score"], drivers=h["conf"]["drivers"])
    return list(days.values())


def write(db, extra: dict, scores: dict):
    st, spots = cfg()
    OUT.mkdir(parents=True, exist_ok=True)
    expo = exposure_json(spots)
    winds = extra.get("winds", {})
    site_spots = []
    for s in spots:
        issued, hours = latest_forecast(db, s["slug"])
        now = None
        tnow = datetime.now(timezone.utc)
        if hours:
            now = min(hours, key=lambda h: abs((datetime.fromisoformat(h["valid"].replace("Z", "+00:00")) - tnow).total_seconds()))
        w = winds.get(s["slug"], [])
        wq = []
        for x in w[:72]:
            q = wind_quality(s, x.get("wdir"), x.get("wspd_ms"))
            wq.append({"time": x["time"], **q})
        site_spots.append({
            "slug": s["slug"], "name": s["name"], "region": s["region"], "lat": s["lat"], "lon": s["lon"],
            "facing": s["facing"], "gain": s["gain"], "wind": bool(s.get("wind")), "tide": s["tide"], "notes": s["notes"], "nws_shore": s["nws_shore"],
            "breaks_cfg": [b["name"] for b in s.get("breaks", [])],
            "issued": issued, "now": now, "hours": hours[:41], "days": daily(hours)[:5], "wind": wq,
            "exposure": expo[s["slug"]], "track": scores.get("spots", {}).get(s["slug"], {}),
            "nws_agreement": scores.get("nws", {}).get(s["slug"], {}),
            "reports": scores.get("reports", {}).get(s["slug"], {}),
            "swan": extra.get("swan", {}).get(s["slug"]),
        })
    site = {"generated": _iso(datetime.now(timezone.utc)), "spots": site_spots,
            "buoys": extra.get("buoys", {}), "tides": extra.get("tides", []), "metar": extra.get("metar", [])[:6],
            "srf": extra.get("srf"), "refs": extra.get("refs"), "featured": extra.get("featured"), "wind": extra.get("wind"), "model_check": extra.get("model_check"), "station_check": extra.get("station_check")}
    (OUT / "site.json").write_text(json.dumps(site, indent=1, default=str))
    (OUT / "scores.json").write_text(json.dumps(scores, indent=1, default=str))
    (OUT / "news.json").write_text(json.dumps({"items": extra.get("news", []), "sources": extra.get("news_sources", [])}, indent=1, default=str))
    bt = ROOT / "data/backtest.json"
    if bt.exists():
        (OUT / "backtest.json").write_text(bt.read_text())
    return site
