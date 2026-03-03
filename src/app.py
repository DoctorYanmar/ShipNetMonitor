"""Main application — single CTk window with Compact / Expanded frame switching."""

from __future__ import annotations

import atexit
import logging
import os
import queue
import sys
import platform
from datetime import datetime, timezone
from tkinter import filedialog, messagebox

log = logging.getLogger("shipnet.app")

import customtkinter as ctk

from src.config import AppConfig
from src.database import Database
from src.monitor import (
    MonitorController,
    PingResult,
    HttpResult,
    DnsResult,
    SpeedResult,
)
from src.quality import compute_quality_score, classify_status, status_label, STATUS_TIERS
from src.reporter import Reporter
from src.tz_util import TZ_CHOICES, display_now, tz_label, parse_tz
from src.widgets.chart_tab import ChartWidget
from src.widgets.metric_card import MetricCard
from src.widgets.sparkline import Sparkline
from src.widgets.status_dot import StatusDot

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCK_FILE = os.path.join(BASE_DIR, "shipnet.lock")

# Quality-score status colors (used in compact + expanded)
_Q_COLORS = {
    "excellent": "#00c853",
    "good": "#66bb6a",
    "usable": "#ffd600",
    "limited": "#ff9100",
    "minimal": "#ff5252",
    "offline": "#888888",
}


# ======================================================================
# Lock file helpers  (Windows-safe)
# ======================================================================

def _is_pid_running(pid: int) -> bool:
    """Check whether a process with *pid* is still alive."""
    if platform.system().lower() == "windows":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            SYNCHRONIZE = 0x00100000
            handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
            if handle:
                kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return False
    else:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def _acquire_lock() -> bool:
    if os.path.exists(LOCK_FILE):
        try:
            with open(LOCK_FILE, "r") as f:
                pid = int(f.read().strip())
            if _is_pid_running(pid):
                return False
        except (ValueError, IOError):
            pass
    with open(LOCK_FILE, "w") as f:
        f.write(str(os.getpid()))
    return True


def _release_lock() -> None:
    try:
        os.remove(LOCK_FILE)
    except OSError:
        pass


# ======================================================================
# Application  — single root window
# ======================================================================

class App(ctk.CTk):
    """Root CTk window that switches between Compact and Expanded frames."""

    def __init__(self) -> None:
        # --- Duplicate-instance check ---
        if not _acquire_lock():
            try:
                import tkinter as tk
                root = tk.Tk()
                root.withdraw()
                messagebox.showwarning(
                    "ShipNetMonitor",
                    "Another instance is already running.\n"
                    "Close the other instance or delete shipnet.lock.",
                )
                root.destroy()
            except Exception:
                pass
            sys.exit(0)

        atexit.register(_release_lock)

        # --- Config ---
        self.config = AppConfig()
        self.config.write_default_ini()

        ctk.set_appearance_mode(self.config.theme)
        ctk.set_default_color_theme("blue")

        super().__init__()

        self.title("ShipNetMonitor")
        self.protocol("WM_DELETE_WINDOW", self._on_quit)

        ico = os.path.join(BASE_DIR, "assets", "icon.ico")
        if os.path.exists(ico):
            try:
                self.iconbitmap(ico)
            except Exception:
                pass

        # --- Database + monitor ---
        self.db = Database()
        self._queue: queue.Queue = queue.Queue()
        self.monitor = MonitorController(self.config, self._queue)

        # Latest metrics cache
        self._latest: dict = {
            "ping_ms": None,
            "jitter_ms": None,
            "packet_loss": None,
            "download_mbps": None,
            "upload_mbps": None,
            "dns_ms": None,
            "http_ms": None,
            "quality_score": None,
            "status": "offline",
            "last_test_time": None,
            "last_speed_time": None,
        }
        self._rec_blink = True

        # Saved expanded window geometry (restored on expand)
        self._expanded_geometry: str | None = None

        # --- Build both frames (packed on demand) ---
        self._mode = ""  # set by _show_*
        self._compact_frame = CompactFrame(self, self)
        self._expanded_frame = ExpandedFrame(self, self)

        # Show initial mode
        if self.config.default_mode == "expanded":
            self._show_expanded()
        else:
            self._show_compact()

        # --- Start background work ---
        self.monitor.start()
        self._poll_queue()
        self._blink_rec()

    # ------------------------------------------------------------------
    # Mode switching — no Toplevels, just pack/unpack frames + resize
    # ------------------------------------------------------------------

    def _show_compact(self) -> None:
        if self._mode == "compact":
            return
        # Save current expanded geometry before switching away
        if self._mode == "expanded":
            self._expanded_geometry = self.geometry()
        self._mode = "compact"
        self._expanded_frame.pack_forget()
        self._compact_frame.pack(fill="both", expand=True)

        w, h = self.config.compact_width, self.config.compact_height
        self.geometry(f"{w}x{h}")
        self.resizable(False, False)
        self.minsize(0, 0)
        if self.config.always_on_top:
            self.attributes("-topmost", True)
        try:
            self.attributes("-alpha", self.config.window_opacity)
        except Exception:
            pass

    def _clamp_to_screen(self, w: int, h: int, x: int, y: int) -> str:
        """Return geometry string with x,y clamped to keep the window on-screen."""
        self.update_idletasks()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        taskbar = 40  # estimated taskbar height

        # Ensure the window isn't wider/taller than the screen
        w = min(w, screen_w)
        h = min(h, screen_h - taskbar)

        # Clamp position so the window is fully visible
        x = max(0, min(x, screen_w - w))
        y = max(0, min(y, screen_h - h - taskbar))
        return f"{w}x{h}+{x}+{y}"

    def _show_expanded(self) -> None:
        if self._mode == "expanded":
            return
        self._mode = "expanded"
        self._compact_frame.pack_forget()
        self._expanded_frame.pack(fill="both", expand=True)

        self.resizable(True, True)
        self.minsize(800, 600)

        if self._expanded_geometry:
            # Restore saved geometry — parse and clamp to screen bounds
            import re as _re
            m = _re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", self._expanded_geometry)
            if m:
                ew, eh, ex, ey = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
                self.geometry(self._clamp_to_screen(ew, eh, ex, ey))
            else:
                self.geometry(self._expanded_geometry)
        else:
            # First-time default
            ew, eh = 1000, 820
            cur_x = self.winfo_x()
            cur_y = self.winfo_y()
            self.geometry(self._clamp_to_screen(ew, eh, cur_x, cur_y))

        self.attributes("-topmost", False)
        try:
            self.attributes("-alpha", 1.0)
        except Exception:
            pass
        self._expanded_frame.refresh_all()

    def toggle_mode(self) -> None:
        if self._mode == "compact":
            self._show_expanded()
        else:
            self._show_compact()

    # ------------------------------------------------------------------
    # Display time helper
    # ------------------------------------------------------------------

    def _display_time_str(self) -> str:
        """Return current time formatted for display using config timezone."""
        tz_str = self.config.timezone_str
        now = display_now(tz_str)
        label = tz_label(tz_str)
        return now.strftime("%H:%M") + f" {label}"

    # ------------------------------------------------------------------
    # Quality score recalculation
    # ------------------------------------------------------------------

    def _recalc_quality(self) -> tuple[float, str]:
        """Recalculate quality score from self._latest using current thresholds."""
        th = self.config.thresholds
        score, status = compute_quality_score(
            self._latest["ping_ms"],
            self._latest["jitter_ms"],
            self._latest["packet_loss"],
            self._latest["http_ms"],
            self._latest["dns_ms"],
            self._latest["download_mbps"],
            th,
        )
        self._latest["quality_score"] = score
        self._latest["status"] = status
        return score, status

    # ------------------------------------------------------------------
    # Queue polling — GUI thread
    # ------------------------------------------------------------------

    def _poll_queue(self) -> None:
        try:
            for _ in range(50):  # drain up to 50 per tick
                result = self._queue.get_nowait()
                self._process_result(result)
        except queue.Empty:
            pass
        self.after(500, self._poll_queue)

    def _process_result(self, result) -> None:
        now_str = self._display_time_str()

        if isinstance(result, PingResult):
            self._latest["ping_ms"] = result.ping_ms
            self._latest["jitter_ms"] = result.jitter_ms
            self._latest["packet_loss"] = result.packet_loss
            self._latest["last_test_time"] = now_str
            score, status = self._recalc_quality()
            self.db.insert(
                "ping",
                ping_ms=result.ping_ms,
                jitter_ms=result.jitter_ms,
                packet_loss=result.packet_loss,
                status=status,
                quality_score=score,
            )

        elif isinstance(result, HttpResult):
            self._latest["http_ms"] = result.http_ms
            score, status = self._recalc_quality()
            self.db.insert(
                "http", http_ms=result.http_ms,
                status=status, quality_score=score,
            )

        elif isinstance(result, DnsResult):
            self._latest["dns_ms"] = result.dns_ms
            score, status = self._recalc_quality()
            self.db.insert(
                "dns", dns_ms=result.dns_ms,
                status=status, quality_score=score,
            )

        elif isinstance(result, SpeedResult):
            self._latest["download_mbps"] = result.download_mbps
            self._latest["upload_mbps"] = result.upload_mbps
            self._latest["last_speed_time"] = now_str
            score, status = self._recalc_quality()
            self.db.insert(
                "speedtest",
                download_mbps=result.download_mbps,
                upload_mbps=result.upload_mbps,
                ping_ms=result.ping_ms,
                status=status,
                quality_score=score,
            )
            if result.error:
                log.warning("Speedtest error: %s", result.error)
            else:
                log.info(
                    "Speedtest result: DL=%.2f UL=%.2f Mbps",
                    result.download_mbps or 0, result.upload_mbps or 0,
                )

        # Refresh whichever frame is visible
        self._compact_frame.update_display(self._latest)
        if self._mode == "expanded":
            self._expanded_frame.update_display(self._latest)

    # ------------------------------------------------------------------
    # REC blink
    # ------------------------------------------------------------------

    def _blink_rec(self) -> None:
        self._rec_blink = not self._rec_blink
        self._compact_frame.set_rec_visible(self._rec_blink)
        self.after(800, self._blink_rec)

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------

    def _on_quit(self) -> None:
        self.monitor.stop()
        _release_lock()
        self.quit()
        self.destroy()


# ======================================================================
# Compact Frame
# ======================================================================

class CompactFrame(ctk.CTkFrame):
    """Small widget content — packed inside the root window in compact mode."""

    def __init__(self, master, app: App):
        super().__init__(master, fg_color=("gray92", "#1a1a2e"))
        self.app = app

        self.grid_columnconfigure(0, weight=1)

        # --- Header row ---
        hdr = ctk.CTkFrame(self, fg_color="transparent", height=24)
        hdr.grid(row=0, column=0, sticky="ew", padx=4, pady=(2, 0))
        hdr.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            hdr, text="\u26f0 ShipNetMonitor",
            font=ctk.CTkFont(size=11, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        btn_frame = ctk.CTkFrame(hdr, fg_color="transparent")
        btn_frame.grid(row=0, column=2, sticky="e")

        ctk.CTkButton(
            btn_frame, text="\u2699", width=24, height=20,
            font=ctk.CTkFont(size=12), fg_color="transparent",
            hover_color=("gray80", "#333"),
            command=lambda: (
                app._show_expanded(),
                app._expanded_frame._tabview.set("Settings"),
            ),
        ).pack(side="left", padx=1)

        ctk.CTkButton(
            btn_frame, text="\u2922", width=24, height=20,
            font=ctk.CTkFont(size=12), fg_color="transparent",
            hover_color=("gray80", "#333"),
            command=app.toggle_mode,
        ).pack(side="left", padx=1)

        ctk.CTkButton(
            btn_frame, text="\u2715", width=24, height=20,
            font=ctk.CTkFont(size=12), fg_color="transparent",
            hover_color=("#fcc", "#633"),
            command=app._on_quit,
        ).pack(side="left", padx=1)

        # --- Middle row: dot + conn + quality + sparkline + status ---
        mid = ctk.CTkFrame(self, fg_color="transparent", height=30)
        mid.grid(row=1, column=0, sticky="ew", padx=6, pady=0)
        mid.grid_columnconfigure(3, weight=1)

        self._dot = StatusDot(mid, size=14)
        self._dot.grid(row=0, column=0, padx=(0, 4))

        self._lbl_conn = ctk.CTkLabel(
            mid, text="VSAT", font=ctk.CTkFont(size=10, weight="bold"),
            width=45, anchor="w",
        )
        self._lbl_conn.grid(row=0, column=1, padx=(0, 4))

        self._lbl_quality = ctk.CTkLabel(
            mid, text="Q: --",
            font=ctk.CTkFont(size=11, weight="bold"), anchor="w",
        )
        self._lbl_quality.grid(row=0, column=2, padx=(0, 4))

        self._sparkline = Sparkline(mid, width=100, height=24)
        self._sparkline.grid(row=0, column=3, sticky="ew", padx=(0, 4))

        self._lbl_status_text = ctk.CTkLabel(
            mid, text="OFFLINE",
            font=ctk.CTkFont(size=10, weight="bold"), anchor="e",
        )
        self._lbl_status_text.grid(row=0, column=4, padx=(0, 2))

        # --- Bottom row: speed + ping + loss + last test + REC ---
        bot = ctk.CTkFrame(self, fg_color="transparent", height=24)
        bot.grid(row=2, column=0, sticky="ew", padx=6, pady=(0, 2))
        bot.grid_columnconfigure(3, weight=1)

        self._lbl_speed = ctk.CTkLabel(
            bot, text="\u25b2 --- \u25bc --- Mbps",
            font=ctk.CTkFont(size=10), anchor="w",
        )
        self._lbl_speed.grid(row=0, column=0, sticky="w")

        self._lbl_ping = ctk.CTkLabel(
            bot, text="PING ---",
            font=ctk.CTkFont(size=10), anchor="w",
        )
        self._lbl_ping.grid(row=0, column=1, padx=(6, 0))

        self._lbl_loss = ctk.CTkLabel(
            bot, text="LOSS ---",
            font=ctk.CTkFont(size=10), anchor="w",
        )
        self._lbl_loss.grid(row=0, column=2, padx=(6, 0))

        self._lbl_time = ctk.CTkLabel(
            bot, text="--:--",
            font=ctk.CTkFont(size=9), anchor="w",
            text_color=("gray40", "gray60"),
        )
        self._lbl_time.grid(row=0, column=3, sticky="w", padx=(6, 0))

        self._lbl_rec = ctk.CTkLabel(
            bot, text="[\u25cf REC]",
            font=ctk.CTkFont(size=9, weight="bold"),
            text_color="#ff1744", anchor="e",
        )
        self._lbl_rec.grid(row=0, column=4, sticky="e")

        # Double-click to expand
        self.bind("<Double-Button-1>", lambda e: app.toggle_mode())

    # ------------------------------------------------------------------

    def update_display(self, data: dict) -> None:
        conn = self.app.config.connection_type.upper()
        self._lbl_conn.configure(text=conn)

        score = data.get("quality_score")
        status = data.get("status", "offline")
        self._dot.set_status(status)

        # Quality score display
        if score is not None:
            self._lbl_quality.configure(text=f"Q:{score:.0f}")
        else:
            self._lbl_quality.configure(text="Q: --")

        # Status label (5-tier)
        slabel = status_label(status)
        scolor = _Q_COLORS.get(status, "#888")
        self._lbl_status_text.configure(text=slabel, text_color=scolor)

        # Ping on bottom row
        ping = data.get("ping_ms")
        if ping is not None:
            self._lbl_ping.configure(text=f"P:{ping:,.0f}")
        else:
            self._lbl_ping.configure(text="P:---")

        dl = data.get("download_mbps")
        ul = data.get("upload_mbps")
        dl_str = f"{dl:.1f}" if dl is not None else "---"
        ul_str = f"{ul:.1f}" if ul is not None else "---"
        self._lbl_speed.configure(
            text=f"\u25b2{ul_str} \u25bc{dl_str}"
        )

        loss = data.get("packet_loss")
        if loss is not None:
            self._lbl_loss.configure(text=f"L:{loss:.0f}%")
        else:
            self._lbl_loss.configure(text="L:---")

        last = data.get("last_test_time")
        if last:
            self._lbl_time.configure(text=last)

        # Sparkline — quality scores
        scores = self.app.db.recent_quality_scores(30)
        self._sparkline.update_data(scores, status)

    def set_rec_visible(self, visible: bool) -> None:
        if visible:
            self._lbl_rec.configure(text="[\u25cf REC]")
        else:
            self._lbl_rec.configure(text="")


# ======================================================================
# Expanded Frame
# ======================================================================

class ExpandedFrame(ctk.CTkFrame):
    """Full dashboard content — packed inside the root window in expanded mode."""

    def __init__(self, master, app: App):
        super().__init__(master, fg_color=("gray95", "#1a1a2e"))
        self.app = app

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # --- Header ---
        hdr = ctk.CTkFrame(self, fg_color="transparent", height=30)
        hdr.grid(row=0, column=0, sticky="ew", padx=8, pady=(4, 0))
        hdr.grid_columnconfigure(1, weight=1)

        self._lbl_title = ctk.CTkLabel(
            hdr,
            text=f"\u26f0 ShipNetMonitor  |  {app.config.vessel_name}",
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self._lbl_title.grid(row=0, column=0, sticky="w")

        self._lbl_clock = ctk.CTkLabel(
            hdr, text="--:--:-- UTC", font=ctk.CTkFont(size=11),
        )
        self._lbl_clock.grid(row=0, column=1, sticky="e", padx=(0, 4))

        btn_frame = ctk.CTkFrame(hdr, fg_color="transparent")
        btn_frame.grid(row=0, column=2, sticky="e")

        ctk.CTkButton(
            btn_frame, text="\u2921", width=28, height=22,
            font=ctk.CTkFont(size=13), fg_color="transparent",
            hover_color=("gray80", "#333"),
            command=app.toggle_mode,
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            btn_frame, text="\u2715", width=28, height=22,
            font=ctk.CTkFont(size=13), fg_color="transparent",
            hover_color=("#fcc", "#633"),
            command=app._on_quit,
        ).pack(side="left", padx=2)

        # --- Tabview ---
        self._tabview = ctk.CTkTabview(self)
        self._tabview.grid(row=1, column=0, sticky="nsew", padx=6, pady=4)

        self._tab_dashboard = self._tabview.add("Dashboard")
        self._tab_history = self._tabview.add("History")
        self._tab_report = self._tabview.add("Report")
        self._tab_settings = self._tabview.add("Settings")

        self._build_dashboard_tab()
        self._build_history_tab()
        self._build_report_tab()
        self._build_settings_tab()

        self._update_clock()

    # ------------------------------------------------------------------
    # Timezone offset for charts
    # ------------------------------------------------------------------

    def _tz_offset_hours(self) -> float:
        """Get display timezone offset in hours."""
        tz = parse_tz(self.app.config.timezone_str)
        return tz.utcoffset(None).total_seconds() / 3600

    # ------------------------------------------------------------------
    # Dashboard tab
    # ------------------------------------------------------------------

    def _build_dashboard_tab(self) -> None:
        tab = self._tab_dashboard
        tab.grid_columnconfigure((0, 1), weight=1)

        # Quality score card — prominent, spans full width
        self._card_quality = MetricCard(
            tab, title="QUALITY SCORE", unit="/100", max_value=100,
        )
        self._card_quality.grid(
            row=0, column=0, columnspan=2, padx=6, pady=6, sticky="nsew",
        )

        self._card_ping = MetricCard(tab, title="PING", unit="ms", max_value=3000)
        self._card_ping.grid(row=1, column=0, padx=6, pady=6, sticky="nsew")

        self._card_jitter = MetricCard(tab, title="JITTER", unit="ms", max_value=500)
        self._card_jitter.grid(row=1, column=1, padx=6, pady=6, sticky="nsew")

        self._card_loss = MetricCard(tab, title="PKT LOSS", unit="%", max_value=20)
        self._card_loss.grid(row=2, column=0, padx=6, pady=6, sticky="nsew")

        self._card_dns = MetricCard(tab, title="DNS", unit="ms", max_value=2000)
        self._card_dns.grid(row=2, column=1, padx=6, pady=6, sticky="nsew")

        self._card_http = MetricCard(tab, title="HTTP", unit="ms", max_value=5000)
        self._card_http.grid(row=3, column=0, padx=6, pady=6, sticky="nsew")

        # Download / Upload card
        speed_frame = ctk.CTkFrame(tab, corner_radius=8)
        speed_frame.grid(row=3, column=1, padx=6, pady=6, sticky="nsew")
        speed_frame.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(
            speed_frame, text="DOWNLOAD / UPLOAD",
            font=ctk.CTkFont(size=11, weight="bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(6, 0))

        self._lbl_dl = ctk.CTkLabel(
            speed_frame, text="\u25bc --- Mbps",
            font=ctk.CTkFont(size=16, weight="bold"), anchor="w",
        )
        self._lbl_dl.grid(row=1, column=0, padx=8, pady=2, sticky="w")

        self._lbl_ul = ctk.CTkLabel(
            speed_frame, text="\u25b2 --- Mbps",
            font=ctk.CTkFont(size=16, weight="bold"), anchor="w",
        )
        self._lbl_ul.grid(row=1, column=1, padx=8, pady=2, sticky="w")

        self._bar_dl = ctk.CTkProgressBar(speed_frame, height=10)
        self._bar_dl.grid(row=2, column=0, padx=8, pady=2, sticky="ew")
        self._bar_dl.set(0)

        self._bar_ul = ctk.CTkProgressBar(speed_frame, height=10)
        self._bar_ul.grid(row=2, column=1, padx=8, pady=2, sticky="ew")
        self._bar_ul.set(0)

        self._lbl_speed_time = ctk.CTkLabel(
            speed_frame, text="last: --:--",
            font=ctk.CTkFont(size=9), text_color=("gray40", "gray60"),
        )
        self._lbl_speed_time.grid(
            row=3, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 6),
        )

        # Chart — quality score (0-100)
        tab.grid_rowconfigure(4, weight=1)
        self._dash_chart = ChartWidget(
            tab, dark=(self.app.config.theme == "dark"),
        )
        self._dash_chart.grid(
            row=4, column=0, columnspan=2, padx=6, pady=6, sticky="nsew",
        )

        # Action buttons
        btn_row = ctk.CTkFrame(tab, fg_color="transparent")
        btn_row.grid(row=5, column=0, columnspan=2, pady=(0, 6))

        ctk.CTkButton(
            btn_row, text="\u25b6 Speedtest", width=110,
            command=self.app.monitor.trigger_speedtest,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            btn_row, text="Export CSV", width=100,
            command=self._export_csv,
        ).pack(side="left", padx=4)

    # ------------------------------------------------------------------
    # History tab
    # ------------------------------------------------------------------

    def _build_history_tab(self) -> None:
        tab = self._tab_history
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(1, weight=1)

        ctrl = ctk.CTkFrame(tab, fg_color="transparent")
        ctrl.grid(row=0, column=0, sticky="ew", padx=4, pady=4)

        ctk.CTkLabel(ctrl, text="Metric:", font=ctk.CTkFont(size=11)).pack(
            side="left", padx=(0, 4),
        )

        self._hist_metric = ctk.CTkComboBox(
            ctrl,
            values=[
                "quality_score",
                "ping_ms", "jitter_ms", "download_mbps",
                "upload_mbps", "packet_loss", "dns_ms", "http_ms",
            ],
            width=150,
            command=lambda _: self._refresh_history_chart(),
        )
        self._hist_metric.set("quality_score")
        self._hist_metric.pack(side="left", padx=4)

        ctk.CTkLabel(ctrl, text="Range:", font=ctk.CTkFont(size=11)).pack(
            side="left", padx=(12, 4),
        )

        self._hist_range = ctk.CTkComboBox(
            ctrl,
            values=["1 hour", "4 hours", "24 hours", "All voyage"],
            width=120,
            command=lambda _: self._refresh_history_chart(),
        )
        self._hist_range.set("4 hours")
        self._hist_range.pack(side="left", padx=4)

        ctk.CTkButton(
            ctrl, text="Refresh", width=70,
            command=self._refresh_history_chart,
        ).pack(side="left", padx=8)

        self._hist_chart = ChartWidget(
            tab, dark=(self.app.config.theme == "dark"),
        )
        self._hist_chart.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)

    def _refresh_history_chart(self) -> None:
        metric = self._hist_metric.get()
        range_str = self._hist_range.get()

        hours_map = {"1 hour": 1, "4 hours": 4, "24 hours": 24, "All voyage": 0}
        hours = hours_map.get(range_str, 4)

        # Set timezone offset on chart
        tz_off = self._tz_offset_hours()
        self._hist_chart.set_tz_offset(tz_off)

        # Quality score uses its own query (spans all test types)
        if metric == "quality_score":
            data = (
                self.app.db.recent_with_quality(hours=hours)
                if hours > 0
                else self.app.db.all_quality_data()
            )
            thresholds = {
                "good": 55, "good_label": "Good (55+)",
                "normal": 30, "normal_label": "Usable (30+)",
            }
            title = f"Quality Score \u2014 {range_str}"
            self._hist_chart.plot_timeseries(
                data, metric="quality_score", thresholds=thresholds,
                title=title, show_trend=self.app.config.show_trend_line,
            )
            return

        # Filter by test_type for individual metrics
        type_map = {
            "ping_ms": "ping", "jitter_ms": "ping", "packet_loss": "ping",
            "download_mbps": "speedtest", "upload_mbps": "speedtest",
            "dns_ms": "dns", "http_ms": "http",
        }
        tt = type_map.get(metric)
        data = (
            self.app.db.recent(test_type=tt, hours=hours)
            if hours > 0
            else self.app.db.all_data(test_type=tt)
        )

        thresholds = None
        th = self.app.config.thresholds
        metric_thresh_map = {
            "ping_ms": ("ping_good_ms", "ping_normal_ms"),
            "jitter_ms": ("jitter_good_ms", "jitter_normal_ms"),
            "packet_loss": ("packet_loss_good_pct", "packet_loss_normal_pct"),
            "dns_ms": ("dns_good_ms", "dns_normal_ms"),
            "http_ms": ("http_good_ms", "http_normal_ms"),
        }
        if metric in metric_thresh_map:
            gk, nk = metric_thresh_map[metric]
            thresholds = {"good": th.get(gk, 0), "normal": th.get(nk, 0)}

        title = f"{metric.replace('_', ' ').title()} \u2014 {range_str}"
        self._hist_chart.plot_timeseries(
            data, metric=metric, thresholds=thresholds, title=title,
            show_trend=self.app.config.show_trend_line,
        )

    # ------------------------------------------------------------------
    # Report tab
    # ------------------------------------------------------------------

    def _build_report_tab(self) -> None:
        tab = self._tab_report
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(0, weight=1)

        self._report_text = ctk.CTkTextbox(
            tab, font=ctk.CTkFont(family="Consolas", size=12), wrap="word",
        )
        self._report_text.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)

        btn_row = ctk.CTkFrame(tab, fg_color="transparent")
        btn_row.grid(row=1, column=0, pady=4)

        ctk.CTkButton(
            btn_row, text="Generate Report", width=130,
            command=self._generate_report,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            btn_row, text="Save as TXT", width=110,
            command=self._save_report,
        ).pack(side="left", padx=4)

    def _generate_report(self) -> None:
        reporter = Reporter(self.app.db, self.app.config)
        text = reporter.generate()
        self._report_text.delete("1.0", "end")
        self._report_text.insert("1.0", text)

    def _save_report(self) -> None:
        default_name = f"report_{datetime.now().strftime('%Y-%m-%d')}.txt"
        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt")],
            initialfile=default_name,
        )
        if path:
            reporter = Reporter(self.app.db, self.app.config)
            reporter.save_txt(path)
            messagebox.showinfo("ShipNetMonitor", f"Report saved to:\n{path}")

    # ------------------------------------------------------------------
    # Settings tab
    # ------------------------------------------------------------------

    def _build_settings_tab(self) -> None:
        tab = self._tab_settings
        tab.grid_columnconfigure(1, weight=1)

        # Destroy previous widgets if rebuilding
        for child in tab.winfo_children():
            child.destroy()

        self._settings_entries: dict[str, ctk.CTkEntry | ctk.CTkComboBox] = {}

        # Determine which threshold section to show based on current type
        ct = self.app.config.connection_type
        th_section = f"thresholds_{ct}"
        # Validate section exists, fall back to vsat
        if th_section not in ("thresholds_vsat", "thresholds_starlink", "thresholds_unknown"):
            th_section = "thresholds_vsat"

        fields = [
            ("general", "vessel_name", "Vessel Name"),
            ("general", "voyage", "Voyage"),
            ("general", "connection_type", "Connection Type"),
            ("general", "timezone", "Timezone"),
            ("intervals", "ping_interval_sec", "Ping Interval (sec)"),
            ("intervals", "http_interval_sec", "HTTP Interval (sec)"),
            ("intervals", "dns_interval_sec", "DNS Interval (sec)"),
            ("intervals", "speedtest_interval_min", "Speedtest Interval (min)"),
            ("display", "theme", "Theme"),
            ("display", "always_on_top", "Always on Top"),
            ("display", "chart_window_hours", "Chart Window (hours)"),
            ("display", "show_trend_line", "Show Trend Line"),
            # --- Thresholds (editable, per connection type) ---
            (th_section, "ping_good_ms", "Ping GOOD below (ms)"),
            (th_section, "ping_normal_ms", "Ping NORMAL below (ms)"),
            (th_section, "jitter_good_ms", "Jitter GOOD below (ms)"),
            (th_section, "jitter_normal_ms", "Jitter NORMAL below (ms)"),
            (th_section, "packet_loss_good_pct", "Pkt Loss GOOD below (%)"),
            (th_section, "packet_loss_normal_pct", "Pkt Loss NORMAL below (%)"),
            (th_section, "download_good_mbps", "Download GOOD above (Mbps)"),
            (th_section, "download_normal_mbps", "Download NORMAL above (Mbps)"),
            (th_section, "dns_good_ms", "DNS GOOD below (ms)"),
            (th_section, "dns_normal_ms", "DNS NORMAL below (ms)"),
            (th_section, "http_good_ms", "HTTP GOOD below (ms)"),
            (th_section, "http_normal_ms", "HTTP NORMAL below (ms)"),
        ]

        scroll = ctk.CTkScrollableFrame(tab, label_text="Configuration")
        scroll.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=6, pady=6)
        tab.grid_rowconfigure(0, weight=1)
        scroll.grid_columnconfigure(1, weight=1)

        grid_row = 0
        threshold_header_added = False
        self._threshold_header = None  # label reference for live update
        for section, key, label in fields:
            # Add a separator header before threshold fields
            if section.startswith("thresholds_") and not threshold_header_added:
                threshold_header_added = True
                self._threshold_header = ctk.CTkLabel(
                    scroll,
                    text=f"--- Thresholds ({ct.upper()}) ---",
                    font=ctk.CTkFont(size=11, weight="bold"),
                    text_color=("gray40", "#aaa"),
                )
                self._threshold_header.grid(
                    row=grid_row, column=0, columnspan=2, sticky="w", padx=6, pady=(10, 3),
                )
                grid_row += 1

            ctk.CTkLabel(
                scroll, text=label, font=ctk.CTkFont(size=11), anchor="w",
            ).grid(row=grid_row, column=0, sticky="w", padx=6, pady=3)

            current = self.app.config.get(section, key)

            if key == "connection_type":
                w = ctk.CTkComboBox(
                    scroll, values=["vsat", "starlink", "unknown"], width=200,
                    command=self._on_connection_type_preview,
                )
                w.set(current)
            elif key == "timezone":
                w = ctk.CTkComboBox(scroll, values=TZ_CHOICES, width=200)
                w.set(current)
            elif key == "theme":
                w = ctk.CTkComboBox(scroll, values=["dark", "light"], width=200)
                w.set(current)
            elif key in ("always_on_top", "show_trend_line"):
                w = ctk.CTkComboBox(scroll, values=["true", "false"], width=200)
                w.set(current)
            else:
                w = ctk.CTkEntry(scroll, width=200)
                w.insert(0, current)

            w.grid(row=grid_row, column=1, sticky="w", padx=6, pady=3)
            self._settings_entries[f"{section}.{key}"] = w
            grid_row += 1

        self._settings_status = ctk.CTkLabel(
            tab, text="", font=ctk.CTkFont(size=10),
            text_color=("green", "#6f6"),
        )
        self._settings_status.grid(row=1, column=0, columnspan=2, pady=(0, 2))

        ctk.CTkButton(
            tab, text="Apply", width=100, command=self._apply_settings,
        ).grid(row=2, column=0, columnspan=2, pady=(0, 8))

    def _on_connection_type_preview(self, new_ct: str) -> None:
        """Update threshold fields instantly when the dropdown changes."""
        new_ct = new_ct.lower()
        new_section = f"thresholds_{new_ct}"
        if new_section not in ("thresholds_vsat", "thresholds_starlink", "thresholds_unknown"):
            return

        # Update header label
        if self._threshold_header:
            self._threshold_header.configure(
                text=f"--- Thresholds ({new_ct.upper()}) ---",
            )

        # Swap threshold entry values and re-key the entries dict
        updated = {}
        for key_path, widget in self._settings_entries.items():
            section, key = key_path.split(".", 1)
            if section.startswith("thresholds_"):
                # Read value from the new profile
                new_val = self.app.config.get(new_section, key)
                if isinstance(widget, ctk.CTkEntry):
                    widget.delete(0, "end")
                    widget.insert(0, new_val)
                # Re-key to new section
                updated[f"{new_section}.{key}"] = widget
            else:
                updated[key_path] = widget
        self._settings_entries = updated

    def _apply_settings(self) -> None:
        cfg = self.app.config
        old_ct = cfg.connection_type

        for key_path, widget in self._settings_entries.items():
            section, key = key_path.split(".", 1)
            cfg.set(section, key, widget.get())
        cfg.save()
        cfg.reload()

        ctk.set_appearance_mode(cfg.theme)
        try:
            if self.app._mode == "compact" and cfg.always_on_top:
                self.app.attributes("-topmost", True)
        except Exception:
            pass

        self._lbl_title.configure(
            text=f"\u26f0 ShipNetMonitor  |  {cfg.vessel_name}"
        )

        # Rebuild settings if connection type changed (thresholds section differs)
        new_ct = cfg.connection_type
        if new_ct != old_ct:
            self._build_settings_tab()
            self._settings_status.configure(
                text=f"Settings applied. Thresholds switched to {new_ct.upper()}.",
            )
            self.after(4000, lambda: self._settings_status.configure(text=""))
        else:
            self._settings_status.configure(text="Settings applied successfully.")
            self.after(3000, lambda: self._settings_status.configure(text=""))

    # ------------------------------------------------------------------
    # Export CSV
    # ------------------------------------------------------------------

    def _export_csv(self) -> None:
        default_name = f"export_{datetime.now().strftime('%Y-%m-%d')}.csv"
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile=default_name,
        )
        if path:
            count = self.app.db.export_csv(path)
            messagebox.showinfo(
                "ShipNetMonitor", f"Exported {count} records to:\n{path}",
            )

    # ------------------------------------------------------------------
    # Refresh helpers
    # ------------------------------------------------------------------

    def update_display(self, data: dict) -> None:
        ping = data.get("ping_ms")
        jitter = data.get("jitter_ms")
        loss = data.get("packet_loss")
        dns = data.get("dns_ms")
        http = data.get("http_ms")
        dl = data.get("download_mbps")
        ul = data.get("upload_mbps")
        score = data.get("quality_score")
        status = data.get("status", "offline")

        cfg = self.app.config

        # Quality card
        self._card_quality.update_metric(score, status)

        # Individual metric cards
        self._card_ping.update_metric(ping, cfg.classify_ping(ping))
        self._card_jitter.update_metric(jitter, cfg.classify_jitter(jitter))
        self._card_loss.update_metric(loss, cfg.classify_packet_loss(loss))
        self._card_dns.update_metric(dns, cfg.classify_dns(dns))
        self._card_http.update_metric(http, cfg.classify_http(http))

        if dl is not None:
            self._lbl_dl.configure(text=f"\u25bc {dl:.1f} Mbps")
            self._bar_dl.set(min(dl / 20.0, 1.0))
            self._bar_dl.configure(
                progress_color={
                    "good": "#00c853", "normal": "#ffd600", "degraded": "#ff1744",
                }.get(cfg.classify_download(dl), "#888")
            )
        if ul is not None:
            self._lbl_ul.configure(text=f"\u25b2 {ul:.1f} Mbps")
            self._bar_ul.set(min(ul / 10.0, 1.0))

        speed_time = data.get("last_speed_time")
        if speed_time:
            self._lbl_speed_time.configure(text=f"last: {speed_time}")

        # Dashboard chart — quality score
        # Threshold lines match STATUS_TIERS: good≥55, usable≥30
        self._dash_chart.set_tz_offset(self._tz_offset_hours())
        recent = self.app.db.recent_with_quality(hours=cfg.chart_window_hours)
        self._dash_chart.plot_timeseries(
            recent,
            metric="quality_score",
            thresholds={
                "good": 55, "good_label": "Good (55+)",
                "normal": 30, "normal_label": "Usable (30+)",
            },
            title=f"Quality Score \u2014 last {cfg.chart_window_hours} hours",
        )

    def refresh_all(self) -> None:
        self.update_display(self.app._latest)
        self._refresh_history_chart()

    def _update_clock(self) -> None:
        tz_str = self.app.config.timezone_str
        now = display_now(tz_str)
        label = tz_label(tz_str)
        self._lbl_clock.configure(text=f"{now.strftime('%H:%M:%S')} {label}")
        self.after(1000, self._update_clock)
