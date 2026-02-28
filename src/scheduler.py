"""Schedule-based background task runner.

This module is kept thin — MonitorController already handles its own
timing loops via daemon threads.  Scheduler exists as an optional
coordination layer if `schedule` library-based cron-like jobs are
desired in the future.  For v1 the MonitorController loops are the
primary mechanism.
"""

import threading
import time

try:
    import schedule
except ImportError:
    schedule = None  # type: ignore[assignment]


class Scheduler:
    """Wraps the `schedule` library in a daemon thread."""

    def __init__(self) -> None:
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if schedule is None:
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._loop, name="scheduler", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def add_job(self, interval_seconds: int, func, *args, **kwargs) -> None:
        if schedule is None:
            return
        schedule.every(interval_seconds).seconds.do(func, *args, **kwargs)

    def _loop(self) -> None:
        while self._running:
            schedule.run_pending()
            time.sleep(1)
