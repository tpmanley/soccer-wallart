from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from soccer_wallart import app as app_module
from soccer_wallart.devices import DeviceLog, decode_boot, estimate
from test_app import FakeProvider

TZ = ZoneInfo("America/Chicago")
H = 3600


def test_estimate_steady_drain():
    # 2 points a day, read every 3 hours for 4 days, from 80%.
    r = [(i * 3 * H, round(80 - i * 0.25)) for i in range(33)]
    e = estimate(r, r[-1][0])
    assert e["drain_per_day"] == pytest.approx(2.0, abs=0.2)
    assert e["days_remaining"] == pytest.approx(72 / 2.0, rel=0.1)
    assert e["last_charged_at"] is None


def test_estimate_starts_after_the_last_charge():
    # Drained fast to 10%, charged up to 100%, then draining 1 point a day.
    before = [(i * H, 60 - i) for i in range(50)]
    charge = [(55 * H + i * 900, min(100, 15 + i * 10)) for i in range(10)]
    after = [(60 * H + d * 86400 / 4, round(100 - d / 4)) for d in range(1, 25)]
    e = estimate(before + charge + after, after[-1][0])
    assert e["last_charged_at"] is not None
    assert e["drain_per_day"] == pytest.approx(1.0, abs=0.15)


def test_estimate_needs_enough_data():
    e = estimate([(0, 90), (H, 90), (2 * H, 89)], 2 * H)
    assert e["days_remaining"] is None and "not enough data" in e["estimate_note"]
    assert estimate([], 0)["estimate_note"] == "no battery readings yet"


def test_summary_counts_and_history(tmp_path):
    log = DeviceLog(tmp_path / "d.db")
    now = datetime(2026, 11, 29, 18, 0, tzinfo=TZ)
    for i in range(10):  # every 6 h back from now; today local (since midnight) holds 3
        ts = (now - timedelta(hours=6 * i)).timestamp()
        log.record("frame", 50 + i, 200 if i % 2 else 304, 6 * H, ts=ts)
    log.record("frame", None, 304, 6 * H, ts=now.timestamp() + 1)
    s = log.summary("frame", now + timedelta(seconds=2), TZ)
    assert s["battery"] is None and s["checkins_today"] == 5  # 18:00, 12:00, 06:00, 00:00 and the extra
    assert s["checkins_last_24h"] == 5
    assert s["drain_per_day"] == pytest.approx(4.0, abs=0.1) and s["overdue"] is False
    h = log.history("frame", now, TZ, 3)
    assert [d["checkins"] for d in h["days"]] == [2, 4, 5]
    assert h["days"][-1]["battery_last"] == 50 and len(h["readings"]) == 10


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module._svc, "provider", FakeProvider())
    monkeypatch.setattr(app_module, "_devices", DeviceLog(tmp_path / "devices.db"))
    app_module._memo.clear()
    return TestClient(app_module.app)


def test_frame_requests_are_logged_and_served(client):
    r = client.get("/frame.bin?battery=72")
    client.get("/frame.bin?battery=71", headers={"If-None-Match": r.headers["etag"]})
    client.get("/frame.bin?battery=90&device=kitchen")
    client.get("/preview.png")  # not a check-in
    devs = {d["device"]: d for d in client.get("/api/devices").json()["devices"]}
    assert set(devs) == {"testclient", "kitchen"}
    assert devs["testclient"]["battery"] == 71 and devs["testclient"]["checkins_today"] == 2
    one = client.get("/api/devices/testclient?days=7").json()
    assert len(one["days"]) == 7 and one["days"][-1]["redraws"] == 1
    assert client.get("/api/devices/nope").status_code == 404
    page = client.get("/devices")
    assert page.status_code == 200 and "api/devices" in page.text


def test_restarts_are_decoded_with_the_silence_before_them(tmp_path):
    log = DeviceLog(tmp_path / "d.db")
    now = datetime(2026, 12, 4, 18, 0, tzinfo=TZ)
    t = now.timestamp()
    log.record("frame", 80, 200, 6 * H, ts=t - 30 * H, boot="8.4.4.1")      # normal timer wake
    log.record("frame", 80, 200, 6 * H, ts=t - 2 * H, boot="1.0.1.9")       # power-on after 28 h off
    log.record("frame", 80, 304, 6 * H, ts=t - 1 * H, boot="bogus;drop")    # malformed: ignored
    s = log.summary("frame", now, TZ)
    (r,) = s["restarts_7d"]
    assert r["reset"].startswith("power-on") and r["unexpected"] is False
    assert r["pmic_on_source"] == ["PWR button"]
    assert r["pmic_off_source"] == ["PWR button held down", "battery too low (VSYS undervoltage)"]
    assert r["silent_before_minutes"] == 28 * 60
    assert s["last_boot"]["code"] == "1.0.1.9"
    assert decode_boot("9.0.4.0")["unexpected"] is True and decode_boot("8.4.4.1")["restart"] is False


def test_old_database_gains_the_boot_column(tmp_path):
    import sqlite3
    db = sqlite3.connect(tmp_path / "d.db")
    db.execute("CREATE TABLE checkins (ts REAL NOT NULL, device TEXT NOT NULL, battery INTEGER,"
               " status INTEGER NOT NULL, sleep_s INTEGER)")
    db.execute("INSERT INTO checkins VALUES (1, 'frame', 50, 200, 60)")
    db.commit(); db.close()
    log = DeviceLog(tmp_path / "d.db")
    log.record("frame", 49, 200, 60, ts=2, boot="11.0.4.1")
    assert len(log.rows("frame", 0)) == 2


def test_frame_boot_parameter_is_logged(client):
    client.get("/frame.bin?battery=93&boot=11.0.4.1")
    (d,) = client.get("/api/devices").json()["devices"]
    assert d["last_boot"]["reset"].startswith("USB") and d["restarts_7d"][0]["pmic_off_source"] == ["PWR button held down"]
