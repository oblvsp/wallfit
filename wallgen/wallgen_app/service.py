"""Операции приложения: библиотека, генерация, применение, ротация."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from . import classic, desktop, palettes, slicer, wallfit
from .engine import Layout, STYLES, apply_palette, render, seed_for
from .settings import (
    Config,
    Lock,
    State,
    THUMB_DIR,
    load_config,
    load_state,
    save_state,
)

MAX_BATCH = 20


def styles_for(mode: str) -> dict[str, tuple[str, str]]:
    """Список стилей режима: slug -> (название, пояснение)."""
    if mode == "classic":
        return {
            slug: (title, "демосцена") for slug, title in classic.CLASSIC_TITLES.items()
        }
    if mode == "vector":
        from .vector_engine import SCENES
        return {slug: (sc.title, sc.note) for slug, sc in SCENES.items()}
    return {slug: (st.title, st.note) for slug, st in STYLES.items()}


def layout_for(cfg: Config) -> Layout:
    """Полотно и миллиметры стола — из движка, единственный источник (спека §2)."""
    return wallfit.layout()


@dataclass
class Item:
    path: Path
    kind: str
    mode: str
    style: str
    seed: int | None
    title: str
    mtime: float
    size: int

    def as_dict(self):
        return {
            "path": str(self.path),
            "name": self.path.name,
            "kind": self.kind,
            "mode": self.mode,
            "style": self.style,
            "seed": self.seed,
            "title": self.title,
            "mtime": self.mtime,
            "size": self.size,
        }


def _png_meta(path: Path):
    try:
        with Image.open(path) as im:
            info = im.info
        return info.get("wallgen.style"), info.get("wallgen.seed")
    except Exception:
        return None, None


def _vector_title(style, fallback: str) -> str:
    """Название векторного кадра из реестра; слаг не найден — имя файла, не отказ."""
    from .vector_engine import SCENES
    scene = SCENES.get(style or "")
    return scene.title if scene else fallback


def history_dirs(history: list) -> list[Path]:
    """Папки уже поставленных обоев — в порядке первой встречи, без повторов.

    Библиотека обязана находить готовые ковры там, куда их положил человек или
    прежний прогон: четыре подпапки `wall_dir` — про движки, а про «что вообще
    стояло на столе» знает только история.
    """
    seen: set[str] = set()
    out: list[Path] = []
    for row in history or []:
        raw = row.get("path") if isinstance(row, dict) else None
        if not raw:
            continue
        parent = Path(str(raw)).expanduser().parent
        key = str(parent.resolve()) if parent.exists() else str(parent)
        if key in seen:
            continue
        seen.add(key)
        out.append(parent)
    return out


def _is_finished(path: Path, canvas: tuple[int, int] | None) -> bool:
    """Готовый ковёр — он же кадр стола: чужой размер в библиотеке не показан."""
    if canvas is None:
        return True
    try:
        with Image.open(path) as im:
            return im.size == (int(canvas[0]), int(canvas[1]))
    except Exception:
        return False


def _discover(dirs: list[Path], canvas, taken: set[str]) -> list[Item]:
    """PNG из папок человека и истории: рекурсивно, скрытое и дубли — мимо."""
    found: list[Item] = []
    for folder in dirs:
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob("*.png")):
            if any(part.startswith(".") for part in path.relative_to(folder).parts):
                continue
            if not path.is_file():
                continue
            key = str(path.resolve())
            if key in taken or not _is_finished(path, canvas):
                continue
            try:
                st = path.stat()
            except OSError:
                continue
            taken.add(key)
            found.append(Item(path, "source", "", "", None, path.stem,
                              st.st_mtime, st.st_size))
    return found


def library(cfg: Config | None = None, canvas: tuple[int, int] | None = None,
            extra_dirs: list[Path] | None = None) -> list[Item]:
    """Все обои приложения: современные, классические, векторные и нарезанные из фото.

    Три папки движка (`cfg.mode_paths`: modern, classic, vector) обходятся тем же циклом —
    они и есть выход движков, их размер знать не надо. Сверху кладётся обход `wall_dir`
    рекурсивно и папки из истории (`extra_dirs`): там лежат готовые ковры, и отбираются они
    по размеру холста. `kind="source"` у найденного — не случайность: «Удалить все
    сгенерированные» чинит только своё, движковское: чужие файлы под нож не идут.
    """
    cfg = cfg or load_config()
    items: list[Item] = []
    taken: set[str] = set()
    for path in sorted(cfg.wall_path.glob("*.png")):
        try:
            st = path.stat()
        except OSError:
            continue  # W-017: файл исчез между glob и stat (prune/CLI)
        taken.add(str(path.resolve()))
        items.append(
            Item(path, "classic", "legacy", "", None, path.stem, st.st_mtime, st.st_size)
        )
    for mode, folder in (("modern", cfg.modern_path), ("classic", cfg.classic_path),
                         ("vector", cfg.vector_path)):
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.png")):
            try:
                st = path.stat()
            except OSError:
                continue
            taken.add(str(path.resolve()))
            style, seed = _png_meta(path)
            if mode == "vector":
                title = _vector_title(style, path.stem)
            elif style in STYLES:
                title = STYLES[style].title
            else:
                title = classic.CLASSIC_TITLES.get(style or "", path.stem)
            items.append(
                Item(
                    path,
                    "generated",
                    mode,
                    style or "",
                    int(seed) if seed and seed.isdigit() else None,
                    title,
                    st.st_mtime,
                    st.st_size,
                )
            )
    if cfg.sliced_path.is_dir():
        for path in sorted(cfg.sliced_path.glob("*.png")):
            try:
                st = path.stat()
            except OSError:
                continue
            taken.add(str(path.resolve()))
            items.append(
                Item(path, "sliced", "sliced", "", None,
                     slicer.title_for(path), st.st_mtime, st.st_size)
            )
    items += _discover([cfg.wall_path, *[Path(d) for d in (extra_dirs or [])]],
                       canvas, taken)
    items.sort(key=lambda i: i.mtime, reverse=True)
    return items


def thumb_path(path: Path, width: int = 440) -> Path:
    try:
        stat = path.stat()
    except OSError:
        stat = None
    key = hashlib.sha1(
        f"{path}:{getattr(stat, 'st_mtime', 0)}:{getattr(stat, 'st_size', 0)}:{width}"
        .encode("utf-8")
    ).hexdigest()[:16]
    return THUMB_DIR / f"{key}.png"


def make_thumb(path: Path, width: int = 440) -> Path:
    out = thumb_path(path, width)
    if out.exists():
        return out
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    # W-016/WG-06: уникальное имя временного файла, чтобы параллельные потоки
    # не писали в один и тот же `<hash>.tmp`.
    import os
    import tempfile

    fd, tmp_name = tempfile.mkstemp(dir=THUMB_DIR, prefix=".thumb-", suffix=".tmp")
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            h = max(1, int(width * im.height / im.width))
            im = im.resize((width, h), Image.Resampling.LANCZOS)
            im.save(tmp, "PNG", compress_level=9)
        tmp.replace(out)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return out


def _vector_apply_refusal(cfg: Config, apply_after: bool) -> None:
    """Векторный режим не применяет фон сам.

    `render_desk` даёт три кадра по панелям, а фон ставится одним файлом
    (`desktop.apply_picture:40-49` — `picture-uri` плюс `options spanned`), поэтому
    применение векторных обоев на стол — отдельный шаг. Отказ до первого экспорта:
    29 отрендеренных кадров и отказ на последнем — работа впустую, а не «отказ вслух».
    """
    if apply_after and cfg.mode == "vector":
        raise ValueError(
            "векторный режим не применяет фон сам: три кадра по панелям не становятся "
            "одним picture-uri; применение векторных обоев на стол — отдельный шаг")


def _vector_lum(panels) -> tuple[float, float]:
    """Средняя яркость и p95 по кадрам — ключи те же, что печатает `cli.py:33`.

    Числа режимов между собой несравнимы: здесь Rec.601 по полному кадру через
    гистограмму, у движка `engine._lum_stats` — Rec.709 по даунскейлу 368×160,
    и p95 берётся по первому уровню, достигшему 95 % массы, а не по `s[int(n*0.95)]`.

    Только Pillow: numpy в приложении запрещён (спека §1 граница 5). Гистограмма 256
    ячеек на кадр, порядок миллисекунд.
    """
    hist = [0] * 256
    total = 0
    for p in panels:
        with Image.open(p) as im:
            for level, n in enumerate(im.convert("L").histogram()):
                hist[level] += n
                total += n
    mean = sum(i * n for i, n in enumerate(hist)) / max(total, 1)
    acc, p95 = 0, 255
    for level, n in enumerate(hist):
        acc += n
        if acc >= total * 0.95:
            p95 = level
            break
    return round(mean, 2), round(float(p95), 2)


def generate(
    cfg: Config,
    style: str,
    seed: int | None = None,
    apply_after: bool = False,
    layout: Layout | None = None,
) -> dict:
    _vector_apply_refusal(cfg, apply_after)
    cfg.generated_path.mkdir(parents=True, exist_ok=True)
    layout = layout or layout_for(cfg)
    use_seed = seed_for(style, seed)
    path = cfg.generated_path / f"{style}-{use_seed:08x}.png"
    if cfg.mode == "vector":
        from . import vector_render
        from .vector_engine import SCENES
        if style not in SCENES:
            raise ValueError(f"неизвестный векторный сюжет: {style}")
        if layout.desk is None:
            raise ValueError("геометрия стола не получена: кроп по панелям невозможен")
        t0 = time.time()
        res = vector_render.render_desk(style, layout.desk, cfg.vector_path,
                                        seed=use_seed, style=style)
        mean, p95 = _vector_lum(res["panels"])
        return {"path": str(res["panels"][0]), "style": style, "seed": use_seed,
                "elapsed": time.time() - t0,
                "size": sum(p.stat().st_size for p in res["panels"]),
                "metrics": {"mean": mean, "p95": p95},
                "panels": [str(p) for p in res["panels"]], "svg": str(res["svg"])}
    if cfg.mode == "classic":
        if style not in classic.CLASSIC_STYLES:
            raise ValueError(f"неизвестный классический пресет: {style}")
        res = classic.render_classic(style, use_seed, path, layout=layout,
                                     variant=palettes.get(cfg.palette))
    else:
        if style not in STYLES:
            raise ValueError(f"неизвестный стиль: {style}")
        apply_palette(palettes.get(cfg.palette).tokens)
        res = render(style, use_seed, path, layout=layout, comfort=cfg.comfort)
        res = res.as_dict()
    if apply_after:
        apply_path(cfg, path, style=style, seed=use_seed)
    return res


def generate_many(
    cfg: Config,
    styles,
    count: int,
    seed: int | None = None,
    apply_after: bool = False,
    layout: Layout | None = None,
    progress=None,
) -> list[dict]:
    """Пакетная генерация: count картинок по кругу из списка стилей."""
    _vector_apply_refusal(cfg, apply_after)
    styles = [s for s in styles]
    if not styles:
        raise ValueError("нет стилей для генерации")
    count = max(1, min(MAX_BATCH, int(count)))
    layout = layout or layout_for(cfg)
    out = []
    for i in range(count):
        slug = styles[i % len(styles)]
        use_seed = None if seed is None else seed + i
        if progress:
            progress(i, count, slug)
        out.append(
            generate(
                cfg,
                slug,
                seed=use_seed,
                apply_after=apply_after and i == count - 1,
                layout=layout,
            )
        )
    return out


def cut_photo(cfg: Config, photo: Path, values: dict, apply_after: bool = False) -> dict:
    """Нарезать фото под стол движком `wallfit`; фон меняется только по просьбе.

    Отказ движка летит наружу до `apply_path`: на отказе фон не трогается, а
    слово CLI остаётся словом CLI.
    """
    path, report = slicer.cut(cfg, photo, values)
    applied = None
    if apply_after:
        applied = apply_path(cfg, path, style="sliced", seed=None)
    return {"path": str(path), "report": report, "applied": applied}


def apply_path(cfg: Config, path: Path, style: str = "", seed: int | None = None) -> str:
    path = Path(path)
    with Lock():
        state = load_state()
        current = desktop.current_uri()
        if not state.original_uri:
            legacy = desktop.legacy_original_uri()
            if legacy and not _is_own(legacy):
                state.original_uri = legacy
            elif not _is_own(current):
                state.original_uri = current
        uri = desktop.apply_picture(path)
        state.current = str(path)
        state.history.append(
            {
                "file": path.name,
                "path": str(path),
                "style": style,
                "seed": seed,
                "uri": uri,
                "ts": time.time(),
            }
        )
        save_state(state)
    return uri


def _is_own(uri: str) -> bool:
    if not uri.startswith("file://"):
        return False
    return "wallgen" in uri.lower()


def _uri_path(uri: str) -> Path | None:
    """Путь из file://-URI; не file:// — None (проверять нечего)."""
    from urllib.parse import unquote, urlparse
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        return None
    return Path(unquote(parsed.path))


def restore_original(cfg: Config | None = None) -> str:
    cfg = cfg or load_config()
    state = load_state()
    uri = state.original_uri or desktop.legacy_original_uri()
    if not uri:
        raise RuntimeError("не сохранён исходный фон")
    path = _uri_path(uri)
    if path is not None and not path.exists():
        raise RuntimeError(
            f"исходный фон исчез с диска: {path} — откат невозможен, "
            "поставьте обои заново или поправьте original_uri в state.json")
    desktop.restore_uri(uri)
    state.current = None
    save_state(state)
    return uri


def _generated_files(cfg: Config) -> list[Path]:
    """Файлы, сгенерированные приложением, из папок всех трёх движков."""
    out = []
    for folder in cfg.mode_paths:
        if not folder.is_dir():
            continue
        for p in folder.glob("*.png"):
            style, _ = _png_meta(p)
            if style is None:
                continue  # не наш файл — не трогаем
            out.append(p)
    return out


def prune(cfg: Config, keep: int | None = None):
    keep = keep if keep is not None else cfg.keep
    if keep < 0:
        raise ValueError("keep не может быть отрицательным")
    current = desktop.current_path()
    files = _generated_files(cfg)
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    removed = []
    for p in files[keep:]:
        if current and p.resolve() == current.resolve():
            continue
        try:
            p.unlink()
            removed.append(p.name)
        except OSError:
            continue
    return removed


def delete_generated(cfg: Config) -> list[str]:
    """Удаляет все сгенерированные обои. Если текущий фон был одним из них — возвращает исходный."""
    current = desktop.current_path()
    removed = []
    for p in _generated_files(cfg):
        try:
            p.unlink()
            removed.append(p.name)
        except OSError:
            continue
    if current and current.parent in cfg.mode_paths:
        restore_original(cfg)
    return removed


def pick_style(cfg: Config, state: State) -> str:
    available = list(styles_for(cfg.mode))
    styles = [s for s in (cfg.styles or []) if s in available] or available
    style = styles[state.rotation_index % len(styles)]
    state.rotation_index += 1
    return style


def tick(cfg: Config | None = None) -> dict:
    """Один цикл расписания: сгенерировать (или выбрать) и поставить фон."""
    cfg = cfg or load_config()
    with Lock():
        state = load_state()
        result = {"action": "rotate", "applied": None}
        if cfg.regenerate:
            style = pick_style(cfg, state)
            seed = seed_for(style)
            res = generate(cfg, style, seed=seed, apply_after=True, layout=layout_for(cfg))
            result.update(
                {
                    "action": "regenerate",
                    "style": style,
                    "seed": seed,
                    "path": res["path"],
                    "metrics": res.get("metrics"),
                    "elapsed": round(res["elapsed"], 2),
                    "applied": desktop.current_uri(),
                }
            )
        else:
            items = [i for i in library(cfg) if str(i.path) != (state.current or "")]
            items.sort(key=lambda i: i.mtime)
            if not items:
                raise RuntimeError("нет обоев для ротации")
            item = items[0]
            uri = apply_path(cfg, item.path, style=item.style, seed=item.seed)
            result.update({"action": "rotate", "path": str(item.path), "applied": uri})
        # apply_path записал свою копию состояния — забираем её, но сохраняем счётчик ротации
        fresh = load_state()
        fresh.rotation_index = state.rotation_index
        fresh.last_tick = time.time()
        save_state(fresh)
        prune(cfg)
        return result


def status(cfg: Config | None = None) -> dict:
    cfg = cfg or load_config()
    state = load_state()
    items = library(cfg)
    cur = desktop.current_path()
    return {
        "current": str(cur) if cur else "",
        "current_uri": desktop.current_uri(),
        "original_uri": state.original_uri,
        "total": len(items),
        "generated": sum(1 for i in items if i.kind == "generated"),
        "modern": sum(1 for i in items if i.mode == "modern"),
        "classic": sum(1 for i in items if i.mode == "classic"),
        "legacy": sum(1 for i in items if i.mode == "legacy"),
        "sliced": sum(1 for i in items if i.mode == "sliced"),
        "layout": layout_for(cfg).as_dict(),
        "history": state.history[-10:],
        "last_tick": state.last_tick,
        "config": cfg.as_dict(),
    }
