# Architecture — Luminous Hub

Luminous Hub is a single-file Python desktop utility (`luminous_hub.py`) that detects a connected PSP Memory Stick / SD card, scans all 6 **Luminous Series** ports, checks GitHub Releases for newer `EBOOT.PBP` builds, and updates them cleanly **without touching `data/` or saves**.

## Layout

```text
luminous_hub.py   CLI (--list, --scan, --update-all) and tkinter desktop UI
packaging/        AppImage / PyInstaller build scripts
.github/          CI workflow that publishes LuminousHub.exe & AppImage
```

## Key Components inside `luminous_hub.py`

1. **Project Registry (`PROJECTS`):** Typed `LuminousProject` definitions (repo slug, display title, game name, accent color, minimum expected script count, whether voices are expected).
2. **PSP Detection (`detect_psp_roots`, `resolve_psp_game_dir`):** Finds removable drives / mount points containing `PSP/GAME` (handles drives whose volume label itself is `PSP`).
3. **Health Scanner (`scan_project`, `_read_lrpk_count`):** Checks `EBOOT.PBP` size, compiled `.lrvn` script count, and `LRPK` `voice.pak` entry count without modifying any files.
4. **Release Updater:** Queries `https://api.github.com/repos/nikita-crt/<slug>/releases/latest` over TLS (`certifi` when available), downloads the `EBOOT.PBP` asset, and replaces it atomically.
5. **CLI & GUI Entry Point:** Uses `argparse` for headless scripting (`--list`, `--scan`, `--update-all`) and lazy-imports `tkinter` only when running interactively.
