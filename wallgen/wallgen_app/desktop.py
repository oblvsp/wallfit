"""Рабочий стол Cinnamon: применение фона и симлинки запуска."""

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


def gsettings_get(key: str) -> str:
    r = _run(["gsettings", "get", SCHEMA, key])
    return _unwrap_gvariant_string(r.stdout)


def current_uri() -> str:
    return gsettings_get(KEY)


def current_path() -> Path | None:
    uri = current_uri()
    if not uri.startswith("file://"):
        return None
    from urllib.parse import unquote, urlparse

    return Path(unquote(urlparse(uri).path))


def apply_picture(path: Path) -> str:
    uri = path.expanduser().as_uri()
    r = _run(["gsettings", "set", SCHEMA, KEY, _gvariant_string(uri)])
    if r.returncode != 0:
        raise RuntimeError(f"gsettings set не сработал: {r.stderr.strip()}")
    _run(["gsettings", "set", SCHEMA, OPTIONS, "spanned"])
    got = current_uri()
    if got != uri:
        raise RuntimeError(f"фон не применился: ожидалось {uri}, получено {got}")
    return uri


def restore_uri(uri: str):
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
