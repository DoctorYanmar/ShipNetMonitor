"""Mini sparkline chart widget using matplotlib."""

import customtkinter as ctk
import matplotlib

matplotlib.use("Agg")

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


STATUS_COLORS = {
    "excellent": "#00c853",
    "good": "#66bb6a",
    "usable": "#ffd600",
    "limited": "#ff9100",
    "minimal": "#ff5252",
    "offline": "#888888",
}

BG_DARK = "#1a1a2e"
BG_LIGHT = "#f0f0f0"


class Sparkline(ctk.CTkFrame):
    """Tiny inline chart showing recent ping values."""

    def __init__(self, master, width: int = 120, height: int = 30, **kwargs):
        super().__init__(master, width=width, height=height, **kwargs)
        self._data: list[float] = []
        self._status = "offline"

        self._fig = Figure(figsize=(width / 72, height / 72), dpi=72)
        self._fig.patch.set_alpha(0.0)
        self._ax = self._fig.add_axes([0, 0, 1, 1])
        self._ax.set_axis_off()
        self._ax.patch.set_alpha(0.0)

        # Must NOT be named self._canvas — CTkFrame uses that internally
        self._mpl_canvas = FigureCanvasTkAgg(self._fig, master=self)
        widget = self._mpl_canvas.get_tk_widget()
        widget.configure(highlightthickness=0, bd=0)
        widget.pack(fill="both", expand=True)

    def update_data(self, values: list[float], status: str = "normal") -> None:
        self._data = values[-30:] if len(values) > 30 else list(values)
        self._status = status.lower()
        self._redraw()

    def _redraw(self) -> None:
        self._ax.clear()
        self._ax.set_axis_off()
        if not self._data:
            self._mpl_canvas.draw_idle()
            return

        color = STATUS_COLORS.get(self._status, "#888888")
        self._ax.plot(self._data, color=color, linewidth=1.2)
        self._ax.fill_between(
            range(len(self._data)), self._data, alpha=0.15, color=color
        )
        self._ax.set_xlim(0, max(len(self._data) - 1, 1))
        self._mpl_canvas.draw_idle()
