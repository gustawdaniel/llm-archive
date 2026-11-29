#!/usr/bin/env bash
set -euo pipefail

# Build Safari App Extension for Brain LLM Sync
# Runs on macOS (local or via SSH)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
DIST_DIR="$EXT_DIR/dist"
SAFARI_SRC="$DIST_DIR/safari"
XCODE_OUT="$DIST_DIR/safari-xcode"
APP_NAME="Brain LLM Sync"
BUNDLE_ID="com.brain.llmsync"

echo "=== Preparing Safari Manifest V3 Assets ==="
python3 "$EXT_DIR/build.py"

if ! command -v xcrun &>/dev/null; then
  echo "Error: xcrun not found. Safari App Extension Xcode project conversion requires macOS with Xcode Command Line Tools." >&2
  exit 1
fi

echo "=== Converting extension for Safari with Apple Converter ==="
rm -rf "$XCODE_OUT"
mkdir -p "$XCODE_OUT"

xcrun safari-web-extension-converter "$SAFARI_SRC" \
  --project-location "$XCODE_OUT" \
  --app-name "$APP_NAME" \
  --bundle-identifier "$BUNDLE_ID" \
  --swift \
  --macos-only \
  --no-open \
  --force

# Fix Xcode project bundle identifier mismatch:
# safari-web-extension-converter may generate parent bundle ID as com.brain.Brain-LLM-Sync
# while extension gets com.brain.llmsync.Extension, causing ValidateEmbeddedBinary to fail.
PROJECT_FILE="$XCODE_OUT/$APP_NAME/$APP_NAME.xcodeproj/project.pbxproj"
if [ -f "$PROJECT_FILE" ]; then
  sed -i '' "s/com.brain.Brain-LLM-Sync/$BUNDLE_ID/g" "$PROJECT_FILE" 2>/dev/null || \
  sed -i "s/com.brain.Brain-LLM-Sync/$BUNDLE_ID/g" "$PROJECT_FILE" 2>/dev/null || true
fi

echo "=== Building macOS Safari Extension App with xcodebuild ==="
cd "$XCODE_OUT/$APP_NAME"
xcodebuild -scheme "$APP_NAME" \
  -destination 'platform=macOS' \
  CODE_SIGN_IDENTITY="-" \
  CODE_SIGNING_REQUIRED=YES \
  build

BUILD_APP_PATH=$(find ~/Library/Developer/Xcode/DerivedData -name "$APP_NAME.app" -type d 2>/dev/null | head -n 1)
echo ""
echo "=================================================="
echo "  Safari Extension App Built Successfully!"
echo "=================================================="
if [ -n "$BUILD_APP_PATH" ] && [ -d "$BUILD_APP_PATH" ]; then
  echo "Application binary: $BUILD_APP_PATH"
  echo ""
  echo "To launch and register in Safari:"
  echo "  open \"$BUILD_APP_PATH\""
  echo ""
  echo "Next steps in Safari (macOS):"
  echo "  1. Safari -> Settings -> Advanced -> check 'Show features for web developers'"
  echo "  2. Develop menu -> check 'Allow Unsigned Extensions'"
  echo "  3. Safari -> Settings -> Extensions -> enable 'Brain LLM Sync'"
fi
