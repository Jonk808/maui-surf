"""Swell-window geometry: island shadowing from a 1 km land mask.

For each break we cast rays from its `sea_point` toward every direction a swell
could come FROM (1 deg steps, out to RAY_KM). A ray that hits land within
RAY_KM is blocked. Shadows from islands farther than FAR_KM are only partly
dark (FAR_FILL), because swell diffracts and refracts back in behind a distant
island.

The open/blocked mask is then smoothed with the swell's directional spread plus
a period-dependent diffraction width. That gives the fraction of a swell train's
energy that reaches the break, by direction and period. This is the "exposure
table" shown on every spot page.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

try:
    from global_land_mask import globe
except ImportError:  # pragma: no cover - dependency documented in requirements
    globe = None

R_EARTH_KM = 6371.0
RAY_KM = 260.0      # reaches past Oahu (~150-200 km) and Hawaii Island
STEP_KM = 0.5
FAR_KM = 120.0
FAR_FILL = 0.5      # blocked fraction for land met beyond FAR_KM
NEAR_SKIP_KM = 0.6  # ignore the first cells (the break's own shoreline)


def destination(lat, lon, bearing_deg, dist_km):
    """Great-circle destination point (vectorised over bearing/dist)."""
    lat1 = np.radians(lat)
    lon1 = np.radians(lon)
    b = np.radians(bearing_deg)
    d = np.asarray(dist_km) / R_EARTH_KM
    lat2 = np.arcsin(np.sin(lat1) * np.cos(d) + np.cos(lat1) * np.sin(d) * np.cos(b))
    lon2 = lon1 + np.arctan2(np.sin(b) * np.sin(d) * np.cos(lat1), np.cos(d) - np.sin(lat1) * np.sin(lat2))
    return np.degrees(lat2), np.degrees(lon2)


def bearing(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH_KM * math.asin(math.sqrt(a))


@lru_cache(maxsize=64)
def open_mask(lat: float, lon: float) -> tuple[np.ndarray, np.ndarray]:
    """Return (openness[360], first_land_km[360]) for directions 0..359 deg.

    openness 1 = clear to RAY_KM; 0 = land within FAR_KM; 1-FAR_FILL = land
    only beyond FAR_KM.
    """
    if globe is None:
        raise RuntimeError("global-land-mask is required for geometry")
    dirs = np.arange(360.0)
    dists = np.arange(NEAR_SKIP_KM, RAY_KM, STEP_KM)
    B, D = np.meshgrid(dirs, dists, indexing="ij")
    la, lo = destination(lat, lon, B, D)
    land = globe.is_land(la, lo)
    hit = land.any(axis=1)
    first = np.where(hit, dists[np.argmax(land, axis=1)], np.inf)
    openness = np.where(~hit, 1.0, np.where(first > FAR_KM, 1.0 - FAR_FILL, 0.0))
    return openness, first


def diffraction_sigma(tp: float) -> float:
    """Extra angular smoothing (deg) for refraction/diffraction around headlands.
    Heuristic: longer period swell bends further into shadows."""
    return float(np.clip(3.0 + 0.6 * (tp - 8.0), 3.0, 10.0))


def spread_sigma(tp: float, is_windsea: bool) -> float:
    """Default directional spread (deg, 1-sigma) when the spectrum doesn't give one."""
    if is_windsea:
        return 30.0
    return float(np.clip(22.0 - 0.8 * (tp - 8.0), 8.0, 22.0))


def _wrap(a):
    return (np.asarray(a) + 180.0) % 360.0 - 180.0


def exposure_factor(lat, lon, facing, dp, tp, sigma=None, is_windsea=False) -> float:
    """Height multiplier (0..1) for a swell train from direction dp with period tp.

    energy fraction = sum D(theta) * open(theta) * max(cos(theta - facing), 0)
    height factor   = sqrt(energy fraction)
    D is a wrapped Gaussian with sigma = sqrt(spread^2 + diffraction^2).
    """
    openness, _ = open_mask(round(lat, 4), round(lon, 4))
    s = sigma if sigma is not None else spread_sigma(tp, is_windsea)
    s = math.hypot(s, diffraction_sigma(tp))
    th = np.arange(360.0)
    w = np.exp(-0.5 * (_wrap(th - dp) / s) ** 2)
    w /= w.sum()
    obliq = np.clip(np.cos(np.radians(_wrap(th - facing))), 0.0, None)
    frac = float((w * openness * obliq).sum())
    return math.sqrt(max(frac, 0.0))


def exposure_table(lat, lon, facing, periods=(8, 12, 16), step=10):
    """Rows of direction -> height factor at several periods, plus what blocks it."""
    openness, first = open_mask(round(lat, 4), round(lon, 4))
    rows = []
    for d in range(0, 360, step):
        row = {"dir": d, "open": float(openness[d]),
               "land_km": None if not np.isfinite(first[d]) else round(float(first[d]), 1)}
        for t in periods:
            row[f"k{t}"] = round(exposure_factor(lat, lon, facing, d, t), 2)
        rows.append(row)
    return rows


ISLANDS = {  # rough centroids, only used to label what blocks a ray
    "West Maui": (20.90, -156.60), "East Maui (Haleakala)": (20.75, -156.20),
    "Molokai": (21.13, -157.00), "Lanai": (20.83, -156.92), "Kaho'olawe": (20.55, -156.61),
    "Oahu": (21.45, -157.97), "Hawaii Island": (19.6, -155.5),
}


def blocker_name(lat, lon, d, land_km) -> str | None:
    if land_km is None:
        return None
    la, lo = destination(lat, lon, d, land_km + 2)
    best, bd = None, 1e9
    for n, (a, b) in ISLANDS.items():
        k = haversine_km(float(la), float(lo), a, b)
        if k < bd:
            best, bd = n, k
    return best


def window_summary(lat, lon, facing, tp=14, thresh_open=0.6, thresh_part=0.25):
    """Compress the table into open / partial arcs for a written summary."""
    ks = np.array([exposure_factor(lat, lon, facing, d, tp) for d in range(360)])
    cls = np.where(ks >= thresh_open, 2, np.where(ks >= thresh_part, 1, 0))
    arcs = []
    start = 0
    # rotate so we start at a class boundary
    changes = np.nonzero(cls != np.roll(cls, 1))[0]
    if len(changes) == 0:
        return [{"from": 0, "to": 359, "class": ["blocked", "partial", "open"][cls[0]]}]
    start = changes[0]
    order = [(start + i) % 360 for i in range(360)]
    cur, a0 = cls[order[0]], order[0]
    for i in order[1:] + [order[0]]:
        if cls[i] != cur:
            arcs.append({"from": int(a0), "to": int((i - 1) % 360), "class": ["blocked", "partial", "open"][cur]})
            cur, a0 = cls[i], i
    return arcs
