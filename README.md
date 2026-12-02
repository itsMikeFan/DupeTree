# DupeTree 2

Finds duplicate files on your drives and frees space safely. Redesign of DupeTree 1.x
(`legacy/dupetree.pyw`, built with `legacy/construieste_exe.bat`), following the "DupeTree Redesign: Modern Themed UI" document.

## Run

- Build the exe: double-click `build_exe.bat` (installs Python, PySide6 and PyInstaller if needed).
- Or run from source: `py -m pip install -r requirements.txt`, then double-click `main.pyw`.

Works on Windows 10 (1809+) and 11. Settings, history and custom themes live in `%APPDATA%\DupeTree\`.

## What's new

- Six screens behind a navigation rail: Scan, Results, Cleanup (review), History, Settings.
- Themes: Midnight (default), Daylight, Graphite, Nord Frost, High Contrast, or follow Windows;
  accent colour, compact/comfortable rows. Custom themes: drop a `.json` like `dupetree/themes/midnight.json`
  into `%APPDATA%\DupeTree\themes\`.
- Safer cleanup: keep rules with a keeper star per group, a cleanup basket, a review gate that blocks
  until every warning is fixed or confirmed, Undo after the move, and restore from History.
- Game, app and system files are flagged and locked until you choose Allow.
- No 10,000-group display cap; results are saved so recent scans can be reopened.
- English by default, Romanian in Settings. CSV export keeps the 1.x Romanian format as an option.

## Layout

- `dupetree/engine/` scan engine (moved from 1.x unchanged) plus `risk.py`, `store.py`, `restore.py`
- `dupetree/session.py` results state and selection rules (no Qt)
- `dupetree/ui/` PySide6 screens, theme system, widgets
- `tests/` engine, session and an end-to-end window test (`py -m pytest tests`)
- `tools/make_icon.py` regenerates `assets/dupetree.ico`; `tools/screens.py` renders screenshots from a CSV export (kept out of git: real scans show your file paths)
