"""CLI.  python -m surf <command>

  verify-stations          check every station / dataset ID against live metadata
  backtest --days 30       issue forecasts from archived GFS-Wave cycles, score vs buoys/NWS
  live                     hourly job: latest cycle, obs, wind, tide, alerts, news -> site data
  exposure                 regenerate docs/exposure-tables.md
  demo                     synthetic data so the site builds offline (marked DEMO everywhere)
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import http, store
from .export import exposure_json, write
from .pipeline import ROOT, _iso, cfg, choose_refs, ingest_obs, ingest_srf, issue_gfs, nowcast, refs_from, score, spot_track
from .sources import buoys, gfswave, met, news
from .report import write_backtest_report, write_exposure_md


def utcnow():
    return datetime.now(timezone.utc)


def cmd_verify_stations(a):
    st, _ = cfg()
    out = {"checked": _iso(utcnow()), "buoys": {}, "other": {}}
    cyc = gfswave.latest_cycle()
    pts = gfswave.list_points(cyc)
    for sid, b in st["buoys"].items():
        r = {"name_cfg": b["name"]}
        page = http.get(f"https://www.ndbc.noaa.gov/station_page.php?station={sid}", ttl=0)
        if page:
            import re
            m = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
            r["ndbc_title"] = re.sub(r"<[^>]+>|\s+", " ", m.group(1)).strip() if m else None
            m = re.search(r"([\d.]+)\s*N\s+([\d.]+)\s*W", page)
            if m:
                r["ndbc_latlon"] = [float(m.group(1)), -float(m.group(2))]
        bulk = buoys.ndbc_bulk(sid)
        r["ndbc_last_obs"] = _iso(bulk[0]["time"]) if bulk else None
        if b.get("cdip"):
            src, recs = buoys.observe(b, sid, start=utcnow() - timedelta(days=2), end=utcnow(), prefer="cdip")
            r["cdip_last_obs"] = _iso(recs[-1]["time"]) if recs and src and src.startswith("cdip") else None
        r["in_gfswave_bulletins"] = sid in pts
        out["buoys"][sid] = r
    out["other"]["gfswave_cycle"] = _iso(cyc)
    out["other"]["gfswave_points_total"] = len(pts)
    out["other"]["gfswave_hawaii_points"] = [p for p in pts if p.startswith("51")]
    t = met.tide_predictions(st["tide"]["coops"], days=1)
    out["other"]["coops_1615680"] = bool(t)
    m = met.metar(st["metar"]["icao"], hours=3)
    out["other"]["metar_PHOG"] = m[0]["raw"] if m else None
    for key in ("pacioos_ww3", "pacioos_swan"):
        ds = st["models"][key]
        info = http.get_json(f"{st['models']['erddap']}/info/{ds}/index.json", ttl=0)
        rng = None
        if info:
            for row in info["table"]["rows"]:
                if row[0] == "attribute" and row[1] == "NC_GLOBAL" and row[2] in ("time_coverage_end",):
                    rng = row[4]
        out["other"][ds] = {"exists": bool(info), "time_coverage_end": rng,
                            "variables": [r[1] for r in (info or {"table": {"rows": []}})["table"]["rows"] if r[0] == "variable"]}
    srf = met.nws_srf_latest()
    out["other"]["nws_srf_latest"] = srf and srf["issued"]
    # Meta tokenless oEmbed (featured posts): probe with Instagram's own public profile
    j = http.get_json("https://graph.facebook.com/v25.0/instagram_oembed",
                      params={"url": "https://www.instagram.com/instagram/", "omitscript": "true"}, ttl=0)
    out["other"]["meta_oembed_tokenless"] = bool(j and j.get("html")) or (j or {}).get("error", {}).get("message", "no answer")
    Path(ROOT / "data/station_check.json").write_text(json.dumps(out, indent=1))
    http.dump_log()
    print(json.dumps(out, indent=1))


def cmd_backtest(a):
    st, spots = cfg()
    end = (datetime.fromisoformat(a.end).replace(tzinfo=timezone.utc) if a.end else utcnow()).replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(days=a.days)
    db = store.connect(a.db)
    # observations cover the verification window plus 3 days before (persistence at issue time)
    wind_series = met.metar_history(st["metar"]["icao"], start - timedelta(days=4), end)
    wind = met.wind_lookup(wind_series) if wind_series else None
    http.note('backtest: observations')
    obs_report = ingest_obs(db, st, spots, None, start - timedelta(days=3), end, wind=wind)
    refs = choose_refs(db, st, start, end, north=a.north)
    http.note(f"references chosen: {list(refs)}")
    obs_report["_nowcast"] = nowcast(db, spots, refs)
    print("obs", json.dumps(obs_report, indent=1), flush=True)
    http.note('backtest: NWS SRF archive')
    srf_n = ingest_srf(db, start - timedelta(days=1), end)
    print("srf rows", srf_n, flush=True)
    cyc = start - timedelta(days=3)
    cyc = cyc.replace(hour=0)
    n = 0
    while cyc <= end - timedelta(hours=6):
        if cyc.hour in a.cycles:
            got = issue_gfs(db, cyc, spots, refs)
            n += bool(got)
            print(cyc.isoformat(), {k: len(v) for k, v in got.items()}, flush=True)
        cyc += timedelta(hours=6)
    http.note('backtest: scoring')
    sc = score(db, start, end)
    sc["inputs"] = {"observations": obs_report, "srf_rows": srf_n, "cycles": n, "wind_obs": len(wind_series),
                    "refs": list(refs), "cycles_utc": a.cycles}
    Path(ROOT / "data/backtest.json").write_text(json.dumps(sc, indent=1))
    write_backtest_report(sc, spots, ROOT / "docs/verification-report.md")
    http.dump_log()
    print(json.dumps(sc, indent=1)[:4000])


def cmd_live(a):
    st, spots = cfg()
    db = store.connect(a.db)
    now = utcnow()
    extra = {}
    wind_series = {}
    for m in met.metar(st["metar"]["icao"], hours=72):
        if m["wdir"] is not None and m["wspd_kt"] is not None:
            wind_series[datetime.fromisoformat(m["time"])] = (m["wspd_kt"] * 0.5144, m["wdir"])
    extra["metar"] = sorted(met.metar(st["metar"]["icao"], hours=6), key=lambda x: x["time"], reverse=True)
    http.note('live: buoy spectra')
    obs_rep = ingest_obs(db, st, spots, None, now - timedelta(days=3), now, wind=met.wind_lookup(wind_series))
    refs = choose_refs(db, st, now - timedelta(days=3), now, north=a.north)
    obs_rep["_nowcast"] = nowcast(db, spots, refs)
    north_id = next(r for r in refs if refs[r]["sector"] == "north")
    extra["buoys"] = _latest_obs(db, st, obs_rep)
    # upstream lead indicator: is there >=13 s NW energy at 51001 now?
    up = extra["buoys"].get("51001", {})
    has_long = any(p["tp"] >= 13 and 280 <= p["dp"] <= 360 and p["hs"] >= 0.5 for p in up.get("parts", []))
    upstream = {s["slug"]: has_long for s in spots if s["nws_shore"] == "north"}
    http.note('live: scoring')
    sc_prev = score(db, now - timedelta(days=30), now)
    http.note('live: PacIOOS WW3')
    # regional model check at the north reference
    agreement, model_check = None, None
    ww3 = met.erddap_point(st["models"]["erddap"], st["models"]["pacioos_ww3"], refs[north_id]["lat"], refs[north_id]["lon"],
                           now, now + timedelta(hours=72))
    http.note('live: GFS-Wave')
    cyc = gfswave.latest_cycle(now)
    got = issue_gfs(db, cyc, spots, refs, upstream=upstream, track=spot_track(sc_prev))
    if north_id not in got:  # NOMADS lag: fall back one cycle
        cyc -= timedelta(hours=6)
        got = issue_gfs(db, cyc, spots, refs, upstream=upstream, track=spot_track(sc_prev))
    if ww3 and ww3["rows"] and north_id in got:
        hsvar = next((v for v in ww3["vars"] if v.lower() in ("thgt", "hs", "swh")), ww3["vars"][0])
        g = {r["valid"].strftime("%Y-%m-%dT%H"): r["hs"] for r in got[north_id]}
        diffs = []
        for r in ww3["rows"]:
            k = (r["time"] or "")[:13]
            if k in g and r.get(hsvar):
                diffs.append(abs(r[hsvar] - g[k]) / max(g[k], 0.3))
        if diffs:
            agreement = sorted(diffs)[len(diffs) // 2]
            model_check = {"pacioos_var": hsvar, "median_rel_diff": round(agreement, 3), "n": len(diffs)}
            # re-issue with agreement in confidence
            issue_gfs(db, cyc, spots, refs, upstream=upstream, track=spot_track(sc_prev), agreement=agreement)
    extra["refs"] = {r: st["buoys"][r]["name"] for r in refs}
    extra["model_check"] = model_check or {"status": "PacIOOS WW3 point not available this run"}
    # SWAN nearshore check at each spot (independent of our transform)
    http.note('live: SWAN')
    swan = {}
    for s in spots:
        la, lo = s["sea_point"]
        r = met.erddap_point(st["models"]["erddap"], st["models"]["pacioos_swan"], la, lo, now, now + timedelta(hours=24))
        if r and r["rows"]:
            hv = next((v for v in r["vars"] if v.lower() in ("shgt", "hs", "thgt")), r["vars"][0])
            vals = [x[hv] for x in r["rows"] if x.get(hv) is not None and x[hv] < 50]
            if vals:
                swan[s["slug"]] = {"var": hv, "hs_m_next24_max": round(max(vals), 2), "time": r["rows"][0]["time"]}
    extra["swan"] = swan
    http.note('live: wind, tide, NWS, news')
    extra["winds"] = {s["slug"]: met.nws_point_wind(*s["sea_point"]) for s in spots}
    extra["wind"] = _wind_block(db, st, spots, extra["winds"], now)
    extra["tides"] = met.tide_predictions(st["tide"]["coops"], start=now - timedelta(hours=12), days=3)
    srf = met.nws_srf_latest()
    if srf:
        extra["srf"] = {"issued": srf["issued"], "maui": met.parse_srf_maui(srf["text"]), "id": srf["id"]}
        for shore, (lo, hi) in extra["srf"]["maui"].items():
            db.execute("INSERT OR IGNORE INTO nws_srf VALUES(?,?,?,?,?)", (srf["issued"], shore, lo, hi, srf["id"]))
    _pull_reports(db)
    http.note('live: featured post')
    from . import featured
    _pull_submissions()
    today, fstatus = featured.pick_today(db, spots, str(ROOT / "config/featured.yaml"))
    extra["featured"] = {"today": today, "status": fstatus, "history": featured.history(db, 30)}
    http.note(f"featured: {fstatus}")
    items, srcs = news.collect(str(ROOT / "config/news.yaml"))
    extra["news"], extra["news_sources"] = items, srcs
    sc = score(db, now - timedelta(days=30), now)
    chk = ROOT / "data/station_check.json"
    extra["station_check"] = json.loads(chk.read_text()) if chk.exists() else None
    db.commit()
    write(db, extra, sc)
    http.dump_log()
    print("live ok", _iso(cyc), {k: v.get("n") if isinstance(v, dict) else v for k, v in obs_rep.items()})


def _latest_obs(db, st, rep):
    out = {}
    for sid, b in st["buoys"].items():
        r = db.execute("SELECT time, hs, tp, parts, source FROM observation WHERE station=? ORDER BY time DESC LIMIT 1", (sid,)).fetchone()
        out[sid] = {"name": b["name"], "role": b["role"], "status": "offline" if not r else "ok"}
        if r:
            out[sid].update(time=r[0], hs=r[1], tp=r[2], parts=json.loads(r[3]), source=r[4])
            age = (utcnow() - datetime.fromisoformat(r[0])).total_seconds() / 3600
            out[sid]["age_h"] = round(age, 1)
            if age > 6:
                out[sid]["status"] = "stale"
    return out


def _pull_reports(db):
    """Reports come from the Cloudflare Worker (worker/). URL in env REPORTS_URL."""
    import os
    url = os.environ.get("REPORTS_URL")
    if not url:
        return
    j = http.get_json(url.rstrip("/") + "/export", ttl=0, headers={"Authorization": "Bearer " + os.environ.get("REPORTS_TOKEN", "")})
    for r in (j or {}).get("reports", []):
        db.execute("INSERT OR IGNORE INTO report VALUES(?,?,?,?,?,?,?)",
                   (r["id"], r["spot"], r["time"], r["face_ft"], r.get("quality"), (r.get("note") or "")[:280], r.get("received")))


def cmd_diagnose(a):
    """Print model vs observed partitions side by side (for the Actions log)."""
    st, spots = cfg()
    db = store.connect(":memory:")
    end = utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    start = end - timedelta(days=a.days)
    for sid in a.stations:
        src, recs = buoys.observe(st["buoys"][sid], sid, start=start, end=end, prefer="ndbc")
        bulk = {r["time"].replace(minute=0): r for r in buoys.ndbc_bulk(sid)}
        cyc = (start).replace(hour=0)
        model = {}
        while cyc < end - timedelta(hours=24):
            for r in gfswave.fetch_cycle(cyc, [sid]).get(sid, []):
                if r["lead_h"] == 24:
                    model[r["valid"]] = r
            cyc += timedelta(hours=12)
        print(f"\n==== {sid} via {src}: {len(recs)} obs, {len(model)} model rows (24 h lead)")
        for r in recs:
            t = r["time"].replace(minute=0)
            m = model.get(t)
            if not m:
                continue
            b = bulk.get(t) or bulk.get(r["time"].replace(minute=0) + timedelta(hours=1))
            print(f"{t:%m-%d %HZ} obsHs {r['hs']:.2f} (ndbc WVHT {b and b['hs']} DPD {b and b['tp']} MWD {b and b['dp']}) | modelHs {m['hs']:.2f}")
            print("   obs  :", "; ".join(f"{p['hs']:.2f}m {p['tp']:.1f}s {p['dp']:.0f}{'*' if p['windsea'] else ''}" for p in r["parts"]))
            print("   model:", "; ".join(f"{p['hs']:.2f}m {p['tp']:.1f}s {p['dp']:.0f}{'*' if p['windsea'] else ''}" for p in m["parts"]))
    raw = http.get(f"https://www.ndbc.noaa.gov/data/realtime2/{a.stations[0]}.swdir", ttl=0)
    print("\nraw swdir head:\n" + "\n".join((raw or "").splitlines()[:3])[:600])
    raw = http.get(f"https://www.ndbc.noaa.gov/data/realtime2/{a.stations[0]}.swr1", ttl=0)
    print("raw swr1 head:\n" + "\n".join((raw or "").splitlines()[:3])[:600])


def _wind_block(db, st, spots, winds, now):
    """Wind page data: NWS hourly forecast per wind spot, PHOG obs, typical build, scores."""
    from . import wind as W
    KT = 1 / 0.514444
    issued = now.replace(minute=0, second=0, microsecond=0)
    for m in met.metar(st["metar"]["icao"], hours=72):
        if m["wspd_kt"] is not None:
            db.execute("INSERT OR REPLACE INTO wind_obs VALUES(?,?,?,?)",
                       (datetime.fromisoformat(m["time"]).isoformat(), m["wspd_kt"], m.get("wgst_kt"), m["wdir"]))
    hist = met.metar_history(st["metar"]["icao"], now - timedelta(days=15), now)
    out = {"spots": [], "track": None}
    for s in spots:
        if not s.get("wind"):
            continue
        rows = winds.get(s["slug"], [])
        surf = {}
        for valid, payload in db.execute("SELECT valid, payload FROM spot_forecast WHERE spot=? AND issued=(SELECT MAX(issued) FROM spot_forecast WHERE spot=?)", (s["slug"], s["slug"])):
            surf[valid[:13]] = json.loads(payload)["res"]["face_ft"][1]
        hours = []
        for r in rows:
            t = datetime.fromisoformat(r["time"]).astimezone(timezone.utc)
            if t < issued - timedelta(hours=1) or t > issued + timedelta(hours=72):
                continue
            spd = None if r["wspd_ms"] is None else r["wspd_ms"] * KT
            gst = None if r.get("wgst_ms") is None else r["wgst_ms"] * KT
            db.execute("INSERT OR IGNORE INTO wind_forecast VALUES(?,?,?,?,?,?,?)",
                       (_iso(issued), s["slug"], t.isoformat(), int((t - issued).total_seconds() // 3600), spd, gst, r.get("wdir")))
            key = t.strftime("%Y-%m-%dT%H")
            face = surf.get(key) or surf.get((t - timedelta(hours=1)).strftime("%Y-%m-%dT%H")) or surf.get((t + timedelta(hours=1)).strftime("%Y-%m-%dT%H"))
            hours.append(W.call(s, t, spd, gst, r.get("wdir"), face))
        out["spots"].append({"slug": s["slug"], "name": s["name"], "facing": s["facing"], "hours": hours[:60],
                             "windows": W.windows(hours)})
    db.commit()
    latest = db.execute("SELECT time, wspd_kt, gust_kt, wdir FROM wind_obs ORDER BY time DESC LIMIT 1").fetchone()
    out["obs_now"] = latest and {"time": latest[0], "wspd_kt": latest[1], "gust_kt": latest[2], "wdir": latest[3], "station": "PHOG"}
    out["diurnal"] = W.diurnal(hist, 14, now) if hist else []
    out["track"] = W.score(db, now - timedelta(days=30))
    return out


def _pull_submissions():
    """Photographer submissions from the Worker (/submissions) are appended to the
    featured queue in config/featured.yaml for this run, oldest first."""
    import os
    url = os.environ.get("REPORTS_URL")
    if not url:
        return
    j = http.get_json(url.rstrip("/") + "/submissions", ttl=0, headers={"Authorization": "Bearer " + os.environ.get("REPORTS_TOKEN", "")})
    subs = (j or {}).get("submissions", [])
    if not subs:
        return
    import yaml
    p = ROOT / "config/featured.yaml"
    cfg = yaml.safe_load(p.read_text()) or {}
    have = {q["url"] for q in cfg.get("queue") or []}
    for s_ in subs:
        if s_["url"] not in have:
            cfg.setdefault("queue", []).append({"url": s_["url"], "spot": s_.get("spot"), "note": "submitted by the photographer"})
    p.write_text(yaml.safe_dump(cfg, sort_keys=False))


def cmd_exposure(a):
    _, spots = cfg()
    write_exposure_md(spots, exposure_json(spots), ROOT / "docs/exposure-tables.md")
    print("wrote docs/exposure-tables.md")


def cmd_demo(a):
    """Offline synthetic run. Everything it writes is flagged demo:true."""
    from .spectra import synth_spectrum, partition
    st, spots = cfg()
    refs = refs_from(st)
    db = store.connect(a.db)
    now = utcnow().replace(minute=0, second=0, microsecond=0)
    cyc = now - timedelta(hours=now.hour % 6)
    rnd = random.Random(7)

    def model(t):
        h = (t - cyc).total_seconds() / 3600
        nw = 1.2 + 1.1 * math.exp(-((h - 30) / 22) ** 2)
        return {"51205": [{"hs": round(nw, 2), "tp": 14.5 - h * 0.02, "dp": 318, "windsea": False},
                          {"hs": 1.5 + 0.3 * math.sin(h / 12), "tp": 8.2, "dp": 65, "windsea": True}],
                "51213": [{"hs": 0.5 + 0.2 * math.exp(-((h - 60) / 30) ** 2), "tp": 15, "dp": 192, "windsea": False}]}
    for k in range(0, 121, 3):
        v = cyc + timedelta(hours=k)
        p = model(v)
        for stn in refs:
            store.put_ref(db, _iso(cyc), stn, [{"valid": v, "lead_h": k, "hs": round(math.sqrt(sum(x["hs"] ** 2 for x in p[stn])), 2), "parts": p[stn]}], "demo")
    from .transform import forecast_spot
    from .confidence import assess
    from .spectra import label_for
    for k in range(0, 121, 3):
        v = cyc + timedelta(hours=k)
        p = {s: [dict(x, label=label_for(x["tp"], x["dp"], x["windsea"])) for x in xs] for s, xs in model(v).items()}
        for s in spots:
            res = forecast_spot(s, p, refs)
            store.put_spot(db, _iso(cyc), s["slug"], _iso(v), k, res, assess(s, res["breaks"][0], k), "demo")
    db.commit()
    winds = {s["slug"]: [{"time": _iso(now + timedelta(hours=h)), "wspd_ms": 6 + 3 * math.sin((h - 4) / 24 * 6.28), "wdir": 70} for h in range(72)] for s in spots}
    extra = {"winds": winds, "demo": True,
             "buoys": {sid: {"name": b["name"], "role": b["role"], "status": "demo"} for sid, b in st["buoys"].items()},
             "tides": [{"time": _iso(now + timedelta(hours=6.2 * i)), "h_m": 0.6 if i % 2 else 0.05, "type": "H" if i % 2 else "L"} for i in range(10)],
             "news": [{"id": "demo1", "kind": "advisory", "source": "NWS Honolulu", "title": "DEMO: High Surf Advisory for north facing shores", "url": "https://www.weather.gov/hfo/", "published": _iso(now), "excerpt": "Demo item - not a real advisory.", "primary": True}],
             "news_sources": []}
    from . import wind as W
    wsp = []
    for s_ in spots:
        if not s_.get("wind"):
            continue
        hrs = []
        for h in range(72):
            t = now + timedelta(hours=h)
            loc = (t.hour - 10) % 24
            base = 6 + 16 * max(0, math.sin((loc - 8) / 12 * math.pi)) if 8 <= loc <= 20 else 5
            hrs.append(W.call(s_, t, base, base * 1.3, 65 + 5 * math.sin(h / 7), 9))
        wsp.append({"slug": s_["slug"], "name": s_["name"], "facing": s_["facing"], "hours": hrs, "windows": W.windows(hrs)})
    extra["wind"] = {"spots": wsp, "obs_now": {"time": _iso(now), "wspd_kt": 17, "gust_kt": 24, "wdir": 60, "station": "PHOG"},
                     "diurnal": [{"hour": h, "mean": round(5 + 15 * max(0, math.sin((h - 8) / 12 * math.pi)), 1),
                                  "p25": round(3 + 12 * max(0, math.sin((h - 8) / 12 * math.pi)), 1),
                                  "p75": round(7 + 18 * max(0, math.sin((h - 8) / 12 * math.pi)), 1), "n": 14} for h in range(24)],
                     "track": {"1-6h": {"n": 0}, "24h": {"n": 0}, "48h": {"n": 0}}}
    bt = ROOT / "data/backtest.json"
    sc = json.loads(bt.read_text()) if bt.exists() else {"spots": {}, "reference": {}}
    site = write(db, extra, sc)
    p = ROOT / "site/src/data/site.json"
    j = json.loads(p.read_text())
    j["demo"] = True
    p.write_text(json.dumps(j, indent=1))
    print("demo data written")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="surf")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("verify-stations", "backtest", "live", "exposure", "demo", "diagnose"):
        p = sub.add_parser(name)
        p.add_argument("--db", default=str(ROOT / "data/surf.sqlite"))
        p.add_argument("--north", default=None)
        if name == "backtest":
            p.add_argument("--days", type=int, default=30)
            p.add_argument("--end", default=None)
            p.add_argument("--cycles", type=int, nargs="+", default=[0, 12])
        if name == "diagnose":
            p.add_argument("--days", type=int, default=3)
            p.add_argument("--stations", nargs="+", default=["51001", "51201"])
    a = ap.parse_args(argv)
    {"verify-stations": cmd_verify_stations, "backtest": cmd_backtest, "live": cmd_live,
     "exposure": cmd_exposure, "demo": cmd_demo, "diagnose": cmd_diagnose}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
