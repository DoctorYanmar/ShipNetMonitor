"""Full-size chart widget for the History tab using matplotlib."""

import customtkinter as ctk
import matplotlib

matplotlib.use("Agg")

import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from datetime import datetime, timezone, timedelta


DARK_BG = "#1a1a2e"
DARK_AXES = "#16213e"
DARK_TEXT = "#e0e0e0"
DARK_GRID = "#2a2a4e"

METRIC_COLORS = {
    "ping_ms": "#42a5f5",
    "jitter_ms": "#ab47bc",
    "download_mbps": "#66bb6a",
    "upload_mbps": "#ffa726",
    "packet_loss": "#ef5350",
    "dns_ms": "#26c6da",
    "http_ms": "#78909c",
    "quality_score": "#7c4dff",
}

METRIC_DISPLAY = {
    "quality_score": "Quality Score",
    "ping_ms": "Ping Ms",
    "jitter_ms": "Jitter Ms",
    "download_mbps": "Download Mbps",
    "upload_mbps": "Upload Mbps",
    "packet_loss": "Packet Loss",
    "dns_ms": "Dns Ms",
    "http_ms": "Http Ms",
}


class ChartWidget(ctk.CTkFrame):
    """Embeddable matplotlib chart for time series data with cursor support."""

    def __init__(self, master, dark: bool = True, **kwargs):
        super().__init__(master, **kwargs)
        self._dark = dark
        self._tz_offset_hours: float = 0.0  # display timezone offset

        self._fig = Figure(figsize=(9, 4), dpi=96)
        if dark:
            self._fig.patch.set_facecolor(DARK_BG)
        self._ax = self._fig.add_subplot(111)
        self._style_axes()

        # Must NOT be named self._canvas — CTkFrame uses that internally
        self._mpl_canvas = FigureCanvasTkAgg(self._fig, master=self)
        self._mpl_canvas.get_tk_widget().pack(fill="both", expand=True)

        # Cursor info label below the chart
        self._cursor_label = ctk.CTkLabel(
            self, text="", font=ctk.CTkFont(size=10),
            text_color=("gray40", "#aaa"), height=18, anchor="w",
        )
        self._cursor_label.pack(fill="x", padx=8)

        # Cursor artists (lazy-created on hover)
        self._cursor_vline = None
        self._cursor_hline = None
        self._cursor_dot = None
        self._cursor_annotation = None

        # Plot data for nearest-point lookup
        self._plot_timestamps: list[datetime] = []
        self._plot_values: list[float] = []
        self._plot_metric: str = ""

        # Connect mouse events
        self._mpl_canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        self._mpl_canvas.mpl_connect("axes_leave_event", self._on_mouse_leave)

    def set_tz_offset(self, hours: float) -> None:
        """Set display timezone offset (hours from UTC)."""
        self._tz_offset_hours = hours

    def _style_axes(self) -> None:
        ax = self._ax
        if self._dark:
            ax.set_facecolor(DARK_AXES)
            ax.tick_params(colors=DARK_TEXT, labelsize=8)
            ax.xaxis.label.set_color(DARK_TEXT)
            ax.yaxis.label.set_color(DARK_TEXT)
            ax.title.set_color(DARK_TEXT)
            for spine in ax.spines.values():
                spine.set_color(DARK_GRID)
            ax.grid(True, color=DARK_GRID, alpha=0.4, linewidth=0.5)
        else:
            ax.grid(True, alpha=0.3)

    def plot_timeseries(
        self,
        data: list[dict],
        metric: str = "ping_ms",
        thresholds: dict | None = None,
        title: str = "",
        show_trend: bool = False,
    ) -> None:
        self._clear_cursor()
        self._ax.clear()
        self._style_axes()
        self._plot_metric = metric

        if not data:
            self._ax.set_title(title or "No data", fontsize=11)
            self._plot_timestamps = []
            self._plot_values = []
            self._mpl_canvas.draw_idle()
            return

        timestamps = []
        values = []
        tz_delta = timedelta(hours=self._tz_offset_hours)
        for row in data:
            val = row.get(metric)
            if val is None:
                continue
            try:
                ts = datetime.fromisoformat(row["timestamp"])
                ts = ts + tz_delta  # shift to display timezone
            except (KeyError, ValueError):
                continue
            timestamps.append(ts)
            values.append(val)

        if not values:
            self._ax.set_title(title or "No data for metric", fontsize=11)
            self._plot_timestamps = []
            self._plot_values = []
            self._mpl_canvas.draw_idle()
            return

        # Store for cursor lookup
        self._plot_timestamps = timestamps
        self._plot_values = values

        color = METRIC_COLORS.get(metric, "#42a5f5")
        self._ax.plot(timestamps, values, color=color, linewidth=1.2, alpha=0.9)
        self._ax.fill_between(timestamps, values, alpha=0.08, color=color)

        # Trend line (linear regression)
        if show_trend and len(values) >= 3:
            try:
                x_num = np.array([ts.timestamp() for ts in timestamps])
                y_arr = np.array(values)
                coeffs = np.polyfit(x_num, y_arr, 1)
                trend_y = np.polyval(coeffs, x_num)
                self._ax.plot(
                    timestamps, trend_y,
                    color="#ff9800", linewidth=2, linestyle="-",
                    alpha=0.7, label="Trend",
                )
            except Exception:
                pass

        # Threshold lines
        if thresholds:
            good = thresholds.get("good")
            normal = thresholds.get("normal")
            good_label = thresholds.get("good_label", "Good")
            normal_label = thresholds.get("normal_label", "Normal")
            if good is not None:
                self._ax.axhline(
                    y=good, color="#00c853", linestyle="--", linewidth=0.8,
                    alpha=0.6, label=good_label,
                )
            if normal is not None:
                self._ax.axhline(
                    y=normal, color="#ffd600", linestyle="--", linewidth=0.8,
                    alpha=0.6, label=normal_label,
                )
            self._ax.legend(
                fontsize=7, loc="upper right",
                facecolor=DARK_BG if self._dark else "white",
                edgecolor="none",
                labelcolor=DARK_TEXT if self._dark else "black",
            )

        self._ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        self._fig.autofmt_xdate(rotation=30, ha="right")
        if title:
            self._ax.set_title(title, fontsize=11)
        ylabel = METRIC_DISPLAY.get(metric, metric.replace("_", " ").title())
        self._ax.set_ylabel(ylabel, fontsize=9)

        self._fig.tight_layout(pad=1.5)
        self._mpl_canvas.draw_idle()

    # ------------------------------------------------------------------
    # Cursor / Tooltip
    # ------------------------------------------------------------------

    def _on_mouse_move(self, event) -> None:
        if event.inaxes != self._ax or not self._plot_timestamps:
            self._on_mouse_leave(event)
            return

        # Find nearest data point by x-coordinate
        try:
            mouse_date = mdates.num2date(event.xdata).replace(tzinfo=None)
        except Exception:
            return

        best_idx = 0
        best_dist = abs((self._plot_timestamps[0] - mouse_date).total_seconds())
        for i in range(1, len(self._plot_timestamps)):
            dist = abs((self._plot_timestamps[i] - mouse_date).total_seconds())
            if dist < best_dist:
                best_dist = dist
                best_idx = i

        ts = self._plot_timestamps[best_idx]
        val = self._plot_values[best_idx]

        # Format value based on metric
        metric = self._plot_metric
        if metric in ("download_mbps", "upload_mbps"):
            val_str = f"{val:.2f} Mbps"
        elif metric == "packet_loss":
            val_str = f"{val:.1f}%"
        elif metric == "quality_score":
            val_str = f"{val:.0f}/100"
        else:
            val_str = f"{val:,.0f} ms"

        time_str = ts.strftime("%H:%M:%S")

        # Update cursor label (below chart, if visible)
        self._cursor_label.configure(
            text=f"  \u2502 {time_str}  |  {val_str}"
        )

        # Remove old cursor artists
        self._clear_cursor()

        # Draw new cursor
        self._cursor_vline = self._ax.axvline(
            x=ts, color="#aaa", linewidth=0.7, linestyle=":", alpha=0.6,
        )
        self._cursor_hline = self._ax.axhline(
            y=val, color="#aaa", linewidth=0.7, linestyle=":", alpha=0.6,
        )
        self._cursor_dot = self._ax.plot(
            ts, val, "o", color="#fff", markersize=5, markeredgecolor="#aaa",
            zorder=10,
        )[0]

        # Annotation box on the chart itself (always visible)
        ann_text = f"{time_str}\n{val_str}"
        bbox_props = dict(
            boxstyle="round,pad=0.3",
            facecolor=DARK_BG if self._dark else "#fff",
            edgecolor="#aaa",
            alpha=0.9,
        )
        self._cursor_annotation = self._ax.annotate(
            ann_text, xy=(ts, val),
            xytext=(15, 15), textcoords="offset points",
            fontsize=8, color=DARK_TEXT if self._dark else "#222",
            bbox=bbox_props,
            zorder=11,
        )

        self._mpl_canvas.draw_idle()

    def _on_mouse_leave(self, event) -> None:
        self._clear_cursor()
        self._cursor_label.configure(text="")
        self._mpl_canvas.draw_idle()

    def _clear_cursor(self) -> None:
        for artist in (
            self._cursor_vline, self._cursor_hline,
            self._cursor_dot, self._cursor_annotation,
        ):
            if artist is not None:
                try:
                    artist.remove()
                except (ValueError, AttributeError):
                    pass
        self._cursor_vline = None
        self._cursor_hline = None
        self._cursor_dot = None
        self._cursor_annotation = None

    def clear(self) -> None:
        self._ax.clear()
        self._style_axes()
        self._plot_timestamps = []
        self._plot_values = []
        self._mpl_canvas.draw_idle()
