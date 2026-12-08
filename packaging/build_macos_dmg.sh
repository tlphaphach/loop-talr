#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "[1/5] Building frontend production bundle..."
pushd frontend >/dev/null
npm ci
npm run build
popd >/dev/null

echo "[2/5] Building LoopTalr.app with PyInstaller..."
pyinstaller --noconfirm --clean packaging/looptalr.spec

echo "[3/5] Stripping extended attributes and ad-hoc signing LoopTalr.app..."
xattr -cr "dist/LoopTalr.app"
codesign --force --deep --sign - "dist/LoopTalr.app"
codesign --verify --deep --strict --verbose=2 "dist/LoopTalr.app"

echo "[4/5] Smoke-testing frozen LoopTalr.app..."
SMOKE_DATA_DIR="$(mktemp -d)"
trap 'rm -rf "$SMOKE_DATA_DIR"' EXIT
LOOPTALR_DATA_DIR="$SMOKE_DATA_DIR" "dist/LoopTalr.app/Contents/MacOS/LoopTalr" --smoke-test

echo "[5/5] Packaging dist/LoopTalr-macos.dmg..."
DMG_STAGING="dist/dmg_staging"
rm -rf "$DMG_STAGING" "dist/LoopTalr-macos.dmg"
mkdir -p "$DMG_STAGING"
ditto "dist/LoopTalr.app" "$DMG_STAGING/LoopTalr.app"
ln -s /Applications "$DMG_STAGING/Applications"

cat > "$DMG_STAGING/README - macOS First Launch.txt" <<'EOF'
LoopTalr for macOS — First Launch Instructions
==============================================

1. Drag LoopTalr.app into the Applications folder.
2. LoopTalr is 100% free & open-source and is not signed with a paid
   Apple Developer ID certificate. If macOS shows:
   '"LoopTalr.app" is damaged and can'\''t be opened. You should move it to the Trash.'
   open Terminal once and run:

   xattr -cr /Applications/LoopTalr.app

3. Open LoopTalr normally from Applications.

---

Hướng dẫn mở LoopTalr lần đầu trên macOS
========================================

1. Kéo LoopTalr.app vào thư mục Applications.
2. LoopTalr hoàn toàn miễn phí & mã nguồn mở nên chưa có chữ ký trả phí
   của Apple Developer ID. Nếu macOS báo lỗi:
   '"LoopTalr.app" is damaged and can'\''t be opened...'
   hãy mở Terminal một lần và chạy lệnh:

   xattr -cr /Applications/LoopTalr.app

3. Mở lại LoopTalr bình thường từ Applications.
EOF

hdiutil create \
  -volname "LoopTalr" \
  -srcfolder "$DMG_STAGING" \
  -ov \
  -format UDZO \
  "dist/LoopTalr-macos.dmg"

rm -rf "$DMG_STAGING"
echo "Done: dist/LoopTalr-macos.dmg"
