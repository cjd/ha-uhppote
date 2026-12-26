#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="${REPO_ROOT}/custom_components/uhppote"
if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <path-to-custom_components/uhppote>" >&2
  echo "Example: $0 /config/custom_components/uhppote" >&2
  exit 2
fi
DST="$1"

if [[ -L "${DST}" ]]; then
  echo "ERROR: destination ${DST} is a symlink; refusing to proceed" >&2
  exit 1
fi

mkdir -p "${DST}"
# Remove stale Python files/dirs from previous installs without touching unrelated dirs.
find "${DST}" -mindepth 1 -maxdepth 3 \( -name "*.py" -o -name "*.json" -o -name "*.yaml" -o -name "__pycache__" \) -exec rm -rf {} +

cp -a "${SRC}/." "${DST}/"
find "${DST}" -name "__pycache__" -type d -exec rm -rf {} +
find "${DST}" -type d -exec chmod 0755 {} +
find "${DST}" -type f -exec chmod 0644 {} +

echo "Installed UHPPOTE integration from ${SRC} to ${DST} (dirs 0755, files 0644)"
