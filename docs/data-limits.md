# Where the free data runs out

| Need | Free primary source used | Where it runs out |
|---|---|---|
| Directional spectra, north shore | NDBC 51205 / CDIP 187 Pauwela | NDBC realtime for 51205 stops at **2026-10-13 18:56 UTC** (checked 2026-11-27). CDIP may still have it; `verify-stations` checks each run. NDBC realtime keeps 45 days; older data is in monthly archive files. |
| Upstream lead | NDBC 51001 | Only N–NW swell passes it. No equivalent buoy for south swells (nearest are thousands of km away). South-swell confidence can't use upstream confirmation. |
| South/west reference | CDIP 239 / NDBC 51213 Kaumalapau | West of Lanai, so it sees W swell the Maui breaks don't. |
| Forecast swell trains at lead times | NOAA GFS-Wave bulletins (NOMADS ~10 days; NOAA Open Data on AWS for older cycles) | Global grid is ~16 km. Molokai, Lanai and Kaho'olawe are barely resolved, so we compute shadows ourselves. Partition tracking can merge or split swells between hours. |
| High-resolution regional model | PacIOOS WW3-Hawaii, SWAN Maui (ERDDAP) | ERDDAP serves a "best" rolling series, not archived runs by lead time, so **PacIOOS can't be backtested at 24/48/72 h**. It's used live only, as a cross-check and in confidence. SWAN Maui output stopped on 2026-10-02 at last check. |
| Observed surf height at a break | none | **No free source measures surf at any of the six breaks.** NWS publishes *forecasts* for Maui shores, not observations. Surf cams are commercial. The one-tap reports are the only ground truth for the transform. |
| NWS surf forecast history | NWS SRF via api.weather.gov (recent); IEM's archive of NWS text products (older) | api.weather.gov keeps only recent products. IEM is a university archive of the NWS's own text, verbatim. |
| Wind observations | PHOG METAR (aviationweather.gov, 15 days); IEM ASOS archive for older | One airport sensor. It's representative for Kanaha, poor for Honolua, Ma'alaea and Kihei, which have their own wind regimes (Ma'alaea funnel, Kihei sea breeze). |
| Wind forecast | NWS gridpoint forecast (NDFD, ~2.5 km) | About 7 days ahead. No free archive of past NDFD runs, so wind forecasts aren't backtested. |
| Tide | NOAA CO-OPS 1615680 Kahului | Fine. One gauge for the island; Lahaina and Kihei tide timing differs by up to ~30 min. |
| Bathymetry (for a better transform) | NOAA CUDEM 1/9 arc-second | Available, but not used yet in this transform. Kanaha sim already reads it. |
| Brown-water / water-quality advisories | Hawaii DOH | No documented API. Feed URLs are tried every run and their status is shown on /news. |
| Contest schedules | organiser websites | No stable free API. Contest windows are entered by hand in `config/news.yaml`. |
