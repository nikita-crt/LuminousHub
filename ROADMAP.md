# Luminous Series — Architecture & Maintainability Roadmap

Notes from real maintenance across all 10 Luminous ports (PSP + Linux + Windows).
Goal: turn 10 near-duplicate repos into a small, readable, maintainable C++ codebase where fixing one bug fixes it everywhere.

## What Makes the Codebase Feel Human
1. **Small, focused modules:** break up 2,600–3,000 line files (`src/main.cpp`, `src/vn_engine.cpp`) by responsibility.
2. **One shared core:** avoid copy-pasting the same fix across 6–10 repositories (e.g., `ARGB8888` logo fix, `Update Launcher`, `pl_mpeg` integration, `.desktop` metadata).
3. **Comments explain *why*, not *what*:** drop hype/marketing comments (`"Ultra-fast PSP path!"`, `"~14x smaller!"`) and keep short technical notes where something isn't obvious (e.g., why RGB565 is used for PSP VRAM or why `-bf 0` disables B-frames).
4. **Honest, concise docs & commits:** short READMEs with real build steps and known limitations; plain commit messages (`Fix swapped R/B logo colors`).
5. **Fast, focused tests:** small unit tests for script compilers, `ascii_stem()`, choice branching, and PSP path detection so regressions are caught before shipping.

## Phases

### Phase 1 — Shared Core (`LuminousCore`)
- [x] Create `/mnt/BIG_GAMES/LuminousCore` on HDD and publish to `github.com/nikita-crt/LuminousCore`
- [x] Define per-game metadata in `games/*.json` (slug, title, engine, colors, movie sources, script thresholds)
- [x] Extract shared Python launcher helpers into `setup_base.py` (PSP detection, HDD staging, self-updater, MPEG-1 video conversion)
- [x] Move canonical `mpeg_player.hpp`, `mpeg_player.cpp`, and `pl_mpeg.h` into `core/`
- [x] Add `tests/test_core.py` for config validation, version parsing, and PSP path logic

### Phase 2 — Pilot Cleanup (`YouMeAndLuminous`)
- [x] Add `tests/test_sq_compile.py` (tests `ascii_stem`, `OP_TEXT` order, 4-arg `OP_CHAR`, choice branching, `SetChoice00` narration)
- [x] Clean hype/exaggerated comments in `src/mpeg_player.hpp`, `src/mpeg_player.cpp`, and `src/main.cpp`
- [x] Extract `Screen::MoviePlayer` and `LrmvReader` from `src/main.cpp` into `src/movie_screen.{hpp,cpp}`
- [x] Extract `ThumbCache` from `src/main.cpp` into `src/thumb_cache.{hpp,cpp}`
- [x] Extract save/load persistence from `src/vn_engine.cpp` into `src/vn_saves.cpp` (done across all 6 HDD repos)
- [x] Extract audio & voice streaming into `src/vn_audio.cpp` + `src/vn_audio_internal.hpp` (done across all 6 HDD repos)
- [x] Extract rendering (`render_choices`, `render_backlog`, `render_quick_bar`, `draw_styled_textbox`, `render`) into `src/vn_render.cpp` (done across all 6 HDD repos; `vn_engine.cpp` down to ~1,375 lines)
- [x] Extract VM execution & scenario loading (`str`, `resolve_scenario_name`, `eval_condition`, `load_scenario`, `start`, `run_until_pause`, `move_choice`, backlog controls, `advance`, `step_scenario`) into `src/vn_vm.cpp` (done across all 6 HDD repos; `vn_engine.cpp` now 988–999 lines)
- [x] Add compiler unit tests for YU-RIS (`tests/test_ystb_compile.py` in `LuminousProhibited`, `LuminousAgape`, `LuminousDead`) and ActiveSoft (`tests/test_hgo_compile.py` in `LuminousBlack`) — 24/24 tests passing across all 6 HDD repos

### Phase 3 — Converge All 10 Ports
- [x] Modularize `LuminousMuramasa`, `LuminousProhibited`, `LuminousAgape`, `LuminousDead`, and `LuminousBlack` (`movie_screen`, `thumb_cache`, `vn_saves`)
- [x] Migrate `LuminousRabbit`, `LuminousRabbits`, `LuminousSong`, `LuminousMilk` (`src/vn_render.cpp`, `src/vn_vm.cpp`, compiler unit tests, and CI `tests` job)
- [x] Vendor shared `tools/setup_base.py` into all 10 repos and wire `setup_gui.py` + PyInstaller (`build.yml` / `build.sh`) to import from it

### Phase 4 — Docs & CI Hygiene
- [x] Trim per-repo `README.md` to clear, concise developer/user guides (all 6 HDD repos already 74–82 lines)
- [x] Run `unittest` for every compiler in GitHub Actions before/alongside building `EBOOT.PBP`, Windows, and Linux (`tests` job + `src/vn_vm.cpp` wired into `build.yml` and `packaging/appimage/build.sh` across all 6 HDD repos)
- [x] Keep `.desktop` metadata generated from `game.json` (`LuminousCore/games/*.json`) via `tools/gen_desktop.py` so copy-paste bugs (`Luminous Dead Setup`) cannot happen again
