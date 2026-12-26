"""Пути, конфиг и состояние приложения."""

from __future__ import annotations

import fcntl
import json
import math
import os
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path

APP = "wallgen-app"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / APP
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / APP
CONFIG_PATH = CONFIG_DIR / "config.json"
STATE_PATH = STATE_DIR / "state.json"
LOCK_PATH = STATE_DIR / "lock"
THUMB_DIR = CACHE_DIR / "thumbs"


def pictures_dir() -> Path:
    """Локализованная XDG-папка изображений, полученная на лету: в исходнике её
    имени нет — рецензия 30.11, §14.1 (решение владельца: guard дерева ловит голое
    имя личной папки, поэтому код обязан спрашивать систему, а не печатать литерал).
    """
    try:
        import gi
        gi.require_version("GLib", "2.0")
        from gi.repository import GLib
        got = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        if got:
            return Path(got)
    except Exception:  # noqa: BLE001 — gi может отсутствовать в headless-подъёме
        pass
    return Path.home() / "Pictures"


DEFAULT_WALL_DIR = pictures_dir() / "WallGen"
GENERATED_SUBDIR = "modern"
LEGACY_HOME = Path.home() / "Документы" / "WallGen"
LEGACY_BACKUP = LEGACY_HOME / "background-backup.txt"

ALL_STYLES = (
    "aurora",
    "deepfield",
    "orbit",
    "gridhorizon",
    "dune",
    "rain",
    "marble",
    "mist",
    "lattice",
    "bokeh",
    "ridge",
    "ripple",
    "mesh",
    "strata",
    "topo",
    "prism",
    "arcs",
    "monolith",
    "waves",
    "zen",
)
MODES = ("modern", "classic", "vector")


def known_styles() -> set[str]:
    from .classic import CLASSIC_TITLES
    from .engine import STYLES

    return set(STYLES) | set(CLASSIC_TITLES)


@dataclass
class Config:
    version: int = 3
    wall_dir: str = str(DEFAULT_WALL_DIR)
    generated_subdir: str = GENERATED_SUBDIR
    regenerate: bool = True
    keep: int = 24
    styles: list[str] = field(default_factory=lambda: list(ALL_STYLES))
    comfort: bool = True
    mode: str = "modern"
    palette: str = "v1"
    # ширина физической рамки по имени монитора, мм; «*» — для всех мониторов
    bezels: dict[str, float] = field(default_factory=dict)
    # измеренный линейкой верх панели по имени монитора, мм вниз от самой
    # высокой кромки стола; задавать либо у всех мониторов, либо ни у кого
    top_mm: dict[str, float] = field(default_factory=dict)

    @property
    def wall_path(self) -> Path:
        return Path(os.path.expanduser(self.wall_dir))

    @property
    def generated_path(self) -> Path:
        """Куда пишет `generate()`. Для vector это ровно `vector_path`: иначе кадры
        легли бы в папку modern-движка, а библиотека и уборка смотрят в `vector_path`.
        """
        sub = {"classic": "classic", "vector": "vector"}.get(self.mode, self.generated_subdir)
        return self.wall_path / sub

    @property
    def modern_path(self) -> Path:
        return self.wall_path / self.generated_subdir

    @property
    def classic_path(self) -> Path:
        return self.wall_path / "classic"

    @property
    def sliced_path(self) -> Path:
        """Холсты из фото: их не создаёт ни один из двух движков.

        Папки нет в `mode_paths` намеренно — иначе `prune()` и «Удалить все
        сгенерированные» начали бы выбрасывать нарезанные пользователем обои.
        """
        return self.wall_path / "sliced"

    @property
    def vector_path(self) -> Path:
        """Кадры векторного рендера. В `mode_paths` намеренно: их создаёт приложение,
        а не человек, — как `modern_path` и `classic_path` (спека §6).
        """
        return self.wall_path / "vector"

    @property
    def mode_paths(self) -> tuple[Path, Path, Path]:
        """Папки обоев всех трёх движков — библиотека показывает их вместе."""
        return (self.modern_path, self.classic_path, self.vector_path)

    def as_dict(self):
        return asdict(self)


@dataclass
class State:
    history: list[dict] = field(default_factory=list)
    current: str | None = None
    original_uri: str | None = None
    last_tick: float = 0.0
    rotation_index: int = 0

    def as_dict(self):
        return asdict(self)


def _tops(raw) -> dict[str, float]:
    """Измеренные верха панелей: словарь «имя монитора» → миллиметры."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("top_mm должен быть словарём «имя монитора»: миллиметры")
    out: dict[str, float] = {}
    for name, value in raw.items():
        try:
            mm = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"top_mm: {name} — не число ({value!r})") from None
        if not math.isfinite(mm):
            raise ValueError(f"top_mm: {name} — не конечное число ({value!r})")
        out[str(name)] = mm
    return out


def load_config() -> Config:
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Config()
    if not isinstance(data, dict):
        return Config()
    cfg = Config()
    for key in cfg.as_dict():
        if key in data:
            setattr(cfg, key, data[key])
    if cfg.mode not in MODES:
        cfg.mode = "modern"
    valid = known_styles()
    cfg.styles = [s for s in cfg.styles if s in valid]
    if not cfg.styles:
        cfg.styles = list(ALL_STYLES)
    cfg.keep = max(1, int(cfg.keep))
    if not isinstance(cfg.bezels, dict):
        cfg.bezels = {}
    # прежняя настройка была одна на все мониторы — переносим её как «*»
    legacy = data.get("bezel_mm")
    if legacy and not cfg.bezels:
        cfg.bezels = {"*": legacy}
    cfg.bezels = {
        str(k): max(0.0, min(40.0, float(v))) for k, v in cfg.bezels.items()
    }
    cfg.top_mm = _tops(cfg.top_mm)
    cfg.version = Config.version
    return cfg


def _atomic_write_text(path: Path, text: str) -> None:
    """Уникальный временный файл рядом с целью и атомарная замена (W-016)."""
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        tmp.unlink(missing_ok=True)
        raise


def save_config(cfg: Config):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(CONFIG_PATH, json.dumps(cfg.as_dict(), ensure_ascii=False, indent=2))


def load_state() -> State:
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return State()
    if not isinstance(data, dict):
        return State()
    st = State()
    for key in st.as_dict():
        if key in data:
            setattr(st, key, data[key])
    if not isinstance(st.history, list):
        st.history = []
    return st


def save_state(st: State):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    st.history = st.history[-200:]
    _atomic_write_text(STATE_PATH, json.dumps(st.as_dict(), ensure_ascii=False, indent=2))


class Lock:
    """Один экземпляр операции: ротация не должна накладываться сама на себя.

    Повторный вход из того же процесса не блокирует: flock привязан к дескриптору,
    а второй open() того же файла создаёт новый и конфликтует сам с собой.
    """

    _depth = 0
    _owner: int | None = None

    def __init__(self, timeout: float = 120.0):
        self.timeout = timeout
        self.fh = None

    def __enter__(self):
        pid = os.getpid()
        if Lock._owner == pid and Lock._depth > 0:
            Lock._depth += 1
            return self
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.fh = open(LOCK_PATH, "a+")
        deadline = time.time() + self.timeout
        while True:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > deadline:
                    self.fh.close()
                    self.fh = None
                    raise TimeoutError("занято другим процессом WallStudio")
                time.sleep(0.2)
        Lock._owner = pid
        Lock._depth = 1
        return self

    def __exit__(self, *exc):
        Lock._depth -= 1
        if Lock._depth == 0 and self.fh:
            fcntl.flock(self.fh, fcntl.LOCK_UN)
            self.fh.close()
            self.fh = None
            Lock._owner = None
        return False
