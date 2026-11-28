# Verification report: backtest

Window: **2026-10-29T11:00:00Z → 2026-11-28T11:00:00Z** · generated 2026-11-28T12:17:12Z

Forecasts were re-issued from archived NOAA GFS-Wave cycles (00Z, 12Z, 67 cycles) exactly as the live system would have issued them, then scored against observations that arrived later. Nothing was tuned on this window.

## Inputs that actually answered

- buoy 51205: NO DATA · 0 hourly spectra ·  → 
- buoy 51001: ndbc:51001 · 741 hourly spectra · 2026-10-26T11:20:00Z → 2026-11-28T10:50:00Z
- buoy 51201: cdip:106 · 793 hourly spectra · 2026-10-26T11:00:00Z → 2026-11-28T11:00:00Z
- buoy 51213: NO DATA · 0 hourly spectra ·  → 
- buoy 51212: ndbc:51212 · 401 hourly spectra · 2026-10-26T11:00:00Z → 2026-11-12T03:00:00Z
- spot nowcasts: 793 hours from 51201(793)+51212(401)
- PHOG wind obs: 10623 · NWS SRF Maui rows: 404

## 1. Model wave height at the buoy vs what the buoy measured (m)

Persistence = 'it will stay what it is now'. Skill > 0 means the forecast beat persistence.

| buoy | lead | n | bias | RMSE | r | persistence RMSE | skill |
|---|---|---|---|---|---|---|---|
| 51001 | 24h | 120 | +0.02 | 0.28 | 0.95 | 0.95 | 0.71 |
| 51001 | 48h | 120 | +0.02 | 0.29 | 0.95 | 1.20 | 0.76 |
| 51001 | 72h | 120 | +0.01 | 0.31 | 0.94 | 1.18 | 0.74 |
| 51201 | 24h | 121 | -0.45 | 0.55 | 0.95 | 0.81 | 0.32 |
| 51201 | 48h | 121 | -0.45 | 0.55 | 0.95 | 1.11 | 0.50 |
| 51201 | 72h | 121 | -0.46 | 0.57 | 0.94 | 1.18 | 0.52 |
| 51205 | - | 0 | no observations | | | | |
| 51212 | 24h | 56 | -0.33 | 0.38 | 0.61 | 0.38 | -0.02 |
| 51212 | 48h | 56 | -0.34 | 0.39 | 0.60 | 0.41 | 0.06 |
| 51212 | 72h | 56 | -0.35 | 0.41 | 0.51 | 0.28 | -0.46 |
| 51213 | - | 0 | no observations | | | | |

## 2. Dominant swell train, 24 h lead (model partition vs our partition of the buoy spectrum)

| buoy | n | Hs bias / RMSE (m) | Tp bias / RMSE (s) | Dir bias / RMSE (°) |
|---|---|---|---|---|
| 51001 | 118 | -0.47 / 0.66 | -0.36 / 0.92 | -3.25 / 15.54 |
| 51201 | 121 | -0.29 / 0.49 | +0.14 / 1.46 | +9.97 / 16.15 |
| 51212 | 56 | -0.61 / 0.64 | +0.02 / 1.06 | +13.77 / 21.73 |

## 3. Spot forecast vs spot nowcast (face ft)

The nowcast runs the *same* transform on the trains the buoys actually measured. This isolates **forecast** error from **transform** error. The transform itself can only be checked against eyes on the beach (reports, section 5).

| spot | lead | n | bias | RMSE | r | persistence RMSE | skill |
|---|---|---|---|---|---|---|---|
| Honolua Bay | 24h | 30 | -0.89 | 1.40 | 0.92 | 2.48 | 0.43 |
| Honolua Bay | 48h | 30 | -0.85 | 1.43 | 0.90 | 3.48 | 0.59 |
| Honolua Bay | 72h | 30 | -0.96 | 1.54 | 0.89 | 3.58 | 0.57 |
| Ho'okipa | 24h | 30 | -1.54 | 2.07 | 0.94 | 3.52 | 0.41 |
| Ho'okipa | 48h | 30 | -1.54 | 2.08 | 0.94 | 4.99 | 0.58 |
| Ho'okipa | 72h | 30 | -1.64 | 2.20 | 0.94 | 5.31 | 0.59 |
| Kanaha | 24h | 30 | -1.14 | 1.54 | 0.94 | 2.59 | 0.41 |
| Kanaha | 48h | 30 | -1.12 | 1.55 | 0.93 | 3.68 | 0.58 |
| Kanaha | 72h | 30 | -1.20 | 1.65 | 0.93 | 3.90 | 0.58 |
| Kihei / South Shore | 24h | 14 | +0.08 | 0.57 | 0.86 | 0.67 | 0.14 |
| Kihei / South Shore | 48h | 14 | +0.04 | 0.56 | 0.87 | 1.18 | 0.52 |
| Kihei / South Shore | 72h | 14 | +0.01 | 0.62 | 0.84 | 1.35 | 0.54 |
| Ma'alaea / Lahaina side | 24h | 14 | +0.13 | 1.35 | 0.90 | 1.16 | -0.16 |
| Ma'alaea / Lahaina side | 48h | 14 | +0.10 | 1.35 | 0.90 | 2.31 | 0.42 |
| Ma'alaea / Lahaina side | 72h | 14 | +0.02 | 1.46 | 0.90 | 2.82 | 0.48 |
| Pe'ahi (Jaws) | 24h | 30 | +0.02 | 8.61 | 0.48 | 10.12 | 0.15 |
| Pe'ahi (Jaws) | 48h | 30 | -1.02 | 10.90 | -0.05 | 5.48 | -0.99 |
| Pe'ahi (Jaws) | 72h | 30 | -0.20 | 7.67 | 0.54 | 8.70 | 0.12 |

## 4. Agreement with the NWS Honolulu surf forecast (face ft)

NWS publishes **forecasts**, not observed heights, for Maui shores. This is agreement with another forecaster, not truth.

| spot | NWS shore | n | bias vs NWS | MAE | ranges overlap |
|---|---|---|---|---|---|
| Ho'okipa | north | 97 | -0.48 | 3.33 | 46% |
| Pe'ahi (Jaws) | north | 97 | -9.16 | 9.71 | 3% |
| Honolua Bay | north | 97 | -3.23 | 3.98 | 46% |
| Kanaha | north | 97 | -2.72 | 3.86 | 50% |
| Ma'alaea / Lahaina side | south | 97 | -0.69 | 0.79 | 81% |
| Kihei / South Shore | south | 97 | -1.70 | 1.70 | 42% |

## 5. Reports from the water

None yet. The report button goes live when the Worker is deployed (see worker/README.md).
