# Protocolo de Testeo PC vs PSP — Serie Luminous

Guía estándar reutilizable para comparar cualquier port **Luminous** contra su juego original de PC usando capturas reales, **sin adivinar efectos ni hardcodear escenas**.

---

## 1. Principios
1. **PC real con Proton** (`GE-Proton10-34` con `PROTON_USE_WINED3D=1` + `SDL_VIDEODRIVER=x11`) dentro de `Xvfb` headless.
2. **Port PSP real compilado nativo Linux (`480×272`)** y ejecutado atado a **1 solo núcleo** (`taskset -c 0`) para aproximar condiciones de CPU de PSP.
3. **Nunca** usar `pkill -f` con un string que aparezca en el propio comando (mata el subshell); usar PIDs explícitos y displays únicos (`:96`, `:97`, `:99`).
4. **Cero assets con copyright en repos**: todo vive en `/mnt/BIG_GAMES/Dev/_tmp/<juego>_cmp/` y se limpia al terminar.

---

## 2. Fase A — Preparar datos y binario nativo PSP
1. Compilar scripts (`LRVN`) con el compilador real del port en `_tmp/<juego>_cmp/data/scripts/`.
2. Extraer únicamente los BGs/CGs/sprites referenciados por los primeros escenarios (`order.txt`) redimensionados a resolución PSP (`480×272`), en la estructura exacta que espera `src/vn_engine.cpp` (`data/bg/`, `data/char/`).
3. Copiar una fuente `.ttf` del sistema a `data/font.ttf` y `assets/font.ttf`.
4. Compilar el binario nativo:
   ```bash
   g++ -std=c++17 -O2 src/*.cpp \
     $(pkg-config --cflags --libs sdl2 SDL2_image SDL2_mixer SDL2_ttf) \
     -lvorbisfile -lvorbis -logg -lz -lpthread -lm \
     -o /mnt/BIG_GAMES/Dev/_tmp/<juego>_cmp/port_linux
   ```

---

## 3. Fase B — Captura del juego original de PC (Proton)
```bash
STEAM_COMPAT_CLIENT_INSTALL_PATH="$HOME/.local/share/Steam" \
STEAM_COMPAT_DATA_PATH="/mnt/BIG_GAMES/Dev/_tmp/proton_<juego>" \
PROTON_USE_WINED3D=1 \
PROTON_ENABLE_NVAPI=0 \
SDL_VIDEODRIVER=x11 \
DISPLAY=:96 \
"$HOME/.local/share/Steam/compatibilitytools.d/GE-Proton10-34/proton" run "<RUTA_EXE>"
```
- Esperar la ventana con `xdotool search --onlyvisible --name "."` y verificar geometría real con `xdotool getwindowgeometry --shell "$WIN"` (no asumir `1280×720` ni `(0,0)` — muchos motores YU-RIS/Wine abren `1024×768` o `1152×720` desplazados).
- Si la ventana está desplazada, moverla a `(0,0)` con `xdotool windowmove` o calcular clics relativos a `+$X+$Y`. Usar clics sostenidos (`mousedown 1; sleep 0.25; mouseup 1`) en motores que pollean mouse por frame (ej. YU-RIS).
- Avanzar con `Return` / clic / `Control_L` (skip) para capturar **al menos**:
  1. Arranque, aviso legal y menú principal.
  2. Primeras escenas de narración (verificar si usa modo **NVL** o **ADV**).
  3. **Primera decisión interactiva real** (anotar texto exacto, estilo de banner y navegación).
  4. **Primeros personajes en pantalla** (sprite solo y 2+ sprites si aplica, expresión facial + diálogo con nombre de speaker).
  5. **Al menos 1 efecto de pantalla o transición real** (fade, zoom, paneo, shake, flash o filtro CRT).
- Recortar capturas al área exacta del juego (`import -window root -crop "${W}x${H}+${X}+${Y}" +repage`).
- Si un motor DirectDraw antiguo da pantalla negra con `wined3d`, usar `Direct3D\renderer=gdi` + `WINEDLLOVERRIDES="ddraw=b"`.
- **Si un `.exe` falla o crashea en Proton/Wine:** antes de darlo por bloqueado, **buscar en la web** la mejor manera de correrlo en Linux (versiones de Proton/Wine, `winetricks`, overrides DLL, locales, flags de motor o parches problemáticos) y probarlo en un prefix temporal aislado.
- **Receta verificada para Nitroplus `Mware` (`You and Me and Her / Totono`):**
  - Hacer **`cd` a la carpeta real del juego** antes de invocar `proton run "./totono_en.exe"` (si no, `Mware.dll` no encuentra los `.npk`).
  - Usar `PROTON_NO_ESYNC=1 PROTON_NO_FSYNC=1 PROTON_NO_NTSYNC=1 PROTON_USE_WINED3D=1` con `GE-Proton10-34`.
  - Si se necesitan capturas de escenas tardías (ej. `a0113` CRT / 4ta pared), avanzar con `Control_L` sostenido o save temporal para no quedarte solo en el prólogo.
- **Receta verificada para Kirikiri2 (`Yosuga no Sora`, `Haruka na Sora`, etc.):**
  - `LANG=ja_JP.UTF-8 LC_ALL=ja_JP.UTF-8` (requiere `ja_JP.UTF-8` generado con `locale-gen`).
  - Instalar **`devenum`** y **`quartz`** (`winetricks -q devenum && winetricks --force -q quartz`) en el prefix temporal de `GE-Proton10-34`.
  - Si hay un parche tipo `win11fix_*.xp3`, probar **excluyéndolo vía symlinks temporales** (sin tocar la carpeta original del usuario).

---

## 4. Fase C — Captura del port PSP (1 núcleo, `480×272`)
```bash
Xvfb :99 -screen 0 480x272x24 >/dev/null 2>&1 &
rm -f data/save.dat data/settings.ini
SDL_AUDIODRIVER=dummy DISPLAY=:99 taskset -c 0 ./port_linux
```
- Capturar keyframes equivalentes 1-a-1 a los de PC en `psp_shots/`: título, narración NVL/ADV, **decisión interactiva**, **personajes con diálogo**, y **efecto/transición** (guardar `run.log`).
- Al enviar teclas con `xdotool` a un port SDL2, usar **`--delay 40..60`** (sin delay el poll loop de 60 Hz puede perder pulsaciones).
- Auditar por script Python los archivos `.lrvn` compilados **y los helpers del motor original** (ej. `media/script/function/*.nut`):
  - **Contar llamadas reales primero:** priorizar opcodes frecuentes y no perder tiempo en funciones con `0` usos activos.
  - **No asumir unidades ni orden de argumentos:** confirmar `permille` (`1000=100%`) vs `%`, orden `(ms, amp)` en shakes, y valores centinela (`0` = detener/instantáneo, `-1` = zoom continuo).
  - **Decisiones:** contar `OP_ADD_SELECT(16)` / `OP_START_SELECT(17)` y comparar contra el script original (detectar si el compilador está saltando elecciones como `ES.SEL.SET` o `SELECT`).
  - **Screen effects / cámara:** verificar el número de línea exacto donde disparan `OP_FLASH(22)`, `OP_CAMERA(27)`, `OP_SHAKE(32)`, `OP_ZOOM(33)`, `OP_FX(34)` y `OP_TRANSITION(35)`.
  - **Build PSP real:** si no hay `psp-g++` local, verificar el build de `EBOOT.PBP` en GitHub Actions / CI.
  - **Versión:** confirmar que `kVersion` en `src/main.cpp` coincide con `APP_VERSION`, badge de `README.md`, `RELEASE_NOTES.md` y el último tag de git.

---

## 5. Checklist obligatoria de comparación PC vs PSP
| Categoría | Qué revisar **BIEN** |
|---|---|
| **Aspect ratio / encuadre** | `4:3` (`640×480` / `1024×768`) vs `16:10` (`1152×720`) vs `16:9` (`1280×720`). ¿Opción `Screen Mode` con `Original 4:3` default si el juego es `4:3`? ¿Caja ajustada al área `4:3` (`362px`)? |
| **Personajes cara a cara** | **Escala y encuadre** (altura de cabeza/hombros respecto a PC, corte inferior flush), posición X/Y, **expresiones faciales** por línea, orientación/colorimetría (RGB vs BGR), layering y distribución de **2+ sprites simultáneos**. |
| **Decisiones interactivas** | ¿Aparecen **TODAS** las decisiones reales de la historia en los `.lrvn`? ¿Se omiten solo prompts de dev/prólogo si corresponde? Comparar **estilo visual** (banner ahumado, botón, selección), wrapping y navegación arriba/abajo/confirmar. |
| **Detalles visuales** | Modo **NVL** (arriba, acumulación de párrafos, viñeta suave) vs **ADV** (abajo), caja `Original` (feathering/degradado/bordes/opacidad), **indicador de avance auténtico** (nunca dejar el cursor heredado de otro port), nombre de speaker (flotante vs pestaña/oculto), tipografía, **em-dash (`—`)** en vez de `--`, y limpieza de marcadores de control (`§`). |
| **Versión y HUD** | `kVersion` sincronizado con el último tag; `show_quick_bar` / `show_status_pill` / mini-iconos de voz y estado sin solaparse. |
| **Screen effects BIEN** | Compilados desde el script/bytecode **real** (cero hardcode por escena). Probar **inicio, duración y fin exacto** de: fades/crossfades (¿se oculta la caja durante `bg_fade_active_ || trans_active_`?), **`OP_SHAKE`**, **`OP_ZOOM`**, **`OP_CAMERA` (paneos sin doble división `/16` `/20` y con overscan dinámico sin bordes negros)**, **`OP_FLASH`**, **`OP_FX` (filtros desacoplados, ej. CRT vs caja retro vs glitch)**, **`OP_TRANSITION` (reloj encadenado `trans_start_ = -1.f` tras `loading_active_`)**, pila de overlays (`Delete`/`FadeDelete` + wildcards restaurando el BG base), distinción *veil* persistente (`SP` opaco) vs transparente (`EX` + `Fade`), y que pulsar `X` durante carga/transición la termine sin saltarse diálogo no leído. |
| **Flujo y rendimiento (1 núcleo)** | Prólogo correcto, orden de escenas, fluidez al pulsar `X` (detectar decodes `OP_CG` repetidos), cero `SIGABRT`/crashes al iniciar. Para profiling profundo usar [PERF_OPTIMIZATION_PROTOCOL.md](PERF_OPTIMIZATION_PROTOCOL.md). |

---

## 6. Fase D — Roadmap, fixes y cierre
1. Listar diferencias en orden de impacto (con links a capturas).
2. Priorizar: **1) bugs de gameplay/imagen → 2) caja de texto y UI → 3) ocultado en transiciones → 4) efectos/cámara desde bytecode real**.
3. En cada iteración: actualizar `RELEASE_NOTES.md` **antes** del tag, compilar `EBOOT.PBP`, re-capturar para verificar, commit/tag/push como `nikita-crt`. Si el compilador necesita texturas FX derivadas nuevas (ej. `fx_loading.png`, `fx_crt.png`), extraerlas también en modo `--scripts-only` y sincronizar los scripts en `LuminousHub/tools/<juego>/` para no obligar a reinstalar todos los CGs.
4. Limpiar `/mnt/BIG_GAMES/Dev/_tmp/` al terminar.

---

## 7. Fase E — Reporte Final (Screenshots Cara a Cara + Análisis)
Antes de dar por cerrado el testeo, generar **siempre** un reporte final (en respuesta o artifact `.md`) que incluya:
1. **Tabla comparativa cara a cara** con las capturas reales de PC (Proton) vs port PSP (`480×272`, 1 núcleo `taskset -c 0`), cubriendo **título, narración, decisión, personajes y screen effects**:
   ```markdown
   | Momento | PC (Proton) | PSP (1 núcleo, 480×272) | Estado |
   |---|---|---|---|
   | Arranque / Título | ![PC](pc_01.png) | ![PSP](psp_01.png) | Exacto / Parcial / Falta |
   | Narración (NVL / ADV) | ![PC](pc_04.png) | ![PSP](psp_04.png) | ... |
   | Decisión interactiva | ![PC](pc_06.png) | ![PSP](psp_06.png) | ... |
   | Personaje(s) + diálogo | ![PC](pc_08.png) | ![PSP](psp_08.png) | ... |
   | Screen effect / Transición | ![PC](pc_10.png) | ![PSP](psp_10.png) | ... |
   ```
2. **Análisis de diferencias** clasificado en:
   - **Coincidencias exactas** (timing, textos, proporción, assets, expresiones).
   - **Diferencias visuales** (caja de texto, feathering, cursor de avance, fuente, em-dash, escala/posición de sprites, estilo de decisiones).
   - **Diferencias funcionales / faltantes** (decisiones faltantes en `.lrvn`, screen effects, zoom/paneos de cámara, `kVersion`, audio).
   - *(Nunca adjuntar capturas explícitas NSFW en el reporte; resumir solo layout/UI.)*
3. **Siguientes pasos priorizados** (qué se corrige primero y qué se deja para después).
4. **Limpieza confirmada:** indicar que no quedaron procesos colgados (`Xvfb` / `wine` / `proton`) ni carpetas temporales pesadas.
