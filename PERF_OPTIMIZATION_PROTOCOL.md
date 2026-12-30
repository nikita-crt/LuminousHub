# Protocolo de Rendimiento y Optimización — Serie Luminous

Guía estándar para **medir, diagnosticar y eliminar cuellos de botella** en cualquier port **Luminous** (especialmente en hardware real de PSP: **CPU MIPS 333 MHz mononúcleo, 32/64 MB RAM, 2 MB VRAM e I/O lento en Memory Stick**).

> Complementa a [PC_VS_PSP_TEST_PROTOCOL.md](PC_VS_PSP_TEST_PROTOCOL.md): aquel verifica *fidelidad visual/funcional*, este verifica *fluidez, memoria, latencia al pulsar `X` e integridad del prólogo*.

---

## 1. Presupuestos objetivo en PSP real

| Métrica | Meta verde | Alerta amarilla | Crítico (arreglar) |
|---|---|---|---|
| **Latencia al pulsar `X` (mismo BG/CG)** | `< 16 ms` | `16–40 ms` | `> 40 ms` |
| **Latencia al pulsar `X` (cambio de BG/CG)** | `< 80 ms` | `80–180 ms` | `> 180 ms` |
| **Frame time en reposo / efecto (1 núcleo)** | `< 16.7 ms` (60 fps) | `16.7–33 ms` (30 fps) | `> 33 ms` |
| **Decodes `IMG_Load` repetidos del mismo BG/CG** | `0` | `1–2` por escena | `>= 3` o en cada línea |
| **Texturas vivas en VRAM** | `<= 2 MB` (`~4` capas `480×272`) | `2–4 MB` | `> 4 MB` (swapping) |
| **Memoria RSS (build nativo `480×272`)** | `< 24 MB` | `24–40 MB` | `> 40 MB` |
| **Warnings de compilación (`-Wall`)** | `0` | — | `>= 1` |

---

## 2. Fase A — Auditoría estática de scripts y assets (antes de correr)

1. **Integridad del prólogo y orden de escenas:**
   - Comparar `order.txt` / primer escenario cargado en `start()` contra el primer script real que ejecuta el `.exe` de PC.
   - Contar líneas, speakers, decisiones (`OP_ADD_SELECT`/`OP_START_SELECT`), BGs/CGs y opcodes FX (`OP_FLASH`, `OP_CAMERA`, `OP_SHAKE`, `OP_ZOOM`, `OP_FX`, `OP_TRANSITION`) en los `.lrvn` del prólogo vs el script fuente.
   - Detectar **opcodes ignorados o vacíos** en el compilador (`tools/*_compile.py`) que expliquen escenas o efectos faltantes.
2. **Búsqueda de recargas redundantes en `.lrvn`:**
   - Detectar secuencias consecutivas `OP_BG(x) ... línea ... OP_BG(x)` o `OP_CG(x)` idénticos sin cambio real de imagen (en PSP cada `IMG_Load` desde Memory Stick cuesta **50–250 ms**).
   - Verificar que `VnEngine::set_bg()` y `VnEngine::set_char()` tengan **early-return** cuando `name == current_name` y no esté en fade/blackout.
3. **Auditoría de assets en `data/`:**
   - Confirmar que **todos** los PNG en `data/bg/` estén en `480×272` exactos (sin sobredimensionar) y sin archivos fantasma o máscaras de transparencia opacas.
   - Verificar que `data/char/` no supere el tamaño necesario para `272px` de altura.
   - Revisar si `voice.pak` / `bgm/` abren/cierran archivos en cada línea sin caché.

---

## 3. Fase B — Profiling en ejecución (1 núcleo, `480×272`)

Compilar un binario Linux con `-O2` (o `-g -O2` para `perf`/flamegraphs) y correrlo atado a **1 solo núcleo**:

```bash
Xvfb :98 -screen 0 480x272x24 >/dev/null 2>&1 &
SDL_AUDIODRIVER=dummy DISPLAY=:98 taskset -c 0 ./port_linux
```

Medir con instrumentación ligera (log temporal `perf.log`, **nunca** commitearlo):
1. **Latencia por pulsación de `X`** (enviar 50–100 pulsaciones `Return`/`x` en el prólogo y primera escena con personajes):
   - Registrar `dt_advance_ms` (desde que llega el evento de entrada hasta que termina `run_until_pause()` + primer `render()`).
   - Separar en **sin cambio visual** vs **cambio de BG/CG/sprite/audio**.
2. **Frame time por subsistema** (imprimir si `> 16 ms`):
   - `t_bg_load_ms` (`set_bg` / `IMG_Load` / upload a textura)
   - `t_char_load_ms` (`set_char` / cálculo `bottom_pad` por escaneo de píxeles)
   - `t_text_wrap_ms` (`wrap_px` y rasterización TTF)
   - `t_audio_ms` (`play_bgm` / `play_se` / `play_voice`)
   - `t_render_ms` (`render()` total, incluyendo overlays CRT/gradientes/halos)
3. **Estadísticas obligatorias:** reportar `p50`, `p95`, `p99`, `max`, cantidad de `IMG_Load` por minuto y `max RSS` (`/usr/bin/time -v`, o en sistemas sin `time`, leer `/proc/$PID/status` → `VmHWM`/`VmRSS` y `ps`).

---

## 4. Fase C — Catálogo de cuellos de botella típicos (Luminous)

| Síntoma en PSP | Causa probable | Fix estándar |
|---|---|---|
| **Tirón de 100–300 ms cada que pulsas `X`** | `OP_BG`/`OP_CG` repetido recarga el PNG desde disco | Early-return en `set_bg()` / `set_char()` si el stem ya está activo; no re-emitir BGs idénticos en el compilador |
| **Tirón al aparecer un personaje** | Escaneo CPU de `bottom_pad` en superficie completa en cada `set_char()` | Cachear `bottom_pad` por stem (o precomputar), no re-escanear al restaurar el mismo sprite |
| **Caída a 15–25 fps con caja de texto o efectos** | Loops `SDL_RenderDrawLine`/`ui_fill` por fila (feathering, halos, scanlines CRT, mosaic de 500+ rects) o `TTF_RenderUTF8_Blended` cada frame | Cachear texturas GPU **siempre con ancho múltiplo de 16 px** (`>= 16px`, nunca `1×N`/`N×1` porque el GU de PSP corrompe el stride con basura de VRAM): `mosaic` (`32×18` `STREAMING`), `circle` iris (`64×36` `STREAMING`), CRT pre-horneado (`480×272` RGBA *lazy* + `release_vram()`), y para degradados/feathers cortos usar `8–14` bandas `fill()` de `2–4px` (cero VRAM y cero riesgo GU) |
| **Bordes negros al hacer paneo/shake de cámara** | Overscan insuficiente o doble división de coordenadas entre compilador y motor | Definir una sola unidad en el opcode (`px PSP`), quitar divisiones heredadas en `set_camera()`, y aplicar overscan matemático dinámico: `req_zoom = 1.02 + 2 * |d| / dim` |
| **FX / fades / shakes se sienten recortados o muy rápidos solo en PSP real** | Relojes de inicio sellados con `last_elapsed_` antes de `IMG_Load()` / audio (el I/O de Memory Stick consume 150–350 ms antes del primer frame) | Usar centinelas diferidos (`-1.f` / `-2.f`) en todos los relojes FX para iniciarlos en el **primer frame renderizado tras el I/O**; renderizar pantallas bloqueantes (`loading_active_`) al inicio de `render()` y pausar el typewriter durante `in_transition` |
| **Falta de VRAM en escenas con efectos grandes** | Texturas FX `480×272` (`~510 KB` c/u sin comprimir) siempre residentes junto a CG + 2 sprites + fuente | Carga *lazy* (`ensure_fx_textures()`), liberación explícita en `release_vram()` y `~VnEngine()`, y verificar pico de VRAM en PSP real |
| **Pausa breve al cambiar de línea con voz** | Abrir/decodificar Ogg Vorbis o seek lento en `voice.pak` | Mantener el descriptor de `PakArchive` abierto (índice en RAM); no reabrir `voice.pak` en cada línea |
| **Prólogo incompleto / faltan escenas o FX** | El compilador salta funciones/subrutinas del prólogo o ignora comandos de FX/cámara | Auditar `order.txt` y el script inicial en PC; mapear comandos reales a opcodes (`OP_BG`, `OP_CHAR`, `OP_FLASH`, `OP_CAMERA`, `OP_SHAKE`, `OP_ZOOM`, `OP_TRANSITION`) |
| **Micro-tirones cada N líneas** | `save_progress()` / escritura a `save.dat` o `read_hashes` en disco síncrona | Guardar solo en puntos seguros (cambio de escena / menú / cada 25–50 líneas), no en cada `X` |
| **Colorimetría azul o sprites al revés** | Conversión BGR/RGB o flip vertical faltante en extractor (`BMP`/`DWQ`/`WGQ`) | Verificar en el extractor del juego (`tools/build_*_data.py`), nunca compensar con shaders |

---

## 5. Fase D — Reporte de optimización (Antes vs Después)

Cada sesión de optimización debe cerrar con un reporte breve con:
1. **Tabla Antes vs Después** (`p50`, `p95`, `max` al pulsar `X`, `IMG_Load`/escena, `RSS MB`, fps en efectos).
2. **Lista de fixes reales aplicados** (archivos y commits exactos, cero hardcodes por escena).
3. **Estado del prólogo** (escenas/FX presentes vs faltantes respecto a PC).
4. **Verificación final:** compilación limpia con `0` warnings, `kVersion == APP_VERSION == README badge == git tag`, `RELEASE_NOTES.md` actualizado **antes** del tag, build real de PSP (`EBOOT.PBP`) comprobado en CI/hardware cuando no haya `psp-g++` local, y limpieza de `/mnt/BIG_GAMES/Dev/_tmp/<juego>_perf/`.

---

## 6. Prioridad actual de aplicación

1. **`LuminousClown` (*Gore Screaming Show*)** — prioridad máxima: auditar prólogo incompleto, recargas en cada `X`, `t_char_load_ms` / `t_bg_load_ms` y mapeo de FX del motor `SPT`/`DWQ`.
2. **`YouMeAndLuminous` (*Totono*)** — verificar `p95`/`max` en secuencias con CRT + `Scale` + `MoveCameraN2`.
3. **`LuminousMuramasa`** — verificar `p95` en modo NVL + minijuego Magic Cube.
