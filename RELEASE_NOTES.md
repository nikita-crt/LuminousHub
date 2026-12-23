# Luminous Hub Release Notes

## v0.1.0

First public release of **Luminous Hub** — all-in-one PSP `EBOOT.PBP` updater & health checker for all **6 Luminous Series** visual novels.

### Added
- **Auto-detect PSP** on Windows & Linux (hardened for SD cards whose volume label is `PSP`).
- **One-click updates** for installed `EBOOT.PBP` files across:
  - *Luminous Rabbit* (*Yosuga no Sora*)
  - *Luminous Rabbits* (*Haruka na Sora*)
  - *Luminous Song* (*Saya no Uta*)
  - *Luminous Milk* (*Milk inside a bag of milk*)
  - *Luminous Prohibited* (*euphoria*)
  - *Luminous Black* (*Bible Black*)
- **Safe upgrades:** verifies the `\x00PBP` header before replacing `EBOOT.PBP` and **never touches `data/` packs or save files**.
- **Prebuilt binaries:** `LuminousHub.exe` (Windows) and `LuminousHub-x86_64.AppImage` (Linux), plus CLI mode (`--list`, `--scan`, `--update-all`) requiring zero `tkinter`.
