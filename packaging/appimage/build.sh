#!/usr/bin/env bash
set -euo pipefail

# Builds LuminousHub-x86_64.AppImage — all-in-one PSP EBOOT.PBP updater
# for all 11 Luminous Series ports. Zero copyrighted game assets!

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT_DIR="${1:-$ROOT/dist_linux}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

APPDIR="$WORK/AppDir"
SETUP_STAGE="$WORK/pyinstaller"
mkdir -p "$APPDIR/usr/lib" "$OUT_DIR"

echo "==> 1/2 Bundling LuminousHub GUI (PyInstaller --onedir)..."
PY="${PYTHON:-python3}"
"$PY" -m PyInstaller --noconfirm --onedir \
  --name LuminousHub \
  --distpath "$SETUP_STAGE/dist" \
  --workpath "$SETUP_STAGE/build" \
  --specpath "$SETUP_STAGE" \
  --collect-data certifi \
  --collect-all cryptography \
  --collect-all zstandard \
  --add-data "$ROOT/assets/logo_120.png:." \
  --add-data "$ROOT/tools/totono:tools/totono" \
  --add-data "$ROOT/tools/muramasa:tools/muramasa" \
  --add-data "$ROOT/tools/dead:tools/dead" \
  --add-data "$ROOT/tools/black:tools/black" \
  "$ROOT/luminous_hub.py"

mv "$SETUP_STAGE/dist/LuminousHub" "$APPDIR/usr/lib/hub"
chmod +x "$APPDIR/usr/lib/hub/LuminousHub"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
if [ -z "${SSL_CERT_FILE:-}" ]; then
  for ca in /etc/ssl/certs/ca-certificates.crt /etc/pki/tls/certs/ca-bundle.crt /etc/ssl/ca-bundle.pem /etc/ssl/cert.pem; do
    if [ -f "$ca" ]; then
      export SSL_CERT_FILE="$ca"
      break
    fi
  done
fi
exec "$HERE/usr/lib/hub/LuminousHub" "$@"
EOF
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/LuminousHub.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Luminous Hub
Comment=All-in-one PSP EBOOT.PBP updater for the Luminous Series
Exec=LuminousHub
Icon=luminoushub
Categories=Game;Utility;
Terminal=false
EOF

cp "$ROOT/assets/logo_120.png" "$APPDIR/luminoushub.png"
cp "$ROOT/assets/logo_120.png" "$APPDIR/.DirIcon"

APPIMAGETOOL="${APPIMAGETOOL:-}"
if [[ -z "$APPIMAGETOOL" ]]; then
  if command -v appimagetool >/dev/null 2>&1; then
    APPIMAGETOOL="$(command -v appimagetool)"
  else
    APPIMAGETOOL="$WORK/appimagetool"
    curl -fsSLo "$APPIMAGETOOL" \
      "https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage"
    chmod +x "$APPIMAGETOOL"
  fi
fi

OUT_APPIMAGE="$OUT_DIR/LuminousHub-x86_64.AppImage"
echo "==> 2/2 Packaging $OUT_APPIMAGE..."
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$APPIMAGETOOL" "$APPDIR" "$OUT_APPIMAGE"
chmod +x "$OUT_APPIMAGE"
ls -lh "$OUT_APPIMAGE"
