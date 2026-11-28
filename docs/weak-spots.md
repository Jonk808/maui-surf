# Where the transform is weakest, and why

Ranked weakest first. Sensitivities come from `surf/geometry.py` (k = share of deep-water
height reaching the break, 14 s swell). Measured numbers come from the 30-day backtest
(2026-10-29 → 11-28, [verification-report.md](verification-report.md)), run on the fallback
references (Waimea 51201 north, Barbers Point 51212 south) because Pauwela and Lanai were down.
They measure **forecast** error at each break. They cannot measure **transform** error: no free
source observes surf height at these breaks. Only the report button can.

**Measured, 48 h lead (face ft):**

| spot | n | bias | RMSE | beat persistence by | vs NWS shore forecast |
|---|---|---|---|---|---|
| Ho'okipa | 30 | -1.5 | 2.1 | 58 % | -0.5 bias, ranges overlap 46 % |
| Kanaha | 30 | -1.1 | 1.6 | 58 % | -2.7, 50 % |
| Honolua | 30 | -0.9 | 1.4 | 59 % | -3.2, 46 % |
| Pe'ahi | 30 | -1.0 | 10.9 | **-99 %** | -9.2, 3 % |
| Lahaina / Ma'alaea | 14 | +0.1 | 1.4 | 42 % | -0.7, 81 % |
| Kihei | 14 | +0.0 | 0.6 | 52 % | -1.7, 42 % |

The north-shore low bias (about 1–1.5 ft) traces to GFS-Wave running 0.44 m low at Waimea 51201
over the month (Hs RMSE 0.55 m, r 0.95). A per-reference bias correction is the obvious next step,
but it was **not** fitted on this window. South-shore spots have only 14 checks each because Barbers
Point 51212 stopped reporting on 2026-11-12.

## 1. Pe'ahi (Jaws): size on big days
- **Measured:** the only spot that lost to persistence (-99 % at 48 h, RMSE 10.9 ft). The
  on/off threshold flips between "not breaking" and 25+ ft when the forecast and the buoy land on
  opposite sides of 3 m, so small height errors become huge face errors. Replace the hard
  step with a ramp before trusting any Jaws call.
- Komar-Gaughan grows as H^0.8. Jaws focuses energy through a deep-water reef channel far
  more than that, so a single `gain` (1.7) is carrying almost all the size. That gain comes
  from typical reported Jaws days. It is not fitted to any measurement.
- The on/off threshold (deep-water Hs ≥ 3 m at ≥ 13 s) is a hard step. Near threshold the
  call flips between "not breaking" and 20+ ft.
- Fix: per-swell reports on big days, or ray-tracing over NOAA CUDEM bathymetry. The Kanaha
  sim's refraction engine already reads CUDEM.

## 2. Honolua Bay: Molokai's shadow edge
- **Measured:** forecast error looks fine (RMSE 1.4 ft, beats persistence by 59 %), but that compares
  the transform with itself. Against NWS's north-shore range it runs 3.2 ft low, the most of the
  north spots. Consistent with too much Molokai shadow on long-period NW swell (below).
- k climbs from 0.24 at 300° to 0.66 at 335° (about 1.2 % per degree). GFS-Wave direction
  errors of 10° move the call by roughly 30 %.
- The diffraction term widens with period, but the default spread narrows with period, so
  long-period NW swell gets *less* wrap around Molokai's east end than 9 s swell (0.24 vs 0.30
  at 300°). Locals know the reverse is true. This heuristic is wrong in the direction that
  matters most here.
- ENE trade windswell reaching the bay is overstated (k ≈ 0.4) because the 30° wind-sea
  spread leaks energy in from the open north. In reality Nakalele Point and the bay's own
  orientation cut most of it.
- Fix: period-dependent refraction around Molokai (ray tracing), or a fitted correction from reports.

## 3. Kihei / South Shore: Kaho'olawe's shadow
- **Measured:** small errors (RMSE 0.6 ft at 48 h) but only 14 checks, and 1.7 ft below the NWS
  south-shore range on average. NWS's number is the most-exposed south-shore breaks, so part of
  that gap is expected; part may be the smoothing below.
- The ray-cast mask blocks 195–225° (Kaho'olawe, 18–26 km away). After smoothing, k at 200°
  is still 0.48. Kaho'olawe is close and small, so how much SSW swell refracts around it is
  uncertain. The smoothing may be too generous.
- The reef is shallow and small waves dominate. Komar-Gaughan was fitted to beaches with
  larger waves.
- Fix: PacIOOS SWAN Maui output at the spot is a direct check. It's shown on the page when
  the model is up.

## 4. Kanaha: reef, tide and wind sea
- The 1 km land mask cannot see Kanaha's outer reef, the harbor breakwater or the channel. The
  outer-reef sections lose energy that `gain` 0.8 only roughly represents.
- Trade windswell and local chop dominate here. Komar-Gaughan treats wind sea as if it were
  swell; that's a poor fit for steep 6–8 s seas.
- Tide sensitivity is written text only. The transform has no tide term, but Kanaha's inside
  section depends on it. The Kanaha sim covers this better: refraction over CUDEM bathymetry, wave-current.
- Fix: feed the north-reference trains through `kanaha_sim`'s Phase 2 reef propagation instead
  of the generic transform.

## 5. Ma'alaea / Lahaina: two narrow gaps, one model point
- Lahaina's window is a gap between Kaho'olawe and Lanai. k swings from 0.48 at 170° to 0.85
  at 200°, and drops off again past 230°.
- Ma'alaea (Freight Trains) faces 190° and loses 0.62 → 0.28 between 180° and 210°.
- Both are driven by the SW Lanai (51213) model point. It sits west of Lanai, so it sees W
  swell neither break gets, and the `k_ref` undo step assumes the point itself is unshadowed
  for S–SW.

## 6. Ho'okipa: best-behaved
- The window is open from 305° to 72° and changes slowly with direction (k 0.78–0.96 from 320° to 20°).
- Main error source: the forecast, not the transform. Plus the Hawaiian-scale convention.

## Everywhere
- **Hawaiian scale = face ÷ 2** is a convention, not physics. Locals vary between ~0.5 and 0.7 of face.
- **Set ratio 1.27 (H1/10 / H1/3)** assumes Rayleigh-distributed heights. In the surf zone it's lower.
- **Wind sea through Komar-Gaughan** overstates steep, short-period trade swell at every north-shore spot.
- **MEM repair**: when MEM splits a single swell into two symmetric lobes, we replace them with one
  peak. Two real swells at the same period, symmetric about their mean direction, are
  indistinguishable in buoy data and will be merged.
- **Partitioning noise**: on synthetic spectra with buoy-like noise (r1/r2 ±0.06-0.08, energy ±20 %),
  all three trains of a 1.6 m NW + 1.4 m ENE + 0.6 m S mix were recovered in 20 of 40 spectra, with
  0.8 spurious small partitions per spectrum (saddle 0.7, min Hs 0.2 m). The small S swell is the one
  most often lost. Spurious fragments are small and add little height after the energy sum.
- **Model direction convention**: GFS-Wave bulletins give the direction waves travel *toward*.
  The first backtest read it as *from*, so every swell was 180° off. Fixed, with a regression test and
  an unfiltered direction check that now runs in every backtest (median error at 51001: -0.2°).
- **North reference**: if Pauwela 51205 is down (it was from mid-Oct 2026), observed north-shore
  trains have to come from Waimea 51201 off Oahu. Its swell window differs from Maui's.
  `k_ref` partly corrects this; it can't recover direction detail Oahu doesn't see.
