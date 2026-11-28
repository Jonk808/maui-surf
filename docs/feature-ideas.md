# Feature ideas (researched 2026-11-28)

What the big apps offer, and what's worth copying here. The filter: it must work on free
primary data, and it must be checkable, so it can go on the track record.

## What the others do
- **Surfline:** hourly ratings, a favourites view comparing spots on rating, height, wind and
  energy, alerts when your conditions line up, "footage from similar days", a nearshore model,
  10–16 day forecasts, an in-house forecaster's swell analysis, live cams with Cam Rewind, and
  AI Smart Cams (wave timeline, wave counts by height, crowd forecast) on Premium+.
- **iWindsurf / iKitesurf (WeatherFlow):** live wind from pro stations (Kanaha, Kite Beach,
  Kihei), wind alerts with custom thresholds, historical wind statistics.
- **Surf-forecast.com:** links to locally owned cams instead of installing its own; multi-swell
  display; custom alerts on paid plans.
- **PacIOOS:** West Maui wave run-up forecasts with public photo validation.

## Worth building, in order

### Next (small, high value)
1. **Alerts that cost $0.** A per-spot calendar feed (`.ics`) of upcoming windows that meet a
   threshold, for example "Ho'okipa ≥ 6 ft face, offshore or side-off, Medium+ confidence".
   Plus a push via ntfy.sh topics. Both are static or free, and both get scored: did the alerted
   window happen?
2. **Hourly quality rating** (poor / fair / good / epic) per spot, from size, wind class, tide and
   period. The one-tap report gains a second tap for quality, so the rating gets its own track record.
3. **Swell arrival tracker.** When 51001 sees a new long-period NW pulse, publish an ETA per spot
   from group velocity (the Kanaha sim already does dispersion timing). Afterwards, score the
   predicted arrival against when the size actually rose. This is a check no other Maui source publishes.
4. **Wind page for windsurfers, kiters and wingers.** Kanaha and Ho'okipa wind by hour, the
   afternoon trade build, gusts, and a call like "jumping/wave-sailing" or "light-wind foil". Uses
   the NWS gridded forecast plus PHOG obs. WeatherFlow's Kanaha station is paid, so it's link-only.
5. **Compare view.** All six spots side by side for the next 5 days, like Surfline's favourites
   screen, as one static page.
6. **Fixes from the backtest:** a per-reference bias correction (GFS-Wave ran 0.44 m low at
   Waimea), and a ramp instead of the hard on/off at Jaws.

### Later
7. **16-day outlook with real spread.** NOAA's GEFS-Wave ensemble is free. Members' spread becomes
   the confidence for days 4–16, measured rather than guessed.
8. **"Days like today."** Find past dates with similar swell trains, wind and tide, and show what
   reports and featured posts said those days. This is Surfline's similar-days idea, built from our own archive.
9. **Cam links per spot.** Link to the hotel and condo cams near each break (Kihei Cove, Napili,
   Lahaina breakwall…). Never re-host them.
10. **Run-up and coastal flooding** for West Maui from PacIOOS's run-up forecast, shown when NWS
    has a High Surf product out.
11. **Water quality on each spot page:** the DOH brown-water advisory for that stretch of coast.

### Not worth it here
- **Crowd counts and wave counts:** they need cams with computer vision. That's Surfline's moat
  and isn't free.
- **Session tracking (Garmin/Strava):** better done through the Kanaha sim's session logs, which
  already feed its validation.
