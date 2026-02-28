# ShipNetMonitor

Desktop GUI application for continuous monitoring of internet connection quality on ships during voyages.

## Quick Start

### Requirements
- Python 3.11+
- Windows (primary), Linux/macOS compatible

### Installation

```bash
pip install -r requirements.txt
```

### Run

**Windows (no console):**
```
pythonw shipnet.pyw
```
Or double-click `run.bat`.

**Linux/macOS:**
```bash
python3 shipnet.pyw
```

## Features

- **Compact mode** — small always-on-top widget (360x110 px) showing current status
- **Expanded mode** — full dashboard with live metrics, history charts, reports, and settings
- **Multi-level testing** — ICMP ping (30s), HTTP HEAD (2min), DNS (5min), Speedtest (2h)
- **VSAT/Starlink calibrated** — thresholds tuned for satellite connections
- **SQLite logging** — full voyage history with CSV export
- **Voyage reports** — auto-generated text reports with best hours analysis

## Configuration

Edit `config.ini` or use the Settings tab in Expanded mode.

Key settings:
- `connection_type` — `vsat` or `starlink` (changes threshold calibration)
- `speedtest_interval_min` — set to `0` to disable speedtest
- `theme` — `dark` or `light`

## File Structure

```
ShipNetMonitor/
├── shipnet.pyw          # Entry point
├── config.ini           # Settings
├── requirements.txt
├── run.bat              # Windows launcher
├── src/
│   ├── app.py           # GUI application
│   ├── monitor.py       # Background workers
│   ├── scheduler.py     # Task scheduler
│   ├── database.py      # SQLite storage
│   ├── reporter.py      # Report generator
│   ├── config.py        # Config manager
│   └── widgets/         # GUI components
├── assets/
│   └── icon.ico
└── data/
    └── shipnet.db       # Auto-created
```
