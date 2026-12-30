## v0.2.6

- **PSP SD Card Health Check & FAT32 Repair (`luminous_hub.py`):** added a **`PSP Health`** button in the GUI and `--health <PSP>` (`--repair`) CLI mode covering all 11 ports:
  - Detects **read-only (`ro`) SD card mounts** (FAT32 dirty bit / filesystem errors) and offers safe one-click repair (`udisksctl unmount` → `pkexec fsck.vfat -a` → `udisksctl mount` on Linux, elevated `chkdsk /f` on Windows) without touching saves or `data/`.
  - Verifies every installed **`EBOOT.PBP`** (`> 0` bytes, `\x00PBP` magic, table offsets, `\x00PSF` `PARAM.SFO`, `\x7fELF` `DATA.PSP`) and flags **stuck/outdated builds** compared against GitHub Releases.
  - Verifies `data/scripts/*.lrvn` (`LRVN v1`) headers, `data/voice.pak` (`LRPK`) headers, and free disk space.
- **Dirty-bit prevention & clear `EROFS` errors (`luminous_hub.py`):** calls `os.sync()` after installing `EBOOT.PBP` and shows a friendly message pointing straight to **`PSP Health`** if the SD card is mounted read-only.

---

## v0.2.5

- **One-click `Rebuild Scripts` for ALL 11 Luminous Series ports (`luminous_hub.py`, `tools/*/`):** expanded `REBUILD_SUPPORTED` from 4 games to all 11 ports (`LuminousRabbit`, `LuminousRabbits`, `LuminousSong`, `LuminousMilk`, `LuminousProhibited`, `LuminousBlack`, `LuminousAgape`, `LuminousDead`, `YouMeAndLuminous`, `LuminousMuramasa`, `LuminousClown`) using bundled pure-Python compilers — zero Mono, `tlg2png`, or `ffmpeg` required, and never touches saves, images, or `voice.pak`.
- **Voice preservation fix for YU-RIS rebuilds (`luminous_hub.py`, `tools/{dead,prohibited,agape}/`):** reads `vo.ypf` / `vof.ypf` / `voice.ypf` entries directly so Dead Days, euphoria, and Maggot Baits never lose voice cues during `Rebuild Scripts`.
- **Smart PC-folder auto-discovery & CLI support (`luminous_hub.py`):** selecting one PC game folder automatically discovers sibling Luminous games under the same root directory, plus added `--rebuild-scripts <PSP> --pc-root <PC_GAMES_DIR>` CLI mode.
- **Bundled all 11 compiler suites in Windows ZIP & Linux AppImage (`.github/workflows/build.yml`, `packaging/appimage/build.sh`).**
- Updated `README.md` Luminous Series table for **Lote 4 Compilers, Real Choices & Bytecode FX** (`LuminousRabbit v1.9.33`, `LuminousRabbits v0.1.29`, `LuminousSong v0.1.27`, `LuminousMilk v0.1.23`, `LuminousProhibited v0.1.27`, `LuminousAgape v0.1.28`, `LuminousDead v0.1.28`, `LuminousClown v0.1.28`).
- Synced `APP_VERSION` to **`0.2.5`**.

---

## v0.2.4

- Updated `README.md` Luminous Series table for **Lote 3 P1 Deferred FX Clocks + Performance** across all 11 ports (`LuminousRabbit v1.9.32`, `LuminousRabbits v0.1.28`, `LuminousSong v0.1.26`, `LuminousMilk v0.1.22`, `LuminousProhibited v0.1.26`, `LuminousBlack v0.1.28`, `LuminousAgape v0.1.27`, `LuminousDead v0.1.27`, `YouMeAndLuminous v0.3.22`, `LuminousMuramasa v0.1.30`, `LuminousClown v0.1.27`) — deferred `-1.f`/`-2.f` FX clocks, Confirm (`X`) transition completion without skipping unread text, `SoftText` `ColorMod` VRAM halving + `wrap_px` LRU cache, major draw-call reductions (`Black` 325->2, `Rabbit`/`Rabbits` 74->17, `Clown` 46->1, `Agape` 24->8), and autosave every 25 lines.
- Synced `APP_VERSION` to **`0.2.4`**.

---

## v0.2.3

- Updated `README.md` Luminous Series table for **Lote 2 P0 Save/Load + VRAM Fixes** across all 11 ports (`LuminousRabbit v1.9.31`, `LuminousRabbits v0.1.27`, `LuminousSong v0.1.25`, `LuminousMilk v0.1.21`, `LuminousProhibited v0.1.25`, `LuminousBlack v0.1.27`, `LuminousAgape v0.1.26`, `LuminousDead v0.1.26`, `YouMeAndLuminous v0.3.21`, `LuminousMuramasa v0.1.29`, `LuminousClown v0.1.26`) — memory-only save/load replay (zero intermediate Memory Stick I/O), `C <last_select>` branch replay, `OP_BLACKOUT`/location-cut sprite clearing, FX/camera/zoom/veil/plaque/NVL restore, Totono split loading/CRT VRAM cleanup, and `std::stable_sort` Z-order.
- Synced `APP_VERSION` to **`0.2.3`**.

---

## v0.2.2

- Updated `README.md` Luminous Series table for **Lote 1 P0 Engine Fixes** (`LuminousProhibited v0.1.24`, `LuminousAgape v0.1.25`, `LuminousDead v0.1.25`, `LuminousBlack v0.1.26`, `LuminousRabbit v1.9.30`, `LuminousRabbits v0.1.26`) — fixes `char_slot_key` collisions/pose-clones, PSP GU `>512 px` sprite clamping, `Bible Black` ghost characters, `Maggot Baits` camera double-division, and `Yosuga`/`Haruka` `OP_UPDATE` wipes.
- Synced `APP_VERSION` to **`0.2.2`**.

---

## v0.2.1

- Updated `README.md` Luminous Series table for **`LuminousRabbit v1.9.29`** (*Yosuga no Sora*) and **`LuminousRabbits v0.1.25`** (*Haruka na Sora*) — fixes ghost characters across `B*` location cuts and 4:3 sprite framing.
- Synced `APP_VERSION` to **`0.2.1`**.

---

## v0.2.0

- **Critical Windows & Linux packaging fix (`build.yml`, `packaging/appimage/build.sh`):** added **`zstandard`** (`--collect-all zstandard`) to both Windows `.exe` and Linux `.AppImage` builds so in-process **`Rebuild Scripts`** for *Totono* and *Muramasa* works reliably on all zstd-compressed NPK3 archives.
- **Full `luminous_hub.py` renovation (Windows & Linux):**
  - **Safe Windows PSP detection:** uses `GetLogicalDrives()` + `GetDriveTypeW()` (`DRIVE_REMOVABLE`/`DRIVE_FIXED`) + `SetErrorMode(SEM_FAILCRITICALERRORS)` — zero hangs or "Insert a disk" popups on empty card/optical readers.
  - **Fast USB-safe `Rebuild Scripts`:** compiles all scripts/assets on fast local disk first, then bulk-copies to the PSP with live progress bar (including Totono's `fx_loading.png`, `fx_crt.png`, and `meta_lines.txt`).
  - **Smart `Update Outdated`:** skips games already matching latest release size, catches per-game errors cleanly, and supports `--force` + `--version` in CLI.
  - **Busy lock + live `ttk.Progressbar`:** prevents concurrent double-click writes on FAT32.
  - **Zero hardcoded personal paths:** persists remembered PSP path and per-game PC source folders cleanly in `%APPDATA%/LuminousHub/config.json` (Windows) / `~/.config/LuminousHub/config.json` (Linux).
  - **UX polish:** auto-detects PSP and checks releases on startup, cross-platform fonts (`Segoe UI` / `Noto Sans`), **Open** PSP folder button, silent `CREATE_NO_WINDOW` subprocesses on Windows, hardened Windows self-update retry script, and clean CLI fallback message if `tkinter` is unavailable.
- Synced `README.md` Luminous Series table to all latest tags and bumped `APP_VERSION` to **`0.2.0`**.

---

## v0.1.32

- Documented the **deferred FX start-clock rule** in `PERF_OPTIMIZATION_PROTOCOL.md` (use `-1.f`/`-2.f` sentinels so PSP Memory Stick I/O never eats animation durations, gate blocking loading cards at the top of `render()`, and pause typewriter during `in_transition`).
- Updated `README.md` table (`YouMeAndLuminous v0.3.19`, `LuminousMuramasa v0.1.27`) and synced `APP_VERSION` to **`0.1.32`**.

---

## v0.1.31

- Documented the **PSP GU 16-pixel texture stride rule** in `PERF_OPTIMIZATION_PROTOCOL.md` (never create `1×N` / `N×1` static `SDL_Texture`s on PSP GU — use 16px-aligned widths or `8–14` solid `fill()` bands to prevent VRAM garbage stripes on real hardware).
- Updated `README.md` table (`YouMeAndLuminous v0.3.18`, `LuminousMuramasa v0.1.26`) and synced `APP_VERSION` to **`0.1.31`**.

---

## v0.1.30

- Synced bundled **`tools/totono/sq_compile.py`** with **`YouMeAndLuminous v0.3.17`** (exact PC `function_tt.nut` timings: `2000ms` `meta_loading` + `1000ms` `mosaic` = `3.0s`, `1000ms` `MetaScene` CRT eyelids, and `fx_crt.png` at `80%` alpha).
- Updated `README.md` project table and synced `APP_VERSION` to **`0.1.30`**.

---

## v0.1.29

- Synced bundled **`tools/muramasa/sq_compile.py`** with **`LuminousMuramasa v0.1.25`** (unlocking `18,248` FX instructions across all `883` Muramasa scenes: `7,468` persistent `veil_*` FX, `3,697` `OP_CAMERA` pans, `3,566` `OP_ZOOM` permille zooms, `2,214` `OP_TRANSITION` wipes incl. `blind`/`circle`/`slide_*`, `1,303` `OP_SHAKE`, overlay layer stack, and `OP_CG` deduplication).
- Updated `README.md` project table and synced `APP_VERSION` to **`0.1.29`**.

---

## v0.1.28

- Integrated lessons learned from the **`YouMeAndLuminous v0.3.15`** FX parity overhaul into **`PC_VS_PSP_TEST_PROTOCOL.md`** and **`PERF_OPTIMIZATION_PROTOCOL.md`**:
  - Nitroplus `Mware` / Proton recipe (`cd` to game dir, `PROTON_NO_ESYNC/FSYNC/NTSYNC=1`, `PROTON_USE_WINED3D=1`), `xdotool --delay 40..60`, helper bytecode auditing, unit/argument-order checks, and real call-count triage.
  - Overlay layer stack (`Delete`/`FadeDelete` + wildcards), persistent `SP` vs `EX` veil lifecycle, chained transition clocks, decoupled filters, and `X` input completing active transitions without skipping unread dialogue.
  - PSP GPU-cached 1–2 draw-call FX patterns (`mosaic` `30×17`, `circle` `60×34`, `1×28` / `28×1` feathering, lazy pre-baked `OVERLAY` CRT textures), dynamic overscan math, `--scripts-only` FX asset extraction, `/proc/$PID/status` RSS fallback, and CI/real-PSP VRAM verification checklist.
- Synced `APP_VERSION` to **`0.1.28`**.

---

## v0.1.27

- Synced bundled **`tools/totono/sq_compile.py`** and **`tools/totono/build_totono_data.py`** with **`YouMeAndLuminous v0.3.15`** (full PC FX parity: permille `Scale`, direct PSP-pixel `Move` across all CG/effect layers, `FadeDelete`/`Delete` overlay stack pop, persistent `CreateColorSP`/`EX` + `Fade` screen veil, `GameFilterTes` 8-mode `"Now Loading..."` + CRT + mosaic wipe, `MetaScene*` CRT eyelid transitions, `WorldReCreate*` 4th-wall glitch/negative flash, and fixed `Shake`/`BGPlainShake`).
- **`Rebuild Scripts`** for `YouMeAndLuminous` (`--scripts-only`) now also automatically extracts the authentic PC `fx_loading.png` (`Now Loading...`) and `fx_crt.png` (CRT aperture grille + scanlines) textures into `data/bg/` when missing.
- Updated `README.md` project table to all current latest versions and synced `APP_VERSION` to **`0.1.27`**.

---

## v0.1.26

- Added **`PERF_OPTIMIZATION_PROTOCOL.md`** — reusable performance, latency, memory, and prologue-integrity profiling protocol for all Luminous PSP ports (with `LuminousClown` prioritized first).
- Cross-linked `PERF_OPTIMIZATION_PROTOCOL.md` from `PC_VS_PSP_TEST_PROTOCOL.md`.
- Synced `APP_VERSION` to **`0.1.26`**.

---

## v0.1.25

- Synced bundled `tools/totono/sq_compile.py` with **`YouMeAndLuminous v0.3.11`** (decoupled `crt_on`/`crt_off` vs `retro_on`/`retro_off`, continuous `Scale` zoom chaining with `-1` sentinel, and real `MoveCameraN2` argument parsing).
- Synced `APP_VERSION` to **`0.1.25`**.

---

## v0.1.24

- **Critical fix:** added missing `import sys` in `luminous_hub.py` that caused **`Rebuild Scripts`** to crash with `NameError: name 'sys' is not defined`.
- Synced `APP_VERSION` to **`0.1.24`**.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.23

- Fixed `_rebuild_dead_tips_and_scripts()` to also exclude **`cg/tip/xxx*`** transparent eyelid masks (matching `LuminousDead v0.1.21`).
- Added **`LuminousClown`** PC path candidate (`Gore Screaming Show/Gore Screaming Show`).
- Synced `README.md` badges and the full Luminous Series table to all latest tags.
- Synced `APP_VERSION` to **`0.1.23`**.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.22

- Synced bundled **`tools/dead/ystb_compile.py`** and **`tools/dead/build_dead_data.py`** with **`LuminousDead` `v0.1.21`** (9 real choices, spoiler-free `DisplayName／InternalName:` speakers, `OP_ZOOM`, `OP_FADE_IN`, `em-dash`, and `cg/tip/xxx*` mask exclusion).
- Synced `APP_VERSION` to **`0.1.22`**.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.21

- Fixed PC video source lookup paths for **`LuminousDead`** (`03_Dead_Days/Dead_Days/Dead Days`) and **`LuminousAgape`** (`04_Maggot_Baits/Maggot_Baits/Maggot Baits`).
- Synced `APP_VERSION` to **`0.1.21`**.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.20

- Added **`Luminous Clown` (*Gore Screaming Show*)** as game **#11** in **Luminous Hub**.
- Added official **`NEW_PORT_PROTOCOL.md`** checklist for future Luminous Series ports.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.19

- **CRITICAL FIX for `Rebuild Scripts` (`Totono` & `Muramasa`):** fixed a path-matching bug in `--scripts-only` where `elif "/ev/" in norm or "/cg/" in norm:` swallowed every `media/cg/st/` and `media/cg/bu/` character sprite into `known_cgs`, leaving `known_sts` empty and stripping **all `OP_CHAR` sprites** from rebuilt scripts. Run **`Rebuild Scripts`** once after updating to restore all character sprites in both games!

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.18

- Extended **`Rebuild Scripts`** to support **`LuminousBlack` (`Bible Black`)** standalone on Windows and Linux (bundled `tools/black/`): extracts all `93` cropped RGBA `K*.EDT` character sprites into `data/char/` and recompiles `bb01..bb11.lrvn` with `560 OP_CHAR` calls directly onto the connected PSP.

> **Note:** No copyrighted game files are included. Supply your own PC copy of the game.

---

## v0.1.17

- Fixed **`Update Hub`** on Windows to **self-update in place** from `LuminousHub-Windows.zip` and restart automatically — no longer opens GitHub in the browser.

---

## v0.1.16

- Extended **`Rebuild Scripts`** to support **`LuminousDead` (`Dead Days`)** standalone on Windows and Linux (bundled `tools/dead/`).
- Automatically extracts any missing **`cg/tip/`** chat-bubble frames (`480×272`) and recompiles `bn.ypf` → `data/scripts/*.lrvn` without touching saves, voices, BGM, SE, or existing backgrounds/videos.

---

## v0.1.15

- **`Rebuild Scripts` now works 100% standalone on Windows and Linux** — no Python install, no Git repos, and no Linux paths required.
- Bundled the pure-Python Totono and Muramasa script compilers (`tools/totono`, `tools/muramasa`) + `cryptography` directly inside the Hub and run them in-process.
- When your PC game folder isn't auto-detected (e.g., on Windows), the Hub now asks you to pick the folder containing `script.npk` directly.

---

## v0.1.14

- Fixed PC game folder auto-detection inside `/mnt/BIG_GAMES/Dev/Luminous/Contenido/` (`10_You_and_Me_and_Her/You and Me and Her`, `02_Muramasa/Juego_Instalado`, `03_Dead_Days`, `04_Maggot_Baits`, `05_Euphoria`) so **`Rebuild Scripts`** and **`Update & Add Videos`** find every installed game automatically.

---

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
