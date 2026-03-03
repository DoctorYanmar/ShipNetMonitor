"""Configuration manager — INI parser with defaults and live reload."""

import configparser
import os
import threading

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(BASE_DIR, "config.ini")

DEFAULTS = {
    "general": {
        "vessel_name": "MV Example",
        "voyage": "Unknown",
        "timezone": "UTC",
        "connection_type": "vsat",
    },
    "targets": {
        "ping_hosts": "8.8.8.8, 1.1.1.1, 208.67.222.222",
        "http_check": "https://www.google.com",
        "dns_resolve": "google.com",
    },
    "intervals": {
        "ping_interval_sec": "30",
        "http_interval_sec": "120",
        "dns_interval_sec": "300",
        "speedtest_interval_min": "120",
    },
    "thresholds_vsat": {
        "ping_good_ms": "800",
        "ping_normal_ms": "1250",
        "jitter_good_ms": "100",
        "jitter_normal_ms": "300",
        "packet_loss_good_pct": "0.0",
        "packet_loss_normal_pct": "3.0",
        "download_good_mbps": "2.0",
        "download_normal_mbps": "0.3",
        "dns_good_ms": "500",
        "dns_normal_ms": "1500",
        "http_good_ms": "2000",
        "http_normal_ms": "5000",
    },
    "thresholds_starlink": {
        "ping_good_ms": "50",
        "ping_normal_ms": "150",
        "jitter_good_ms": "20",
        "jitter_normal_ms": "50",
        "packet_loss_good_pct": "0.0",
        "packet_loss_normal_pct": "1.0",
        "download_good_mbps": "50.0",
        "download_normal_mbps": "10.0",
        "dns_good_ms": "100",
        "dns_normal_ms": "300",
        "http_good_ms": "500",
        "http_normal_ms": "1500",
    },
    "thresholds_unknown": {
        "ping_good_ms": "200",
        "ping_normal_ms": "600",
        "jitter_good_ms": "50",
        "jitter_normal_ms": "150",
        "packet_loss_good_pct": "0.0",
        "packet_loss_normal_pct": "2.0",
        "download_good_mbps": "10.0",
        "download_normal_mbps": "2.0",
        "dns_good_ms": "200",
        "dns_normal_ms": "800",
        "http_good_ms": "1000",
        "http_normal_ms": "3000",
    },
    "display": {
        "default_mode": "compact",
        "chart_window_hours": "4",
        "theme": "dark",
        "always_on_top": "true",
        "window_opacity": "0.95",
        "compact_width": "360",
        "compact_height": "110",
        "show_trend_line": "false",
    },
}


class AppConfig:
    """Thread-safe configuration manager with INI file backend."""

    def __init__(self, path: str | None = None):
        self._path = path or CONFIG_PATH
        self._lock = threading.Lock()
        self._parser = configparser.ConfigParser()
        self._load_defaults()
        self._load_file()

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def _load_defaults(self) -> None:
        for section, values in DEFAULTS.items():
            self._parser.setdefault(section, {})
            for key, val in values.items():
                self._parser[section].setdefault(key, val)

    def _load_file(self) -> None:
        if os.path.exists(self._path):
            try:
                self._parser.read(self._path, encoding="utf-8")
            except configparser.Error:
                pass  # keep defaults on corrupt file

    def reload(self) -> None:
        with self._lock:
            self._parser = configparser.ConfigParser()
            self._load_defaults()
            self._load_file()

    # ------------------------------------------------------------------
    # Getters (thread-safe reads)
    # ------------------------------------------------------------------

    def get(self, section: str, key: str, fallback: str = "") -> str:
        with self._lock:
            return self._parser.get(section, key, fallback=fallback)

    def getint(self, section: str, key: str, fallback: int = 0) -> int:
        with self._lock:
            return self._parser.getint(section, key, fallback=fallback)

    def getfloat(self, section: str, key: str, fallback: float = 0.0) -> float:
        with self._lock:
            return self._parser.getfloat(section, key, fallback=fallback)

    def getboolean(self, section: str, key: str, fallback: bool = False) -> bool:
        with self._lock:
            return self._parser.getboolean(section, key, fallback=fallback)

    # ------------------------------------------------------------------
    # Convenience properties
    # ------------------------------------------------------------------

    @property
    def vessel_name(self) -> str:
        return self.get("general", "vessel_name")

    @property
    def voyage(self) -> str:
        return self.get("general", "voyage")

    @property
    def timezone_str(self) -> str:
        return self.get("general", "timezone", "UTC")

    @property
    def connection_type(self) -> str:
        return self.get("general", "connection_type", "vsat").lower()

    @property
    def ping_hosts(self) -> list[str]:
        raw = self.get("targets", "ping_hosts")
        return [h.strip() for h in raw.split(",") if h.strip()]

    @property
    def http_check_url(self) -> str:
        return self.get("targets", "http_check")

    @property
    def dns_resolve_host(self) -> str:
        return self.get("targets", "dns_resolve")

    @property
    def ping_interval(self) -> int:
        return self.getint("intervals", "ping_interval_sec", 30)

    @property
    def http_interval(self) -> int:
        return self.getint("intervals", "http_interval_sec", 120)

    @property
    def dns_interval(self) -> int:
        return self.getint("intervals", "dns_interval_sec", 300)

    @property
    def speedtest_interval(self) -> int:
        return self.getint("intervals", "speedtest_interval_min", 120)

    @property
    def theme(self) -> str:
        return self.get("display", "theme", "dark")

    @property
    def always_on_top(self) -> bool:
        return self.getboolean("display", "always_on_top", True)

    @property
    def window_opacity(self) -> float:
        return self.getfloat("display", "window_opacity", 0.95)

    @property
    def compact_width(self) -> int:
        return self.getint("display", "compact_width", 360)

    @property
    def compact_height(self) -> int:
        return self.getint("display", "compact_height", 110)

    @property
    def chart_window_hours(self) -> int:
        return self.getint("display", "chart_window_hours", 4)

    @property
    def default_mode(self) -> str:
        return self.get("display", "default_mode", "compact")

    # ------------------------------------------------------------------
    # Thresholds for the active connection type
    # ------------------------------------------------------------------

    @property
    def show_trend_line(self) -> bool:
        return self.getboolean("display", "show_trend_line", False)

    def _threshold_section(self) -> str:
        ct = self.connection_type
        section = f"thresholds_{ct}"
        # Fall back to vsat if section doesn't exist
        with self._lock:
            if self._parser.has_section(section):
                return section
        return "thresholds_vsat"

    def threshold(self, key: str) -> float:
        return self.getfloat(self._threshold_section(), key, 0.0)

    @property
    def thresholds(self) -> dict[str, float]:
        sect = self._threshold_section()
        with self._lock:
            return {k: float(v) for k, v in self._parser.items(sect)}

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------

    def set(self, section: str, key: str, value: str) -> None:
        with self._lock:
            if not self._parser.has_section(section):
                self._parser.add_section(section)
            self._parser.set(section, key, value)

    def save(self) -> None:
        with self._lock:
            with open(self._path, "w", encoding="utf-8") as fh:
                self._parser.write(fh)

    def write_default_ini(self) -> None:
        if not os.path.exists(self._path):
            self.save()

    # ------------------------------------------------------------------
    # Status helpers
    # ------------------------------------------------------------------

    def classify_ping(self, ms: float | None) -> str:
        if ms is None:
            return "offline"
        good = self.threshold("ping_good_ms")
        normal = self.threshold("ping_normal_ms")
        if ms < good:
            return "good"
        if ms <= normal:
            return "normal"
        return "degraded"

    def classify_jitter(self, ms: float | None) -> str:
        if ms is None:
            return "offline"
        good = self.threshold("jitter_good_ms")
        normal = self.threshold("jitter_normal_ms")
        if ms < good:
            return "good"
        if ms <= normal:
            return "normal"
        return "degraded"

    def classify_packet_loss(self, pct: float | None) -> str:
        if pct is None:
            return "offline"
        good = self.threshold("packet_loss_good_pct")
        normal = self.threshold("packet_loss_normal_pct")
        if pct <= good:
            return "good"
        if pct <= normal:
            return "normal"
        return "degraded"

    def classify_download(self, mbps: float | None) -> str:
        if mbps is None:
            return "offline"
        good = self.threshold("download_good_mbps")
        normal = self.threshold("download_normal_mbps")
        if mbps >= good:
            return "good"
        if mbps >= normal:
            return "normal"
        return "degraded"

    def classify_http(self, ms: float | None) -> str:
        if ms is None:
            return "offline"
        good = self.threshold("http_good_ms")
        normal = self.threshold("http_normal_ms")
        if ms < good:
            return "good"
        if ms <= normal:
            return "normal"
        return "degraded"

    def classify_dns(self, ms: float | None) -> str:
        if ms is None:
            return "offline"
        good = self.threshold("dns_good_ms")
        normal = self.threshold("dns_normal_ms")
        if ms < good:
            return "good"
        if ms <= normal:
            return "normal"
        return "degraded"

    def classify_overall(self, ping_ms, jitter_ms, loss_pct) -> str:
        statuses = [
            self.classify_ping(ping_ms),
            self.classify_jitter(jitter_ms),
            self.classify_packet_loss(loss_pct),
        ]
        if "offline" in statuses:
            return "offline"
        if "degraded" in statuses:
            return "degraded"
        if "normal" in statuses:
            return "normal"
        return "good"
