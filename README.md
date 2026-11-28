# Maui Surf Check

A per-spot Maui surf forecast that publishes its own track record. Six spots: Ho'okipa,
Pe'ahi, Honolua, Kanaha, Ma'alaea/Lahaina, and Kihei. Every call shows the swell trains
behind it, the spot's swell window, a confidence level with its reasons, and how that spot
has scored.

Static Astro site, rebuilt hourly by GitHub Actions and served from GitHub Pages. $0.

Live site: https://jonk808.github.io/maui-surf/

## How a forecast is made

1. **Swell trains.** NOAA GFS-Wave station bulletins give partitioned swell (Hs, Tp, dir) at
   the Pauwela (51205) and SW Lanai (51213) points every 6 h. Buoy spectra are partitioned
   the same way: MEM directional reconstruction plus a steepest-ascent watershed (`surf/spectra.py`).
2. **Exposure.** For each break, rays are cast over a 1 km land mask to find island shadows
   (Molokai, Lanai, Kaho'olawe, Maui itself), then smoothed for directional spread and
   period-dependent diffraction, times coast obliquity (`surf/geometry.py`). The tables are
   in [docs/exposure-tables.md](docs/exposure-tables.md).
3. **Breaking height.** Komar & Gaughan (1973) breaker height × per-break reef gain. Trains
   add in energy. Results are in face feet (NWS scale), with Hawaiian scale at face/2 (`surf/transform.py`).
4. **Confidence.** Lead time × model agreement × shadow-edge sensitivity × swell regime ×
   upstream confirmation at 51001 × recent track record (`surf/confidence.py`).
5. **Verification.** Every forecast is stored in SQLite and scored at 24/48/72 h against
   buoys, persistence, the NWS SRF and user reports (`surf/pipeline.py:score`).

## Run it

    pip install -r requirements.txt
    python -m pytest -q tests
    python -m surf verify-stations      # checks every station/dataset ID live
    python -m surf backtest --days 30   # needs network to NOAA/CDIP/AWS
    python -m surf live                 # the hourly job
    python -m surf demo                 # offline synthetic data, flagged DEMO on the site
    cd site && npm ci && npm run build

## GitHub setup

1. Settings → Pages → Source: **GitHub Actions**.
2. Actions → *backtest* → Run workflow. This writes `docs/verification-report.md`.
3. *hourly* then runs on its own. The forecast store lives on the `data` branch.
4. Optional: deploy `worker/` to switch on the one-tap reports.

## Docs

- [docs/exposure-tables.md](docs/exposure-tables.md): per-spot swell windows
- [docs/verification-report.md](docs/verification-report.md): 30-day backtest (written by Actions)
- [docs/weak-spots.md](docs/weak-spots.md): where the transform is weakest, and why
- [docs/data-limits.md](docs/data-limits.md): where the free data runs out
- [docs/featured-posts.md](docs/featured-posts.md): the daily featured post and its setup
- [docs/feature-ideas.md](docs/feature-ideas.md): researched feature roadmap
