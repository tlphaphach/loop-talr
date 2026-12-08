#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "[1/3] Building frontend production bundle..."
pushd frontend >/dev/null
npm ci
npm run build
popd >/dev/null

echo "[2/3] Building LoopTalr.app with PyInstaller..."
pyinstaller --noconfirm --clean packaging/looptalr.spec

echo "[3/3] Packaging dist/LoopTalr-macos.dmg..."
DMG_STAGING="dist/dmg_staging"
rm -rf "$DMG_STAGING" "dist/LoopTalr-macos.dmg"
mkdir -p "$DMG_STAGING"
cp -R "dist/LoopTalr.app" "$DMG_STAGING/"
ln -s /Applications "$DMG_STAGING/Applications"

hdiutil create \
  -volname "LoopTalr" \
  -srcfolder "$DMG_STAGING" \
  -ov \
  -format UDZO \
  "dist/LoopTalr-macos.dmg"

rm -rf "$DMG_STAGING"
echo "Done: dist/LoopTalr-macos.dmg"
