"""NOAA GFS-Wave (WAVEWATCH III) station bulletins.

Each 6-hourly cycle publishes `gfswave.tCCz.bull_tar` with one text bulletin per
output point. Rows give day/hour, total Hs, and up to six tracked partitions
(Hs, Tp, dir); a leading '*' marks a partition under active wind forcing.
The bulletin's dir is the direction waves travel TOWARD (oceanographic). Verified
2026-11-28 against buoys 51001/51201: model 158 deg vs observed 338 deg, so we
convert to the direction waves come FROM, like every other source here.
Live runs come from NOMADS (~10 days kept); older runs from NOAA's Open Data
bucket on AWS, which is what makes a 24/48/72 h backtest possible.
"""
from __future__ import annotations

import io
import re
import tarfile
from datetime import datetime, timedelta, timezone

from .. import http

AWS = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
NOMADS = "https://nomads.ncep.noaa.gov/pub/data/nccf/com/gfs/prod"

_CYCLE = re.compile(r"Cycle\s*:\s*(\d{8})\s*t?(\d{2})")
_ROW = re.compile(r"^\|\s*(\d{1,2})\s+(\d{2})\s*\|\s*([\d.]+)\s+(\d+)\s*(\d*)\s*\|(.*)$")
_PART = re.compile(r"(\*?)\s*([\d.]+)\s+([\d.]+)\s+(\d+)")


def parse_bulletin(text: str, cycle: datetime | None = None) -> list[dict]:
    """Parse a .bull file into [{valid, lead_h, hs, parts:[{hs,tp,dp,windsea}]}]."""
    m = _CYCLE.search(text)
    if m:
        cycle = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H").replace(tzinfo=timezone.utc)
    if cycle is None:
        raise ValueError("bulletin has no cycle line and none was given")
    rows = []
    prev = cycle - timedelta(hours=1)
    for line in text.splitlines():
        r = _ROW.match(line.strip())
        if not r:
            continue
        day, hour = int(r.group(1)), int(r.group(2))
        # resolve the month: walk forward from the previous row
        cand = prev.replace(hour=0, minute=0)
        valid = None
        for add in range(0, 40):
            d = cand + timedelta(days=add)
            if d.day == day:
                v = d.replace(hour=hour)
                if v >= prev:
                    valid = v
                    break
        if valid is None:
            continue
        prev = valid
        parts = []
        for cell in r.group(6).split("|"):
            pm = _PART.search(cell)
            if pm:
                parts.append({"hs": float(pm.group(2)), "tp": float(pm.group(3)), "dp": (float(pm.group(4)) + 180.0) % 360.0,
                              "windsea": pm.group(1) == "*"})
        rows.append({"valid": valid, "lead_h": int((valid - cycle).total_seconds() // 3600),
                     "hs": float(r.group(3)), "n": int(r.group(4)), "parts": parts})
    return rows


def _paths(cycle: datetime):
    d, c = cycle.strftime("%Y%m%d"), cycle.strftime("%H")
    return f"gfs.{d}/{c}/wave/station", c


def fetch_cycle(cycle: datetime, stations: list[str], prefer_nomads=True) -> dict[str, list[dict]]:
    """Return {station: rows} for one cycle. Tries per-station files then the tarball,
    first on NOMADS (recent) then on AWS (archive)."""
    path, c = _paths(cycle)
    out = {}
    bases = [NOMADS, AWS] if prefer_nomads else [AWS, NOMADS]
    for base in bases:
        for st in stations:
            if st in out:
                continue
            t = http.get(f"{base}/{path}/bulls.t{c}z/gfswave.{st}.bull", ttl=-1)
            if t:
                out[st] = parse_bulletin(t, cycle)
        if len(out) == len(stations):
            return out
        b = http.get(f"{base}/{path}/gfswave.t{c}z.bull_tar", ttl=-1, binary=True, timeout=240)
        if not b:
            continue
        try:
            with tarfile.open(fileobj=io.BytesIO(b)) as tf:
                names = {n.split("/")[-1]: n for n in tf.getnames()}
                for st in stations:
                    key = f"gfswave.{st}.bull"
                    if st not in out and key in names:
                        out[st] = parse_bulletin(tf.extractfile(names[key]).read().decode(), cycle)
        except tarfile.TarError:
            continue
        if len(out) == len(stations):
            break
    return out


def list_points(cycle: datetime) -> list[str]:
    """Station ids present in a cycle's bull_tar (used to verify IDs)."""
    path, c = _paths(cycle)
    for base in (NOMADS, AWS):
        b = http.get(f"{base}/{path}/gfswave.t{c}z.bull_tar", ttl=-1, binary=True, timeout=240)
        if b:
            with tarfile.open(fileobj=io.BytesIO(b)) as tf:
                return sorted(n.split("/")[-1].replace("gfswave.", "").replace(".bull", "") for n in tf.getnames())
    return []


def latest_cycle(now: datetime | None = None, delay_h=5) -> datetime:
    now = now or datetime.now(timezone.utc)
    t = now - timedelta(hours=delay_h)
    return t.replace(hour=(t.hour // 6) * 6, minute=0, second=0, microsecond=0)
