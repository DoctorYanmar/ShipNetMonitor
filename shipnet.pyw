#!/usr/bin/env python3
"""ShipNetMonitor — entry point.

Usage:
    python  shipnet.pyw          # with console (for debugging)
    pythonw shipnet.pyw          # without console (production on Windows)
"""

import logging
import sys
import os

# Ensure src/ is importable regardless of cwd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Console logging — visible when launched with `python` (not pythonw)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(message)s",
    datefmt="%H:%M:%S",
    stream=sys.stdout,
)

from src.app import App

if __name__ == "__main__":
    app = App()
    app.mainloop()
