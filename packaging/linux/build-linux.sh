#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

echo "=== WardenDB Linux Build ==="
rm -rf build/linux dist/WardenDB

export UV_PYTHON="${UV_PYTHON:-3.15}"
uv sync --frozen --no-group gui --no-group dev
WX_WHEEL_URL="${WX_WHEEL_URL:-https://github.com/wxWidgets/Phoenix/releases/download/wxPython-4.3.2/wxpython-4.3.2%2Bubuntu2404-cp315-cp315-linux_x86_64.whl}"
uv pip install "${WX_WHEEL_URL}" pyinstaller

if command -v xvfb-run >/dev/null 2>&1; then
  xvfb-run -a .venv/bin/python packaging/linux/prepare_build.py
else
  .venv/bin/python packaging/linux/prepare_build.py
fi

SAFE_VER="$(.venv/bin/python -c "import json; print(json.load(open('build/linux/build_meta.json'))['safe_version'])")"
ARCH="$(uname -m)"

.venv/bin/pyinstaller --noconfirm --clean packaging/linux/wardendb.spec

cp build/linux/wardendb.png dist/WardenDB/wardendb.png
cp build/linux/wardendb.desktop dist/WardenDB/wardendb.desktop
cp packaging/linux/install.sh dist/WardenDB/install.sh
cp LICENSE dist/WardenDB/LICENSE
chmod +x dist/WardenDB/WardenDB dist/WardenDB/wardendb-bridge dist/WardenDB/install.sh

echo "=== Smoke-testing Linux binaries ==="
dist/WardenDB/wardendb-bridge --help

PORT="$(.venv/bin/python -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1]); s.close()")"
TMP_CFG="$(mktemp -d)"
cleanup() {
  if [[ -n "${APP_PID:-}" ]] && kill -0 "${APP_PID}" 2>/dev/null; then
    kill "${APP_PID}" || true
    wait "${APP_PID}" || true
  fi
  rm -rf "${TMP_CFG}"
}
trap cleanup EXIT

dist/WardenDB/WardenDB --headless --demo-sqlite --host 127.0.0.1 --port "${PORT}" --config-dir "${TMP_CFG}" &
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

TAR_OUT="dist/WardenDB-${SAFE_VER}-linux-${ARCH}.tar.gz"
rm -f "${TAR_OUT}"
tar -C dist -czf "${TAR_OUT}" WardenDB

ls -lh "${TAR_OUT}"
