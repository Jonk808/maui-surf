"""Wind, tide, NWS products and alerts, PacIOOS model points."""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timedelta, timezone

from .. import http

NWS = "https://api.weather.gov"
COOPS = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
AWC = "https://aviationweather.gov/api/data/metar"
IEM = "https://mesonet.agron.iastate.edu"
NWS_HDR = {"Accept": "application/geo+json"}


# ---------- tide (NOAA CO-OPS 1615680 Kahului) ----------
def tide_predictions(station="1615680", start=None, days=3, interval="hilo"):
    start = start or datetime.now(timezone.utc)
    p = {"station": station, "product": "predictions", "datum": "MLLW", "units": "metric", "time_zone": "gmt",
         "format": "json", "interval": interval, "begin_date": start.strftime("%Y%m%d %H:%M"),
         "end_date": (start + timedelta(days=days)).strftime("%Y%m%d %H:%M"), "application": "maui-surf"}
    j = http.get_json(COOPS, params=p, ttl=6 * 3600)
    out = []
    for r in (j or {}).get("predictions", []):
        out.append({"time": r["t"] + "Z", "h_m": float(r["v"]), "type": r.get("type")})
    return out


def tide_observed(station="1615680", hours=24):
    p = {"station": station, "product": "water_level", "datum": "MLLW", "units": "metric", "time_zone": "gmt",
         "format": "json", "range": hours, "application": "maui-surf"}
    j = http.get_json(COOPS, params=p, ttl=900)
    return [{"time": r["t"] + "Z", "h_m": float(r["v"])} for r in (j or {}).get("data", []) if r.get("v")]


# ---------- wind obs (PHOG METAR) ----------
def metar(icao="PHOG", hours=48):
    j = http.get_json(AWC, params={"ids": icao, "format": "json", "hours": hours}, ttl=900)
    out = []
    for r in j or []:
        wdir = r.get("wdir")
        out.append({"time": datetime.fromtimestamp(r["obsTime"], tz=timezone.utc).isoformat(),
                    "wspd_kt": r.get("wspd"), "wgst_kt": r.get("wgst"),
                    "wdir": None if wdir in (None, "VRB") else float(wdir), "raw": r.get("rawOb")})
    return out


def metar_history(icao="PHOG", start=None, end=None):
    """30+ days of METARs from the Iowa Environmental Mesonet ASOS archive (aviationweather.gov keeps 15 days)."""
    out = {}
    t = None
    for sid in (icao, icao[1:]):  # IEM may file Hawaii ASOS under PHOG or OGG
        p = {"station": sid, "data": ["sknt", "drct"], "tz": "Etc/UTC",
             "format": "onlycomma", "year1": start.year, "month1": start.month, "day1": start.day,
             "year2": end.year, "month2": end.month, "day2": end.day, "missing": "empty", "latlon": "no"}
        t = http.get(f"{IEM}/cgi-bin/request/asos.py", params=p, ttl=-1, timeout=120)
        if t and t.count("\n") > 5:
            break
    if not t:
        return out
    for r in csv.DictReader(io.StringIO(t)):
        try:
            tm = datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            out[tm] = (float(r["sknt"]) * 0.5144, float(r["drct"]))
        except (ValueError, KeyError, TypeError):
            continue
    return out


def wind_lookup(series: dict):
    """Return f(time)->(U10 m/s, dir) using the nearest obs within 90 min."""
    keys = sorted(series)

    def f(t):
        import bisect
        i = bisect.bisect_left(keys, t)
        best = None
        for j in (i - 1, i):
            if 0 <= j < len(keys):
                d = abs((keys[j] - t).total_seconds())
                if d < 5400 and (best is None or d < best[0]):
                    best = (d, series[keys[j]])
        return best[1] if best else (None, None)
    return f


# ---------- model wind (NWS gridpoint forecast = NDFD) ----------
def nws_point_wind(lat, lon):
    pt = http.get_json(f"{NWS}/points/{lat:.4f},{lon:.4f}", ttl=7 * 86400, headers=NWS_HDR)
    if not pt:
        return []
    grid = http.get_json(pt["properties"]["forecastGridData"], ttl=3000, headers=NWS_HDR)
    if not grid:
        return []
    props = grid["properties"]

    def series(name):
        out = []
        for v in props.get(name, {}).get("values", []):
            t0, dur = v["validTime"].split("/")
            t = datetime.fromisoformat(t0)
            hrs = _iso_hours(dur)
            for h in range(hrs):
                out.append((t + timedelta(hours=h), v["value"]))
        return dict(out)
    spd, drc, gst = series("windSpeed"), series("windDirection"), series("windGust")
    unit = props.get("windSpeed", {}).get("uom", "wmoUnit:km_h-1")
    k = 1 / 3.6 if "km_h" in unit else 1.0
    return [{"time": t.isoformat(), "wspd_ms": None if spd[t] is None else spd[t] * k,
             "wgst_ms": None if gst.get(t) is None else gst[t] * k, "wdir": drc.get(t)} for t in sorted(spd)]


def _iso_hours(dur):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?", dur)
    return int(m.group(1) or 0) * 24 + int(m.group(2) or 0) if m else 1


# ---------- NWS surf forecast + alerts ----------
def nws_srf_latest():
    lst = http.get_json(f"{NWS}/products/types/SRF/locations/HFO", ttl=1800, headers=NWS_HDR)
    if not lst or not lst.get("@graph"):
        return None
    p = http.get_json(lst["@graph"][0]["@id"], ttl=1800, headers=NWS_HDR)
    return p and {"issued": p["issuanceTime"], "text": p["productText"], "id": p["id"]}


def nws_srf_archive(day: datetime):
    """All SRFHFO issuances for a UTC day from the IEM NWS text archive (verbatim copies)."""
    j = http.get_json(f"{IEM}/api/1/nws/afos/list.json", params={"pil": "SRFHFO", "date": day.strftime("%Y-%m-%d")}, ttl=-1)
    out = []
    for r in (j or {}).get("data", []):
        t = http.get(f"{IEM}/api/1/nwstext/{r['product_id']}", ttl=-1)
        if t:
            out.append({"issued": r["entered"], "text": t, "id": r["product_id"]})
    return out


_RANGE = re.compile(r"(\d+)\s*(?:-|to)\s*(\d+)")


def parse_srf_maui(text: str) -> dict:
    """Extract the Maui segment's first-period surf ranges (face ft) per shore.
    The 2020+ national SRF format lists rows like 'Surf.........  North Facing  5-7 ...'.
    Parsing is defensive: anything it can't read is left out, never guessed."""
    seg = None
    parts = re.split(r"\n(?=[A-Z][A-Za-z ]+-\s*\n|HIZ\d{3})", text)
    for p in parts:
        if re.search(r"\bMaui\b", p[:200]) and "Surf" in p:
            seg = p
            break
    seg = seg or text
    out = {}
    for shore in ("North", "East", "South", "West"):
        m = re.search(rf"{shore}\s+Facing[^\n]*?(\d+\s*(?:-|to)\s*\d+)", seg, re.I)
        if m:
            a, b = _RANGE.search(m.group(1)).groups()
            out[shore.lower()] = [int(a), int(b)]
    return out


def nws_alerts_maui():
    j = http.get_json(f"{NWS}/alerts/active", params={"area": "HI"}, ttl=600, headers=NWS_HDR)
    out = []
    for f in (j or {}).get("features", []):
        p = f["properties"]
        if "Maui" not in (p.get("areaDesc") or ""):
            continue
        out.append({"id": p["id"], "event": p["event"], "headline": p.get("headline"), "severity": p.get("severity"),
                    "onset": p.get("onset"), "ends": p.get("ends") or p.get("expires"), "area": p.get("areaDesc"),
                    "description": p.get("description"), "url": p.get("@id"), "source": "NWS Honolulu"})
    return out


# ---------- PacIOOS ERDDAP point extraction ----------
def erddap_point(base, dataset, lat, lon, start, end, want=None):
    """Nearest-grid time series. Reads the dataset's dimension/variable list first so
    the query matches whatever axes (time[, z], latitude, longitude) it actually has."""
    info = http.get_json(f"{base}/info/{dataset}/index.json", ttl=7 * 86400)
    if not info:
        return None
    rows = info["table"]["rows"]
    dims = [r[1] for r in rows if r[0] == "dimension"]
    vars_ = [r[1] for r in rows if r[0] == "variable"]
    use = [v for v in (want or vars_) if v in vars_]
    if not use:
        return None
    lon_q = lon % 360 if any(r[0] == "attribute" and r[1] == "longitude" and r[2] == "actual_range" and float(str(r[4]).split(",")[0]) >= 0 for r in rows) else lon
    sel = []
    for d in dims:
        if d == "time":
            sel.append(f"[({start:%Y-%m-%dT%H:%M:%SZ}):1:({end:%Y-%m-%dT%H:%M:%SZ})]")
        elif d.startswith("lat"):
            sel.append(f"[({lat})]")
        elif d.startswith("lon"):
            sel.append(f"[({lon_q})]")
        else:
            sel.append("[0]")
    q = ",".join(v + "".join(sel) for v in use)
    t = http.get(f"{base}/griddap/{dataset}.csv?{q}", ttl=3000, timeout=120)
    if not t:
        return None
    lines = t.splitlines()
    hdr = lines[0].split(",")
    out = []
    for ln in lines[2:]:
        v = dict(zip(hdr, ln.split(",")))
        rec = {"time": v.get("time")}
        for k in use:
            try:
                rec[k] = float(v[k])
            except (ValueError, KeyError):
                rec[k] = None
        out.append(rec)
    return {"vars": use, "rows": out}
