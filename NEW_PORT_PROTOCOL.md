# Protocolo Oficial — Nuevo Port Luminous

Checklist paso a paso basado en todo lo aprendido en los primeros **11 proyectos** (`LuminousRabbit`..`LuminousClown`) para que ningún port salga con colores heredados, bugs de sprites, audio que trabe la PSP o releases mal formateados.

---

## 1. Reconocimiento del juego (PC)
- [ ] Identificar motor, archivos y rutas en `/mnt/BIG_GAMES/Dev/Luminous/Contenido/<Nombre>/`.
- [ ] Revisar formatos de:
  - **Fondos / CGs / Sprites** (y si tienen máscara alfa separada, color-key o padding transparente horizontal).
  - **BGM / SE / Voces** (verificar si ya son Ogg Vorbis para copiar directo sin recodificar).
  - **Videos** (`.mpg`/`.wmv`/`.ogv` → LRMV optimizado para PSP).
  - **Scripts** (texto plano, bytecode, XOR, clave AES, etc.).
- [ ] **Buscar títulos reales del OST** en archivos de extra/música/scripts (ej. `listenbgmlist.xtx`, `sys_extra_media.nut`) para el reproductor de música.
- [ ] **Buscar eventos especiales / minijuegos / pantallas propias**:
  - Celulares/keypads (`Totono` → `OP_PHONE`), puzzles (`Muramasa` → `OP_CUBE`), avisos/filtros de contenido (`Saya no Uta` → `Gore Filter`), placas de fecha/lugar (`Bible Black`), tarjetas `cg/tip/` (`Dead Days`).
- [ ] **Buscar SEs pesados (`> 320 KB`)** en el archivo de sonido: en PSP `Mix_LoadWAV()` decodifica todo a PCM en RAM.

---

## 2. Scaffold y herramientas Python puras
- [ ] Clonar desde el repo modular más limpio (`LuminousBlack` / `LuminousClown`) **sin `.git`** ni assets de otros juegos.
- [ ] Borrar **inmediatamente** los placeholders de `assets/` y `docs/screenshots/` heredados.
- [ ] Crear `game.json`, `tools/<arch>_extract.py`, `tools/<script>_compile.py`, `tools/build_<slug>_data.py`, `tests/test_<script>_compile.py`.
- [ ] **Cero assets con copyright ni líneas de diálogo reales** en el repo ni en los tests.
- [ ] Soporte **`--scripts-only`** (o `--chars-and-scripts-only`):
  - **CUIDADO con el orden de rutas:** evaluar `/st/`, `/bu/`, `/stand/` **ANTES** de `/ev/` o `/cg/` para no vaciar `known_sts` y perder todos los `OP_CHAR`.
- [ ] **Sprites `char/`**: recortar padding transparente horizontal (`getbbox()`), escalar a `272 px` de alto y usar `ascii_stem()` con prefijo determinístico de 4 chars (sin `'c'` inicial).
- [ ] **Audio**: mantener `kMaxSeOggBytes = 320L * 1024L` en `play_se()` y `play_env_se()` de `src/vn_audio.cpp`.
- [ ] **Unit tests** mínimos (`unittest`) pasando al 100%.

---

## 3. Auditoría de escenas, personajes, CGs y audio
- [ ] Verificar con script en las salidas `.lrvn` reales:
  - `OP_TEXT` > 0 y sin bytes de control/basura al inicio de línea.
  - `OP_CG` > 0 y todos los fondos existen en `data/bg/`.
  - `OP_CHAR` > 0 y todos los sprites existen en `data/char/` (**si `OP_CHAR == 0`, revisar qué opcode/macro del motor original dibuja sprites**).
  - `OP_CLEAR_CHAR` se emite en `black`, `white` y Event CGs.
- [ ] Verificar `is_event_cg_name()` y `is_event_cg_entry()` en **los 4 archivos**:
  - `src/vn_vm.cpp`
  - `src/vn_engine.cpp`
  - `src/vn_saves.cpp`
  - `src/main.cpp` (para que la pestaña **Event CG** de la galería no quede en `0` y excluya tarjetas utilitarias `black`/`white`).
- [ ] Verificar que **todas** las rutas/capítulos de `main.cpp` existan como `.lrvn`.
- [ ] Verificar que no queden referencias al nombre del juego base (`LuminousBlack`, `Bible Black`, `bb01`, etc.).

---

## 4. Identidad visual y personalización completa
- [ ] **Logo & XMB acordes a la serie Luminous**:
  - `assets/ICON0.PNG` (`144×80`) — logo/emblema limpio sobre el fondo característico.
  - `assets/PIC1.PNG` (`480×272`) — **todo el texto, divisor y arte alineados a la DERECHA** para que el ícono del XMB nunca tape nada.
  - `assets/logo_120.png` + `src/logo_data.h` regenerados desde el logo nuevo.
- [ ] **Par de temas propios** en `src/theme.cpp` (prohibido dejar `Clinical White` o `Sora Summer` heredados):
  - 1 tema **oscuro** acorde al juego.
  - 1 tema **claro** acorde al juego.
- [ ] **Caja de diálogo `Original`** fiel al juego de PC (y con `Display Font` override + `gui_font_scale` que quepa en `480×272`).
- [ ] **Selector de decisiones** (`render_choices()` en `src/vn_render.cpp`) con paleta propia (no azul heredado).
- [ ] **Backlog** (`render_backlog()` en `src/vn_render.cpp`) con paleta propia en **oscuro y claro**.
- [ ] **Reproductor de música** (`src/music_player.cpp`): fondo/deck propio y **títulos reales del OST** si existen.
- [ ] **Galería / Museo**: categorías limpias (`All CG`, `Event CG`, `Scenery`, `Unlocked`, `Sprites`) y sin archivos basura.
- [ ] **Auto Mode**: sin flicker de 1 frame + toggle `Auto: Wait for Voice`.
- [ ] **Transiciones / efectos**: fades de BGM (`450 ms` in / `350 ms` out), crossfade de BG y efectos propios ligeros (ej. CRT/loading/shake/placas si el juego los usa).

---

## 5. Launcher (Windows + Linux) y LuminousHub
- [ ] `tools/setup_gui.py`:
  - `APP_VERSION` sincronizado con el tag.
  - Auto-updater real en Windows que descargue **`<Juego>-Windows-and-PSP.zip`**, extraiga `<Juego>Setup.exe` + `EBOOT.PBP`, haga swap con `.bat` y se relance solo.
  - Botón de **fix/rebuild** si el juego tiene sprites/tips/scripts especiales.
  - Captura de `stdout`/`stderr` en cualquier subproceso externo (ej. `EntisCli.exe`, `ffmpeg`).
  - Compatibilidad **Windows .NET Framework 4.x** en cualquier helper C# (ej. usar `TrimEnd(new char[] { '\0' })`, nunca `TrimEnd(char)`).
- [ ] `packaging/appimage/build.sh` genera `.desktop` desde `game.json` (`tools/gen_desktop.py`).
- [ ] **Agregar el nuevo juego a `LuminousHub`**:
  - Lista `PROJECTS` + color de barra + `min_scripts`.
  - Detección automática en `/mnt/BIG_GAMES/Dev/Luminous/Contenido/`.
  - `tools/<slug>/` empaquetado si requiere `Rebuild Scripts` standalone.

---

## 6. Build, privacidad y Release (Regla estricta)
- [ ] Compilar **PSP `EBOOT.PBP`** en HDD (`TMPDIR=/mnt/BIG_GAMES/Dev/_tmp`) con `0` errores y borrar `build_psp/` al terminar.
- [ ] Correr unit tests y `python3 -m py_compile` en `tools/*.py`.
- [ ] Commitear estrictamente como `nikita-crt <259492821+nikita-crt@users.noreply.github.com>`.
- [ ] **SIEMPRE actualizar `RELEASE_NOTES.md` con la sección exacta `## vX.Y.Z` *ANTES* de crear y pushear el tag git** (si no, GitHub Actions publica un release sin Markdown).
- [ ] Verificar que **GitHub Actions** termine en verde (`completed | success`) para PSP, Linux AppImage y Windows `.zip`.

---

## 7. Validación obligatoria: Protocolo PC vs PSP
- [ ] **Al terminar el port**, continuar **siempre** con [`PC_VS_PSP_TEST_PROTOCOL.md`](./PC_VS_PSP_TEST_PROTOCOL.md):
  - Correr el juego original de PC bajo **Proton** (`GE-Proton10-34`) en `Xvfb` headless.
  - Correr el build nativo `480×272` del port atado a **1 solo núcleo** (`taskset -c 0`).
  - Generar el **reporte final con screenshots cara a cara** y el **análisis de diferencias** (coincidencias exactas, visuales, funcionales/faltantes y siguientes pasos).
  - Confirmar **0 procesos colgados** (`Xvfb` / `wine` / `proton`) y temporales limpios.
