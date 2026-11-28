"""Wind calls for windsurfers, kiters and wing foilers at Kanaha and Ho'okipa.

Every threshold is in this file, in knots, so the calls are explainable and can be scored.
Sizes assume a ~80 kg rider; lighter riders go a size down.
"""
from __future__ import annotations

import math
import statistics as stats
from datetime import datetime, timedelta, timezone

HST = timezone(timedelta(hours=-10))
KT = 1 / 0.514444

# (min mean kt, label, windsurf sail, kite, wing)
BANDS = [
    (0, "Calm", None, None, None),
    (8, "Light: foil only", "7.0+ m foil sail", None, "6–7 m wing, big foil"),
    (12, "Marginal planing", "6.0–7.0 m", "12–14 m", "5.5–6 m"),
    (16, "Planing", "5.0–5.7 m", "9–12 m", "4.5–5 m"),
    (22, "Strong", "4.2–5.0 m", "7–9 m", "3.5–4.5 m"),
    (28, "Nuking: experts", "3.7–4.2 m", "5–7 m", "2.5–3.5 m"),
]
GUSTY = 1.45          # gust / mean above this = gusty, holes and overpowered gusts
START_HOUR = 11       # local rule at Ho'okipa and Kanaha: sails, kites and wings after 11 am


def band(mean_kt):
    b = BANDS[0]
    for x in BANDS:
        if mean_kt >= x[0]:
            b = x
    return b


def call(spot: dict, t: datetime, wspd_kt, gust_kt, wdir, face_ft_hi=None) -> dict:
    """One hour's call. face_ft_hi = forecast set-wave face at the spot (for wave-sailing)."""
    local = t.astimezone(HST)
    if wspd_kt is None:
        return {"label": "No data"}
    b = band(wspd_kt)
    out = {"time": t.isoformat(), "hour": local.hour, "wspd_kt": round(wspd_kt), "gust_kt": None if gust_kt is None else round(gust_kt),
           "wdir": None if wdir is None else round(wdir), "band": b[1], "sail": b[2], "kite": b[3], "wing": b[4]}
    out["gusty"] = bool(gust_kt and wspd_kt >= 8 and gust_kt / max(wspd_kt, 1) > GUSTY)
    rel = None
    if wdir is not None:
        rel = abs((wdir - spot["facing"] + 180) % 360 - 180)   # 0 = straight onshore
    trade = wdir is not None and 30 <= wdir <= 110
    style = None
    if wspd_kt >= 16:
        if face_ft_hi and face_ft_hi >= 5 and rel is not None and 40 <= rel <= 120:
            style = "Wave-sailing"            # side-on / side-off with real surf
        elif rel is not None and rel < 40:
            style = "Onshore chop, jumping only"
        else:
            style = "Bump-and-jump"
    elif wspd_kt >= 8:
        style = "Light-wind foil"
    out["style"] = style
    out["trade"] = trade
    out["allowed"] = local.hour >= START_HOUR
    if not trade and wdir is not None and wspd_kt >= 8:
        out["note"] = "Not a trade direction: expect shifty, gusty wind"
    return out


def windows(hours: list[dict], min_kt=16):
    """Best continuous daylight window per day at or above min_kt (and allowed)."""
    days = {}
    for h in hours:
        t = datetime.fromisoformat(h["time"]).astimezone(HST)
        if not 11 <= t.hour <= 18:
            continue
        days.setdefault(t.strftime("%Y-%m-%d"), []).append((t, h))
    out = []
    for d, hs in sorted(days.items()):
        best, cur = [], []
        for t, h in hs:
            if (h.get("wspd_kt") or 0) >= min_kt:
                cur.append((t, h))
            else:
                best, cur = (cur if len(cur) > len(best) else best), []
        best = cur if len(cur) > len(best) else best
        peak = max(hs, key=lambda x: x[1].get("wspd_kt") or 0)[1]
        out.append({"date": d, "label": hs[0][0].strftime("%a %b %-d"),
                    "from": best[0][0].strftime("%-I %p") if best else None,
                    "to": (best[-1][0] + timedelta(hours=1)).strftime("%-I %p") if best else None,
                    "peak_kt": peak.get("wspd_kt"), "peak_gust": peak.get("gust_kt"), "band": peak.get("band"),
                    "style": peak.get("style"), "sail": peak.get("sail"), "kite": peak.get("kite"), "wing": peak.get("wing")})
    return out


def diurnal(series: dict, days=14, now=None):
    """Typical trade build: mean and 25-75 % range of observed wind by local hour, last N days."""
    now = now or datetime.now(timezone.utc)
    by = {h: [] for h in range(24)}
    for t, (ms, _d) in series.items():
        if now - t > timedelta(days=days) or ms is None:
            continue
        by[t.astimezone(HST).hour].append(ms * KT)
    out = []
    for h in range(24):
        v = sorted(by[h])
        if len(v) >= 4:
            q = lambda p: v[min(len(v) - 1, int(p * (len(v) - 1)))]
            out.append({"hour": h, "mean": round(stats.fmean(v), 1), "p25": round(q(0.25), 1), "p75": round(q(0.75), 1), "n": len(v)})
    return out


def score(db, start=None):
    """Forecast wind (NWS gridpoint at Kanaha) vs PHOG observations, by lead."""
    res = {}
    rows = db.execute("SELECT issued, valid, lead_h, wspd_kt, gust_kt, wdir FROM wind_forecast WHERE spot='kanaha'").fetchall()
    obs = {datetime.fromisoformat(t): (s, d) for t, s, d in db.execute("SELECT time, wspd_kt, wdir FROM wind_obs")}
    keys = sorted(obs)
    import bisect

    def near(t):
        i = bisect.bisect_left(keys, t)
        best = None
        for j in (i - 1, i):
            if 0 <= j < len(keys) and abs((keys[j] - t).total_seconds()) <= 1800:
                if best is None or abs((keys[j] - t).total_seconds()) < abs((best - t).total_seconds()):
                    best = keys[j]
        return obs[best] if best else None
    for lo, hi, name in ((1, 6, "1-6h"), (18, 30, "24h"), (42, 54, "48h")):
        e, de, hit = [], [], []
        for issued, valid, lead, s, g, d in rows:
            if not lo <= lead <= hi:
                continue
            vt = datetime.fromisoformat(valid)
            if start and vt < start:
                continue
            o = near(vt)
            if not o or o[0] is None or s is None:
                continue
            e.append(s - o[0])
            if d is not None and o[1] is not None and o[0] >= 8:
                de.append((d - o[1] + 180) % 360 - 180)
            hit.append((s >= 16) == (o[0] >= 16))
        if len(e) >= 5:
            res[name] = {"n": len(e), "bias_kt": round(stats.fmean(e), 1), "rmse_kt": round(math.sqrt(stats.fmean([x * x for x in e])), 1),
                         "dir_rmse": round(math.sqrt(stats.fmean([x * x for x in de])), 0) if de else None,
                         "planing_call_right": round(sum(hit) / len(hit), 3)}
        else:
            res[name] = {"n": len(e)}
    return res
