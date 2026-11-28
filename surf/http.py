"""Small HTTP helper: retries, a polite User-Agent, an on-disk cache, and a fetch log
so every run records which primary source answered and which did not."""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import requests

UA = os.environ.get("SURF_UA", "maui-surf/0.1 (github.com/Jonk808/maui-surf)")
CACHE = Path(os.environ.get("SURF_CACHE", "data/cache"))
LOG: list[dict] = []
FAILS: dict[str, int] = {}
T0 = time.time()


def note(msg):
    """Timestamped progress line (shows up in the Actions log)."""
    print(f"[{time.time() - T0:7.1f}s] {msg}", flush=True)


def get(url: str, *, params=None, ttl: float = 3000, binary=False, timeout=30, retries=2, headers=None):
    """GET with cache (ttl seconds; ttl<0 = cache forever). Returns text/bytes or None."""
    key = hashlib.sha1((url + json.dumps(params or {}, sort_keys=True)).encode()).hexdigest()
    p = CACHE / key[:2] / key
    if p.exists() and (ttl < 0 or time.time() - p.stat().st_mtime < ttl):
        data = p.read_bytes()
        LOG.append({"url": url, "status": "cache"})
        return data if binary else data.decode("utf-8", "replace")
    host = url.split("/")[2]
    if FAILS.get(host, 0) >= 3:  # circuit breaker: a dead host costs at most 3 timeouts per run
        LOG.append({"url": url, "status": "skipped (host failing)"})
        return None
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    err = None
    for i in range(retries):
        try:
            r = requests.get(url, params=params, headers=h, timeout=timeout)
            if r.status_code == 200:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(r.content)
                LOG.append({"url": r.url, "status": 200, "bytes": len(r.content)})
                return r.content if binary else r.text
            err = r.status_code
            if r.status_code in (400, 403, 404):
                break
        except requests.RequestException as e:  # network hiccup: back off and retry
            err = type(e).__name__
            FAILS[host] = FAILS.get(host, 0) + 1
            if FAILS[host] >= 3:
                break
        time.sleep(2 * (i + 1))
    LOG.append({"url": url, "status": err})
    note(f"FAIL {err} {url[:120]}")
    return None


def get_json(url, **kw):
    t = get(url, **kw)
    if t is None:
        return None
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        return None


def dump_log(path="data/fetch_log.json"):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(LOG[-500:], indent=1))
