#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
./build-ubuntu.sh
mkdir -p build/SD-Flash.AppDir/usr/bin build/tools
cp -a dist/SD-Flash/. build/SD-Flash.AppDir/usr/bin/
cp packaging/AppRun packaging/sd-flash.desktop packaging/sd-flash.svg packaging/sd-flash.png build/SD-Flash.AppDir/
chmod +x build/SD-Flash.AppDir/AppRun
# Supply APPIMAGETOOL to use a predownloaded, verified AppImage build tool.
appimage_tool="${APPIMAGETOOL:-$PWD/build/tools/appimagetool-x86_64.AppImage}"
if [[ ! -f "$appimage_tool" ]]; then
    curl --fail --location --output "$appimage_tool" \
        https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
fi
chmod +x "$appimage_tool"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$appimage_tool" build/SD-Flash.AppDir dist/SD-Flash-x86_64.pending.AppImage
mv -f dist/SD-Flash-x86_64.pending.AppImage dist/SD-Flash-x86_64.AppImage
(cd dist && sha256sum SD-Flash-x86_64.AppImage > SHA256SUMS)
