"""WallAI: план пакета, манифест свипа и посадка кадров на измеренном столе.

Сети здесь нет намеренно: растр приносит внешний `scripts/giga_sweep.mjs`, а этот модуль
превращает готовые промпты в задание, а скачанные кадры — в холст. Пропорция берётся из
геометрии монитора, а не из головы: живой зонд 10.12 показал, что чат слушает только
явный текст про соотношение (без него отдаёт 3:2 независимо от панели).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING

from . import slicer, wallfit
from .settings import Config

if TYPE_CHECKING:                      # Pillow нужен при сборке холста, не при импорте плана
    from PIL import Image

PANEL_ORDER = ("L", "C", "R")
PROMPT_STAGES = ("base", "ref")
# i2i-шаг из архивного метода: та же сцена, но без зерна и с жёсткими краями
REF_PROMPT = ("Keep the exact same composition, subject, color palette and flat minimalist "
              "style. Make every edge crisp and sharp, increase contrast between the main "
              "subject and the background. Remove any grain, noise, blur and haze.")
# что вырезает проверка содержимого: формулировку подсказал отказ 10.12 на «16:9 … triptych»
_ALT_WORDS = (r"\s*three-panel triptych\s*", r"\s*(?:left|center|right) panel of a\s*",
              r"\s*triptych\s*")


class AiPlanError(RuntimeError):
    """Пакет не собирается: источник промптов неполон или противоречив."""


class AiGeometryError(RuntimeError):
    """Кадр не садится на стол: не та пропорция или чат перестал её слушать."""


def ratio_of(width: int, height: int) -> str:
    """Пропорция монитора словами, которые слушает чат (1024×1280 → «4:5»)."""
    frac = Fraction(width, height).limit_denominator(32)
    return f"{frac.numerator}:{frac.denominator}"


def ratio_tail(ratio: str) -> str:
    side, other = ratio.split(":")
    axis = "Горизонтальный" if int(side) >= int(other) else "Вертикальный"
    return (f" {axis} кадр, соотношение сторон ровно {ratio},"
            f" композиция под экран монитора.")


def alt_prompt(prompt: str) -> str:
    """Тот же сюжет без слов, на которые ругается проверка содержимого."""
    out = prompt
    for pattern in _ALT_WORDS:
        out = re.sub(pattern, " ", out)
    return re.sub(r"\s{2,}", " ", out).strip()


@dataclass(frozen=True)
class Job:
    """Один вызов чата: что отправить, что приложить и куда скачать."""

    job: str
    id: int
    slug: str
    panel: str
    stage: str
    ratio: str
    prompt: str
    prompt_alt: str
    attach: str | None
    out: str


def plan_jobs(
    prompts: list[dict],
    sizes: dict[str, tuple[int, int]],
    panels: tuple[str, ...] = PANEL_ORDER,
    stages: tuple[str, ...] = PROMPT_STAGES,
    limit: int | None = None,
) -> list[Job]:
    """`prompts.jsonl` архива → список вызовов чата. Один id = один сюжет = три панели."""
    for row in prompts:
        if not str(row.get("prompt") or "").strip():
            raise AiPlanError(f"пустой промпт в id {row.get('id')} {row.get('panel')}")
        if row.get("panel") not in panels:
            raise AiPlanError(f"неизвестная панель {row.get('panel')!r} в id {row.get('id')}")
    for stage in stages:
        if stage not in PROMPT_STAGES:
            raise AiPlanError(f"неизвестная стадия {stage!r}")
    ids = sorted({int(r["id"]) for r in prompts})
    if limit is not None:
        ids = ids[: max(0, int(limit))]
    jobs: list[Job] = []
    for sid in ids:
        rows = {r["panel"]: r for r in prompts if int(r["id"]) == sid}
        for panel in panels:
            if panel not in rows:
                raise AiPlanError(f"сюжет {sid}: нет панели {panel}")
            if panel not in sizes:
                raise AiPlanError(f"сюжет {sid}: нет размера монитора для панели {panel}")
            ratio = ratio_of(*sizes[panel])
            stem = f"f{sid:02d}{panel}"
            base = str(rows[panel]["prompt"]).strip() + ratio_tail(ratio)
            for stage in stages:
                jobs.append(Job(
                    job=f"{stem}-{stage}",
                    id=sid,
                    slug=str(rows[panel].get("slug") or f"scene{sid:02d}"),
                    panel=panel,
                    stage=stage,
                    ratio=ratio,
                    prompt=base if stage == "base" else REF_PROMPT + ratio_tail(ratio),
                    prompt_alt=alt_prompt(base if stage == "base" else REF_PROMPT),
                    attach=None if stage == "base" else f"raw/{stem}-base.jpg",
                    out=f"raw/{stem}-{stage}.jpg",
                ))
    return jobs


def write_jobs(path: Path, jobs: list[Job]) -> None:
    """План одним файлом; запись через tmp, чтобы полстроки не остались в jobs.jsonl."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(json.dumps(asdict(j), ensure_ascii=False) + "\n" for j in jobs),
                   encoding="utf-8")
    tmp.replace(path)


def read_jobs(path: Path) -> list[Job]:
    path = Path(path)
    if not path.is_file():
        raise AiPlanError(f"нет плана пакета: {path}")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]
    return [Job(**row) for row in rows]


CDN_HOST = "gc.cdn.giga.chat"


@dataclass
class Frame:
    """Строка `manifest.jsonl`: факт одного вызова чата, каким бы он ни был."""

    job: str
    status: str = "failed"
    src: str = ""
    sha256: str = ""
    w: int = 0
    h: int = 0
    bytes: int = 0
    ts: float = 0.0
    ms: int = 0
    reason: str = ""
    attempt: int = 1

    @property
    def cdn(self) -> bool:
        return f"//{CDN_HOST}/" in self.src

    @property
    def name(self) -> str:
        return f"{self.job}.jpg"


def read_manifest(path: Path) -> dict[str, Frame]:
    """Последняя строка на job: манифест — журнал прогона, повторы в нём легальны."""
    path = Path(path)
    out: dict[str, Frame] = {}
    if not path.is_file():
        return out
    known = set(Frame.__dataclass_fields__)
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        data = {k: v for k, v in json.loads(line).items() if k in known}
        out[str(data["job"])] = Frame(**data)
    return out


def is_done(frame: Frame | None, raw_dir: Path) -> bool:
    """Кадр считается готовым только если он скачан, с CDN и совпадает по sha256."""
    if frame is None or frame.status != "ok" or not frame.cdn or not frame.sha256:
        return False
    path = Path(raw_dir) / frame.name
    if not path.is_file():
        return False
    return frame.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def pending(jobs: list[Job], frames: dict[str, Frame], raw_dir: Path) -> list[Job]:
    return [j for j in jobs if not is_done(frames.get(j.job), raw_dir)]


def counts(jobs: list[Job], frames: dict[str, Frame], raw_dir: Path) -> dict:
    """Раздельно: готово, отказ содержимого, авария канала, ещё не запускалось."""
    tallied = {"ok": 0, "refused": 0, "failed": 0, "missing": 0}
    for job in jobs:
        frame = frames.get(job.job)
        if frame is None:
            tallied["missing"] += 1
        elif is_done(frame, raw_dir):
            tallied["ok"] += 1
        else:
            tallied["refused" if frame.status == "refused" else "failed"] += 1
    return {"jobs": len(jobs), **tallied}


MAX_CROP = 25.0


@dataclass(frozen=True)
class PanelFit:
    """Куда сажать кадр и сколько от него отрезается."""

    name: str
    pos: tuple[int, int]
    target: tuple[int, int]
    src: tuple[int, int]
    crop_pct: float


def panel_fit(panel: wallfit.PanelDesk, src_w: int, src_h: int,
              max_crop: float = MAX_CROP) -> PanelFit:
    """Cover-crop под панель: масштаб по узкой оси, лишнее отсекается по центру.

    Доля кропа — единственный дешёвый признак того, что чат перестал слушать текст про
    соотношение: на своих пропорциях она меньше процента (зонд 10.12), на чужих — десятки.
    """
    x, y, w, h = panel.canvas
    if min(src_w, src_h, w, h) <= 0:
        raise AiGeometryError(f"{panel.name}: нулевой размер источника или панели")
    scale = max(w / src_w, h / src_h)
    crop = 100.0 * (1.0 - (w * h) / (src_w * scale * src_h * scale))
    if crop > max_crop:
        raise AiGeometryError(
            f"{panel.name}: просили {ratio_of(w, h)}, пришло {src_w}×{src_h} "
            f"({ratio_of(src_w, src_h)}), кроп {crop:.1f} % выше порога {max_crop:.0f} %")
    return PanelFit(name=panel.name, pos=(x, y), target=(w, h), src=(src_w, src_h),
                    crop_pct=round(crop, 2))


def ordered_panels(desk: wallfit.Desk) -> dict[str, wallfit.PanelDesk]:
    """Панели стола слева направо → L, C, R. Ровно три — иначе триптиха нет."""
    panels = sorted(desk.panels, key=lambda p: p.canvas[0])
    if len(panels) != len(PANEL_ORDER):
        raise AiGeometryError(
            f"нужно ровно {len(PANEL_ORDER)} монитора, а видно {len(panels)}: "
            + ", ".join(p.name for p in panels))
    return dict(zip(PANEL_ORDER, panels))


def desk_sizes(desk: wallfit.Desk) -> dict[str, tuple[int, int]]:
    return {key: (p.canvas[2], p.canvas[3]) for key, p in ordered_panels(desk).items()}


BG = (12, 12, 14)
SHARPEN = (2, 50, 2)
TAGS = ("wallgen.source", "wallgen.batch", "wallgen.id", "wallgen.slug", "wallgen.panel",
        "wallgen.canvas", "wallgen.prompt-sha", "wallgen.metrics")


def canvas_name(cfg: Config, batch: str, sid: int, scene_slug: str, opts: dict) -> Path:
    """Имя по образцу нарезки: стабильный стем + 8 hex от настроек посадки."""
    stem = slicer.slug(Path(f"ai-{batch}-f{sid:02d}-{scene_slug}"))
    return cfg.sliced_path / f"{stem}-{slicer.digest(opts)}.png"


def scene_tag_values(batch: str, sid: int, slug: str, rows: list[dict],
                     canvas: tuple[int, int], prompt_sha: str = "") -> dict[str, str]:
    """Provenance пакета: чем, откуда, для чего и с какими отклонениями."""
    return {
        "wallgen.source": "ai",
        "wallgen.batch": batch,
        "wallgen.id": str(sid),
        "wallgen.slug": slug,
        "wallgen.panel": ",".join(r["panel"] for r in rows),
        "wallgen.canvas": f"{canvas[0]}x{canvas[1]}",
        "wallgen.prompt-sha": prompt_sha,
        "wallgen.metrics": json.dumps({"crops": [r["crop_pct"] for r in rows],
                                       "src": {r["panel"]: r["src"] for r in rows}},
                                      ensure_ascii=False),
    }


def _place(im: Image.Image, fit: PanelFit) -> Image.Image:
    """Cover-crop по центру + LANCZOS + тот же аншарп, что в архивном методе."""
    from PIL import Image, ImageFilter

    sw, sh = fit.src
    tw, th = fit.target
    scale = max(tw / sw, th / sh)
    grown = im.resize((round(sw * scale), round(sh * scale)), Image.Resampling.LANCZOS)
    left = (grown.width - tw) // 2
    top = (grown.height - th) // 2
    return grown.crop((left, top, left + tw, top + th)).filter(
        ImageFilter.UnsharpMask(radius=SHARPEN[0], percent=SHARPEN[1], threshold=SHARPEN[2]))


def compose_scene(
    cfg: Config,
    batch: str,
    desk: wallfit.Desk,
    scenes: dict[str, Path],
    slug: str,
    prompt_sha: str = "",
    dry: bool = False,
    max_crop: float = MAX_CROP,
) -> dict:
    """Один сюжет (три панели) на полотно стола. Никакой сети и никакого рендера.

    Геометрия берётся из переданного `desk`, а не из констант архива: раскладка стола
    менялась (верх панелей 269/469 в снимке 25.11 против 214/329 живьём), и прошлая
    позиция на холсте была бы незаметной ложью.
    """
    from PIL import Image, PngImagePlugin

    order = ordered_panels(desk)
    if set(scenes) != set(PANEL_ORDER):
        raise AiGeometryError(f"нужны панели {PANEL_ORDER}, а есть {sorted(scenes)}")
    canvas = Image.new("RGB", (desk.canvas_w, desk.canvas_h), BG)
    rows: list[dict] = []
    for key in PANEL_ORDER:
        target = order[key]
        with Image.open(scenes[key]) as raw:
            src_w, src_h = raw.size
            fit = panel_fit(target, src_w, src_h, max_crop=max_crop)
            canvas.paste(_place(raw.convert("RGB"), fit), fit.pos)
        rows.append({"panel": key, "monitor": target.name, "src": [src_w, src_h],
                     "target": list(fit.target), "pos": list(fit.pos),
                     "crop_pct": fit.crop_pct})
    sid = int(re.search(r"f0*(\d+)", Path(scenes["L"]).stem).group(1))
    opts = {"panels": rows}
    out = canvas_name(cfg, batch, sid, slug or f"scene{sid:02d}", opts)
    if not dry:
        info = PngImagePlugin.PngInfo()
        for tag, value in scene_tag_values(batch, sid, slug, rows,
                                           (desk.canvas_w, desk.canvas_h), prompt_sha).items():
            info.add_text(tag, value)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.name + ".tmp")
        canvas.save(tmp, "PNG", compress_level=6, pnginfo=info)
        tmp.replace(out)
    return {"id": sid, "path": str(out), "size": [desk.canvas_w, desk.canvas_h],
            "panels": rows, "dry": dry}


_BATCH_RX = re.compile(r"[0-9A-Za-zА-Яа-я][0-9A-Za-zА-Яа-я_.-]{0,63}")
# первая позиция — без дефиса и точки: ".." и ".hidden" не должны стать именем пакета


def batch_dir(cfg: Config, batch: str) -> Path:
    """Папка пакета внутри каталога обоев; имя — безопасный сегмент пути."""
    if not _BATCH_RX.fullmatch(str(batch or "")):
        raise AiPlanError(f"некорректное имя пакета: {batch!r}")
    return cfg.wall_path / "ai" / batch


def read_prompts(path: Path) -> list[dict]:
    path = Path(path)
    if not path.is_file():
        raise AiPlanError(f"нет файла промптов: {path}")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def make_plan(cfg: Config, src: Path, batch: str, sizes: dict[str, tuple[int, int]],
              panels: tuple[str, ...] = PANEL_ORDER,
              limit: int | None = None) -> tuple[list[Job], Path]:
    jobs = plan_jobs(read_prompts(src), sizes, panels=panels, limit=limit)
    out = batch_dir(cfg, batch) / "jobs.jsonl"
    write_jobs(out, jobs)
    return jobs, out


def package_status(cfg: Config, batch: str) -> dict:
    dir_ = batch_dir(cfg, batch)
    plan = dir_ / "jobs.jsonl"
    jobs = read_jobs(plan) if plan.is_file() else []
    return {"batch": batch, "dir": str(dir_), **counts(jobs, read_manifest(dir_ / "manifest.jsonl"), dir_ / "raw")}


def scene_slugs(jobs: list[Job]) -> dict[int, str]:
    return {j.id: j.slug for j in jobs}


def prompt_shas(jobs: list[Job]) -> dict[int, str]:
    """Отпечаток промптов сюжета — чтобы пакет можно было опознать по холсту."""
    blobs: dict[int, list[str]] = {}
    for job in jobs:
        blobs.setdefault(job.id, []).append(job.job + "\0" + job.prompt)
    return {sid: hashlib.sha256("\n".join(v).encode("utf-8")).hexdigest()[:16]
            for sid, v in blobs.items()}


def scene_sources(batch: Path, jobs: list[Job], frames: dict[str, Frame]) -> dict[int, dict[str, Path]]:
    """Готовые кадры по сюжетам: ref, если скачан, иначе base. Неполный сюжет выпадает."""
    raw = Path(batch) / "raw"
    out: dict[int, dict[str, Path]] = {}
    for job in jobs:
        frame = frames.get(job.job)
        if not is_done(frame, raw):
            continue
        scene = out.setdefault(job.id, {})
        if job.stage == "ref" or job.panel not in scene:
            scene[job.panel] = raw / frame.name
    return {sid: panels for sid, panels in out.items() if set(panels) == set(PANEL_ORDER)}


def pack_batch(cfg: Config, batch: str, desk: wallfit.Desk, only: set[int] | None = None,
               dry: bool = False, max_crop: float = MAX_CROP) -> tuple[list[str], int]:
    """Собрать все полные сюжеты пакета. Возвращает строки отчёта и число отказов."""
    dir_ = batch_dir(cfg, batch)
    jobs = read_jobs(dir_ / "jobs.jsonl")
    scenes = scene_sources(dir_, jobs, read_manifest(dir_ / "manifest.jsonl"))
    slugs, shas = scene_slugs(jobs), prompt_shas(jobs)
    lines, failed = [], 0
    for sid in sorted(scenes):
        if only and sid not in only:
            continue
        try:
            res = compose_scene(cfg, batch, desk, scenes[sid], slugs.get(sid, ""),
                                prompt_sha=shas.get(sid, ""), dry=dry, max_crop=max_crop)
        except AiGeometryError as exc:
            failed += 1
            lines.append(f"ошибка: f{sid:02d}: {exc}")
            continue
        crops = " ".join(f"{p['panel']} {p['crop_pct']:.1f}%" for p in res["panels"])
        lines.append(f"f{sid:02d} {slugs.get(sid, ''):22s} кроп: {crops} → {res['path']}")
    if not scenes:
        raise AiPlanError(f"в пакете {batch} нет ни одного готового кадра")
    return lines, failed
