#!/usr/bin/env bash
# Единый .deb: движок wallfit (Rust) + оболочка wallgen (Python GTK).
# Решение владельца 30.12: вариант A (только пакет), бинарь в /usr/bin/wallfit,
# inkscape не тянем — векторный режим вырезан 30.12.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

cargo="$HOME/.cargo/bin/cargo"
[ -x "$cargo" ] || cargo=cargo

VERSION="${WALLGEN_VERSION:-0.1.0}"
ARCH="${WALLGEN_ARCH:-amd64}"
# Адрес хозяина пакета: lintian считает `@localhost` фиктивным. Переопределяется
# DEB_MAINTAINER; по умолчанию — noreply-адрес владельца репозитория на GitHub.
MAINTAINER="${DEB_MAINTAINER:-vsp <oblvsp@users.noreply.github.com>}"
PKG=wallgen
out="${out:-$root/dist}"
stage="$out/${PKG}_${VERSION}"
binary="$stage/usr/bin/wallfit"

rm -rf "$stage"
mkdir -p "$stage/DEBIAN" \
         "$stage/usr/bin" \
         "$stage/usr/lib/$PKG" \
         "$stage/usr/share/applications" \
         "$stage/usr/share/icons/hicolor/256x256/apps" \
         "$stage/usr/share/doc/$PKG" "$out"

echo "== 1/5 сборка движка"
"$cargo" build --release --locked
cp target/release/wallfit "$binary"
chmod 0755 "$binary"
# lintian: unstripped-binary-or-object. Символы остаются в target/release/wallfit.
raw_size=$(stat -c %s "$binary")
command -v strip >/dev/null 2>&1 && strip "$binary"
echo "   движок: $raw_size → $(stat -c %s "$binary") байт после strip"

echo "== 2/5 оболочка"
# __pycache__ и кэши рuff в пакет не едут: байткод собирается на машине установки.
tar -C wallgen -cf - \
    --exclude='__pycache__' --exclude='.ruff_cache' --exclude='.pytest_cache' \
    wallgen_app | tar -C "$stage/usr/lib/$PKG" -xf -

for pair in "wallgenctl:cli" "wallgen-gui:gui"; do
    name="${pair%%:*}"
    mod="${pair##*:}"
    cat > "$stage/usr/bin/$name" <<EOF
#!/usr/bin/python3
"""$name из пакета $PKG: обёртка над /usr/lib/$PKG."""
import os
import sys

sys.path.insert(0, "/usr/lib/$PKG")
os.environ.setdefault("WALLFIT_BIN", "/usr/bin/wallfit")

from wallgen_app.$mod import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
EOF
    chmod 0755 "$stage/usr/bin/$name"
done

echo "== 3/5 ярлык, иконка, man, copyright"
cat > "$stage/usr/share/applications/$PKG.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=WallStudio
GenericName=Обои мультимонитора
Comment=Генерация и нарезка обоев под раскладку мониторов в миллиметрах
Exec=/usr/bin/wallgen-gui
Icon=$PKG
Terminal=false
Categories=Graphics;
Keywords=обои;wallpaper;монитор;multimonitor;
StartupNotify=true
EOF

cp wallgen/wallgen_app/assets/wallgen-256.png \
   "$stage/usr/share/icons/hicolor/256x256/apps/$PKG.png"

# man-страницы — в локализованный каталог `man/ru`: русские заголовки секций
# иначе читаются как англоязычные, и lintian выдаёт неизвестные секции.
mkdir -p "$stage/usr/share/man/ru/man1"
for m in wallfit wallgenctl wallgen-gui; do
    [ -f "packaging/man/$m.1" ] || { echo "нет man-источника packaging/man/$m.1" >&2; exit 1; }
    gzip -9 -n < "packaging/man/$m.1" > "$stage/usr/share/man/ru/man1/$m.1.gz"
done

# Override только один и только на no-english-manual-page (см. комментарии в
# самом файле): no-manual-page остаётся живым и ловит потерю man-страниц.
[ -f packaging/lintian-overrides ] || { echo "нет packaging/lintian-overrides" >&2; exit 1; }
mkdir -p "$stage/usr/share/lintian/overrides"
install -m 0644 packaging/lintian-overrides "$stage/usr/share/lintian/overrides/$PKG"

cat > "$stage/usr/share/doc/$PKG/copyright" <<EOF
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: wallfit
Source: https://github.com/oblvsp/wallfit

Files: *
Copyright: 2026 vsp
License: unspecified
 Поставляется как есть (AS IS). Файл лицензии в репозитории не выбран
 (README.md, раздел «Лицензия»); при появлении лицензии этот файл
 обновляется вместе с ней.
EOF

cat > "$stage/DEBIAN/control" <<EOF
Package: $PKG
Version: $VERSION
Section: graphics
Priority: optional
Architecture: $ARCH
Maintainer: $MAINTAINER
Depends: libc6 (>= 2.39), python3 (>= 3.10), python3-gi, gir1.2-gtk-3.0, python3-pil, python3-cairo, libglib2.0-bin, x11-xserver-utils, python3-dbus
Recommends: python3-gi-cairo
Description: обои мультимонитора с непрерывностью в миллиметрах
 Движок wallfit (Rust) собирает из одного фото PNG-обои на bounding box
 раскладки мониторов с физической непрерывностью через рамки; оболочка
 wallgen (Python, GTK3) даёт генерацию сюжетов, библиотеку, нарезку и
 установку фона. Раскладка берётся из xrandr --listmonitors (X11).
 .
 Установка фона реализована для Cinnamon (gsettings, spanned) и KDE Plasma
 (D-Bus plasmashell, FillMode=Stretch). Плазма ставит фон каждому экрану
 отдельно и режима «растянуть на все экраны» не имеет, поэтому на Plasma
 непрерывность через рамки держится при одноэкранной раскладке. На прочих
 столах генерация, библиотека и нарезка работают, а фон ставится средствами
 стола.
EOF

cat > "$stage/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null 2>&1 &&
    update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null 2>&1 &&
    gtk-update-icon-cache -q /usr/share/icons/hicolor || true
EOF
cat > "$stage/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null 2>&1 &&
    update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null 2>&1 &&
    gtk-update-icon-cache -f -q /usr/share/icons/hicolor || true
EOF
chmod 0755 "$stage/DEBIAN/postinst" "$stage/DEBIAN/postrm"

gzip -9 -n > "$stage/usr/share/doc/$PKG/changelog.gz" <<EOF
$PKG ($VERSION) unstable; urgency=low

  * Единый пакет: движок wallfit (Rust) и оболочка wallgen (Python GTK3).
  * Векторный режим и зависимость от inkscape сняты 30.12.2026.
  * man-страницы (ru) на wallfit, wallgenctl и wallgen-gui; lintian-override
    ровно на no-english-manual-page, меток в пакете ноль.

 -- $MAINTAINER  $(date -R)
EOF

echo "== 4/5 сборка пакета"
# tar переносит права рабочего дерева (0664) — lintian: non-standard-file-perm.
find "$stage/usr" -type d -exec chmod 0755 {} +
find "$stage/usr" -type f -exec chmod 0644 {} +
chmod 0755 "$stage/usr/bin/wallfit" "$stage/usr/bin/wallgenctl" "$stage/usr/bin/wallgen-gui"
deb="$out/${PKG}_${VERSION}_${ARCH}.deb"
dpkg-deb --build --root-owner-group "$stage" "$deb" >/dev/null

echo "== 5/5 проверки без GUI"
desktop-file-validate "$stage/usr/share/applications/$PKG.desktop"
dpkg-deb --info "$deb" | sed -n '1,20p'
# `--contents` печатает и каталоги: счётчик «файлов» без фильтра по trailing
# slash давал 35 вместо 21 (записи вместе с 15 каталогами).
dpkg-deb --contents "$deb" | awk '$6 ~ /^\.\/usr\// { if ($6 ~ /\/$/) d++; else f++ }
    END { printf "в /usr: файлов %d, каталогов %d\n", f, d }'
# Метки lintian — не хвост на просмотр, а проверка: ноль меток, иначе сборка
# красная. До 31.12 здесь стоял `| tail -12 || true`, и предупреждения уходили
# в лог, не влияя на rc: 3 × no-manual-page проходили как PASS.
lint_log="$out/lintian.log"
lintian --tag-display-limit 0 "$deb" > "$lint_log" 2>&1
n_tags=$(grep -cE '^(W|E|I|P): ' "$lint_log" || true)
if [ "${n_tags:-0}" != 0 ]; then
    echo "lintian: $n_tags меток, полный вывод — $lint_log" >&2
    grep -E '^(W|E|I|P): ' "$lint_log" >&2
    exit 1
fi
echo "lintian: 0 меток (override: packaging/lintian-overrides, лог: $lint_log)"

probe="$(mktemp -d)"
trap 'rm -rf "$probe"' EXIT
dpkg-deb -x "$deb" "$probe"
"$probe/usr/bin/wallfit" --version
PYTHONPATH="$probe/usr/lib/$PKG" WALLFIT_BIN="$probe/usr/bin/wallfit" \
    python3 -c 'import wallgen_app.cli, wallgen_app.service, wallgen_app.wallfit; print("импорт оболочки: ok")'
# Обёртки смотрят на установленный /usr/lib/wallgen, поэтому в распакованном
# виде префикс задаётся PYTHONPATH; сам путь проверяется по содержимому пакета.
dpkg-deb --contents "$deb" > "$probe/contents.txt"
grep -q 'usr/lib/wallgen/wallgen_app/cli.py' "$probe/contents.txt" &&
    echo "путь обёртки /usr/lib/$PKG есть в содержимом пакета"
# man-страницы проверяются по собранному пакету: файл есть и рендерится без
# предупреждений groff. Проверка «man лежит в пакете» без рендера была бы
# ложным PASS: битый roff печатается мусором, а не ошибкой.
for m in wallfit wallgenctl wallgen-gui; do
    src="$stage/usr/share/man/ru/man1/$m.1.gz"
    [ -f "$src" ] || { echo "man $m.1: НЕТ в пакете" >&2; exit 1; }
    gunzip -c "$src" > "$probe/$m.1"
    if ! MANWIDTH=80 man --warnings -l -E UTF-8 "$probe/$m.1" \
            > "$probe/$m.txt" 2> "$probe/$m.err"; then
        echo "man $m.1: рендер упал, см. $probe/$m.err" >&2
        exit 1
    fi
    if [ -s "$probe/$m.err" ]; then
        echo "man $m.1: предупреждения рендера:" >&2
        cat "$probe/$m.err" >&2
        exit 1
    fi
    printf 'man %s.1: рендерится, строк %s, самая длинная %s\n' "$m" \
        "$(wc -l < "$probe/$m.txt")" \
        "$(awk '{ if (length > m) m = length } END { print m+0 }' "$probe/$m.txt")"
done
# Движок из пакета на фикстуре раскладки: без X-сессии и без живого xrandr.
# `| head -4` рвал канал: движок ловил SIGPIPE, скрипт с pipefail выходил rc=6
# и финальные гейты (wallgenctl --help, status) не выполнялись вовсе.
probe_json="$("$probe/usr/bin/wallfit" probe --monitors "$root/tests/fixtures/layout.json" --json)"
printf '%s\n' "$probe_json" | head -4
PYTHONPATH="$probe/usr/lib/$PKG" WALLFIT_BIN="$probe/usr/bin/wallfit" \
    "$probe/usr/bin/wallgenctl" --help >/dev/null && echo "wallgenctl --help: ok"
# `status` требует живую X-сессию: без DISPLAY это не дефект пакета.
if [ -n "${DISPLAY:-}" ]; then
    status_out="$(PYTHONPATH="$probe/usr/lib/$PKG" "$probe/usr/bin/wallgenctl" status)"
    printf '%s\n' "$status_out" | head -6
else
    echo "wallgenctl status: пропущен (нет DISPLAY, гейт без GUI)"
fi

echo
echo "ГОТОВО: $deb"
echo "размер: $(du -h "$deb" | cut -f1), sha256: $(sha256sum "$deb" | cut -c1-16)…"
