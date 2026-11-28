# Daily featured post

Once a Hawaii day, the hourly job picks one public post of someone surfing, windsurfing or
foiling on Maui and features it on the home page. Past picks are listed at `/featured/`.

## How it stays legitimate
- **Embedded, never copied.** Posts are shown with Meta's official oEmbed. Since 2026-06-15
  that works without a token or App Review. The image stays on Instagram or Facebook,
  credited to its author, and vanishes here if they delete it. We store the link and the
  embed markup, not the photo.
- **No scraping.** Instagram and Facebook forbid it, and Facebook shut down public post search
  in 2015. Discovery uses only the official Instagram hashtag API, and only once you set it up.
- **Opt-out.** Add an author to `blocklist` in `config/featured.yaml` and they're never picked again.

## Where picks come from, in order
1. **Queue** (`queue:` in `config/featured.yaml`): post URLs you add, plus photographer
   submissions from the `/featured/` form, which needs the Worker deployed. Works today, no Meta setup.
2. **Instagram hashtag search** (automatic). Needs a one-time setup:
   1. Switch an Instagram account to **Business** or **Creator** and link it to a Facebook Page.
   2. Create a Meta app at developers.facebook.com and add the Instagram product (Facebook Login).
   3. Request App Review for **Instagram Public Content Access** and **instagram_basic**. The
      use case: "featuring public surf photos from Maui hashtags on a non-commercial forecast site".
   4. Generate a long-lived user token. Store it as the GitHub secret `IG_TOKEN`, and the
      Instagram Business account ID as `IG_USER_ID`.
   Limits: 30 unique hashtags per rolling 7 days per account, so `hashtags:` is kept to 9.
   Captions must mention a surf/wind word, posts must be ≤ 3 days old, and the most-liked fresh post wins.
3. **Nothing eligible** → the home page shows the day's best forecast call instead.

`#mauisurfcheck` is first in the hashtag list, so photographers can opt in just by tagging it.
