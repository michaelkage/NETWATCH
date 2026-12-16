#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VERSION="${NETWATCH_VERSION:-0.1.0}"
ARCH="${NETWATCH_ARCH:-amd64}"
PACKAGE_ROOT="${ROOT_DIR}/build/deb-root"
OUTPUT="${ROOT_DIR}/NETWATCH-linux-x64.deb"
APP_DIR="${PACKAGE_ROOT}/opt/netwatch"

rm -rf "${PACKAGE_ROOT}" "${OUTPUT}"

# Audit the frozen executable and Qt plugins against the build image. The .deb
# declares the corresponding system libraries as package dependencies.
while IFS= read -r -d '' elf; do
    report="$(ldd "${elf}" 2>&1 || true)"
    missing="$(printf '%s\n' "${report}" | grep 'not found' || true)"
    if [[ -n "${missing}" ]]; then
        printf 'Unresolved shared-library dependency in %s:\n%s\n' "${elf}" "${missing}" >&2
        exit 1
    fi
done < <(find "${ROOT_DIR}/dist/Netwatch" -type f \( -name 'Netwatch' -o -name 'libqxcb.so' -o -name 'libqoffscreen.so' \) -print0)

install -d "${APP_DIR}" "${PACKAGE_ROOT}/usr/bin" "${PACKAGE_ROOT}/usr/share/applications" "${PACKAGE_ROOT}/DEBIAN"
cp -a "${ROOT_DIR}/dist/Netwatch/." "${APP_DIR}/"

cat > "${PACKAGE_ROOT}/usr/bin/netwatch" <<'LAUNCHER'
#!/bin/sh
exec /opt/netwatch/Netwatch "$@"
LAUNCHER
chmod 0755 "${PACKAGE_ROOT}/usr/bin/netwatch"

cat > "${PACKAGE_ROOT}/usr/share/applications/netwatch.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=NETWATCH
Comment=Cross-platform network monitor
Exec=/usr/bin/netwatch
Icon=utilities-system-monitor
Terminal=false
Categories=Network;System;Monitor;
StartupNotify=true
DESKTOP
chmod 0644 "${PACKAGE_ROOT}/usr/share/applications/netwatch.desktop"

cat > "${PACKAGE_ROOT}/DEBIAN/control" <<CONTROL
Package: netwatch
Version: ${VERSION}
Section: net
Priority: optional
Architecture: ${ARCH}
Maintainer: NETWATCH maintainers <netwatch-maintainers@users.noreply.github.com>
Depends: libc6 (>= 2.35), libstdc++6, libgcc-s1, libgl1, libegl1, libdbus-1-3, libfontconfig1, libfreetype6, libglib2.0-0, libsm6, libice6, libx11-6, libx11-xcb1, libxrender1, libxext6, libxi6, libxcb1, libxcb-util1, libxcb-cursor0, libxcb-xinerama0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render0, libxcb-render-util0, libxcb-shape0, libxcb-shm0, libxcb-sync1, libxcb-xfixes0, libxcb-xkb1, libxkbcommon0, libxkbcommon-x11-0
Description: A focused cross-platform network monitor.
 NETWATCH measures ICMP reachability, round-trip latency, packet loss and
 network-interface traffic in a compact desktop application.
CONTROL

cat > "${PACKAGE_ROOT}/DEBIAN/postinst" <<'POSTINST'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q || true
fi
exit 0
POSTINST
chmod 0755 "${PACKAGE_ROOT}/DEBIAN/postinst"

dpkg-deb --build --root-owner-group "${PACKAGE_ROOT}" "${OUTPUT}"
dpkg-deb --info "${OUTPUT}"
echo "Created ${OUTPUT}"
