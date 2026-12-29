## v0.1.13

- Added a **`Rebuild Scripts`** button to recompile only `data/scripts/*.lrvn` for `YouMeAndLuminous` (`OP_PHONE`) and `LuminousMuramasa` (`OP_CUBE`) directly from your PC copy without touching saves, CGs, voices, BGM, or videos.
- Updated local repository/content path detection for `/mnt/BIG_GAMES/Dev/Luminous/`.

---

## v0.1.12

- Pinned the bottom action bar (`Scan PSP`, `Check Releases`, `Update & Add Videos`, `Update All Installed`) so it is always visible on Windows laptops and smaller displays.
- Made the 10-game list scrollable with mouse wheel support.
- Enabled Windows per-monitor DPI awareness and replaced thick `solid` Tk borders with crisp dark hairline borders.
- Added the custom Luminous Hub window icon (replaces the default Tk feather).

---

## v0.1.11

- Switched Windows builds from PyInstaller `--onefile` to `--onedir` packaged as `LuminousHub-Windows.zip` to significantly reduce Windows Defender false positives.
- Documented running `python luminous_hub.py` directly from source as a zero-false-positive alternative on Windows.

---

## v0.1.10

- Updated `YouMeAndLuminous` `min_scripts` threshold to `671` so complete installs show green in the Hub.
