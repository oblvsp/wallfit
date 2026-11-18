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


def _run(cmd, check=False):
    return subprocess.run(cmd, capture_output=True, text=True)


def gsettings_get(key: str) -> str:
    r = _run(["gsettings", "get", SCHEMA, key])
    return r.stdout.strip().strip("'")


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
    r = _run(["gsettings", "set", SCHEMA, KEY, f"'{uri}'"])
    if r.returncode != 0:
        raise RuntimeError(f"gsettings set не сработал: {r.stderr.strip()}")
    _run(["gsettings", "set", SCHEMA, OPTIONS, "spanned"])
    got = current_uri()
    if got != uri:
        raise RuntimeError(f"фон не применился: ожидалось {uri}, получено {got}")
    return uri


def restore_uri(uri: str):
    r = _run(["gsettings", "set", SCHEMA, KEY, f"'{uri}'"])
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
                return line.split("=", 1)[1].strip().strip("'")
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
