"""SQLite store. Every forecast ever issued is kept; nothing is overwritten after
the fact, so scores are computed on what was actually published."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS ref_forecast(
  issued TEXT, station TEXT, valid TEXT, lead_h INT, hs REAL, parts TEXT, source TEXT,
  PRIMARY KEY(issued, station, valid, source));
CREATE TABLE IF NOT EXISTS spot_forecast(
  issued TEXT, spot TEXT, valid TEXT, lead_h INT, face_lo REAL, face_hi REAL, hb_m REAL,
  conf REAL, level TEXT, payload TEXT, source TEXT,
  PRIMARY KEY(issued, spot, valid, source));
CREATE TABLE IF NOT EXISTS observation(
  station TEXT, time TEXT, hs REAL, tp REAL, parts TEXT, source TEXT,
  PRIMARY KEY(station, time));
CREATE TABLE IF NOT EXISTS spot_nowcast(
  spot TEXT, time TEXT, face_lo REAL, face_hi REAL, hb_m REAL, from_station TEXT,
  PRIMARY KEY(spot, time));
CREATE TABLE IF NOT EXISTS nws_srf(
  issued TEXT, shore TEXT, lo REAL, hi REAL, product_id TEXT,
  PRIMARY KEY(issued, shore));
CREATE TABLE IF NOT EXISTS report(
  id TEXT PRIMARY KEY, spot TEXT, time TEXT, face_ft REAL, quality INT, note TEXT, received TEXT);
CREATE TABLE IF NOT EXISTS wind_forecast(
  issued TEXT, spot TEXT, valid TEXT, lead_h INT, wspd_kt REAL, gust_kt REAL, wdir REAL,
  PRIMARY KEY(issued, spot, valid));
CREATE TABLE IF NOT EXISTS wind_obs(time TEXT PRIMARY KEY, wspd_kt REAL, gust_kt REAL, wdir REAL);
CREATE INDEX IF NOT EXISTS sf_valid ON spot_forecast(spot, valid);
CREATE INDEX IF NOT EXISTS rf_valid ON ref_forecast(station, valid);
"""


def connect(path="data/surf.sqlite"):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


def put_ref(db, issued, station, rows, source):
    db.executemany("INSERT OR IGNORE INTO ref_forecast VALUES(?,?,?,?,?,?,?)",
                   [(issued, station, r["valid"].isoformat(), r["lead_h"], r["hs"], json.dumps(r["parts"]), source) for r in rows])


def put_spot(db, issued, spot, valid, lead_h, res, conf, source):
    db.execute("INSERT OR IGNORE INTO spot_forecast VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (issued, spot, valid, lead_h, res["face_ft"][0], res["face_ft"][1], res["hb_m"], conf["score"], conf["level"],
                json.dumps({"res": res, "conf": conf}), source))


def put_obs(db, station, recs, source):
    db.executemany("INSERT OR REPLACE INTO observation VALUES(?,?,?,?,?,?)",
                   [(station, r["time"].isoformat(), r["hs"], r["tp"], json.dumps(r["parts"]), source) for r in recs])
