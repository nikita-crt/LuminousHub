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
- Esperar la ventana con `xdotool search --onlyvisible --name "."`.
- Avanzar con `Return` / clic y capturar `12` keyframes en `pc_shots/pc_01.png .. pc_12.png` con `import -window root`.
- Si un motor DirectDraw antiguo da pantalla negra con `wined3d`, usar `Direct3D\renderer=gdi` + `WINEDLLOVERRIDES="ddraw=b"`.

---

## 4. Fase C — Captura del port PSP (1 núcleo, `480×272`)
```bash
Xvfb :99 -screen 0 480x272x24 >/dev/null 2>&1 &
rm -f data/save.dat data/settings.ini
SDL_AUDIODRIVER=dummy DISPLAY=:99 taskset -c 0 ./port_linux
```
- Capturar `12` keyframes equivalentes en `psp_shots/psp_01.png .. psp_12.png` (y guardar `run.log`).
- Verificar además por script Python el número de línea exacto donde disparan los opcodes de efecto (`OP_FLASH`, `OP_CAMERA`, `OP_SHAKE`, `OP_ZOOM`, `OP_FX`, `OP_TRANSITION`).

---

## 5. Checklist de comparación PC vs PSP
| Categoría | Qué revisar |
|---|---|
| **Aspect ratio / encuadre** | 16:9 vs 4:3 (¿imágenes estiradas o pillarbox correcto?) |
| **Caja de texto (`Original`)** | Forma, degradado/opacidad, bordes, posición, altura sin clipping |
| **Tipografía y hablante** | Contraste, serif/sans, nombre del personaje, margen, typewriter |
| **Indicadores** | Chevron / cursor de avance, `SKIP`/`AUTO`, barra rápida |
| **Visibilidad en transiciones** | ¿Se oculta la caja durante fades de BG / transiciones? |
| **Personajes y CGs** | Orientación, colorimetría (RGB vs BGR), layering, overlays |
| **Efectos de pantalla** | Inicio y **fin exacto** (CRT, flash, shake, zoom, paneos `Move`) |
| **Flujo y decisiones** | Prólogo correcto, orden de escenas, menús de elección |
| **Rendimiento (1 núcleo)** | Fluidez al pulsar `X` (detectar decodes `OP_CG` repetidos seguidos) |

---

## 6. Fase D — Roadmap, fixes y cierre
1. Listar diferencias en orden de impacto (con links a capturas).
2. Priorizar: **1) bugs de gameplay/imagen → 2) caja de texto y UI → 3) ocultado en transiciones → 4) efectos/cámara desde bytecode real**.
3. En cada iteración: actualizar `RELEASE_NOTES.md` **antes** del tag, compilar `EBOOT.PBP`, re-capturar para verificar, commit/tag/push como `nikita-crt`.
4. Limpiar `/mnt/BIG_GAMES/Dev/_tmp/` al terminar.

---

## 7. Fase E — Reporte Final (Screenshots Cara a Cara + Análisis)
Antes de dar por cerrado el testeo, generar **siempre** un reporte final (en respuesta o artifact `.md`) que incluya:
1. **Tabla comparativa cara a cara** con las capturas reales de PC (Proton) vs port PSP (`480×272`, 1 núcleo `taskset -c 0`):
   ```markdown
   | Momento | PC (Proton) | PSP (1 núcleo, 480×272) | Estado |
   |---|---|---|---|
   | Arranque / Título | ![PC](pc_01.png) | ![PSP](psp_01.png) | Exacto / Parcial / Falta |
   | Caja de texto | ![PC](pc_05.png) | ![PSP](psp_05.png) | ... |
   | Transición / Efecto | ![PC](pc_08.png) | ![PSP](psp_08.png) | ... |
   ```
2. **Análisis de diferencias** clasificado en:
   - **Coincidencias exactas** (timing, textos, proporción, assets).
   - **Diferencias visuales** (caja de texto, fuente, bordes, contraste, posición de sprites).
   - **Diferencias funcionales / faltantes** (decisiones, efectos de pantalla, cámara, audio).
3. **Siguientes pasos priorizados** (qué se corrige primero y qué se deja para después).
4. **Limpieza confirmada:** indicar que no quedaron procesos colgados (`Xvfb` / `wine` / `proton`) ni carpetas temporales pesadas.
