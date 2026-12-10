#!/bin/sh
# Wrap the PyInstaller build (dist/Dobby) into a single double-clickable AppImage.
#   packaging/linux/build_appimage.sh VERSION
set -e
VER=${1:-0.0.0}
APPDIR=build/AppDir
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib"
cp -r dist/Dobby "$APPDIR/usr/lib/dobby"
cp dobby/assets/icon.png "$APPDIR/dobby.png"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/dobby/Dobby" "$@"
EOF
chmod +x "$APPDIR/AppRun"
cat > "$APPDIR/dobby.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Dobby
Comment=Design, simulate and program FPGAs
Exec=Dobby %f
Icon=dobby
Categories=Development;Electronics;
MimeType=application/x-dobby-project;
Terminal=false
EOF
TOOL=build/appimagetool
[ -x "$TOOL" ] || { curl -sSL -o "$TOOL" \
  https://github.com/AppImage/appimagetool/releases/download/1.9.0/appimagetool-x86_64.AppImage && chmod +x "$TOOL"; }
APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 "$TOOL" --no-appstream "$APPDIR" "dist/Dobby-$VER-x86_64.AppImage"
echo "built dist/Dobby-$VER-x86_64.AppImage"
