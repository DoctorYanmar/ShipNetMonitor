"""Colored status dot indicator widget."""

import customtkinter as ctk

STATUS_COLORS = {
    "excellent": "#00c853",
    "good": "#66bb6a",
    "usable": "#ffd600",
    "limited": "#ff9100",
    "minimal": "#ff5252",
    "offline": "#888888",
    # Legacy mappings for individual metric cards
    "normal": "#ffd600",
    "degraded": "#ff1744",
    "elevated": "#ffd600",
    "ok": "#00c853",
}


class StatusDot(ctk.CTkLabel):
    """A colored circle label indicating connection status."""

    def __init__(self, master, size: int = 14, **kwargs):
        super().__init__(
            master,
            text="\u25cf",  # ●
            width=size + 4,
            font=ctk.CTkFont(size=size),
            **kwargs,
        )
        self._status = "offline"
        self.set_status("offline")

    def set_status(self, status: str) -> None:
        self._status = status.lower()
        color = STATUS_COLORS.get(self._status, "#888888")
        self.configure(text_color=color)

    @property
    def status(self) -> str:
        return self._status
