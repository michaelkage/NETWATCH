#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STAGING="${ROOT_DIR}/build/dmg-staging"
OUTPUT="${ROOT_DIR}/NETWATCH-macos-native.dmg"

rm -rf "${STAGING}" "${OUTPUT}"
mkdir -p "${STAGING}"
ditto "${ROOT_DIR}/dist/Netwatch.app" "${STAGING}/NETWATCH.app"
ln -s /Applications "${STAGING}/Applications"
hdiutil create -volname "NETWATCH" -srcfolder "${STAGING}" -ov -format UDZO "${OUTPUT}"
hdiutil verify "${OUTPUT}"
echo "Created ${OUTPUT}"
