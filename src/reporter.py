"""Voyage report generator."""

from __future__ import annotations

from datetime import datetime, timezone

from src.tz_util import display_now, tz_label


class Reporter:
    """Generates text reports from database statistics."""

    def __init__(self, db, config):
        self.db = db
        self.config = config

    def generate(self) -> str:
        lines: list[str] = []
        vessel = self.config.vessel_name
        voyage = self.config.voyage
        conn_type = self.config.connection_type.upper()
        tz_str = self.config.timezone_str
        tz_lbl = tz_label(tz_str)

        period_start, period_end = self.db.voyage_period()
        stats = self.db.summary_stats()
        best = self.db.best_hours(top_n=5)
        events = self.db.degradation_events()

        lines.append("=" * 50)
        lines.append("  ShipNetMonitor — Voyage Report")
        lines.append("=" * 50)
        lines.append(f"Vessel:     {vessel}")
        lines.append(f"Voyage:     {voyage}")
        lines.append(f"Connection: {conn_type}")
        if period_start and period_end:
            lines.append(f"Period:     {period_start}  →  {period_end}")
        lines.append("")

        # Summary statistics
        lines.append("--- Summary Statistics ---")
        avg_ping = stats.get("avg_ping")
        min_ping = stats.get("min_ping")
        max_ping = stats.get("max_ping")
        avg_jitter = stats.get("avg_jitter")
        avg_loss = stats.get("avg_loss")
        avg_dl = stats.get("avg_download")
        avg_ul = stats.get("avg_upload")
        avg_quality = stats.get("avg_quality")
        total = stats.get("total_records", 0)

        if avg_quality is not None:
            lines.append(f"  Avg quality:      {avg_quality:.0f}/100")
        if avg_ping is not None:
            lines.append(f"  Avg ping:         {avg_ping:,.0f} ms")
        if min_ping is not None:
            lines.append(f"  Best ping:        {min_ping:,.0f} ms")
        if max_ping is not None:
            lines.append(f"  Worst ping:       {max_ping:,.0f} ms")
        if avg_jitter is not None:
            lines.append(f"  Avg jitter:       {avg_jitter:,.0f} ms")
        if avg_dl is not None:
            lines.append(f"  Avg download:     {avg_dl:.1f} Mbps")
        if avg_ul is not None:
            lines.append(f"  Avg upload:       {avg_ul:.1f} Mbps")
        if avg_loss is not None:
            lines.append(f"  Pkt loss avg:     {avg_loss:.1f}%")
        lines.append(f"  Total records:    {total}")
        lines.append("")

        # Best hours (ranked by quality score)
        if best:
            lines.append(f"--- Best Times to Use Internet ({tz_lbl}) ---")
            for i, h in enumerate(best, 1):
                q_str = f"Q:{h['avg_quality']:.0f}" if h.get("avg_quality") else ""
                ping_str = f"{h['avg_ping']:,.0f} ms" if h.get("avg_ping") else "N/A"
                dl_str = f"{h['avg_download']:.1f} Mbps" if h.get("avg_download") else ""
                stars = self._stars(h.get("avg_quality"))
                lines.append(
                    f"  #{i}  {h['utc_hour']}  {q_str}  avg {ping_str}  {dl_str}  {stars}"
                )
            lines.append("")

        # Degradation events
        if events:
            lines.append("--- Degradation Events ---")
            for ev in events[:20]:
                ts = ev.get("timestamp", "")
                loss = ev.get("packet_loss")
                q = ev.get("quality_score")
                st = ev.get("status", "")
                detail = ""
                if st == "offline":
                    detail = "Offline (no connectivity)"
                elif loss is not None and loss > 0:
                    detail = f"Packet Loss {loss:.1f}%"
                if q is not None:
                    detail += f"  Q:{q:.0f}"
                lines.append(f"  {ts}  {detail}")
            if len(events) > 20:
                lines.append(f"  ... and {len(events) - 20} more events")
            lines.append("")

        lines.append("=" * 50)
        now = display_now(tz_str)
        lines.append(f"Report generated: {now.strftime('%Y-%m-%d %H:%M')} {tz_lbl}")
        return "\n".join(lines)

    def save_txt(self, filepath: str) -> None:
        text = self.generate()
        with open(filepath, "w", encoding="utf-8") as fh:
            fh.write(text)

    @staticmethod
    def _stars(avg_quality: float | None) -> str:
        """Star rating based on quality score."""
        if avg_quality is None:
            return ""
        if avg_quality >= 80:
            return "***"
        if avg_quality >= 55:
            return "**"
        return "*"
