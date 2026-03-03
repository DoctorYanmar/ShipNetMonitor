"""SQLite storage — CRUD operations and aggregating queries."""

import os
import sqlite3
import threading
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "data", "shipnet.db")

CREATE_TABLE = """\
CREATE TABLE IF NOT EXISTS measurements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    test_type TEXT NOT NULL,
    ping_ms REAL,
    jitter_ms REAL,
    packet_loss REAL,
    download_mbps REAL,
    upload_mbps REAL,
    dns_ms REAL,
    http_ms REAL,
    status TEXT,
    quality_score REAL
);
"""

CREATE_INDEX = """\
CREATE INDEX IF NOT EXISTS idx_measurements_ts
ON measurements (timestamp);
"""


class Database:
    """Thread-safe SQLite wrapper (one connection per thread)."""

    def __init__(self, path: str | None = None):
        self._path = path or DB_PATH
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        self._local = threading.local()
        self._init_schema()

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self._path, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn = conn
        return conn

    def _init_schema(self) -> None:
        conn = self._conn()
        conn.execute(CREATE_TABLE)
        conn.execute(CREATE_INDEX)
        # Migration: add quality_score column if missing (older databases)
        try:
            conn.execute("ALTER TABLE measurements ADD COLUMN quality_score REAL")
        except sqlite3.OperationalError:
            pass  # column already exists
        conn.commit()

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn:
            conn.close()
            self._local.conn = None

    # ------------------------------------------------------------------
    # Insert
    # ------------------------------------------------------------------

    def insert(
        self,
        test_type: str,
        *,
        ping_ms: float | None = None,
        jitter_ms: float | None = None,
        packet_loss: float | None = None,
        download_mbps: float | None = None,
        upload_mbps: float | None = None,
        dns_ms: float | None = None,
        http_ms: float | None = None,
        status: str | None = None,
        quality_score: float | None = None,
    ) -> int:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        conn = self._conn()
        cur = conn.execute(
            """\
            INSERT INTO measurements
                (timestamp, test_type, ping_ms, jitter_ms, packet_loss,
                 download_mbps, upload_mbps, dns_ms, http_ms, status,
                 quality_score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ts,
                test_type,
                ping_ms,
                jitter_ms,
                packet_loss,
                download_mbps,
                upload_mbps,
                dns_ms,
                http_ms,
                status,
                quality_score,
            ),
        )
        conn.commit()
        return cur.lastrowid  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def last_measurement(self, test_type: str | None = None) -> dict | None:
        conn = self._conn()
        if test_type:
            row = conn.execute(
                "SELECT * FROM measurements WHERE test_type=? ORDER BY id DESC LIMIT 1",
                (test_type,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM measurements ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return dict(row) if row else None

    def recent(
        self, test_type: str | None = None, hours: int = 4, limit: int = 5000
    ) -> list[dict]:
        conn = self._conn()
        from datetime import timedelta

        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
        if test_type:
            rows = conn.execute(
                "SELECT * FROM measurements WHERE test_type=? AND timestamp>=? ORDER BY timestamp LIMIT ?",
                (test_type, since, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM measurements WHERE timestamp>=? ORDER BY timestamp LIMIT ?",
                (since, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def all_data(self, test_type: str | None = None) -> list[dict]:
        conn = self._conn()
        if test_type:
            rows = conn.execute(
                "SELECT * FROM measurements WHERE test_type=? ORDER BY timestamp",
                (test_type,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM measurements ORDER BY timestamp"
            ).fetchall()
        return [dict(r) for r in rows]

    def recent_quality_scores(self, n: int = 30) -> list[float]:
        """Return the last *n* quality scores (for sparkline)."""
        conn = self._conn()
        rows = conn.execute(
            """\
            SELECT quality_score FROM measurements
            WHERE quality_score IS NOT NULL
            ORDER BY id DESC LIMIT ?
            """,
            (n,),
        ).fetchall()
        return [r["quality_score"] for r in reversed(rows)]

    def recent_with_quality(self, hours: int = 4, limit: int = 5000) -> list[dict]:
        """Return recent rows that have a quality_score value."""
        conn = self._conn()
        from datetime import timedelta

        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
        rows = conn.execute(
            """\
            SELECT * FROM measurements
            WHERE quality_score IS NOT NULL AND timestamp>=?
            ORDER BY timestamp LIMIT ?
            """,
            (since, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def all_quality_data(self) -> list[dict]:
        """Return all rows with a quality_score value (for 'All voyage')."""
        conn = self._conn()
        rows = conn.execute(
            "SELECT * FROM measurements WHERE quality_score IS NOT NULL ORDER BY timestamp"
        ).fetchall()
        return [dict(r) for r in rows]

    def hourly_averages(self, metric: str = "ping_ms") -> list[dict]:
        conn = self._conn()
        rows = conn.execute(
            f"""\
            SELECT
                strftime('%Y-%m-%d %H:00', timestamp) AS hour,
                AVG({metric}) AS avg_val,
                MIN({metric}) AS min_val,
                MAX({metric}) AS max_val,
                COUNT(*) AS cnt
            FROM measurements
            WHERE {metric} IS NOT NULL
            GROUP BY hour
            ORDER BY hour
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def voyage_period(self) -> tuple[str | None, str | None]:
        conn = self._conn()
        row = conn.execute(
            "SELECT MIN(timestamp) AS start, MAX(timestamp) AS end FROM measurements"
        ).fetchone()
        if row:
            return row["start"], row["end"]
        return None, None

    def summary_stats(self) -> dict:
        conn = self._conn()
        row = conn.execute(
            """\
            SELECT
                AVG(ping_ms) AS avg_ping,
                MIN(ping_ms) AS min_ping,
                MAX(ping_ms) AS max_ping,
                AVG(jitter_ms) AS avg_jitter,
                AVG(packet_loss) AS avg_loss,
                AVG(download_mbps) AS avg_download,
                AVG(upload_mbps) AS avg_upload,
                AVG(quality_score) AS avg_quality,
                COUNT(*) AS total_records
            FROM measurements
            """
        ).fetchone()
        return dict(row) if row else {}

    def best_hours(self, top_n: int = 5) -> list[dict]:
        conn = self._conn()
        rows = conn.execute(
            """\
            SELECT
                strftime('%H:00', timestamp) AS utc_hour,
                AVG(ping_ms) AS avg_ping,
                AVG(download_mbps) AS avg_download,
                AVG(quality_score) AS avg_quality,
                COUNT(*) AS samples
            FROM measurements
            WHERE quality_score IS NOT NULL
            GROUP BY utc_hour
            HAVING samples >= 3
            ORDER BY avg_quality DESC
            LIMIT ?
            """,
            (top_n,),
        ).fetchall()
        return [dict(r) for r in rows]

    def degradation_events(self, loss_threshold: float = 3.0) -> list[dict]:
        conn = self._conn()
        rows = conn.execute(
            """\
            SELECT timestamp, ping_ms, packet_loss, quality_score, status
            FROM measurements
            WHERE status IN ('degraded', 'offline', 'limited', 'minimal')
               OR packet_loss > ?
            ORDER BY timestamp
            """,
            (loss_threshold,),
        ).fetchall()
        return [dict(r) for r in rows]

    def export_csv(self, filepath: str) -> int:
        rows = self.all_data()
        if not rows:
            return 0
        import csv

        keys = rows[0].keys()
        with open(filepath, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=keys)
            writer.writeheader()
            writer.writerows(rows)
        return len(rows)

    def recent_pings(self, n: int = 30) -> list[float]:
        conn = self._conn()
        rows = conn.execute(
            """\
            SELECT ping_ms FROM measurements
            WHERE test_type='ping' AND ping_ms IS NOT NULL
            ORDER BY id DESC LIMIT ?
            """,
            (n,),
        ).fetchall()
        return [r["ping_ms"] for r in reversed(rows)]
