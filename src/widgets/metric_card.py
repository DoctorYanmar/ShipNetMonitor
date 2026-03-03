"""Metric card widget — shows a single metric with value, bar, and status."""

import customtkinter as ctk

STATUS_COLORS = {
    "excellent": "#00c853",
    "good": "#66bb6a",
    "usable": "#ffd600",
    "limited": "#ff9100",
    "minimal": "#ff5252",
    "offline": "#888888",
    # Legacy mappings for individual metric classify_* results
    "normal": "#ffd600",
    "degraded": "#ff1744",
    "elevated": "#ffd600",
}

STATUS_LABELS = {
    "excellent": "EXCELLENT",
    "good": "GOOD",
    "usable": "USABLE",
    "limited": "LIMITED",
    "minimal": "MINIMAL",
    "offline": "OFFLINE",
    # Legacy
    "normal": "NORMAL",
    "degraded": "DEGRADED",
    "elevated": "ELEVATED",
}


class MetricCard(ctk.CTkFrame):
    """A card displaying a single metric with label, value, bar, and status."""

    def __init__(
        self,
        master,
        title: str = "METRIC",
        unit: str = "ms",
        max_value: float = 3000,
        invert: bool = False,
        width: int = 200,
        height: int = 100,
        **kwargs,
    ):
        super().__init__(master, width=width, height=height, corner_radius=8, **kwargs)
        self._title = title
        self._unit = unit
        self._max_value = max_value
        self._invert = invert  # True for download where higher=better

        self.grid_columnconfigure(0, weight=1)

        # Title
        self._lbl_title = ctk.CTkLabel(
            self, text=title, font=ctk.CTkFont(size=11, weight="bold"),
            anchor="w",
        )
        self._lbl_title.grid(row=0, column=0, sticky="w", padx=8, pady=(6, 0))

        # Value
        self._lbl_value = ctk.CTkLabel(
            self, text="---", font=ctk.CTkFont(size=20, weight="bold"),
            anchor="w",
        )
        self._lbl_value.grid(row=1, column=0, sticky="w", padx=8, pady=0)

        # Progress bar
        self._bar = ctk.CTkProgressBar(self, width=width - 20, height=8)
        self._bar.grid(row=2, column=0, sticky="ew", padx=8, pady=(2, 0))
        self._bar.set(0)

        # Status label
        self._lbl_status = ctk.CTkLabel(
            self, text="OFFLINE", font=ctk.CTkFont(size=10),
            anchor="w",
        )
        self._lbl_status.grid(row=3, column=0, sticky="w", padx=8, pady=(0, 6))

    def update_metric(self, value: float | None, status: str = "offline") -> None:
        color = STATUS_COLORS.get(status.lower(), "#888888")
        label = STATUS_LABELS.get(status.lower(), status.upper())

        if value is not None:
            if self._unit == "Mbps":
                self._lbl_value.configure(text=f"{value:.1f} {self._unit}")
            elif self._unit == "%":
                self._lbl_value.configure(text=f"{value:.1f}{self._unit}")
            else:
                self._lbl_value.configure(text=f"{value:,.0f} {self._unit}")

            ratio = min(value / self._max_value, 1.0) if self._max_value > 0 else 0
            if self._invert:
                ratio = 1.0 - ratio
            self._bar.set(max(ratio, 0.01))
        else:
            self._lbl_value.configure(text="---")
            self._bar.set(0)

        self._lbl_status.configure(text=label, text_color=color)
        self._bar.configure(progress_color=color)
