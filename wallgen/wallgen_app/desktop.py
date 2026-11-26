"""Рабочий стол Cinnamon и systemd: применение фона и расписание."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from .settings import STATE_DIR, LEGACY_BACKUP

SCHEMA = "org.cinnamon.desktop.background"
KEY = "picture-uri"
OPTIONS = "picture-options"
UNIT = "wallgen-app-rotate"
LEGACY_UNITS = ("wallgen-rotate.timer", "wallgen-verify.timer")
USER_UNIT_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd" / "user"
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
# systemd


def unit_path(name: str) -> Path:
    return USER_UNIT_DIR / name


SERVICE_TEMPLATE = """[Unit]
Description=WallGen: перегенерация и смена обоев рабочего стола

[Service]
Type=oneshot
ExecStart=%h/.local/bin/wallgenctl tick
Environment=DISPLAY=:0
Environment=XDG_RUNTIME_DIR=/run/user/%U
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/%U/bus
Nice=10
IOSchedulingClass=best-effort
IOSchedulingPriority=7
TimeoutStartSec=300
"""

TIMER_TEMPLATE = """[Unit]
Description=WallGen: расписание смены обоев

[Timer]
OnActiveSec=90s
OnUnitActiveSec={interval}min
AccuracySec=1m
RandomizedDelaySec=3min
Unit={unit}.service

[Install]
WantedBy=timers.target
"""


def write_units(interval_minutes: int):
    USER_UNIT_DIR.mkdir(parents=True, exist_ok=True)
    unit_path(f"{UNIT}.service").write_text(SERVICE_TEMPLATE, encoding="utf-8")
    unit_path(f"{UNIT}.timer").write_text(
        TIMER_TEMPLATE.format(interval=interval_minutes, unit=UNIT), encoding="utf-8"
    )
    _run(["systemctl", "--user", "daemon-reload"])


def enable_schedule(interval_minutes: int) -> dict:
    write_units(interval_minutes)
    _run(["systemctl", "--user", "enable", "--now", f"{UNIT}.timer"])
    _run(["systemctl", "--user", "restart", f"{UNIT}.timer"])
    return schedule_status()


def disable_schedule() -> dict:
    _run(["systemctl", "--user", "disable", "--now", f"{UNIT}.timer"])
    return schedule_status()


def schedule_status() -> dict:
    unit = f"{UNIT}.timer"
    enabled = _run(["systemctl", "--user", "is-enabled", unit]).stdout.strip()
    active = _run(["systemctl", "--user", "is-active", unit]).stdout.strip()
    timers = _run(
        ["systemctl", "--user", "list-timers", "--all", "--no-pager", unit]
    ).stdout.strip()
    next_run = ""
    for line in timers.splitlines()[1:]:
        if unit in line:
            parts = line.split()
            next_run = parts[0] if parts else ""
            break
    return {
        "unit": unit,
        "enabled": enabled == "enabled",
        "active": active == "active",
        "state": enabled,
        "next_run": next_run,
        "installed": unit_path(unit).exists(),
        "raw": timers,
    }


def last_run_result() -> str:
    r = _run(["systemctl", "--user", "show", f"{UNIT}.service", "-p", "Result", "-p", "ExecMainStatus"])
    return " ".join(r.stdout.split())


def migrate_legacy() -> list[str]:
    """Отключает старые таймеры wallgen-rotate/verify, файлы сохраняет."""
    moved = []
    backup_dir = STATE_DIR / "legacy-units"
    names = []
    for timer in LEGACY_UNITS:
        names.extend((timer, timer.removesuffix(".timer") + ".service"))
    for name in names:
        _run(["systemctl", "--user", "disable", "--now", name])
        src = unit_path(name)
        if src.exists():
            backup_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(backup_dir / name))
            moved.append(name)
        link = USER_UNIT_DIR / "timers.target.wants" / name
        if link.is_symlink() or link.exists():
            link.unlink(missing_ok=True)
    if moved:
        _run(["systemctl", "--user", "daemon-reload"])
    return moved


def legacy_active() -> list[str]:
    out = []
    for name in LEGACY_UNITS:
        state = _run(["systemctl", "--user", "is-active", name]).stdout.strip()
        if state == "active":
            out.append(name)
    return out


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
