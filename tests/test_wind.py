from datetime import datetime, timedelta, timezone

from surf import wind as W

HOOK = {"facing": 5}


def t(h):  # UTC time for a given Hawaii hour
    return datetime(2026, 11, 28, 10, tzinfo=timezone.utc) + timedelta(hours=h)


def test_bands_and_sizes():
    c = W.call(HOOK, t(14), 20, 26, 70, face_ft_hi=8)
    assert c["band"] == "Planing" and c["sail"] == "5.0–5.7 m" and c["kite"] == "9–12 m"
    assert c["style"] == "Wave-sailing" and c["allowed"] and c["trade"]


def test_before_11_not_allowed_and_light():
    c = W.call(HOOK, t(9), 10, 12, 70)
    assert not c["allowed"] and c["style"] == "Light-wind foil" and c["sail"] == "7.0+ m foil sail"


def test_onshore_and_gusty():
    c = W.call(HOOK, t(13), 18, 30, 5, face_ft_hi=8)
    assert c["style"].startswith("Onshore") and c["gusty"]
    c = W.call(HOOK, t(13), 18, 20, 70, face_ft_hi=2)
    assert c["style"] == "Bump-and-jump"


def test_windows():
    hours = [W.call(HOOK, t(h), 10 + 2 * (h - 9), None, 70) for h in range(9, 19)]
    w = W.windows(hours)
    assert w[0]["from"] == "12 PM" and w[0]["to"] == "7 PM"
