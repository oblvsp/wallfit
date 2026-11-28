#!/usr/bin/env python3
"""Добавление WallStudio в меню Mint (Cinnamon): иконка, .desktop, кэши.

Запуск:  python3 tools/install-menu.py

В меню программа называется WallStudio (вывеска, правка 29.11), а файл, иконка и
WM-класс остаются `wallgen*`: по `StartupWMClass` Cinnamon подбирает окно, и его
смена рассоединила бы значок меню с запущенным процессом.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wallgen_app import desktop  # noqa: E402

APPLICATIONS = Path.home() / ".local" / "share" / "applications"
ICONS = Path.home() / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps"
DESKTOP_FILE = APPLICATIONS / "wallgen.desktop"

DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=WallStudio
Name[ru]=WallStudio
GenericName=Обои рабочего стола
GenericName[ru]=Обои рабочего стола
Comment=Процедурная генерация и установка обоев
Comment[ru]=Процедурная генерация и установка обоев
Exec={exec}
Icon=wallgen
Terminal=false
Categories=Graphics;GTK;
Keywords=wallpaper;обои;generator;генератор;desktop;
StartupNotify=true
StartupWMClass=wallgen-gui
"""


def run(cmd: list[str]) -> None:
    try:
        subprocess.run(cmd, check=False, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass


def main() -> int:
    launchers = desktop.ensure_launchers()
    for path in launchers:
        print(f"запускатель: {path}")
    gui = Path.home() / ".local" / "bin" / "wallgen-gui"
    if not gui.exists():
        print("ОШИБКА: не создан ~/.local/bin/wallgen-gui")
        return 1

    icon_src = ROOT / "wallgen_app" / "assets" / "wallgen-256.png"
    ICONS.mkdir(parents=True, exist_ok=True)
    if not icon_src.exists():
        subprocess.run([sys.executable, str(ROOT / "tools" / "make-icon.py")], check=True)
    from PIL import Image

    Image.open(icon_src).convert("RGBA").save(ICONS / "wallgen.png")
    print(f"иконка: {ICONS / 'wallgen.png'}")

    APPLICATIONS.mkdir(parents=True, exist_ok=True)
    DESKTOP_FILE.write_text(DESKTOP_ENTRY.format(exec=gui), encoding="utf-8")
    os.chmod(DESKTOP_FILE, 0o755)
    print(f"пункт меню: {DESKTOP_FILE}")

    run(["gtk-update-icon-cache", "-f", "-t", str(Path.home() / ".local/share/icons/hicolor")])
    run(["update-desktop-database", str(APPLICATIONS)])
    print("кэши обновлены")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
