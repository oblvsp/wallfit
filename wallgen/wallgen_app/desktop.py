"""Рабочий стол: применение фона (Cinnamon и KDE Plasma) и симлинки запуска."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .settings import LEGACY_BACKUP

SCHEMA = "org.cinnamon.desktop.background"
KEY = "picture-uri"
OPTIONS = "picture-options"
LOCAL_BIN = Path.home() / ".local" / "bin"
PROJECT_ROOT = Path(__file__).resolve().parent.parent

PLASMA_SERVICE = "org.kde.plasmashell"
PLASMA_PATH = "/PlasmaShell"
PLASMA_IFACE = "org.kde.PlasmaShell"
PLASMA_WALLPAPER_PLUGIN = "org.kde.image"
# QtQuick Image.Stretch = 0: холст wallfit уже равен bounding box раскладки в
# пикселях, поэтому любая коррекция пропорций (2 = PreserveAspectCrop, default
# Plasma) сдвигает картинку и ломает непрерывность в миллиметрах.
FILL_STRETCH = 0
# Собственный default Плазмы (замер wallpaper(0) на DeskMin: FillModeDefault: 2).
# Откат возвращает владельцу его обои в том режиме, в котором стол их и показал бы;
# Stretch оставил бы чужое фото растянутым.
FILL_CROP = 2


def _run(cmd, check=False, timeout=10):
    # W-010/WG-07: таймаут не даёт зависшему gsettings/systemctl повесить GUI.
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} завершился с rc {r.returncode}: {r.stderr.strip()}")
    return r


def _gvariant_string(text: str) -> str:
    """Строковый литерал GVariant: экранируем обратный слэш и апостроф (W-010)."""
    escaped = text.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


def _unwrap_gvariant_string(text: str) -> str:
    """Снять ровно одну пару кавычек и раскрыть экранирование, не портя края."""
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == "'":
        text = text[1:-1]
    return text.replace("\\'", "'").replace("\\\\", "\\")


# --------------------------------------------------------------------------
# какой стол под нами


def _plasma_bus():
    """Шина Plasma; ImportError, если python3-dbus не установлен."""
    import dbus

    return dbus.SessionBus()


def _plasma_available() -> bool:
    try:
        bus = _plasma_bus()
    except ImportError:
        return False
    except OSError:
        return False
    import dbus

    try:
        return bool(bus.name_has_owner(PLASMA_SERVICE))
    except dbus.exceptions.DBusException:
        return False


def backend() -> str:
    """`plasma` или `cinnamon`.

    Переменная окружения есть только в графической сессии; из systemd или ssh её
    нет, поэтому второй признак — владелец имени на сеансовой шине.
    """
    env = (os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("XDG_SESSION_DESKTOP") or "")
    env = env.casefold()
    if "kde" in env or "plasma" in env:
        return "plasma"
    if "cinnamon" in env:
        return "cinnamon"
    return "plasma" if _plasma_available() else "cinnamon"


def _plasma_shell():
    import dbus

    bus = _plasma_bus()
    return dbus.Interface(bus.get_object(PLASMA_SERVICE, PLASMA_PATH), PLASMA_IFACE)


def _plasma_screen_count(shell) -> int:
    import dbus

    try:
        count = int(str(shell.evaluateScript("desktops().length")).strip())
    except (dbus.exceptions.DBusException, ValueError):
        return 1
    return count if count > 0 else 1


def _plasma_wallpaper(shell, screen: int) -> dict:
    import dbus

    return dict(shell.wallpaper(dbus.UInt32(screen)))


def _plasma_set(shell, uri: str, screen: int, fill_mode: int):
    import dbus

    params = dbus.Dictionary(
        {
            dbus.String("Image"): dbus.String(uri),
            dbus.String("FillMode"): dbus.UInt32(fill_mode),
        },
        signature="sv",
    )
    shell.setWallpaper(dbus.String(PLASMA_WALLPAPER_PLUGIN), params, dbus.UInt32(screen))


def _plasma_uri(shell, screen: int = 0) -> str:
    # Экран вне диапазона не ошибка: плазма отдаёт словарь с пустым Image
    # (замер на DeskMin, 1 экран, wallpaper(1) → Image: None).
    raw = _plasma_wallpaper(shell, screen).get("Image", "")
    return str(raw) if raw else ""


def _plasma_apply(uri: str, fill_mode: int = FILL_STRETCH) -> str:
    """Плазма ставит фон каждому экрану отдельно: режима «растянуть на все» нет.

    При одном экране это ровно то же, что `spanned` в Cinnamon. При нескольких
    каждый экран получает весь холст, поэтому непрерывность через рамки держится
    только на одноэкранной раскладке — см. описание пакета.
    """
    shell = _plasma_shell()
    for screen in range(_plasma_screen_count(shell)):
        _plasma_set(shell, uri, screen, fill_mode)
    got = _plasma_uri(shell)
    if got != uri:
        raise RuntimeError(f"фон не применился: ожидалось {uri}, получено {got or 'пусто'}")
    return got


# --------------------------------------------------------------------------
# Cinnamon (gsettings)


def gsettings_get(key: str) -> str:
    r = _run(["gsettings", "get", SCHEMA, key])
    return _unwrap_gvariant_string(r.stdout)


def current_uri() -> str:
    if backend() == "plasma":
        return _plasma_uri(_plasma_shell())
    return gsettings_get(KEY)


def current_path() -> Path | None:
    uri = current_uri()
    if not uri.startswith("file://"):
        return None
    from urllib.parse import unquote, urlparse

    return Path(unquote(urlparse(uri).path))


def apply_picture(path: Path) -> str:
    uri = path.expanduser().as_uri()
    if backend() == "plasma":
        return _plasma_apply(uri)
    r = _run(["gsettings", "set", SCHEMA, KEY, _gvariant_string(uri)])
    if r.returncode != 0:
        raise RuntimeError(f"gsettings set не сработал: {r.stderr.strip()}")
    _run(["gsettings", "set", SCHEMA, OPTIONS, "spanned"])
    got = current_uri()
    if got != uri:
        raise RuntimeError(f"фон не применился: ожидалось {uri}, получено {got}")
    return uri


def restore_uri(uri: str):
    if backend() == "plasma":
        return _plasma_apply(uri, FILL_CROP)
    r = _run(["gsettings", "set", SCHEMA, KEY, _gvariant_string(uri)])
    if r.returncode != 0:
        raise RuntimeError(f"gsettings set не сработал: {r.stderr.strip()}")
    _run(["gsettings", "set", SCHEMA, OPTIONS, "spanned"])
    got = current_uri()
    if got != uri:
        raise RuntimeError(f"откат не сработал: {got} != {uri}")
    return got


def legacy_original_uri() -> str | None:
    """Исходный фон из бэкапа старой установки WallGen."""
    try:
        for line in LEGACY_BACKUP.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("picture-uri"):
                return _unwrap_gvariant_string(line.split("=", 1)[1])
    except OSError:
        return None
    return None


# --------------------------------------------------------------------------
# запускалки в ~/.local/bin


def ensure_launchers() -> list[str]:
    """Симлинки в ~/.local/bin — чтобы systemd и меню не зависели от рабочего каталога."""
    LOCAL_BIN.mkdir(parents=True, exist_ok=True)
    made = []
    for name in ("wallgenctl", "wallgen-gui"):
        target = PROJECT_ROOT / name
        link = LOCAL_BIN / name
        if not target.exists():
            continue
        try:
            if link.is_symlink() or link.exists():
                link.unlink()
            link.symlink_to(target)
            made.append(str(link))
        except OSError:
            continue
    return made


def open_folder(path: Path):
    _run(["xdg-open", str(path)])
