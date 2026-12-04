"""Check-in log for the frames: every /frame.bin request, with the battery level the frame sent.

It answers two questions: how often does each frame wake up, and how long will its battery last.
The log is a small SQLite file next to config.yaml, so it survives container rebuilds.

A frame is identified by its `device` query parameter if it sends one, else by its IP address
(give it a DHCP reservation so that stays stable).

Frames also send `boot=<reset>.<wake>.<pmic on>.<pmic off>` (firmware 8cbe44a+): the ESP32 reset
reason, the deep-sleep wake cause, and the AXP2101's latched power-on (0x20) and power-off (0x21)
source registers in hex. A normal wake is reset reason 8 (deep sleep); anything else is a restart,
and after a power-on the power-off register says why the frame lost power.
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

# A reading this many points above the lowest since the last charge means the battery was charged.
# The AXP2101 fuel gauge wobbles by a point or two between wakes, so smaller rises are noise.
CHARGE_RISE = 5
# The drain rate needs readings spanning at least this long, with at least this much drop,
# before the estimate means anything.
MIN_SPAN_HOURS = 6
MIN_DROP = 2

BOOT_RE = re.compile(r"^\d{1,2}\.\d{1,2}\.[0-9a-fA-F]{1,2}\.[0-9a-fA-F]{1,2}$")
DEEP_SLEEP_RESET = 8
# esp_reset_reason_t
RESET_REASONS = {
    0: "unknown reset", 1: "power-on (the frame had been off)", 2: "reset pin", 3: "software restart",
    4: "crash (panic)", 5: "interrupt watchdog", 6: "task watchdog", 7: "watchdog", 8: "deep-sleep wake",
    9: "brownout (supply voltage dipped)", 10: "SDIO reset", 11: "USB reset (flashing or serial monitor)",
    12: "JTAG reset", 13: "eFuse error", 14: "power glitch", 15: "CPU lockup",
}
# Restarts worth a warning. Power-on, software, USB and reset-pin restarts are expected when someone
# switches the frame on or flashes it, so they're reported but not flagged.
UNEXPECTED_RESETS = {0, 4, 5, 6, 7, 9, 13, 14, 15}
# esp_sleep_source_t
WAKE_CAUSES = {0: "not a sleep wake", 2: "EXT0 pin", 3: "KEY button", 4: "timer", 7: "GPIO", 8: "UART"}
# AXP2101 register 0x20 (power-on source) and 0x21 (power-off source), by bit
PMIC_ON_BITS = {0: "PWR button", 1: "IRQ pin", 2: "USB power connected", 3: "battery charged back to normal",
                4: "battery inserted", 5: "EN pin"}
PMIC_OFF_BITS = {0: "PWR button held down", 1: "software power-off", 2: "PWRON pin",
                 3: "battery too low (VSYS undervoltage)", 4: "USB overvoltage", 5: "DC-DC undervoltage",
                 6: "DC-DC overvoltage", 7: "PMIC over-temperature"}


def decode_boot(code: str) -> dict:
    """Decode a frame's `boot` parameter into plain words."""
    r, w, on, off = code.split(".")
    r, w, on, off = int(r), int(w), int(on, 16), int(off, 16)

    def bits(v: int, names: dict) -> list[str]:
        return [names.get(i, f"bit {i}") for i in range(8) if v >> i & 1]

    return {
        "code": code, "reset_reason": r, "reset": RESET_REASONS.get(r, f"reset reason {r}"),
        "wake_cause": w, "wake": WAKE_CAUSES.get(w, f"wake cause {w}"),
        "restart": r != DEEP_SLEEP_RESET, "unexpected": r in UNEXPECTED_RESETS,
        "pmic_on_source": bits(on, PMIC_ON_BITS), "pmic_off_source": bits(off, PMIC_OFF_BITS),
    }


class DeviceLog:
    def __init__(self, path: str | Path, keep_days: int = 180):
        self.path = Path(path)
        self.keep_days = keep_days
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS checkins ("
            " ts REAL NOT NULL, device TEXT NOT NULL, battery INTEGER,"
            " status INTEGER NOT NULL, sleep_s INTEGER)")
        cols = {r[1] for r in self._db.execute("PRAGMA table_info(checkins)")}
        if "boot" not in cols:
            self._db.execute("ALTER TABLE checkins ADD COLUMN boot TEXT")
        self._db.execute("CREATE INDEX IF NOT EXISTS checkins_device_ts ON checkins (device, ts)")
        self._db.commit()
        self._pruned = 0.0

    def record(self, device: str, battery: int | None, status: int, sleep_s: int | None,
               ts: float | None = None, boot: str | None = None) -> None:
        ts = time.time() if ts is None else ts
        if boot is not None and not BOOT_RE.match(boot):
            boot = None
        with self._lock:
            self._db.execute("INSERT INTO checkins (ts, device, battery, status, sleep_s, boot)"
                             " VALUES (?, ?, ?, ?, ?, ?)", (ts, device, battery, status, sleep_s, boot))
            if ts - self._pruned > 86400:
                self._db.execute("DELETE FROM checkins WHERE ts < ?", (ts - self.keep_days * 86400,))
                self._pruned = ts
            self._db.commit()

    def devices(self) -> list[str]:
        with self._lock:
            rows = self._db.execute(
                "SELECT device FROM checkins GROUP BY device ORDER BY MAX(ts) DESC").fetchall()
        return [r[0] for r in rows]

    def rows(self, device: str, since: float) -> list[tuple[float, int | None, int, int | None]]:
        with self._lock:
            return self._db.execute(
                "SELECT ts, battery, status, sleep_s FROM checkins WHERE device = ? AND ts >= ? ORDER BY ts",
                (device, since)).fetchall()

    def restarts(self, device: str, since: float, tz: ZoneInfo) -> list[dict]:
        """Check-ins that weren't a normal deep-sleep wake, newest first, with how long the frame had
        been silent before each one."""
        with self._lock:
            rows = self._db.execute(
                "SELECT ts, boot, (SELECT MAX(p.ts) FROM checkins p WHERE p.device = c.device AND p.ts < c.ts)"
                " FROM checkins c WHERE device = ? AND ts >= ? AND boot IS NOT NULL ORDER BY ts DESC",
                (device, since)).fetchall()
        out = []
        for ts, boot, prev in rows:
            d = decode_boot(boot)
            if not d["restart"]:
                continue
            out.append({"at": _iso(ts, tz), **d,
                        "silent_before_minutes": round((ts - prev) / 60) if prev else None})
        return out

    # -------------------------------------------------------------------------------------------
    def summary(self, device: str, now: datetime, tz: ZoneInfo) -> dict:
        """Latest state, check-in counts and the battery estimate for one frame."""
        rows = self.rows(device, now.timestamp() - 30 * 86400)
        if not rows:
            return {"device": device, "last_seen": None}
        last_ts, last_batt, last_status, last_sleep = rows[-1]
        readings = [(ts, b) for ts, b, _, _ in rows if b is not None]
        today = now.astimezone(tz).date()
        per_day = _count_by_day(rows, tz)
        week = [per_day.get(today - timedelta(days=i), 0) for i in range(1, 8)]
        est = estimate(readings, now.timestamp())
        last_dt = datetime.fromtimestamp(last_ts, timezone.utc)
        with self._lock:
            boot = self._db.execute("SELECT boot FROM checkins WHERE device = ? AND boot IS NOT NULL"
                                    " ORDER BY ts DESC LIMIT 1", (device,)).fetchone()
        next_dt = last_dt + timedelta(seconds=last_sleep) if last_sleep else None
        return {
            "device": device,
            "last_seen": _iso(last_ts, tz),
            "minutes_since_seen": round((now - last_dt).total_seconds() / 60),
            "last_status": last_status,
            "next_expected": next_dt.astimezone(tz).isoformat(timespec="seconds") if next_dt else None,
            "overdue": bool(next_dt and now > next_dt + timedelta(minutes=30)),
            "battery": last_batt,
            "battery_seen": _iso(readings[-1][0], tz) if readings else None,
            "checkins_today": per_day.get(today, 0),
            "checkins_last_24h": sum(1 for r in rows if r[0] >= now.timestamp() - 86400),
            "checkins_per_day_7d": round(sum(week) / 7, 1),
            "last_boot": decode_boot(boot[0]) if boot else None,
            "restarts_7d": self.restarts(device, now.timestamp() - 7 * 86400, tz),
            **{k: (_iso(v, tz) if k.endswith("_at") and v is not None else v) for k, v in est.items()},
        }

    def history(self, device: str, now: datetime, tz: ZoneInfo, days: int) -> dict:
        """Per-day check-ins and battery range, plus every battery reading, for the last `days` days."""
        start_day = now.astimezone(tz).date() - timedelta(days=days - 1)
        since = datetime.combine(start_day, datetime.min.time(), tz).timestamp()
        rows = self.rows(device, since)
        by_day: dict[date, list] = {}
        for ts, b, status, _ in rows:
            by_day.setdefault(datetime.fromtimestamp(ts, tz).date(), []).append((b, status))
        daily = []
        for i in range(days):
            d = start_day + timedelta(days=i)
            items = by_day.get(d, [])
            batts = [b for b, _ in items if b is not None]
            daily.append({
                "date": d.isoformat(),
                "checkins": len(items),
                "redraws": sum(1 for _, s in items if s == 200),
                "battery_first": batts[0] if batts else None,
                "battery_last": batts[-1] if batts else None,
                "battery_min": min(batts) if batts else None,
                "battery_max": max(batts) if batts else None,
            })
        return {"days": daily,
                "readings": [[_iso(ts, tz), b] for ts, b, _, _ in rows if b is not None]}


def _iso(ts: float, tz: ZoneInfo) -> str:
    return datetime.fromtimestamp(ts, tz).isoformat(timespec="seconds")


def _count_by_day(rows, tz: ZoneInfo) -> dict[date, int]:
    out: dict[date, int] = {}
    for r in rows:
        d = datetime.fromtimestamp(r[0], tz).date()
        out[d] = out.get(d, 0) + 1
    return out


def estimate(readings: list[tuple[float, int]], now: float) -> dict:
    """Drain rate and time left, from the readings since the battery was last charged.

    The discharge starts at the highest reading after the most recent charge (a rise of
    CHARGE_RISE points or more). The rate is a least-squares fit over that stretch, which smooths
    the fuel gauge's jitter better than first-minus-last."""
    out = {"drain_per_day": None, "days_remaining": None, "empty_at": None,
           "last_charged_at": None, "estimate_note": None}
    if not readings:
        out["estimate_note"] = "no battery readings yet"
        return out
    start, low, charged = 0, readings[0][1], None
    for i, (_, b) in enumerate(readings):
        if b >= low + CHARGE_RISE:
            start, low, charged = i, b, i
        elif b < low:
            low = b
    seg = readings[start:]
    peak = max(range(len(seg)), key=lambda i: (seg[i][1], -i))
    seg = seg[peak:]
    if charged is not None:
        out["last_charged_at"] = seg[0][0]
    span_h = (seg[-1][0] - seg[0][0]) / 3600
    drop = seg[0][1] - seg[-1][1]
    if len(seg) < 3 or span_h < MIN_SPAN_HOURS or drop < MIN_DROP:
        out["estimate_note"] = (f"not enough data since the last charge yet ({len(seg)} readings over "
                                f"{span_h:.0f} h, {max(drop, 0)} points used)")
        return out
    n = len(seg)
    mt = sum(t for t, _ in seg) / n
    mb = sum(b for _, b in seg) / n
    var = sum((t - mt) ** 2 for t, _ in seg)
    slope = sum((t - mt) * (b - mb) for t, b in seg) / var  # points per second
    if slope >= 0:
        out["estimate_note"] = "battery isn't going down"
        return out
    per_day = -slope * 86400
    left = readings[-1][1]
    days = left / per_day
    out.update(drain_per_day=round(per_day, 2), days_remaining=round(days, 1),
               empty_at=readings[-1][0] + days * 86400)
    out["estimate_note"] = f"fit over {n} readings in {span_h / 24:.1f} days since the last charge"
    return out
