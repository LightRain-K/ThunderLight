#!/usr/bin/env python3
"""ThunderLight uptime monitor.

Checks the two ThunderLight servers every minute via HTTPS, stores results in
SQLite and writes an aggregated JSON snapshot for the public status page and
the /api/status endpoint.
"""

import json
import os
import sqlite3
import ssl
import time
import urllib.error
import urllib.request

DATA_DIR = os.environ.get("TL_STATUS_DIR", "/var/lib/thunderlight-status")
DB_PATH = os.path.join(DATA_DIR, "status.db")
JSON_PATH = os.path.join(DATA_DIR, "status.json")
JSON_TMP = os.path.join(DATA_DIR, "status.json.tmp")
CHECK_TIMEOUT = float(os.environ.get("TL_STATUS_TIMEOUT", "15"))
RETENTION_DAYS = 90
HISTORY_DAYS = 30

TARGETS = [
    {
        "id": "stockholm",
        "name": "Стокгольм",
        "subtitle": "Сайт и инструменты",
        "url": "https://thuderlight.online/",
    },
    {
        "id": "moscow",
        "name": "Москва",
        "subtitle": "Медиа-сервер",
        "url": "https://media.thuderlight.space/",
    },
]

SSL_CONTEXT = ssl.create_default_context()


def check(url: str):
    started = time.monotonic()
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "ThunderLight-Status-Monitor/1.0"},
        method="GET",
    )
    code = None
    ok = False
    try:
        with urllib.request.urlopen(request, timeout=CHECK_TIMEOUT, context=SSL_CONTEXT) as response:
            code = response.status
            ok = code < 500
    except urllib.error.HTTPError as exc:
        code = exc.code
        ok = code < 500
    except Exception:
        ok = False
    latency_ms = round((time.monotonic() - started) * 1000, 1)
    return ok, code, latency_ms


def connect():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS checks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER NOT NULL,
            target TEXT NOT NULL,
            ok INTEGER NOT NULL,
            code INTEGER,
            latency REAL
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_checks_target_ts ON checks(target, ts)")
    conn.commit()
    return conn


def pct(ok_count, total):
    if not total:
        return None
    return round(ok_count / total * 100, 2)


def build_snapshot(conn):
    now = int(time.time())
    targets = []
    for target in TARGETS:
        row = conn.execute(
            "SELECT ts, ok, code, latency FROM checks WHERE target = ? ORDER BY id DESC LIMIT 1",
            (target["id"],),
        ).fetchone()
        online = bool(row[1]) if row else None
        code = row[2] if row else None
        latency = row[3] if row else None

        uptime = {}
        for label, seconds in (("d1", 86400), ("d7", 7 * 86400), ("d30", 30 * 86400)):
            since = now - seconds
            total = conn.execute(
                "SELECT COUNT(*) FROM checks WHERE target = ? AND ts >= ?",
                (target["id"], since),
            ).fetchone()[0]
            ok_count = conn.execute(
                "SELECT COUNT(*) FROM checks WHERE target = ? AND ts >= ? AND ok = 1",
                (target["id"], since),
            ).fetchone()[0]
            uptime[label] = pct(ok_count, total)

        history = []
        for offset in range(HISTORY_DAYS - 1, -1, -1):
            day_start = (now // 86400 - offset) * 86400
            day_end = day_start + 86400
            total = conn.execute(
                "SELECT COUNT(*) FROM checks WHERE target = ? AND ts >= ? AND ts < ?",
                (target["id"], day_start, day_end),
            ).fetchone()[0]
            ok_count = conn.execute(
                "SELECT COUNT(*) FROM checks WHERE target = ? AND ts >= ? AND ts < ? AND ok = 1",
                (target["id"], day_start, day_end),
            ).fetchone()[0]
            day_label = time.strftime("%Y-%m-%d", time.gmtime(day_start))
            history.append(
                {
                    "date": day_label,
                    "ok": round(ok_count / total, 4) if total else None,
                }
            )

        first = conn.execute("SELECT MIN(ts) FROM checks WHERE target = ?", (target["id"],)).fetchone()[0]
        targets.append(
            {
                "id": target["id"],
                "name": target["name"],
                "subtitle": target["subtitle"],
                "url": target["url"],
                "online": online,
                "code": code,
                "latencyMs": latency,
                "lastCheck": row[0] if row else None,
                "monitorSince": first,
                "uptime": uptime,
                "history": history,
            }
        )

    return {"updatedAt": now, "historyDays": HISTORY_DAYS, "targets": targets}


def main():
    conn = connect()
    now = int(time.time())
    for target in TARGETS:
        ok, code, latency = check(target["url"])
        conn.execute(
            "INSERT INTO checks(ts, target, ok, code, latency) VALUES(?,?,?,?,?)",
            (now, target["id"], 1 if ok else 0, code, latency),
        )
    conn.execute("DELETE FROM checks WHERE ts < ?", (now - RETENTION_DAYS * 86400,))
    conn.commit()
    snapshot = build_snapshot(conn)
    with open(JSON_TMP, "w", encoding="utf-8") as handle:
        json.dump(snapshot, handle, ensure_ascii=False)
    os.replace(JSON_TMP, JSON_PATH)
    try:
        os.chmod(JSON_PATH, 0o644)
    except OSError:
        pass
    conn.close()


if __name__ == "__main__":
    main()
