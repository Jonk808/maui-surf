# Report service (optional, $0)

Static sites can't store anything, so the one-tap "what did you see?" button posts to this
Cloudflare Worker (free tier: 100k requests/day, D1 5 GB).

    npm i -g wrangler && wrangler login
    wrangler d1 create maui-surf-reports        # paste the id into wrangler.toml
    wrangler d1 execute maui-surf-reports --remote --file=schema.sql
    wrangler secret put EXPORT_TOKEN            # any long random string
    wrangler deploy                             # prints https://maui-surf-reports.<you>.workers.dev

Then in GitHub → Settings → Secrets and variables → Actions:
- variable `REPORTS_URL` = the workers.dev URL
- secret `REPORTS_TOKEN` = the same EXPORT_TOKEN

The next hourly run turns the buttons on, pulls reports into the forecast store and scores them.
Stored per report: spot, time, height, a daily-rotating hash of the IP (for rate limiting). Nothing else.
