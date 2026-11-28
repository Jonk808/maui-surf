"""Orchestration: issue forecasts, ingest observations, score, export site data."""
from __future__ import annotations

import json
import math
import statistics as stats
from bisect import bisect_left
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import http, store
from .confidence import assess
from .sources import buoys, gfswave, met
from .transform import forecast_spot, select_trains

ROOT = Path(__file__).resolve().parent.parent
LEADS = (24, 48, 72)


def cfg():
    st = yaml.safe_load((ROOT / "config/stations.yaml").read_text())
    sp = yaml.safe_load((ROOT / "config/spots.yaml").read_text())["spots"]
    chk = ROOT / "data/station_check.json"
    if chk.exists():  # NDBC's own coordinates beat anything typed into the config
        for sid, r in json.loads(chk.read_text()).get("buoys", {}).items():
            if sid in st["buoys"] and r.get("ndbc_latlon"):
                st["buoys"][sid]["lat"], st["buoys"][sid]["lon"] = r["ndbc_latlon"]
    return st, sp


def refs_from(st, north="51205", south="51213"):
    b = st["buoys"]
    return {north: {"lat": b[north]["lat"], "lon": b[north]["lon"], "sector": "north", "id": north},
            south: {"lat": b[south]["lat"], "lon": b[south]["lon"], "sector": "south", "id": south}}


def choose_refs(db, st, start, end, north=None):
    """First buoy in each reference chain with >= 24 observations in the window."""
    def has(sid):
        n = db.execute("SELECT COUNT(*) FROM observation WHERE station=? AND time BETWEEN ? AND ?",
                       (sid, start.isoformat(), end.isoformat())).fetchone()[0]
        return n >= 24
    chains = st.get("references", {"north": ["51205"], "south": ["51213"]})
    nch = [north] + [x for x in chains["north"] if x != north] if north else chains["north"]
    n = next((x for x in nch if has(x)), nch[0])
    s = next((x for x in chains["south"] if has(x)), chains["south"][0])
    return refs_from(st, n, s)


def _iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _label(p):
    from .spectra import label_for
    return label_for(p["tp"], p["dp"], p.get("windsea", False))


# ---------------------------------------------------------------- forecasts
def issue_gfs(db, cycle, spots, refs, every_h=3, max_lead=120, upstream=None, track=None, agreement=None):
    """Fetch one GFS-Wave cycle and store reference + spot forecasts. Returns rows by station."""
    want = sorted(set(refs) | {"51001", "51201", "51205", "51212", "51213"})
    got = gfswave.fetch_cycle(cycle, want)
    issued = _iso(cycle)
    for stn, rows in got.items():
        store.put_ref(db, issued, stn, rows, "gfswave")
    if not all(r in got for r in refs):
        return got
    by_valid = {r: {x["valid"]: x for x in got[r]} for r in refs}
    valids = sorted(set.intersection(*(set(v) for v in by_valid.values())))
    for v in valids:
        lead = int((v - cycle).total_seconds() // 3600)
        if lead % every_h or lead > max_lead:
            continue
        parts = {r: [dict(p, label=_label(p)) for p in by_valid[r][v]["parts"]] for r in refs}
        for s in spots:
            res = forecast_spot(s, parts, refs)
            conf = assess(s, res["breaks"][0], lead, agreement=agreement,
                          upstream=(upstream or {}).get(s["slug"]), track=(track or {}).get(s["slug"]))
            store.put_spot(db, issued, s["slug"], _iso(v), lead, res, conf, "gfswave")
    db.commit()
    return got


def ingest_obs(db, st, spots, refs, start, end, wind=None):
    """Partition observed spectra for every buoy, then 'nowcast' each spot by running
    the same transform on observed trains. Returns a source report."""
    report = {}
    for sid, scfg in st["buoys"].items():
        http.note(f"obs {sid}")
        src, recs = buoys.observe(scfg, sid, wind=wind, start=start, end=end)
        report[sid] = {"source": src, "n": len(recs),
                       "first": _iso(recs[0]["time"]) if recs else None, "last": _iso(recs[-1]["time"]) if recs else None}
        if recs:
            store.put_obs(db, sid, recs, src)
    db.commit()
    if refs is not None:
        report["_nowcast"] = nowcast(db, spots, refs)
    return report


def nowcast(db, spots, refs):
    """Run the spot transform on observed trains at the reference buoys.

    Works per sector: a north-shore spot only needs the north buoy, a south-shore spot
    only the south buoy, so one dead buoy doesn't blank the other coast."""
    obs = {r: _obs_series(db, r) for r in refs}
    if not any(obs.values()):
        return "skipped: no reference buoy has observations"
    times = sorted(set().union(*[set(v) for v in obs.values()]))
    times = [t for i, t in enumerate(times) if i == 0 or (t - times[i - 1]).total_seconds() >= 3000]
    n = 0
    for t in times:
        parts, have = {}, set()
        for r in refs:
            rec = _nearest(obs[r], t, 2400) if obs[r] else None
            parts[r] = rec["parts"] if rec else []
            if rec:
                have.add(refs[r]["sector"])
        wrote = False
        for s_ in spots:
            need = "north" if s_.get("nws_shore") in ("north", "east") else "south"
            if need not in have:
                continue
            res = forecast_spot(s_, parts, refs)
            db.execute("INSERT OR REPLACE INTO spot_nowcast VALUES(?,?,?,?,?,?)",
                       (s_["slug"], _iso(t), res["face_ft"][0], res["face_ft"][1], res["hb_m"], "+".join(sorted(have))))
            wrote = True
        n += wrote
    db.commit()
    return f"{n} hours from " + "+".join(f"{r}({len(obs[r])})" for r in refs)


def _obs_series(db, station):
    out = {}
    for t, hs, tp, parts in db.execute("SELECT time, hs, tp, parts FROM observation WHERE station=? ORDER BY time", (station,)):
        out[datetime.fromisoformat(t)] = {"hs": hs, "tp": tp, "parts": json.loads(parts)}
    return out


def _nearest(series: dict, t, tol_s):
    keys = list(series)
    i = bisect_left(keys, t)
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(keys):
            d = abs((keys[j] - t).total_seconds())
            if d <= tol_s and (best is None or d < best[0]):
                best = (d, series[keys[j]])
    return best[1] if best else None


def ingest_srf(db, start, end):
    d = start
    n = 0
    while d <= end:
        for p in met.nws_srf_archive(d):
            ranges = met.parse_srf_maui(p["text"])
            for shore, (lo, hi) in ranges.items():
                db.execute("INSERT OR IGNORE INTO nws_srf VALUES(?,?,?,?,?)", (p["issued"], shore, lo, hi, p["id"]))
                n += 1
        d += timedelta(days=1)
    db.commit()
    return n


# ---------------------------------------------------------------- scoring
def _metrics(pairs):
    pairs = [(f, o) for f, o in pairs if f is not None and o is not None and math.isfinite(f) and math.isfinite(o)]
    n = len(pairs)
    if n < 3:
        return {"n": n}
    e = [f - o for f, o in pairs]
    fs, os_ = zip(*pairs)
    try:
        r = stats.correlation(fs, os_)
    except stats.StatisticsError:
        r = None
    return {"n": n, "bias": round(stats.fmean(e), 3), "rmse": round(math.sqrt(stats.fmean([x * x for x in e])), 3),
            "mae": round(stats.fmean([abs(x) for x in e]), 3), "r": None if r is None else round(r, 3),
            "mean_obs": round(stats.fmean(os_), 3)}


def score(db, start=None, end=None):
    """All verification numbers, in one JSON-able dict."""
    out = {"generated": _iso(datetime.now(timezone.utc)), "window": [start and _iso(start), end and _iso(end)],
           "reference": {}, "trains": {}, "spots": {}, "nws": {}, "reports": {}}
    win = lambda t: (start is None or t >= start) and (end is None or t <= end)
    # 1. model Hs at buoy vs observed Hs, with persistence baseline
    stations = [r[0] for r in db.execute("SELECT DISTINCT station FROM ref_forecast")]
    for stn in stations:
        obs = _obs_series(db, stn)
        if not obs:
            out["reference"][stn] = {"status": "no observations"}
            continue
        res = {}
        for L in LEADS:
            pairs, pers = [], []
            q = db.execute("SELECT issued, valid, hs, parts FROM ref_forecast WHERE station=? AND lead_h BETWEEN ? AND ?",
                           (stn, L - 1, L + 1))
            seen = set()
            for issued, valid, hs, parts in q:
                key = (issued, valid)
                vt = datetime.fromisoformat(valid.replace("Z", "+00:00"))
                it = datetime.fromisoformat(issued.replace("Z", "+00:00"))
                if key in seen or not win(vt):
                    continue
                seen.add(key)
                o = _nearest(obs, vt, 2400)
                o0 = _nearest(obs, it, 3600)
                if o is None:
                    continue
                pairs.append((hs, o["hs"]))
                if o0 is not None:
                    pers.append((o0["hs"], o["hs"]))
            m = _metrics(pairs)
            p = _metrics(pers)
            if m.get("rmse") and p.get("rmse"):
                m["persistence_rmse"] = p["rmse"]
                m["skill_vs_persistence"] = round(1 - m["rmse"] / p["rmse"], 3)
            res[f"{L}h"] = m
        out["reference"][stn] = res
        out["trains"][stn] = _train_scores(db, stn, obs, win)
    # 2. spot forecast vs spot nowcast (same transform applied to observed trains)
    for (spot,) in db.execute("SELECT DISTINCT spot FROM spot_forecast"):
        now = {datetime.fromisoformat(t.replace("Z", "+00:00")): (lo + hi) / 2
               for t, lo, hi in db.execute("SELECT time, face_lo, face_hi FROM spot_nowcast WHERE spot=? ORDER BY time", (spot,))}
        res = {}
        for L in LEADS:
            pairs, pers = [], []
            for issued, valid, lo, hi in db.execute(
                    "SELECT issued, valid, face_lo, face_hi FROM spot_forecast WHERE spot=? AND lead_h BETWEEN ? AND ?", (spot, L - 1, L + 1)):
                vt = datetime.fromisoformat(valid.replace("Z", "+00:00"))
                if not win(vt):
                    continue
                o = _nearest(now, vt, 2400)
                o0 = _nearest(now, datetime.fromisoformat(issued.replace("Z", "+00:00")), 3600)
                if o is None:
                    continue
                pairs.append(((lo + hi) / 2, o))
                if o0 is not None:
                    pers.append((o0, o))
            m = _metrics(pairs)
            p = _metrics(pers)
            if m.get("rmse") and p.get("rmse"):
                m["persistence_rmse"] = p["rmse"]
                m["skill_vs_persistence"] = round(1 - m["rmse"] / p["rmse"], 3)
            res[f"{L}h"] = m
        res["nowcast_hours"] = len(now)
        out["spots"][spot] = res
    # 3. agreement with NWS SRF (their forecast, face ft) - NOT observations
    out["nws"] = _nws_agreement(db, win)
    # 4. user reports
    for spot, n, bias, mae in _report_scores(db):
        out["reports"][spot] = {"n": n, "bias_ft": bias, "mae_ft": mae}
    return out


def _train_scores(db, stn, obs, win):
    """Match the observed dominant swell train to the nearest model partition (24 h lead)."""
    errs = {"hs": [], "tp": [], "dp": []}
    raw_dir = []  # unfiltered: biggest model train vs biggest observed swell, catches convention errors
    for issued, valid, parts in db.execute(
            "SELECT issued, valid, parts FROM ref_forecast WHERE station=? AND lead_h BETWEEN 23 AND 25", (stn,)):
        vt = datetime.fromisoformat(valid.replace("Z", "+00:00"))
        if not win(vt):
            continue
        o = _nearest(obs, vt, 2400)
        if not o:
            continue
        sw = [p for p in o["parts"] if not p["windsea"] and p["hs"] >= 0.3]
        if not sw:
            continue
        ob = max(sw, key=lambda p: p["hs"])
        mp = json.loads(parts)
        if not mp:
            continue
        big = max(mp, key=lambda p: p["hs"])
        raw_dir.append((big["dp"] - ob["dp"] + 180) % 360 - 180)
        cost = lambda p: abs(math.log(p["tp"] / ob["tp"])) / 0.15 + abs((p["dp"] - ob["dp"] + 180) % 360 - 180) / 30
        m = min(mp, key=cost)
        if cost(m) > 4:
            continue
        errs["hs"].append(m["hs"] - ob["hs"])
        errs["tp"].append(m["tp"] - ob["tp"])
        errs["dp"].append((m["dp"] - ob["dp"] + 180) % 360 - 180)
    out = {"n": len(errs["hs"])}
    for k, v in errs.items():
        if len(v) >= 3:
            out[k] = {"bias": round(stats.fmean(v), 2), "rmse": round(math.sqrt(stats.fmean([x * x for x in v])), 2)}
    if raw_dir:
        med = sorted(raw_dir)[len(raw_dir) // 2]
        out["unmatched_dir_median"] = round(med, 1)
        if abs(med) > 120:
            out["warning"] = f"median direction error {med:+.0f} deg between biggest model and observed swell: direction convention?"
    return out


def _nws_agreement(db, win):
    """For each SRF issuance, compare its first-period Maui shore range with our
    max face over the next 12 daylight hours from the latest cycle before it."""
    spots = {s["slug"]: s for s in cfg()[1]}
    res = {}
    for slug, s in spots.items():
        shore = s.get("nws_shore")
        pairs, overlap = [], []
        for issued, lo, hi in db.execute("SELECT issued, lo, hi FROM nws_srf WHERE shore=?", (shore,)):
            it = datetime.fromisoformat(issued.replace("Z", "+00:00"))
            if not win(it):
                continue
            row = db.execute("SELECT MAX(issued) FROM spot_forecast WHERE spot=? AND issued<=?", (slug, _iso(it))).fetchone()
            if not row or not row[0]:
                continue
            q = db.execute("SELECT MAX(face_lo), MAX(face_hi) FROM spot_forecast WHERE spot=? AND issued=? AND valid BETWEEN ? AND ?",
                           (slug, row[0], _iso(it), _iso(it + timedelta(hours=12)))).fetchone()
            if not q or q[0] is None:
                continue
            pairs.append(((q[0] + q[1]) / 2, (lo + hi) / 2))
            overlap.append(q[0] <= hi and q[1] >= lo)
        m = _metrics(pairs)
        if overlap:
            m["range_overlap"] = round(sum(overlap) / len(overlap), 3)
        m["nws_shore"] = shore
        res[slug] = m
    return res


def _report_scores(db):
    out = []
    for (spot,) in db.execute("SELECT DISTINCT spot FROM report"):
        errs = []
        for t, ft in db.execute("SELECT time, face_ft FROM report WHERE spot=?", (spot,)):
            r = db.execute("SELECT face_lo, face_hi FROM spot_forecast WHERE spot=? AND issued<=? ORDER BY issued DESC, ABS(julianday(valid)-julianday(?)) LIMIT 1",
                           (spot, t, t)).fetchone()
            if r:
                errs.append((r[0] + r[1]) / 2 - ft)
        if errs:
            out.append((spot, len(errs), round(stats.fmean(errs), 2), round(stats.fmean(map(abs, errs)), 2)))
    return out


def spot_track(scores):
    """Per-spot 24 h numbers in feet, for the confidence 'track' factor."""
    out = {}
    for slug, s in scores.get("spots", {}).items():
        m = s.get("24h", {})
        if m.get("n", 0) >= 10:
            out[slug] = {"n": m["n"], "bias": m["bias"], "mean_obs": m["mean_obs"]}
    return out
