import math
from datetime import datetime, timezone

import numpy as np
import pytest

from surf import geometry as g
from surf.spectra import (directional_spectrum, fourier_from_E, parse_ndbc_spectral_file, partition, synth_spectrum,
                          ndbc_coeffs, mem_distribution, THETA)
from surf.sources.gfswave import parse_bulletin
from surf.sources.met import parse_srf_maui
from surf.transform import komar_gaughan, in_sector, forecast_spot, wind_quality

BULL = """
 Location : 51205      (21.02N 156.42W)
 Model    : spectral resolution for points
 Cycle    : 20261130 18 UTC

+-------+-----------+-----------------+-----------------+-----------------+
| day & |  Hst  n x |    Hs   Tp  dir |    Hs   Tp  dir |    Hs   Tp  dir |
|  hour |  (m)      |    (m)  (s) (d) |    (m)  (s) (d) |    (m)  (s) (d) |
+-------+-----------+-----------------+-----------------+-----------------+
| 30 18 |  2.04  3   | * 1.43  8.2  66 |   1.24 13.6 318 |   0.40 15.0 195 |
| 30 21 |  2.10  2   | * 1.45  8.2  67 |   1.30 13.5 318 |                 |
|  1 00 |  2.20  2   | * 1.40  8.0  68 |   1.50 13.3 320 |                 |
+-------+-----------+-----------------+-----------------+-----------------+
"""


def test_bulletin_parse_month_rollover():
    rows = parse_bulletin(BULL)
    assert len(rows) == 3
    assert rows[0]["lead_h"] == 0 and rows[2]["lead_h"] == 6
    assert rows[2]["valid"] == datetime(2026, 12, 1, 0, tzinfo=timezone.utc)
    p = rows[0]["parts"]
    assert p[0]["windsea"] and not p[1]["windsea"]
    # bulletin dir is "travelling toward": 318 in the file = swell coming FROM 138
    assert p[1] == {"hs": 1.24, "tp": 13.6, "dp": 138.0, "windsea": False}
    assert len(rows[1]["parts"]) == 2


def test_ndbc_parse_and_mem_roundtrip():
    f, E = synth_spectrum([(1.5, 14, 320, 12, 3.3)])
    ef, a1, b1, a2, b2 = fourier_from_E(f, E)
    alpha1 = np.degrees(np.arctan2(b1, a1)) % 360
    r1 = np.hypot(a1, b1)
    alpha2 = (np.degrees(np.arctan2(b2, a2)) / 2) % 360
    r2 = np.hypot(a2, b2)
    def line(vals):
        return "2026 11 01 00 00 " + " ".join(f"{v:.3f} ({fq:.3f})" for v, fq in zip(vals, f))
    spec = parse_ndbc_spectral_file("#YY\n" + "2026 11 01 00 00 0.120 " + " ".join(f"{v:.4f} ({fq:.3f})" for v, fq in zip(ef, f)))
    sw1 = parse_ndbc_spectral_file(line(alpha1))
    sr1 = parse_ndbc_spectral_file(line(r1 * 100), scale_r=True)
    t = datetime(2026, 11, 1, tzinfo=timezone.utc)
    assert np.allclose(spec[t][1], ef, atol=1e-4)
    assert np.allclose(sr1[t][1], r1, atol=2e-3)
    A1, B1, A2, B2 = ndbc_coeffs(sw1[t][1], alpha2, r1, r2)
    E2 = directional_spectrum(f, ef, A1, B1, A2, B2)
    parts = partition(f, E2)
    assert len(parts) == 1
    assert abs(parts[0].hs - 1.5) < 0.05 and abs(parts[0].tp - 14) < 0.6
    assert abs((parts[0].dp - 320 + 180) % 360 - 180) < 6


def test_mem_matches_moments():
    a1, b1, a2, b2 = np.array([0.5]), np.array([0.3]), np.array([0.1]), np.array([0.2])
    D = mem_distribution(a1, b1, a2, b2)[0]
    th = np.radians(THETA)
    assert abs((D * np.cos(th)).sum() * 5 - 0.5) < 1e-3
    assert abs((D * np.sin(2 * th)).sum() * 5 - 0.2) < 1e-3


@pytest.mark.parametrize("trains,expect", [
    ([(1.6, 15, 320, 12, 3.3), (1.4, 8, 65, 4, 1.5)], 2),
    ([(1.2, 16, 330, 14, 3.3), (0.6, 14, 190, 10, 3.3), (1.5, 8.5, 60, 5, 1.5)], 3),
])
def test_partition_count(trains, expect):
    f, E = synth_spectrum(trains)
    parts = partition(f, directional_spectrum(f, *fourier_from_E(f, E)), wind_speed=9, wind_dir=70)
    assert len(parts) == expect
    for hs, tp, dp, *_ in trains:
        assert any(abs(p.tp - tp) < 1.2 and abs((p.dp - dp + 180) % 360 - 180) < 20 for p in parts)


def test_geometry_known_shadows():
    # Kihei: Kaho'olawe blocks ~205 deg, open gap ~185 and ~245
    o, _ = g.open_mask(20.738, -156.470)
    assert o[210] == 0 and o[185] == 1 and o[245] == 1
    # Honolua: Molokai blocks NW, Pailolo channel open at N
    o, _ = g.open_mask(21.026, -156.645)
    assert o[300] == 0 and o[350] == 1
    # Ho'okipa open to the north
    assert g.exposure_factor(20.948, -156.357, 5, 0, 14) > 0.85
    assert g.exposure_factor(20.948, -156.357, 5, 200, 14) < 0.05


def test_komar_gaughan_scaling():
    a = komar_gaughan(1.0, 10)
    assert abs(komar_gaughan(2.0, 10) / a - 2 ** 0.8) < 1e-9
    assert abs(komar_gaughan(1.0, 20) / a - 2 ** 0.4) < 1e-9
    assert 1.3 < a < 1.6


def test_sector_and_wind():
    assert in_sector(350, (285, 135)) and in_sector(100, (285, 135)) and not in_sector(200, (285, 135))
    spot = {"facing": 330, "offshore": {"offshore": [45, 135], "side_offshore": [[20, 45]]}}
    assert wind_quality(spot, 70, 8)["class"] == "offshore"
    assert wind_quality(spot, 330, 8)["class"] == "onshore"
    assert wind_quality(spot, 330, 1)["class"] == "glassy"


def test_peahi_threshold():
    import yaml
    spots = {s["slug"]: s for s in yaml.safe_load(open("config/spots.yaml"))["spots"]}
    refs = {"n": {"lat": 21.018, "lon": -156.425, "sector": "north"}, "s": {"lat": 20.75, "lon": -157.0, "sector": "south"}}
    small = forecast_spot(spots["peahi"], {"n": [{"hs": 1.5, "tp": 12, "dp": 320}], "s": []}, refs)
    big = forecast_spot(spots["peahi"], {"n": [{"hs": 5.0, "tp": 17, "dp": 320}], "s": []}, refs)
    assert small["face_ft"][0] == 0
    assert big["face_ft"][0] > 30


SRF = """Maui-
...
Surf.............  North Facing    6-9      7-10
                   East Facing     4-6      4-6
                   South Facing    1-3      2-4
                   West Facing     3-5      3-5
"""


def test_srf_parse():
    r = parse_srf_maui(SRF)
    assert r["north"] == [6, 9] and r["south"] == [1, 3]
