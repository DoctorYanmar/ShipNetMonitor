"""Quality Score — composite 0-100 internet quality metric.

Combines ping, jitter, packet_loss, HTTP, DNS, and download into a single
score that reflects real-world usability.  A ship can have working HTTP
(6 778 ms) and DNS (987 ms) but zero ping — the user can still browse
YouTube, so the status must NOT be "OFFLINE".
"""

from __future__ import annotations

# ── Status tiers ──────────────────────────────────────────────────

STATUS_TIERS: list[tuple[int, str, str]] = [
    # (min_score, status_key, display_label)
    (80, "excellent", "EXCELLENT"),
    (55, "good", "GOOD"),
    (30, "usable", "USABLE"),
    (10, "limited", "LIMITED"),
    (1, "minimal", "MINIMAL"),
    (0, "offline", "OFFLINE"),
]


def classify_status(score: float) -> str:
    """Return status key for a quality score (0-100)."""
    for min_score, key, _label in STATUS_TIERS:
        if score >= min_score:
            return key
    return "offline"


def status_label(key: str) -> str:
    """Return display label for a status key."""
    for _, k, label in STATUS_TIERS:
        if k == key:
            return label
    return "OFFLINE"


# ── Sub-score helpers ─────────────────────────────────────────────

def _lower_is_better(value: float | None, good: float, normal: float) -> float:
    """Score 0–100 for a metric where lower values are better (ping, dns…).

    Returns 0 only when *value* is None (test failed completely).
    If a value was returned at all, minimum score is 3 — proving the
    service is reachable.
    """
    if value is None:
        return 0.0
    if good <= 0 and normal <= 0:
        return 50.0

    if value <= good:
        return 100.0
    if value <= normal:
        # linear 100→50 between good and normal
        return 100.0 - 50.0 * (value - good) / max(normal - good, 1)
    # Beyond normal: 50→3, tapering off at 4× normal
    beyond = normal * 4
    if value >= beyond:
        return 3.0
    return 50.0 - 47.0 * (value - normal) / max(beyond - normal, 1)


def _higher_is_better(value: float | None, good: float, normal: float) -> float:
    """Score 0–100 for a metric where higher values are better (download)."""
    if value is None:
        return 0.0
    if good <= 0:
        return 50.0

    if value >= good:
        return 100.0
    if value >= normal:
        return 50.0 + 50.0 * (value - normal) / max(good - normal, 1)
    # Below normal: 50→3
    if value <= 0:
        return 3.0
    return max(3.0, 50.0 * value / max(normal, 0.01))


def _loss_score(value: float | None, good: float, normal: float) -> float:
    """Score for packet loss (lower is better, 0% is perfect)."""
    if value is None:
        return 0.0
    if value <= good:
        return 100.0
    if value <= normal:
        return 100.0 - 50.0 * (value - good) / max(normal - good, 0.1)
    if value >= 100.0:
        return 0.0  # total loss
    return max(0.0, 50.0 - 50.0 * (value - normal) / max(100.0 - normal, 0.1))


# ── Main computation ──────────────────────────────────────────────

# Weights for normal mode (all metrics available)
_W_PING = 0.25
_W_JITTER = 0.05
_W_LOSS = 0.15
_W_HTTP = 0.25
_W_DNS = 0.15
_W_DL = 0.15


def compute_quality_score(
    ping_ms: float | None,
    jitter_ms: float | None,
    packet_loss: float | None,
    http_ms: float | None,
    dns_ms: float | None,
    download_mbps: float | None,
    thresholds: dict[str, float],
) -> tuple[float, str]:
    """Compute quality score (0-100) and status key.

    *thresholds* must contain keys like ``ping_good_ms``, ``ping_normal_ms``,
    ``http_good_ms``, ``http_normal_ms``, ``dns_good_ms``, ``dns_normal_ms``,
    ``jitter_good_ms``, ``jitter_normal_ms``, ``packet_loss_good_pct``,
    ``packet_loss_normal_pct``, ``download_good_mbps``, ``download_normal_mbps``.

    Returns (score, status_key).
    """
    th = thresholds

    s_ping = _lower_is_better(ping_ms, th.get("ping_good_ms", 800), th.get("ping_normal_ms", 1250))
    s_jitter = _lower_is_better(jitter_ms, th.get("jitter_good_ms", 100), th.get("jitter_normal_ms", 300))
    s_loss = _loss_score(packet_loss, th.get("packet_loss_good_pct", 0), th.get("packet_loss_normal_pct", 3))
    s_http = _lower_is_better(http_ms, th.get("http_good_ms", 2000), th.get("http_normal_ms", 5000))
    s_dns = _lower_is_better(dns_ms, th.get("dns_good_ms", 500), th.get("dns_normal_ms", 1500))
    s_dl = _higher_is_better(download_mbps, th.get("download_good_mbps", 2), th.get("download_normal_mbps", 0.3))

    ping_failed = ping_ms is None
    http_works = http_ms is not None
    dns_works = dns_ms is not None

    # ── Ping-failed mode ──────────────────────────────────────────
    # Ping failure doesn't mean "offline" if HTTP or DNS respond.
    if ping_failed:
        if not http_works and not dns_works:
            # Truly nothing works
            score = 0.0
        elif http_works and dns_works:
            # Both HTTP and DNS respond — internet clearly works
            combined = s_http * 0.55 + s_dns * 0.35 + s_dl * 0.10
            score = max(10.0, combined - 15.0)
        elif http_works:
            score = max(8.0, s_http - 20.0)
        else:
            # Only DNS
            score = max(5.0, s_dns - 25.0)
    else:
        # ── Normal mode — weighted average ────────────────────────
        score = (
            s_ping * _W_PING
            + s_jitter * _W_JITTER
            + s_loss * _W_LOSS
            + s_http * _W_HTTP
            + s_dns * _W_DNS
            + s_dl * _W_DL
        )

    score = round(min(100.0, max(0.0, score)), 1)
    return score, classify_status(score)
