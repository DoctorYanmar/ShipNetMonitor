"""Background monitoring workers — ping, HTTP, DNS, speedtest."""

import logging
import platform
import queue
import re
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass

log = logging.getLogger("shipnet.monitor")

# On Windows, hide subprocess console windows
_IS_WINDOWS = platform.system().lower() == "windows"
_SUBPROCESS_FLAGS: int = 0
if _IS_WINDOWS:
    _SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW  # 0x08000000


@dataclass
class PingResult:
    test_type: str = "ping"
    host: str = ""
    ping_ms: float | None = None
    jitter_ms: float | None = None
    packet_loss: float | None = None
    status: str = "offline"
    error: str = ""


@dataclass
class HttpResult:
    test_type: str = "http"
    url: str = ""
    http_ms: float | None = None
    status: str = "offline"
    error: str = ""


@dataclass
class DnsResult:
    test_type: str = "dns"
    host: str = ""
    dns_ms: float | None = None
    status: str = "offline"
    error: str = ""


@dataclass
class SpeedResult:
    test_type: str = "speedtest"
    download_mbps: float | None = None
    upload_mbps: float | None = None
    ping_ms: float | None = None
    status: str = "offline"
    error: str = ""


# ======================================================================
# Ping Worker
# ======================================================================

def _parse_ping_windows(output: str) -> tuple[float | None, float | None, float | None]:
    """Parse Windows ping output. Returns (avg_ms, jitter_ms, loss_pct)."""
    avg_ms = None
    jitter_ms = None
    loss_pct = None

    # Packet loss: "(X% loss)" or "(X% потерь)"
    m = re.search(r'\((\d+)%\s', output)
    if m:
        loss_pct = float(m.group(1))

    # Individual RTTs for jitter: "time=Xms" or "время=Xмс" or "time<1ms"
    rtts = re.findall(r'(?:time|время)[=<](\d+)\s*(?:ms|мс)', output, re.IGNORECASE)
    if rtts:
        rtt_vals = [float(x) for x in rtts]
        avg_ms = sum(rtt_vals) / len(rtt_vals)
        if len(rtt_vals) >= 2:
            jitter_ms = max(rtt_vals) - min(rtt_vals)
        else:
            jitter_ms = 0.0

    # Fallback: "Average = Xms"
    if avg_ms is None:
        m = re.search(r'(?:Average|Среднее)\s*=\s*(\d+)\s*(?:ms|мс)', output, re.IGNORECASE)
        if m:
            avg_ms = float(m.group(1))

    return avg_ms, jitter_ms, loss_pct


def _parse_ping_unix(output: str) -> tuple[float | None, float | None, float | None]:
    """Parse Linux/macOS ping output. Returns (avg_ms, jitter_ms, loss_pct)."""
    avg_ms = None
    jitter_ms = None
    loss_pct = None

    # Packet loss
    m = re.search(r'(\d+(?:\.\d+)?)%\s*packet\s*loss', output)
    if m:
        loss_pct = float(m.group(1))

    # rtt min/avg/max/mdev
    m = re.search(
        r'(?:rtt|round-trip)\s+min/avg/max/(?:mdev|stddev)\s*=\s*'
        r'([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+)',
        output,
    )
    if m:
        min_rtt = float(m.group(1))
        avg_ms = float(m.group(2))
        max_rtt = float(m.group(3))
        jitter_ms = max_rtt - min_rtt

    return avg_ms, jitter_ms, loss_pct


def ping_host(host: str, count: int = 5, timeout: int = 15) -> PingResult:
    """Run system ping and parse results."""
    result = PingResult(host=host)
    cmd = (
        ["ping", "-n", str(count), host]
        if _IS_WINDOWS
        else ["ping", "-c", str(count), host]
    )
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=_SUBPROCESS_FLAGS,
        )
        output = proc.stdout + proc.stderr

        if _IS_WINDOWS:
            avg, jitter, loss = _parse_ping_windows(output)
        else:
            avg, jitter, loss = _parse_ping_unix(output)

        result.ping_ms = avg
        result.jitter_ms = jitter
        result.packet_loss = loss if loss is not None else (100.0 if avg is None else 0.0)

        if result.ping_ms is not None:
            result.status = "ok"
        else:
            result.status = "offline"

    except subprocess.TimeoutExpired:
        result.status = "offline"
        result.packet_loss = 100.0
        result.error = "timeout"
    except Exception as exc:
        result.status = "offline"
        result.error = str(exc)

    log.info(
        "PING %s  avg=%.0f ms  jitter=%s  loss=%s%%  [%s]",
        host,
        result.ping_ms or 0,
        f"{result.jitter_ms:.0f}" if result.jitter_ms is not None else "N/A",
        f"{result.packet_loss:.1f}" if result.packet_loss is not None else "N/A",
        result.status,
    )
    return result


# ======================================================================
# HTTP HEAD Worker
# ======================================================================

def http_check(url: str, timeout: int = 10) -> HttpResult:
    """Perform HTTP HEAD request and measure latency."""
    result = HttpResult(url=url)
    try:
        import requests

        start = time.monotonic()
        resp = requests.head(url, timeout=timeout, allow_redirects=True)
        elapsed = (time.monotonic() - start) * 1000
        result.http_ms = round(elapsed, 1)
        result.status = "ok" if resp.status_code < 400 else "degraded"
    except Exception as exc:
        result.status = "offline"
        result.error = str(exc)
    log.info("HTTP  %s  %.0f ms  [%s]", url, result.http_ms or 0, result.status)
    return result


# ======================================================================
# DNS Worker
# ======================================================================

def dns_resolve(host: str, timeout: int = 10) -> DnsResult:
    """Resolve a hostname and measure time."""
    result = DnsResult(host=host)
    old_timeout = socket.getdefaulttimeout()
    try:
        socket.setdefaulttimeout(timeout)
        start = time.monotonic()
        socket.getaddrinfo(host, 80)
        elapsed = (time.monotonic() - start) * 1000
        result.dns_ms = round(elapsed, 1)
        result.status = "ok"
    except Exception as exc:
        result.status = "offline"
        result.error = str(exc)
    finally:
        socket.setdefaulttimeout(old_timeout)
    log.info("DNS   %s  %.0f ms  [%s]", host, result.dns_ms or 0, result.status)
    return result


# ======================================================================
# Speedtest Worker
# ======================================================================

def run_speedtest(timeout: int = 120) -> SpeedResult:
    """Run speedtest-cli and return results.

    When launched via pythonw (no console), sys.stdout/stderr are None.
    The speedtest library writes to these streams internally, so we
    redirect them to devnull for the duration of the test.
    """
    result = SpeedResult()
    log.info("SPEED starting speedtest...")

    # Guard against None stdout/stderr (pythonw on Windows)
    import io
    import os

    saved_stdout = sys.stdout
    saved_stderr = sys.stderr
    devnull = None
    try:
        if sys.stdout is None or sys.stderr is None:
            devnull = open(os.devnull, "w")
            if sys.stdout is None:
                sys.stdout = devnull
            if sys.stderr is None:
                sys.stderr = devnull

        import speedtest as st_module

        log.info("SPEED finding best server...")
        s = st_module.Speedtest()
        s.get_best_server()
        server = s.best.get("host", "unknown") if hasattr(s, "best") else "unknown"
        log.info("SPEED server: %s — testing download...", server)
        s.download()
        log.info("SPEED testing upload...")
        s.upload()
        res = s.results.dict()
        result.download_mbps = round(res.get("download", 0) / 1_000_000, 2)
        result.upload_mbps = round(res.get("upload", 0) / 1_000_000, 2)
        result.ping_ms = res.get("ping")
        result.status = "ok"
        log.info(
            "SPEED done!  DL=%.2f Mbps  UL=%.2f Mbps  ping=%.0f ms",
            result.download_mbps, result.upload_mbps, result.ping_ms or 0,
        )
    except Exception as exc:
        result.status = "offline"
        result.error = str(exc)
        log.error("SPEED failed: %s", exc)
    finally:
        sys.stdout = saved_stdout
        sys.stderr = saved_stderr
        if devnull is not None:
            devnull.close()
    return result


# ======================================================================
# Monitor Controller
# ======================================================================

class MonitorController:
    """Manages background worker threads and a result queue."""

    def __init__(self, config, result_queue: queue.Queue | None = None):
        self.config = config
        self.queue: queue.Queue = result_queue or queue.Queue()
        self._running = False
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        self._running = True
        workers = [
            ("ping_loop", self._ping_loop),
            ("http_loop", self._http_loop),
            ("dns_loop", self._dns_loop),
            ("speed_loop", self._speed_loop),
        ]
        for name, target in workers:
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self._running = False

    def trigger_speedtest(self) -> None:
        t = threading.Thread(target=self._do_speedtest, daemon=True)
        t.start()

    # -- loops --

    def _ping_loop(self) -> None:
        while self._running:
            hosts = self.config.ping_hosts
            for host in hosts:
                if not self._running:
                    return
                res = ping_host(host)
                self.queue.put(res)
            self._sleep(self.config.ping_interval)

    def _http_loop(self) -> None:
        while self._running:
            url = self.config.http_check_url
            res = http_check(url)
            self.queue.put(res)
            self._sleep(self.config.http_interval)

    def _dns_loop(self) -> None:
        while self._running:
            host = self.config.dns_resolve_host
            res = dns_resolve(host)
            self.queue.put(res)
            self._sleep(self.config.dns_interval)

    def _speed_loop(self) -> None:
        while self._running:
            interval = self.config.speedtest_interval
            if interval <= 0:
                self._sleep(60)
                continue
            self._do_speedtest()
            self._sleep(interval * 60)

    def _do_speedtest(self) -> None:
        res = run_speedtest()
        self.queue.put(res)

    def _sleep(self, seconds: int) -> None:
        end = time.monotonic() + seconds
        while self._running and time.monotonic() < end:
            time.sleep(0.5)
