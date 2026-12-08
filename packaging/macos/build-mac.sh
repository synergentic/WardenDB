#!/usr/bin/env bash
set -euo pipefail
export PATH="/opt/homebrew/bin:${HOME}/.local/bin:${PATH}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

echo "=== WardenDB macOS Build ==="
rm -rf build/macos dist/WardenDB dist/WardenDB.app

if [[ "${WARDENDB_MAC_SIGN:-0}" == "1" ]]; then
  SYNERGENTIC_SIGN="${SYNERGENTIC_SIGN:-${HOME}/.local/bin/synergentic-macos-sign}"
  "${SYNERGENTIC_SIGN}" preflight
fi

uv sync --frozen
uv run python packaging/macos/prepare_build.py

SAFE_VER="$(uv run python -c "import json; print(json.load(open('build/macos/build_meta.json'))['safe_version'])")"
ARCH="$(uname -m)"

uv run --with pyinstaller pyinstaller --noconfirm --clean packaging/macos/wardendb.spec

APP_BIN="dist/WardenDB.app/Contents/MacOS/WardenDB"
BRIDGE_BIN="dist/WardenDB.app/Contents/MacOS/wardendb-bridge"
test -x "${APP_BIN}"
test -x "${BRIDGE_BIN}"

echo "=== Smoke-testing macOS binaries ==="
"${BRIDGE_BIN}" --help

PORT="$(uv run python -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1]); s.close()")"
TMP_CFG="$(mktemp -d)"
cleanup() {
  if [[ -n "${APP_PID:-}" ]] && kill -0 "${APP_PID}" 2>/dev/null; then
    kill "${APP_PID}" || true
    wait "${APP_PID}" || true
  fi
  rm -rf "${TMP_CFG}"
}
trap cleanup EXIT

"${APP_BIN}" --headless --demo-sqlite --host 127.0.0.1 --port "${PORT}" --config-dir "${TMP_CFG}" &
APP_PID=$!

for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.25
done

curl -fsS "http://127.0.0.1:${PORT}/api/health"
echo ""
curl -fsS "http://127.0.0.1:${PORT}/api/connections"
echo ""
kill "${APP_PID}" || true
wait "${APP_PID}" || true
unset APP_PID

ZIP_OUT="dist/WardenDB-${SAFE_VER}-macos-${ARCH}.zip"
DMG_OUT="dist/WardenDB-${SAFE_VER}-macos-${ARCH}.dmg"
rm -f "${ZIP_OUT}" "${DMG_OUT}"

if [[ "${WARDENDB_MAC_SIGN:-0}" == "1" ]]; then
  SIGN_ARGS=(
    release "dist/WardenDB.app"
    --dmg "${DMG_OUT}"
    --portable-zip "${ZIP_OUT}"
    --volname "WardenDB ${SAFE_VER}"
    --python-entitlements
    --reason "${WARDENDB_SIGN_REASON:-WardenDB ${SAFE_VER} macOS release}"
  )
  if [[ "${WARDENDB_MAC_NOTARIZE:-1}" != "0" ]]; then
    SIGN_ARGS+=(--notarize)
  fi
  "${SYNERGENTIC_SIGN}" "${SIGN_ARGS[@]}"
  "${SYNERGENTIC_SIGN}" verify "${DMG_OUT}"
else
  ditto -c -k --sequesterRsrc --keepParent "dist/WardenDB.app" "${ZIP_OUT}"

  STAGE_DIR="build/macos/dmg_stage"
  rm -rf "${STAGE_DIR}"
  mkdir -p "${STAGE_DIR}"
  cp -R "dist/WardenDB.app" "${STAGE_DIR}/WardenDB.app"
  ln -s /Applications "${STAGE_DIR}/Applications"
  cp LICENSE "${STAGE_DIR}/LICENSE"

  hdiutil create -volname "WardenDB" -srcfolder "${STAGE_DIR}" -ov -format UDZO "${DMG_OUT}"
fi

ls -lh "${ZIP_OUT}" "${DMG_OUT}"
