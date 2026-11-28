#!/usr/bin/env bash
# Живая приёмка 28.11.2026 (вечер): fullscreen на центральном (1920) и узком (1024).
# Песочница конфига обязательна: живой ~/.config/wallgen-app не трогаем.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 2
export XDG_CONFIG_HOME=/tmp/wallgen-sandbox
out=${1:-/tmp/wallgen-measure}
mkdir -p "$out"
for mon in 1920 1024; do
  echo "== монитор $mon"
  python3 tools/measure_layout.py --monitor "$mon" --shots "$out/m$mon" \
    > "$out/m$mon.json" 2> "$out/m$mon.err"
  echo "rc=$? -> $out/m$mon.json"
done
