"""Partition -> breaking height at a spot. Simple, documented, every factor visible.

  H_deep   = H_ref / k_ref(dir, T)              undo shadowing already present at the
                                                reference buoy / model point (k_ref>=0.35)
  k_spot   = exposure_factor(spot, dir, T)      ray-cast island shadow x obliquity,
                                                smoothed by spread + diffraction (geometry.py)
  H0       = H_deep * k_spot
  Hb       = gain * 0.39 g^0.2 (T H0^2)^0.4     Komar & Gaughan (1973) breaker height,
                                                = significant (H1/3) breaking face
  combined = sqrt(sum Hb_i^2)                   trains superpose in variance
  face     = [H1/3, H1/10] = [Hb, 1.27 Hb]      Rayleigh ratio for the bigger sets
  Hawaiian = face / 2                           local convention (roughly the back of the wave)

NWS Honolulu also reports face height (trough to crest), so `face` is directly
comparable to the SRF numbers.
"""
from __future__ import annotations

import math

from .geometry import exposure_factor

G = 9.81
M2FT = 3.28084
SET_RATIO = 1.27   # H1/10 / H1/3 for a Rayleigh distribution
NORTH_SECTOR = (285.0, 135.0)   # dirs served by the north reference (clockwise from->to)


def komar_gaughan(h0: float, tp: float) -> float:
    if h0 <= 0 or tp <= 0:
        return 0.0
    return 0.39 * G ** 0.2 * (tp * h0 ** 2) ** 0.4


def in_sector(d, sector):
    a, b = sector
    d %= 360
    return (a <= d or d <= b) if a > b else (a <= d <= b)


def ref_factor(ref_lat, ref_lon, dp, tp, windsea=False) -> float:
    """Shadowing at the reference point itself, no obliquity (open-water buoy)."""
    from .geometry import open_mask, spread_sigma, diffraction_sigma
    import numpy as np
    openness, _ = open_mask(round(ref_lat, 4), round(ref_lon, 4))
    s = math.hypot(spread_sigma(tp, windsea), diffraction_sigma(tp))
    th = np.arange(360.0)
    w = np.exp(-0.5 * (((th - dp + 180) % 360 - 180) / s) ** 2)
    w /= w.sum()
    return max(math.sqrt(float((w * openness).sum())), 0.35)


def break_train(brk: dict, part: dict, ref: dict) -> dict:
    hs, tp, dp = part["hs"], part["tp"], part["dp"]
    ws = bool(part.get("windsea"))
    kref = ref_factor(ref["lat"], ref["lon"], dp, tp, ws)
    h_deep = hs / kref
    lat, lon = brk["sea_point"]
    k = exposure_factor(lat, lon, brk["facing"], dp, tp, is_windsea=ws)
    h0 = h_deep * k
    hb = brk.get("gain", 1.0) * komar_gaughan(h0, tp)
    note = None
    if tp < brk.get("min_period_s", 0):
        note = "short period for this break"
    thr = brk.get("break_threshold_m")
    if thr and (h_deep < thr or tp < brk.get("break_threshold_tp", 0)):
        note = "below outer-reef threshold"
        hb = 0.0
    return {"label": part.get("label") or "", "hs": round(hs, 2), "tp": round(tp, 1), "dp": round(dp),
            "windsea": ws, "k_ref": round(kref, 2), "k_spot": round(k, 2), "h_deep": round(h_deep, 2),
            "hb_m": round(hb, 2), "note": note}


def spot_height(brk: dict, trains: list[dict]) -> dict:
    hb = math.sqrt(sum(t["hb_m"] ** 2 for t in trains)) if trains else 0.0
    lo, hi = hb * M2FT, hb * SET_RATIO * M2FT
    prim = max(trains, key=lambda t: t["hb_m"]) if trains else None
    return {"hb_m": round(hb, 2), "face_ft": [round(lo, 1), round(hi, 1)], "haw_ft": [round(lo / 2, 1), round(hi / 2, 1)],
            "primary": prim["label"] if prim and prim["hb_m"] > 0 else None}


def select_trains(parts_by_ref: dict, refs: dict) -> list[tuple[dict, dict]]:
    """Pick, per direction, which reference point speaks for that swell.
    North sector (285->135 via N) from the north ref, the rest from the south ref."""
    out = []
    for name, parts in parts_by_ref.items():
        r = refs[name]
        for p in parts:
            north = in_sector(p["dp"], NORTH_SECTOR)
            if (r["sector"] == "north") == north:
                out.append((p, r))
    return out


def forecast_spot(spot: dict, parts_by_ref: dict, refs: dict) -> dict:
    """All breaks of one spot for one valid time."""
    breaks = [dict(spot, name=spot["name"])] + [dict(spot, **b) for b in spot.get("breaks", [])]
    res = []
    sel = select_trains(parts_by_ref, refs)
    for b in breaks:
        trains = [break_train(b, p, r) for p, r in sel]
        trains = [t for t in trains if t["hs"] >= 0.1]
        trains.sort(key=lambda t: -t["hb_m"])
        res.append({"break": b["name"], "trains": trains, **spot_height(b, trains)})
    return {"breaks": res, **{k: res[0][k] for k in ("hb_m", "face_ft", "haw_ft", "primary")}}


def wind_quality(spot: dict, wdir, wspd_ms) -> dict:
    """Offshore / side-off / cross / onshore from the spot's written offshore table."""
    if wdir is None or wspd_ms is None:
        return {"class": "unknown"}
    off = spot.get("offshore", {})

    def within(d, rng):
        a, b = rng
        return in_sector(d, (a, b))
    if wspd_ms < 2.5:
        c = "glassy"
    elif within(wdir, off.get("offshore", [0, -1])):
        c = "offshore"
    elif any(within(wdir, r) for r in off.get("side_offshore", [])):
        c = "side-offshore"
    else:
        d = abs((wdir - spot["facing"] + 180) % 360 - 180)
        c = "onshore" if d < 50 else ("side-onshore" if d < 100 else "cross-shore")
    return {"class": c, "wdir": round(wdir), "wspd_kt": round(wspd_ms / 0.5144)}
