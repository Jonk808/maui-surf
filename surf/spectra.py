"""Directional spectra: NDBC/CDIP parsing, MEM reconstruction, watershed partitioning.

Conventions: all directions are compass degrees, the direction waves come FROM.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, asdict
from datetime import datetime, timezone

import numpy as np

G = 9.81
DTH = 5.0
THETA = np.arange(0.0, 360.0, DTH)

_ROW = re.compile(r"^(\d{4})\s+(\d{1,2})\s+(\d{1,2})\s+(\d{1,2})\s+(\d{1,2})\s+(.*)$")
_PAIR = re.compile(r"(-?[\d.]+|MM|999\.0)\s*\(\s*([\d.]+)\s*\)")


def parse_ndbc_spectral_file(text: str, scale_r: bool = False) -> dict[datetime, tuple[np.ndarray, np.ndarray]]:
    """Parse .data_spec / .swdir / .swdir2 / .swr1 / .swr2 realtime2 files.

    Returns {time: (freqs, values)}. data_spec rows carry a separation
    frequency before the pairs; it is skipped.
    """
    out = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        m = _ROW.match(line.strip())
        if not m:
            continue
        y, mo, d, h, mi, rest = m.groups()
        pairs = _PAIR.findall(rest)
        if not pairs:
            continue
        f = np.array([float(p[1]) for p in pairs])
        v = np.array([np.nan if p[0] in ("MM", "999.0") else float(p[0]) for p in pairs])
        if scale_r and np.nanmax(v) > 1.5:  # some archives store r1/r2 x100
            v = v / 100.0
        t = datetime(int(y), int(mo), int(d), int(h), int(mi), tzinfo=timezone.utc)
        out[t] = (f, v)
    return out


def mem_distribution(a1, b1, a2, b2, theta_deg=THETA) -> np.ndarray:
    """Maximum Entropy Method (Lygre & Krogstad 1986), per frequency.

    Inputs are arrays over frequency; output D[f, theta] with sum(D)*dth = 1 (deg).
    """
    c1 = np.asarray(a1) + 1j * np.asarray(b1)
    c2 = np.asarray(a2) + 1j * np.asarray(b2)
    # keep |c1| < 1 so the denominator stays positive (noisy coefficients can exceed it)
    mag = np.abs(c1)
    c1 = np.where(mag > 0.98, c1 * 0.98 / np.maximum(mag, 1e-9), c1)
    phi1 = (c1 - c2 * np.conj(c1)) / (1 - np.abs(c1) ** 2)
    phi2 = c2 - c1 * phi1
    th = np.radians(theta_deg)[None, :]
    e1 = np.exp(-1j * th)
    num = (1 - phi1 * np.conj(c1) - phi2 * np.conj(c2)).real[:, None]
    den = np.abs(1 - phi1[:, None] * e1 - phi2[:, None] * e1 ** 2) ** 2
    D = np.clip(num / np.maximum(den, 1e-12), 0, None)
    D = np.nan_to_num(D)
    s = D.sum(axis=1, keepdims=True) * (theta_deg[1] - theta_deg[0])
    return np.where(s > 0, D / np.maximum(s, 1e-12), 1.0 / 360.0)


def ndbc_coeffs(alpha1, alpha2, r1, r2):
    """NDBC alpha/r form -> Fourier a1,b1,a2,b2 (direction-from, compass)."""
    a1r, a2r = np.radians(alpha1), np.radians(alpha2)
    return r1 * np.cos(a1r), r1 * np.sin(a1r), r2 * np.cos(2 * a2r), r2 * np.sin(2 * a2r)


def cos2s_distribution(a1, b1, theta_deg=THETA):
    """Unimodal cos^2s fit from first moments: mean dir atan2(b1,a1), s = r1/(1-r1)."""
    a1, b1 = np.asarray(a1), np.asarray(b1)
    r1 = np.clip(np.hypot(a1, b1), 0.05, 0.97)
    s = r1 / (1 - r1)
    mdir = np.degrees(np.arctan2(b1, a1))
    d = np.radians(((theta_deg[None, :] - mdir[:, None]) + 180) % 360 - 180)
    D = np.cos(d / 2) ** (2 * s[:, None])
    return D / (D.sum(axis=1, keepdims=True) * (theta_deg[1] - theta_deg[0]))


def _symmetric_split(D, a1, b1, max_sep=90.0, tol=10.0):
    """True where MEM produced two lobes placed symmetrically about the first-moment
    mean direction - the classic MEM artefact for a single unimodal swell."""
    out = np.zeros(D.shape[0], bool)
    mdir = (np.degrees(np.arctan2(b1, a1)) + 360) % 360
    for k in range(D.shape[0]):
        d = D[k]
        peaks = [j for j in range(len(d)) if d[j] > d[j - 1] and d[j] >= d[(j + 1) % len(d)] and d[j] > 0.2 * d.max()]
        if len(peaks) != 2:
            continue
        p1, p2 = THETA[peaks[0]], THETA[peaks[1]]
        sep = abs((p1 - p2 + 180) % 360 - 180)
        mid = (p1 + ((p2 - p1 + 180) % 360 - 180) / 2) % 360
        off = abs((mid - mdir[k] + 180) % 360 - 180)
        if sep <= max_sep and off <= tol:
            out[k] = True
    return out


def directional_spectrum(freq, ef, a1, b1, a2, b2, repair=True):
    """E(f, theta) in m^2/Hz/deg.

    MEM everywhere, except frequencies where MEM splits one peak into two lobes
    symmetric about the mean direction; those get a unimodal cos^2s fit instead.
    Two real swells at the same frequency, symmetric about their mean, cannot be
    told apart from that artefact with buoy data (only 4 Fourier moments exist).
    """
    ok = np.isfinite(ef) & np.isfinite(a1) & np.isfinite(b1) & np.isfinite(a2) & np.isfinite(b2)
    ef = np.where(ok, ef, 0.0)
    a1, b1, a2, b2 = (np.where(ok, x, 0) for x in (a1, b1, a2, b2))
    D = mem_distribution(a1, b1, a2, b2)
    if repair:
        bad = _symmetric_split(D, a1, b1)
        if bad.any():
            D[bad] = cos2s_distribution(a1[bad], b1[bad])
    return ef[:, None] * D


def bandwidths(freq):
    f = np.asarray(freq, float)
    edges = np.concatenate([[f[0] - (f[1] - f[0]) / 2], (f[1:] + f[:-1]) / 2, [f[-1] + (f[-1] - f[-2]) / 2]])
    return np.diff(edges)


@dataclass
class Partition:
    hs: float
    tp: float
    dp: float
    spread: float
    windsea: bool
    label: str
    energy_frac: float

    def as_dict(self):
        d = asdict(self)
        return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in d.items()}


def _neighbors(i, j, nf, nt):
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            if di == 0 and dj == 0:
                continue
            ii = i + di
            if 0 <= ii < nf:
                yield ii, (j + dj) % nt


def steepest_ascent_labels(E: np.ndarray) -> np.ndarray:
    """Watershed by steepest ascent (Hanson & Phillips 2001). Periodic in theta."""
    nf, nt = E.shape
    target = np.empty((nf, nt, 2), int)
    for i in range(nf):
        for j in range(nt):
            best, bv = (i, j), E[i, j]
            for ii, jj in _neighbors(i, j, nf, nt):
                if E[ii, jj] > bv:
                    best, bv = (ii, jj), E[ii, jj]
            target[i, j] = best
    labels = -np.ones((nf, nt), int)
    peaks = {}
    for i in range(nf):
        for j in range(nt):
            path = []
            ci, cj = i, j
            while labels[ci, cj] < 0:
                path.append((ci, cj))
                ni, nj = target[ci, cj]
                if (ni, nj) == (ci, cj):
                    peaks.setdefault((ci, cj), len(peaks))
                    labels[ci, cj] = peaks[(ci, cj)]
                    break
                ci, cj = ni, nj
            lab = labels[ci, cj]
            for p in path:
                labels[p] = lab
    return labels


def _peak_stats(freq, df, E, mask):
    Ep = np.where(mask, E, 0.0)
    m0 = float((Ep.sum(axis=1) * df).sum() * DTH)
    ef = Ep.sum(axis=1) * DTH
    k = int(np.argmax(ef))
    fp = freq[k]
    if 0 < k < len(freq) - 1 and ef[k - 1] > 0 and ef[k + 1] > 0:  # parabolic refine
        y0, y1, y2 = ef[k - 1], ef[k], ef[k + 1]
        den = y0 - 2 * y1 + y2
        if den < 0:
            off = 0.5 * (y0 - y2) / den
            fp = freq[k] + off * (freq[k + 1] - freq[k - 1]) / 2
    band = Ep[max(k - 1, 0):k + 2].sum(axis=0)
    th = np.radians(THETA)
    c, s = (band * np.cos(th)).sum(), (band * np.sin(th)).sum()
    dp = (math.degrees(math.atan2(s, c)) + 360) % 360
    w = Ep.sum(axis=0)
    C, S = (w * np.cos(th)).sum() / max(w.sum(), 1e-12), (w * np.sin(th)).sum() / max(w.sum(), 1e-12)
    R = min(math.hypot(C, S), 0.999999)
    spread = math.degrees(math.sqrt(2 * (1 - R)))
    return m0, fp, dp, spread


def label_for(tp, dp, windsea):
    def sector(d):
        names = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
        return names[int(((d % 360) + 11.25) // 22.5) % 16]
    kind = "wind sea" if windsea else ("groundswell" if tp >= 12 else "swell")
    return f"{sector(dp)} {kind}"


def _adjacent_saddles(lab, Es):
    """{(a,b): saddle height} for 4-neighbour label boundaries (periodic in theta)."""
    out = {}
    for axis, wrap in ((0, False), (1, True)):
        if axis == 0:
            A, B = lab[:-1], lab[1:]
            EA, EB = Es[:-1], Es[1:]
        else:
            A, B = lab, np.roll(lab, -1, axis=1)
            EA, EB = Es, np.roll(Es, -1, axis=1)
        m = A != B
        if not m.any():
            continue
        a, b = A[m], B[m]
        h = np.minimum(EA[m], EB[m])
        lo, hi = np.minimum(a, b), np.maximum(a, b)
        code = lo.astype(np.int64) * 100000 + hi
        order = np.lexsort((-h, code))
        code, h = code[order], h[order]
        first = np.r_[True, code[1:] != code[:-1]]
        for c, v in zip(code[first], h[first]):
            k = (int(c // 100000), int(c % 100000))
            if v > out.get(k, -1):
                out[k] = float(v)
    return out


def partition(freq, E, wind_speed=None, wind_dir=None, min_hs=0.2, merge_df=0.15, merge_dth=25.0,
              saddle=0.7, max_parts=5) -> list[Partition]:
    """Split E(f,theta) into swell trains.

    1. light smoothing; 2. steepest-ascent watershed; 3. hierarchical merge of
    adjacent basins separated by a shallow saddle (saddle > 0.7 x lower peak) -
    union-find, so noisy real spectra with hundreds of basins stay fast;
    4. merge partitions whose peaks are close in (f, theta); 5. fold partitions
    under min_hs into the neighbour they share the highest saddle with;
    6. classify wind sea by wave age (cp < 1.3 U10 cos(dtheta)) when wind is known, else Tp < 8 s.
    """
    freq = np.asarray(freq, float)
    df = bandwidths(freq)
    E = np.nan_to_num(np.asarray(E, float))
    Es = 0.25 * np.roll(E, 1, 1) + 0.5 * E + 0.25 * np.roll(E, -1, 1)
    Es[1:-1] = 0.25 * Es[:-2] + 0.5 * Es[1:-1] + 0.25 * Es[2:]
    lab = steepest_ascent_labels(Es)
    total = float((E.sum(axis=1) * df).sum() * DTH)
    if total <= 0:
        return []
    n = int(lab.max()) + 1
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    flat = Es.ravel()
    pv = np.zeros(n)
    np.maximum.at(pv, lab.ravel(), flat)
    cell_m0 = (E * df[:, None] * DTH).ravel()
    m0 = np.bincount(lab.ravel(), weights=cell_m0, minlength=n)
    sad = _adjacent_saddles(lab, Es)

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra == rb:
            return ra
        if pv[rb] > pv[ra]:
            ra, rb = rb, ra
        parent[rb] = ra
        m0[ra] += m0[rb]
        return ra

    # 3. shallow-saddle merge, highest relative saddle first
    pairs = sorted(sad.items(), key=lambda kv: -kv[1])
    for (a, b), h in pairs:
        ra, rb = find(a), find(b)
        if ra != rb and h > saddle * min(pv[ra], pv[rb]):
            union(ra, rb)

    def relabel():
        roots = np.array([find(i) for i in range(n)])
        return roots[lab]

    def stats_for(lb):
        out = {}
        for L in np.unique(lb):
            msk = lb == L
            mm, fp, dp, sp = _peak_stats(freq, df, E, msk)
            out[int(L)] = dict(m0=mm, fp=fp, dp=dp, sp=sp)
        return out

    lab2 = relabel()
    # 4-5. merge near-identical peaks, then fold tiny partitions into their best neighbour
    for _ in range(3):
        st = stats_for(lab2)
        sad2 = _adjacent_saddles(lab2, Es)
        changed = False
        keys = sorted(st, key=lambda k: -st[k]["m0"])
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                A, B = st[a], st[b]
                if find(a) == find(b):
                    continue
                close_f = abs(A["fp"] - B["fp"]) / max(A["fp"], B["fp"]) < merge_df
                close_d = abs((A["dp"] - B["dp"] + 180) % 360 - 180) < merge_dth
                if close_f and close_d:
                    union(a, b)
                    changed = True
        for k in keys:
            if 4 * math.sqrt(max(st[k]["m0"], 0)) < min_hs:
                nb = [(h, (x if y == k else y)) for (x, y), h in sad2.items() if k in (x, y)]
                if nb:
                    union(max(nb)[1], k)
                    changed = True
        lab2 = relabel()
        if not changed:
            break
    st = stats_for(lab2)
    parts = []
    for L, s_ in st.items():
        hs = 4 * math.sqrt(max(s_["m0"], 0))
        if hs < min_hs or s_["fp"] <= 0:
            continue
        tp = 1 / s_["fp"]
        if wind_speed is not None and wind_dir is not None and np.isfinite(wind_speed):
            cp = G / (2 * math.pi * s_["fp"])
            cosd = math.cos(math.radians((s_["dp"] - wind_dir + 180) % 360 - 180))
            ws = cp < 1.3 * wind_speed * cosd
        else:
            ws = tp < 8.0
        parts.append(Partition(hs, float(tp), s_["dp"], s_["sp"], bool(ws), label_for(tp, s_["dp"], ws), s_["m0"] / total))
    parts.sort(key=lambda p: -p.hs)
    return parts[:max_parts]


def synth_spectrum(trains, freq=None):
    """JONSWAP x cos^2s trains for tests and the offline demo.
    trains: list of (hs, tp, dp, s_exponent, gamma)."""
    if freq is None:
        freq = np.round(np.concatenate([np.arange(0.02, 0.1, 0.005), np.arange(0.1, 0.35, 0.01), np.arange(0.35, 0.5, 0.02)]), 4)
    freq = np.asarray(freq)
    df = bandwidths(freq)
    E = np.zeros((len(freq), len(THETA)))
    for hs, tp, dp, s, gamma in trains:
        fp = 1 / tp
        sig = np.where(freq <= fp, 0.07, 0.09)
        r = np.exp(-((freq - fp) ** 2) / (2 * sig ** 2 * fp ** 2))
        S = freq ** -5.0 * np.exp(-1.25 * (fp / freq) ** 4) * gamma ** r
        S *= (hs / 4) ** 2 / (S * df).sum()
        D = np.cos(np.radians((THETA - dp + 180) % 360 - 180) / 2) ** (2 * s)
        D /= D.sum() * DTH
        E += S[:, None] * D[None, :]
    return freq, E


def fourier_from_E(freq, E):
    """Recover (ef, a1, b1, a2, b2) from E(f,theta) - used to round-trip tests."""
    th = np.radians(THETA)
    ef = E.sum(axis=1) * DTH
    w = np.where(ef > 0, ef, 1.0)
    a1 = (E * np.cos(th)).sum(axis=1) * DTH / w
    b1 = (E * np.sin(th)).sum(axis=1) * DTH / w
    a2 = (E * np.cos(2 * th)).sum(axis=1) * DTH / w
    b2 = (E * np.sin(2 * th)).sum(axis=1) * DTH / w
    return ef, a1, b1, a2, b2


def bulk(freq, ef):
    df = bandwidths(freq)
    m0 = float(np.nansum(ef * df))
    return 4 * math.sqrt(max(m0, 0)), (1 / freq[int(np.nanargmax(ef))]) if np.nanmax(ef) > 0 else float("nan")
