"""Confidence for each call, as a product of named factors so the page can say why.

score = lead * agreement * upstream * shadow_edge * regime * track_record
High >= 0.70, Medium >= 0.45, else Low.
"""
from __future__ import annotations

import math

from .geometry import exposure_factor


def _lead(h):
    if h <= 24:
        return 0.95, f"{h} h ahead: model swell timing is usually good inside a day"
    if h <= 48:
        return 0.85, f"{h} h ahead: arrival time can slip by several hours"
    if h <= 72:
        return 0.72, f"{h} h ahead: storm track still moving in the model"
    return 0.55, f"{h} h ahead: beyond 3 days the source storm may not exist yet"


def shadow_sensitivity(brk, dp, tp):
    """|d k / d theta| in % per 10 deg around the train direction."""
    lat, lon = brk["sea_point"]
    k0 = exposure_factor(lat, lon, brk["facing"], dp, tp)
    k1 = exposure_factor(lat, lon, brk["facing"], dp + 5, tp)
    k2 = exposure_factor(lat, lon, brk["facing"], dp - 5, tp)
    if k0 <= 0.05:
        return 0.0, k0
    return abs(k1 - k2) / k0 * 100, k0


def assess(spot, brk_result, lead_h, agreement=None, upstream=None, track=None):
    factors = []
    f, why = _lead(lead_h)
    factors.append(("lead", f, why))
    if agreement is not None:  # relative diff between regional and global model Hs at the ref point
        if agreement < 0.15:
            factors.append(("models", 1.0, f"PacIOOS regional and NOAA global models agree within {agreement:.0%}"))
        elif agreement < 0.35:
            factors.append(("models", 0.85, f"Models differ by {agreement:.0%} on size"))
        else:
            factors.append(("models", 0.65, f"Models disagree by {agreement:.0%}"))
    prim = brk_result["trains"][0] if brk_result["trains"] else None
    if prim and prim["hb_m"] > 0:
        sens, k0 = shadow_sensitivity(dict(spot, **{"sea_point": spot["sea_point"], "facing": spot["facing"]}), prim["dp"], prim["tp"])
        if sens > 40:
            factors.append(("shadow", 0.7, f"Main swell ({prim['dp']}°) sits on a shadow edge: 10° of direction error changes size by ~{sens:.0f}%"))
        elif sens > 20:
            factors.append(("shadow", 0.85, f"Partly shadowed direction ({prim['dp']}°): size is direction-sensitive"))
        else:
            factors.append(("shadow", 1.0, f"Main swell ({prim['dp']}°) is well inside the window"))
        if prim["windsea"] or prim["tp"] < 9:
            factors.append(("regime", 0.85, "Wind-swell driven: depends on the trade forecast"))
        elif prim["tp"] >= 13:
            factors.append(("regime", 1.0, "Long-period groundswell: travels predictably"))
        if upstream is True:
            factors.append(("upstream", 1.05, "Already seen at NW Hawaii buoy 51001"))
        elif upstream is False and prim["tp"] >= 13 and 280 <= prim["dp"] <= 360:
            factors.append(("upstream", 0.85, "Not yet visible at NW Hawaii buoy 51001"))
    else:
        factors.append(("size", 0.9, "Flat or near-flat: small absolute errors"))
    if track and track.get("n", 0) >= 10 and track.get("mean_obs"):
        rel = abs(track["bias"]) / max(track["mean_obs"], 0.5)
        if rel > 0.3:
            factors.append(("track", 0.8, f"Recent bias at this spot {track['bias']:+.1f} ft over {track['n']} checks"))
        else:
            factors.append(("track", 1.0, f"Recent bias at this spot {track['bias']:+.1f} ft over {track['n']} checks"))
    score = math.prod(f for _, f, _ in factors)
    score = min(score, 0.99)
    level = "High" if score >= 0.70 else ("Medium" if score >= 0.45 else "Low")
    return {"level": level, "score": round(score, 2), "drivers": [{"factor": n, "weight": w, "why": y} for n, w, y in factors]}
