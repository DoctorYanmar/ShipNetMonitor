#!/usr/bin/env python3
"""ShipNetMonitor — entry point (run via pythonw on Windows)."""

import sys
import os

# Ensure src/ is importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.app import App

if __name__ == "__main__":
    App().mainloop()
