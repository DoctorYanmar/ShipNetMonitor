#!/usr/bin/env bash
# ============================================
#  ShipNetMonitor — macOS / Linux Launcher
#  Creates .venv, installs deps, runs the app.
# ============================================

set -e

echo ""
echo " =========================================="
echo "  ShipNetMonitor - Marine Internet Monitor"
echo " =========================================="
echo ""

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

# --- Check Python ---
PYTHON=""
for candidate in python3.12 python3.11 python3 python; do
    if command -v "$candidate" &>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done

if [ -z "$PYTHON" ]; then
    echo "[ERROR] Python not found."
    echo "        Install Python 3.11+ from https://www.python.org/downloads/"
    echo "        or via:  brew install python   (macOS)"
    echo "                 sudo apt install python3 python3-venv  (Ubuntu/Debian)"
    exit 1
fi

PYVER=$("$PYTHON" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo " Found Python $PYVER ($PYTHON)"
if ! "$PYTHON" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"; then
    echo "[ERROR] Python 3.11+ is required."
    echo "        Install Python 3.11+ from https://www.python.org/downloads/"
    echo "        or via:  brew install python   (macOS)"
    echo "                 sudo apt install python3 python3-venv  (Ubuntu/Debian)"
    exit 1
fi
echo ""

# --- Create virtual environment if needed ---
if [ ! -d "$SCRIPT_DIR/.venv" ]; then
    echo " [1/3] Creating virtual environment..."
    "$PYTHON" -m venv "$SCRIPT_DIR/.venv"
    echo "        Done."
else
    echo " [1/3] Virtual environment already exists."
fi
echo ""

# --- Activate and install ---
source "$SCRIPT_DIR/.venv/bin/activate"

echo " [2/3] Installing / updating dependencies..."
python -m pip install --upgrade pip --quiet 2>/dev/null || true
python -m pip install -r "$SCRIPT_DIR/requirements.txt" --quiet
echo "        Done."
echo ""

# --- Launch ---
echo " [3/3] Starting ShipNetMonitor..."
echo ""
echo " =========================================="
echo "  App is running. Press Ctrl+C to stop."
echo " =========================================="
echo ""

python "$SCRIPT_DIR/shipnet.pyw"

echo ""
echo " ShipNetMonitor has exited."
