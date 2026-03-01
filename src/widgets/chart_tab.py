"""Full-size chart widget for the History tab using matplotlib."""

import customtkinter as ctk
import matplotlib

matplotlib.use("Agg")

import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from datetime import datetime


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
}


class ChartWidget(ctk.CTkFrame):
    """Embeddable matplotlib chart for time series data."""

    def __init__(self, master, dark: bool = True, **kwargs):
        super().__init__(master, **kwargs)
        self._dark = dark

        self._fig = Figure(figsize=(9, 4), dpi=96)
        if dark:
            self._fig.patch.set_facecolor(DARK_BG)
        self._ax = self._fig.add_subplot(111)
        self._style_axes()

        # Must NOT be named self._canvas — CTkFrame uses that internally
        self._mpl_canvas = FigureCanvasTkAgg(self._fig, master=self)
        self._mpl_canvas.get_tk_widget().pack(fill="both", expand=True)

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
        self._ax.clear()
        self._style_axes()

        if not data:
            self._ax.set_title(title or "No data", fontsize=11)
            self._mpl_canvas.draw_idle()
            return

        timestamps = []
        values = []
        for row in data:
            val = row.get(metric)
            if val is None:
                continue
            try:
                ts = datetime.fromisoformat(row["timestamp"])
            except (KeyError, ValueError):
                continue
            timestamps.append(ts)
            values.append(val)

        if not values:
            self._ax.set_title(title or "No data for metric", fontsize=11)
            self._mpl_canvas.draw_idle()
            return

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
            if good is not None:
                self._ax.axhline(
                    y=good, color="#00c853", linestyle="--", linewidth=0.8,
                    alpha=0.6, label="Good",
                )
            if normal is not None:
                self._ax.axhline(
                    y=normal, color="#ffd600", linestyle="--", linewidth=0.8,
                    alpha=0.6, label="Normal",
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
        self._ax.set_ylabel(metric.replace("_", " ").title(), fontsize=9)

        self._fig.tight_layout(pad=1.5)
        self._mpl_canvas.draw_idle()

    def clear(self) -> None:
        self._ax.clear()
        self._style_axes()
        self._mpl_canvas.draw_idle()
