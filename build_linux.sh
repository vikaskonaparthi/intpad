#!/usr/bin/env bash
# Build IntPad for Linux (folder build + tar.gz with a desktop launcher).
# Needs Python 3 with Tk:  Debian/Ubuntu: sudo apt install python3-tk python3-venv
#                           Fedora: sudo dnf install python3-tkinter
# Run from this folder:  bash build_linux.sh
set -euo pipefail
cd "$(dirname "$0")"

APP_VERSION="1.0.20"
python3 -c "import tkinter" 2>/dev/null || {
  echo "Python Tk is missing. Install python3-tk (Debian/Ubuntu) or python3-tkinter (Fedora)."; exit 1; }

echo "==> Preparing Python environment"
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip pyinstaller pillow tkinterdnd2

echo "==> Generating icons"
python make_icon.py

echo "==> Building IntPad"
pyinstaller --noconfirm --clean --windowed \
  --name "IntPad" \
  --add-data "assets/icon.png:assets" \
  --add-data "assets/logo.png:assets" \
  --add-data "assets/meaning.bin:assets" \
  --collect-all tkinterdnd2 \
  smart_notepad.py

echo "==> Packaging"
OUT="dist/IntPad-${APP_VERSION}-linux"
rm -rf "$OUT" && mkdir -p "$OUT"
cp -R dist/IntPad "$OUT/IntPad"
cp assets/icon.png "$OUT/intpad.png"
cat > "$OUT/intpad.desktop" <<'DESK'
[Desktop Entry]
Type=Application
Name=IntPad++
Comment=Smart notepad with natural-language search
Exec=@INSTALL@/IntPad/IntPad %F
Icon=@INSTALL@/intpad.png
Terminal=false
Categories=Utility;TextEditor;
MimeType=text/plain;text/markdown;
DESK
cat > "$OUT/install.sh" <<'INST'
#!/usr/bin/env bash
# Installs IntPad for the current user (no sudo needed).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/share/intpad"
mkdir -p "$DEST" "$HOME/.local/share/applications"
cp -R "$HERE/IntPad" "$HERE/intpad.png" "$DEST/"
sed "s#@INSTALL@#$DEST#g" "$HERE/intpad.desktop" > "$HOME/.local/share/applications/intpad.desktop"
echo "Installed. Find IntPad++ in your applications menu."
INST
chmod +x "$OUT/install.sh" "$OUT/IntPad/IntPad"
tar -C dist -czf "dist/IntPad-${APP_VERSION}-linux.tar.gz" "IntPad-${APP_VERSION}-linux"
echo "Done: dist/IntPad-${APP_VERSION}-linux.tar.gz"
