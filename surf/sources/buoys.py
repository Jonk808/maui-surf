"""Buoy observations: NDBC realtime2 (45 days) and CDIP THREDDS (realtime + archive).

Returns tidy records: {time, hs, tp, dp, parts:[...]} where parts come from our
own MEM + watershed partition of the raw directional spectrum.
"""
from __future__ import annotations

import io
import math
from datetime import datetime, timezone

import numpy as np

from .. import http
from ..spectra import (directional_spectrum, ndbc_coeffs, parse_ndbc_spectral_file, partition, bulk)

NDBC = "https://www.ndbc.noaa.gov/data/realtime2"
CDIP_DODS = "https://thredds.cdip.ucsd.edu/thredds/dodsC/cdip"
CDIP_FILE = "https://thredds.cdip.ucsd.edu/thredds/fileServer/cdip"


def ndbc_bulk(station: str) -> list[dict]:
    """Standard met file (.txt): WVHT, DPD, APD, MWD, WSPD, WDIR."""
    txt = http.get(f"{NDBC}/{station}.txt", ttl=1500)
    out = []
    if not txt:
        return out
    lines = txt.splitlines()
    hdr = lines[0].lstrip("#").split()
    for ln in lines[2:]:
        v = ln.split()
        if len(v) != len(hdr):
            continue
        r = dict(zip(hdr, v))
        try:
            t = datetime(int(r["YY"]), int(r["MM"]), int(r["DD"]), int(r["hh"]), int(r["mm"]), tzinfo=timezone.utc)
        except (KeyError, ValueError):
            continue

        def f(k):
            x = r.get(k, "MM")
            return None if x in ("MM", "99.0", "999", "99.00", "9999.0") else float(x)
        out.append({"time": t, "hs": f("WVHT"), "tp": f("DPD"), "dp": f("MWD"), "wspd": f("WSPD"), "wdir": f("WDIR")})
    return out


def ndbc_spectra(station: str):
    """Yield (time, freq, E2d) from raw realtime2 spectral files."""
    names = {"e": "data_spec", "a1": "swdir", "a2": "swdir2", "r1": "swr1", "r2": "swr2"}
    raw = {}
    for k, ext in names.items():
        t = http.get(f"{NDBC}/{station}.{ext}", ttl=1500)
        if not t:
            return
        raw[k] = parse_ndbc_spectral_file(t, scale_r=k in ("r1", "r2"))
    for tm in sorted(set(raw["e"]) & set(raw["a1"]) & set(raw["a2"]) & set(raw["r1"]) & set(raw["r2"])):
        f, ef = raw["e"][tm]
        _, al1 = raw["a1"][tm]
        _, al2 = raw["a2"][tm]
        _, r1 = raw["r1"][tm]
        _, r2 = raw["r2"][tm]
        n = min(map(len, (ef, al1, al2, r1, r2)))
        a1, b1, a2, b2 = ndbc_coeffs(al1[:n], al2[:n], r1[:n], r2[:n])
        yield tm, f[:n], directional_spectrum(f[:n], ef[:n], a1, b1, a2, b2)


def cdip_spectra(cdip_id: str, start: datetime | None = None, end: datetime | None = None, archive=False):
    """CDIP netCDF (realtime `{id}p1_rt.nc` or `archive/{id}p1/{id}p1_historic.nc`).

    Downloads the realtime file whole (small); for archive uses OPeNDAP subsetting.
    Direction convention is checked against CDIP's own waveDp and flipped if needed.
    """
    try:
        import xarray as xr
    except ImportError:
        return
    # OPeNDAP: only the time slice we need crosses the network (realtime files hold months)
    url = f"{CDIP_DODS}/archive/{cdip_id}p1/{cdip_id}p1_historic.nc" if archive else f"{CDIP_DODS}/realtime/{cdip_id}p1_rt.nc"
    try:
        http.note(f"cdip {cdip_id} open {url}")
        ds = xr.open_dataset(url, decode_times=True)
        t = ds["waveTime"].values
    except Exception as e:
        http.note(f"cdip {cdip_id} unavailable: {type(e).__name__}: {str(e)[:120]}")
        return
    sel = np.ones(len(t), bool)
    if start is not None:
        sel &= t >= np.datetime64(start.replace(tzinfo=None))
    if end is not None:
        sel &= t <= np.datetime64(end.replace(tzinfo=None))
    idx = np.nonzero(sel)[0]
    if len(idx) == 0:
        http.note(f"cdip {cdip_id}: no records in window (last {t[-1] if len(t) else None})")
        return
    sl = slice(int(idx[0]), int(idx[-1]) + 1)
    try:
        f = ds["waveFrequency"].values
        sub = ds[["waveEnergyDensity", "waveA1Value", "waveB1Value", "waveA2Value", "waveB2Value", "waveDp"]].isel(waveTime=sl).load()
    except Exception as e:
        http.note(f"cdip {cdip_id} read failed: {type(e).__name__}")
        return
    idx = np.arange(sl.start, sl.stop)
    E = sub["waveEnergyDensity"].values
    A1, B1 = sub["waveA1Value"].values, sub["waveB1Value"].values
    A2, B2 = sub["waveA2Value"].values, sub["waveB2Value"].values
    dp_rep = sub["waveDp"].values
    http.note(f"cdip {cdip_id}: {len(idx)} records")
    # Convention check on the first 50 records: mean dir from (a1,b1) at the peak vs waveDp
    k = np.nanargmax(E, axis=1)
    md = (np.degrees(np.arctan2(B1[np.arange(len(k)), k], A1[np.arange(len(k)), k])) + 360) % 360
    diff = np.nanmedian(np.abs((md - dp_rep + 180) % 360 - 180)[:50])
    flip = diff > 90
    for j, i in enumerate(idx):
        a1, b1 = (-A1[j], -B1[j]) if flip else (A1[j], B1[j])
        tm = datetime.fromtimestamp(t[i].astype("datetime64[s]").astype(int), tz=timezone.utc)
        yield tm, f, directional_spectrum(f, E[j], a1, b1, A2[j], B2[j])


def _has(mod):
    try:
        __import__(mod)
        return True
    except ImportError:
        return False


def _open_tmp(xr, b):
    import tempfile
    tf = tempfile.NamedTemporaryFile(suffix=".nc", delete=False)
    tf.write(b)
    tf.close()
    return xr.open_dataset(tf.name)


def observe(station_cfg: dict, station_id: str, wind=None, start=None, end=None, prefer="cdip", every_h=1):
    """Partitioned observations for one buoy. Tries CDIP then NDBC (or the reverse).
    Returns (source_name, [records])."""
    order = ["cdip", "ndbc"] if prefer == "cdip" else ["ndbc", "cdip"]
    for src in order:
        if src == "cdip" and station_cfg.get("cdip"):
            gen = cdip_spectra(station_cfg["cdip"], start, end)
        elif src == "ndbc":
            gen = ndbc_spectra(station_id)
        else:
            continue
        recs, last = [], None
        for tm, f, E in (gen or []):
            if start and tm < start or end and tm > end:
                continue
            if last and (tm - last).total_seconds() < every_h * 3600 - 60:
                continue
            last = tm
            w = wind(tm) if wind else (None, None)
            parts = partition(f, E, *w)
            ef = E.sum(axis=1) * 5.0
            hs, tp = bulk(f, ef)
            recs.append({"time": tm, "hs": round(hs, 2), "tp": round(tp, 1),
                         "parts": [p.as_dict() for p in parts]})
        http.note(f"obs {station_id} via {src}: {len(recs)} hourly spectra")
        if recs:
            return f"{src}:{station_cfg.get('cdip') if src == 'cdip' else station_id}", recs
    return None, []
