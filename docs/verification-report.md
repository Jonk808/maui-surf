# Verification report: backtest

Window: **2026-10-29T10:00:00Z → 2026-11-28T10:00:00Z** · generated 2026-11-28T10:58:51Z

Forecasts were re-issued from archived NOAA GFS-Wave cycles (00Z, 12Z, 67 cycles) exactly as the live system would have issued them, then scored against observations that arrived later. Nothing was tuned on this window.

## Inputs that actually answered

- buoy 51205: NO DATA · 0 hourly spectra ·  → 
- buoy 51001: ndbc:51001 · 741 hourly spectra · 2026-10-26T10:20:00Z → 2026-11-28T09:40:00Z
- buoy 51201: ndbc:51201 · 793 hourly spectra · 2026-10-26T10:00:00Z → 2026-11-28T10:00:00Z
- buoy 51213: NO DATA · 0 hourly spectra ·  → 
- buoy 51212: ndbc:51212 · 402 hourly spectra · 2026-10-26T10:00:00Z → 2026-11-12T03:00:00Z
- spot nowcasts: 403 hours from 51201+51212
- PHOG wind obs: 10623 · NWS SRF Maui rows: 404

## 1. Model wave height at the buoy vs what the buoy measured (m)

Persistence = 'it will stay what it is now'. Skill > 0 means the forecast beat persistence.

| buoy | lead | n | bias | RMSE | r | persistence RMSE | skill |
|---|---|---|---|---|---|---|---|
| 51001 | 24h | 119 | +0.02 | 0.28 | 0.96 | 0.94 | 0.70 |
| 51001 | 48h | 119 | +0.02 | 0.29 | 0.95 | 1.16 | 0.75 |
| 51001 | 72h | 119 | +0.01 | 0.31 | 0.94 | 1.18 | 0.74 |
| 51201 | 24h | 120 | -0.38 | 0.48 | 0.95 | 0.78 | 0.38 |
| 51201 | 48h | 120 | -0.38 | 0.48 | 0.95 | 1.07 | 0.55 |
| 51201 | 72h | 120 | -0.39 | 0.50 | 0.94 | 1.15 | 0.56 |
| 51205 | - | 0 | no observations | | | | |
| 51212 | 24h | 56 | -0.33 | 0.38 | 0.61 | 0.38 | -0.02 |
| 51212 | 48h | 56 | -0.34 | 0.39 | 0.60 | 0.41 | 0.06 |
| 51212 | 72h | 56 | -0.35 | 0.41 | 0.51 | 0.28 | -0.46 |
| 51213 | - | 0 | no observations | | | | |

## 2. Dominant swell train, 24 h lead (model partition vs our partition of the buoy spectrum)

| buoy | n | Hs bias / RMSE (m) | Tp bias / RMSE (s) | Dir bias / RMSE (°) |
|---|---|---|---|---|
| 51001 | 101 | -2.13 / 2.35 | +0.61 / 1.86 | +31.24 / 47.84 |
| 51201 | 28 | -1.42 / 1.48 | +0.79 / 2.62 | +47.07 / 56.02 |
| 51212 | 52 | -0.95 / 0.99 | -1.27 / 2.00 | +35.95 / 58.97 |

## 3. Spot forecast vs spot nowcast (face ft)

The nowcast runs the *same* transform on the trains the buoys actually measured. This isolates **forecast** error from **transform** error. The transform itself can only be checked against eyes on the beach (reports, section 5).

| spot | lead | n | bias | RMSE | r | persistence RMSE | skill |
|---|---|---|---|---|---|---|---|
| Honolua Bay | 24h | 14 | -5.21 | 5.33 | -0.10 | 1.36 | -2.93 |
| Honolua Bay | 48h | 14 | -5.36 | 5.52 | -0.19 | 1.78 | -2.09 |
| Honolua Bay | 72h | 14 | -5.29 | 5.43 | -0.32 | 1.67 | -2.24 |
| Ho'okipa | 24h | 14 | -8.61 | 8.88 | -0.10 | 2.29 | -2.88 |
| Ho'okipa | 48h | 14 | -8.83 | 9.16 | -0.41 | 3.03 | -2.02 |
| Ho'okipa | 72h | 14 | -8.81 | 9.13 | -0.52 | 3.04 | -2.01 |
| Kanaha | 24h | 14 | -6.62 | 6.79 | -0.11 | 1.57 | -3.31 |
| Kanaha | 48h | 14 | -6.78 | 7.01 | -0.42 | 2.07 | -2.38 |
| Kanaha | 72h | 14 | -6.79 | 7.01 | -0.52 | 2.07 | -2.38 |
| Kihei / South Shore | 24h | 14 | +0.15 | 1.42 | -0.88 | 0.74 | -0.92 |
| Kihei / South Shore | 48h | 14 | +0.12 | 1.45 | -0.82 | 1.15 | -0.25 |
| Kihei / South Shore | 72h | 14 | +0.16 | 1.44 | -0.88 | 1.33 | -0.08 |
| Ma'alaea / Lahaina side | 24h | 14 | -1.12 | 2.81 | -0.92 | 1.18 | -1.39 |
| Ma'alaea / Lahaina side | 48h | 14 | -1.17 | 2.81 | -0.87 | 2.27 | -0.24 |
| Ma'alaea / Lahaina side | 72h | 14 | -1.14 | 2.81 | -0.87 | 2.77 | -0.01 |
| Pe'ahi (Jaws) | 24h | 14 | +0.00 | 0.00 | - | - | - |
| Pe'ahi (Jaws) | 48h | 14 | +0.00 | 0.00 | - | - | - |
| Pe'ahi (Jaws) | 72h | 14 | +0.00 | 0.00 | - | - | - |

## 4. Agreement with the NWS Honolulu surf forecast (face ft)

NWS publishes **forecasts**, not observed heights, for Maui shores. This is agreement with another forecaster, not truth.

| spot | NWS shore | n | bias vs NWS | MAE | ranges overlap |
|---|---|---|---|---|---|
| Ho'okipa | north | 97 | -9.19 | 9.19 | 6% |
| Pe'ahi (Jaws) | north | 97 | -10.53 | 10.53 | 0% |
| Honolua Bay | north | 97 | -9.15 | 9.15 | 8% |
| Kanaha | north | 97 | -9.63 | 9.63 | 2% |
| Ma'alaea / Lahaina side | south | 97 | -1.17 | 1.30 | 69% |
| Kihei / South Shore | south | 97 | -1.25 | 1.31 | 74% |

## 5. Reports from the water

None yet. The report button goes live when the Worker is deployed (see worker/README.md).
