#!/usr/bin/env bash
# A/B по среде прогона: почему аллокации стадии различаются на 2 px при одном коде окна.
# Переменная опыта — где GTK находит CSS темы: живой `$HOME/.themes`, симлинк на него,
# системная тема через `GTK_THEME` или ничего (фолбэк). Живой стол, фон и `~/.themes`
# не трогаются: симлинки создаются только внутри временного `HOME`.
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(dirname "$here")"
out="${1:-/tmp/geo-ab-$(date +%H%M%S)}"
live_home="${HOME:?нужна живая HOME — в ней лежит тема окна}"
cfg="${XDG_CONFIG_HOME:-$live_home/.config}/wallgen-app/config.json"
snap="${XDG_DATA_HOME:-$live_home/.local/share}/wallgen-app/live-layout.json"
theme="$(python3 -c 'import gi; gi.require_version("Gtk","3.0"); from gi.repository import Gtk; print(Gtk.Settings.get_default().get_property("gtk-theme-name"))')"

mkdir -p "$out" || exit 2
sbx="$out/sandbox"
mkdir -p "$sbx/xdg-config/wallgen-app" "$sbx/xdg-data/wallgen-app" "$sbx/xdg-state"
[ -f "$cfg" ] && cp "$cfg" "$sbx/xdg-config/wallgen-app/"
[ -f "$snap" ] && cp "$snap" "$sbx/xdg-data/wallgen-app/"

run() {  # $1 = метка файла, дальше — префикс запуска
    local tag="$1"; shift
    ( cd "$repo" && "$@" python3 tools/geo_probe.py "$repo" > "$out/$tag.json" 2> "$out/$tag.err" )
    printf "%-22s rc=%s %s\n" "$tag" "$?" "$(python3 - "$out/$tag.json" "$out/$tag.err" "$sbx" <<'PY'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
    s = d["settings"]
    print("шапка", d["header"]["alloc"][3],
          "стадия", d["stage"]["alloc"],
          "дека", d["deck"]["alloc"][3],
          "theme", s["theme"],
          "под $HOME нашлась:", s["theme_resolved"],
          "HOME", "песочница" if s["home"] == sys.argv[3] else "не песочница")
except Exception as exc:
    print("нет json:", exc, open(sys.argv[2]).read()[-160:])
PY
)"
}

base=(env XDG_CONFIG_HOME="$sbx/xdg-config" XDG_DATA_HOME="$sbx/xdg-data"
      XDG_STATE_HOME="$sbx/xdg-state")

echo "живая тема: $theme ; артефакты: $out"
run fallback        "${base[@]}" HOME="$sbx"
ln -s "$live_home/.themes" "$sbx/.themes"
run themes-symlink  "${base[@]}" HOME="$sbx"
rm "$sbx/.themes"
ln -s "$live_home/.icons" "$sbx/.icons"
run icons-symlink   "${base[@]}" HOME="$sbx"
rm "$sbx/.icons"
run system-theme    "${base[@]}" HOME="$sbx" GTK_THEME=Mint-Y
run home-theme-env  "${base[@]}" HOME="$sbx" GTK_THEME="$theme"
run live-home       "${base[@]}" HOME="$live_home"
