#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
root=$(pwd)
build="$root/.build"
bundle="AppSwitch.app"
app="$root/dist/$bundle"
if [[ ! -x .build-env/bin/python ]]; then
    python3.13 -m venv .build-env
fi
.build-env/bin/python -m pip --disable-pip-version-check install 'pyinstaller==6.16.0'
mkdir -p "$build/engine" "$build/AppIcon.iconset" "$root/dist"
.build-env/bin/python -m PyInstaller --noconfirm --onedir --name agent-relay \
    --workpath "$build/pyinstaller" --specpath "$build" --distpath "$build/engine" relay/relay.py
stage=$(mktemp -d "$root/dist/.stage.XXXXXX")
trap 'rm -rf "$stage"' EXIT
contents="$stage/$bundle/Contents"
mkdir -p "$contents"/{MacOS,Resources,SharedSupport}
ditto "$build/engine/agent-relay" "$contents/SharedSupport/relay"
cp macos/Info.plist "$contents/"
xcrun swift scripts/icon.swift "$build/AppIcon.iconset"
iconutil -c icns "$build/AppIcon.iconset" -o "$contents/Resources/AppIcon.icns"
xcrun swiftc -O -parse-as-library -module-name AppSwitch macos/*.swift -o "$contents/MacOS/AppSwitch"
codesign --force --sign - "$contents/SharedSupport/relay/agent-relay"
codesign --force --sign - "$stage/$bundle"
codesign --verify --deep --strict "$stage/$bundle"
# Only replace the previous generated bundle once its replacement is ready.
if [[ -e "$app" ]]; then mv "$app" "$stage/previous.app"; fi
if ! mv "$stage/$bundle" "$app"; then
    if [[ -e "$stage/previous.app" ]]; then mv "$stage/previous.app" "$app"; fi
    exit 1
fi
echo "$app"
