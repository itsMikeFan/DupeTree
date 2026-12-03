# DupeTree 

Finds duplicate files on your drives and frees space safely. Redesign of DupeTree 1.x
(`legacy/dupetree.pyw`, built with `legacy/construieste_exe.bat`), following the "DupeTree Redesign: Modern Themed UI" document.

## Run

- Build the exe: double-click `build_exe.bat` (installs Python, PySide6 and PyInstaller if needed).
- Or run from source: `py -m pip install -r requirements.txt`, then double-click `main.pyw`.

Works on Windows 10 (1809+) and 11. Settings, history and custom themes live in `%APPDATA%\DupeTree\`.

## Updates

Every merge to `main` that touches the app builds `DupeTree.exe` on GitHub (`.github/workflows/release.yml`)
and publishes it as a release `v2.0.<n>` with a `.sha256` file. Pull requests get the same build and tests,
with the exe downloadable from the run, but no release. DupeTree.exe checks for a newer release when it
starts (turn off in Settings > Updates, or press Check now), downloads it next to itself, checks the
SHA-256, and swaps it in when you close the app or press Restart now. Running from source never updates.

## Space Map (start screen)

- Pick one or more drives (or a folder) and see what fills them: a folder tree sorted by size on disk,
  a treemap coloured by file type, a File types breakdown, the 1,000 largest files and search
  (`*.iso`, `>1GB`, words in names).
- Whole NTFS drives are read straight from the MFT when DupeTree runs as administrator (the normal
  exe does). Other drives, folders, or no admin: a multi-threaded folder walk.
- Right click: open, show in Explorer, copy path, add a file or folder to the cleanup basket, find
  duplicates in a folder. Removals go through the same review gate, Recycle Bin and Undo.

## What's new

- Screens behind a navigation rail: Space Map, Duplicates, Results, Cleanup (review), History, Settings.
- Themes: Midnight (default), Daylight, Graphite, Nord Frost, Espresso, Lo-fi Dusk, Lagoon, High Contrast, or follow Windows;
  accent colour, compact/comfortable rows. Custom themes: drop a `.json` like `dupetree/themes/midnight.json`
  into `%APPDATA%\DupeTree\themes\`.
- Safer cleanup: keep rules with a keeper star per group, a cleanup basket, a review gate that blocks
  until every warning is fixed or confirmed, Undo after the move, and restore from History.
- Game, app and system files are flagged and locked until you choose Allow.
- No 10,000-group display cap; results are saved so recent scans can be reopened.
- English by default, Romanian in Settings. CSV export keeps the 1.x Romanian format as an option.

## Layout

- `dupetree/engine/` scan engine: `mft.py` (NTFS MFT reader), `space.py` (Space Map index and folder walk),
  grouping and hashing from 1.x, plus `risk.py`, `store.py`, `restore.py`
- `dupetree/session.py` results state and selection rules (no Qt)
- `dupetree/ui/` PySide6 screens, theme system, widgets
- `tests/` engine, session and an end-to-end window test (`py -m pytest tests`)
- `tools/make_icon.py` regenerates `assets/dupetree.ico`; `tools/screens.py` renders screenshots from a CSV export (kept out of git: real scans show your file paths)
