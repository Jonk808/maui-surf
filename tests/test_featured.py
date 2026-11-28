from datetime import datetime, timezone

import yaml

from surf import featured, store


def _cfg(tmp_path, **kw):
    c = {"queue": [{"url": "https://www.instagram.com/p/AAA111/"}, {"url": "https://www.instagram.com/p/BBB222/", "spot": "kanaha"}],
         "hashtags": [], "must_mention": ["surf"], "blocklist": ["@blocked"]}
    c.update(kw)
    p = tmp_path / "f.yaml"
    p.write_text(yaml.safe_dump(c))
    return str(p)


def _fake_oembed(authors):
    def f(url):
        return {"html": f'<blockquote class="instagram-media" data-instgrm-permalink="{url}"></blockquote><script src="x"></script>',
                "author": authors.get(url, "someone"), "provider": "Instagram"}
    return f


def test_one_pick_per_day_no_repeats(tmp_path, monkeypatch):
    monkeypatch.setattr(featured, "oembed", _fake_oembed({}))
    db = store.connect(":memory:")
    spots = yaml.safe_load(open("config/spots.yaml"))["spots"]
    cfg = _cfg(tmp_path)
    d1 = datetime(2026, 11, 28, 18, tzinfo=timezone.utc)
    a, _ = featured.pick_today(db, spots, cfg, now=d1)
    b, msg = featured.pick_today(db, spots, cfg, now=d1)
    assert a["url"].endswith("AAA111/") and b["url"] == a["url"] and msg == "already picked today"
    assert "<script" not in a["html"]  # we load embed.js ourselves
    c, _ = featured.pick_today(db, spots, cfg, now=datetime(2026, 11, 29, 18, tzinfo=timezone.utc))
    assert c["url"].endswith("BBB222/") and c["spot"] == "kanaha"
    d, msg = featured.pick_today(db, spots, cfg, now=datetime(2026, 11, 30, 18, tzinfo=timezone.utc))
    assert d is None and "no eligible post" in msg


def test_blocklist(tmp_path, monkeypatch):
    monkeypatch.setattr(featured, "oembed", _fake_oembed({"https://www.instagram.com/p/AAA111/": "blocked"}))
    db = store.connect(":memory:")
    spots = yaml.safe_load(open("config/spots.yaml"))["spots"]
    a, _ = featured.pick_today(db, spots, _cfg(tmp_path), now=datetime(2026, 11, 28, 18, tzinfo=timezone.utc))
    assert a["url"].endswith("BBB222/")


def test_url_patterns():
    assert featured.IG_POST.match("https://www.instagram.com/reel/Cx_1-a/")
    assert not featured.IG_POST.match("https://www.instagram.com/someuser/")
    assert featured.FB_POST.match("https://www.facebook.com/somepage/posts/123")
