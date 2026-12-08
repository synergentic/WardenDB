#!/usr/bin/env bash
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="${HOME}/.local/share/WardenDB"
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/256x256/apps"

mkdir -p "${INSTALL_DIR}" "${BIN_DIR}" "${APP_DIR}" "${ICON_DIR}"
cp -a "${SRC_DIR}/." "${INSTALL_DIR}/"
chmod +x "${INSTALL_DIR}/WardenDB" "${INSTALL_DIR}/wardendb-bridge"

ln -sf "${INSTALL_DIR}/WardenDB" "${BIN_DIR}/WardenDB"
ln -sf "${INSTALL_DIR}/wardendb-bridge" "${BIN_DIR}/wardendb-bridge"

cp "${SRC_DIR}/wardendb.png" "${ICON_DIR}/wardendb.png"
sed "s|^Exec=.*|Exec=${BIN_DIR}/WardenDB|" "${SRC_DIR}/wardendb.desktop" > "${APP_DIR}/wardendb.desktop"

echo "Installed WardenDB to ${INSTALL_DIR}"
echo "Binaries linked in ${BIN_DIR}/WardenDB and ${BIN_DIR}/wardendb-bridge"
