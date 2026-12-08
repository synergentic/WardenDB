#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

IMAGE_NAME="${WARDENDB_LINUX_BUILDER_IMAGE:-wardendb-linux-builder:ubuntu2404}"

echo "=== Building/updating Linux Docker builder image (${IMAGE_NAME}) ==="
docker build -t "${IMAGE_NAME}" -f packaging/linux/Dockerfile.build .

echo "=== Running portable Ubuntu 24.04 Linux build ==="
docker run --rm \
  -v "${REPO_ROOT}:/work" \
  -v "wardendb-uv-cache:/root/.cache/uv" \
  -w /work \
  -e WARDENDB_BRANCH="${WARDENDB_BRANCH:-}" \
  -e WARDENDB_COMMIT="${WARDENDB_COMMIT:-}" \
  -e WARDENDB_TAG="${WARDENDB_TAG:-}" \
  -e WARDENDB_DIRTY="${WARDENDB_DIRTY:-}" \
  "${IMAGE_NAME}" \
  bash packaging/linux/build-linux.sh
