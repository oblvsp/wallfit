# WallAI (giga.chat) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** собрать три панели обоев из кадров, сгенерированных через веб-чат giga.chat, и пустить их в существующую библиотеку WallGen без сети внутри Python-ядра.

**Architecture:** `wallgenctl ai plan` превращает готовые `prompts.jsonl` в `jobs.jsonl`; внешний Node-скрипт `scripts/giga_sweep.mjs` прогоняет job'ы через открытую вкладку Chromium 158 по CDP и пишет `manifest.jsonl` + `raw/*.jpg`; `wallgenctl ai pack` кропом и посадкой по живому `wallfit.probe()` собирает холст в `cfg.sliced_path` с PNG-тегами provenance. Страница «wallai» в GUI остаётся обёрткой над теми же функциями.

**Tech Stack:** Python 3.12, Pillow (единственная тяжёлая зависимость приложения), stdlib `unittest`, GTK3/PyGObject, Node 24 (нативный `fetch`/`WebSocket`) для свипа, numpy — только в `tools/`.

**Spec:** [docs/superpowers/specs/2026-12-10-wallai-giga-chat-design.md](../specs/2026-12-10-wallai-giga-chat-design.md)

## Global Constraints

- Приложение (`wallgen_app/*`) не импортирует `numpy` и не открывает сетевых сокетов; сеть — только `scripts/giga_sweep.mjs`.
- В `tick`, `wallgen-app-rotate.service/.timer` и в `desktop.py` изменения не вносятся вовсе.
- Тесты — stdlib `unittest` (не pytest); каждый файл сам делает `sys.path.insert(0, …)` и подключает помощники через `from tests.test_slicer import …  # noqa: E402` (канон репозитория).
- Все тесты изолированы: наследуются от `tests.test_slicer.EnvCase` (временная папка обоев, подмена `settings.STATE_DIR/STATE_PATH/LOCK_PATH/THUMB_DIR`, заглушки `service.desktop.*`), стенд `WALLFIT_BIN`/`WALLFIT_MONITORS` — оттуда же.
- Страж приватности `tests/test_public_hygiene.py` сканирует всё отслеживаемое дерево, включая этот план и спеку: голое имя личной папки снимков запрещено, в документах — плейсхолдер `~/<папка>`, в коде — runtime `settings.pictures_dir()`.
- Прогон полного набора — только под Xvfb: `xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest discover -s tests -t .`; без дисплея набор падает на GTK-тестах (замер 10.12: `Gtk-WARNING: cannot open display`, rc=1).
- Базовая линия до правок (замер 10.12 21:13, коммит `519bc2f`, Xvfb 1280×800): `Ran 420 tests in 400.464s`, `FAILED (failures=1, errors=1, skipped=4)`. Красное — (а) `test_public_hygiene`: голое имя личной папки в спеке (снимается задачей 1); (б) `test_owner_edits_2811c.WindowDeck.test_the_status_row_survives_a_missing_layout`: тест зовёт живой `wallfit.probe()`, а под Xvfb живой стол — это `screen`, отсюда rc 4. Это единственные два отклонения; счётчик тестов после задач не должен падать ниже `420 + N_новых`.
- Имена файлов обоев: `ai-<batch>-f<NN>-<slug>-<digest8>.png` в `cfg.sliced_path`; тег `wallgen.style` не пишется никогда (иначе полотно получит стиль процедурной генерации).
- Тексты интерфейса и докстринги — по-русски, стиль как в `slicer.py`/`service.py`.
- Живой стол, `~/.config/wallgen-app/config.json` и `gsettings` во время разработки не трогаются; живой прогон — только задачи 9 и 12.
- Окно живых прогонов на ноутбуке: вне 08:00–17:30 YEKT (правило владельца); перед свипом проверять `pgrep -f 'node .*giga_sweep.mjs'`.

---

### Task 1: Зафиксировать зелёную базу и правки спеки

**Files:**
- Modify: `docs/superpowers/specs/2026-12-10-wallai-giga-chat-design.md` (правки уже внесены в рабочем дереве), `memory-bank/progress.md`

**Interfaces:**
- Consumes: правило `FORBIDDEN_TREE` из `tests/test_public_hygiene.py:47-53`; базовый прогон 10.12.
- Produces: зелёный `tests.test_public_hygiene` и записанная базовая линия. Без этого каждая
  последующая задача коммитится в красную базу и «FAIL» перестаёт что-либо значить.

- [x] **Step 1: Убедиться, что страж приватности зелёный**

Run: `cd ~/Документы/wallfit/wallgen && python3 -m unittest tests.test_public_hygiene -v`
Expected: `Ran 4 tests … OK`. До правок спеки (коммит `519bc2f`) он краснел на двух строках с
голым именем личной папки снимков; в документах канон — плейсхолдер `~/<папка>`, в коде —
`settings.pictures_dir()`. Если тест снова красный, найти попадания его же выводом и заменить
на плейсхолдер; в этот план правило попадает так же — его текст проверяется тем же прогоном.

- [x] **Step 2: Проверить, что правки спеки на месте**

```bash
git diff --stat docs/superpowers/specs/
grep -c "<папка>" docs/superpowers/specs/2026-12-10-wallai-giga-chat-design.md
```
Expected: изменённый файл; не меньше четырёх вхождений плейсхолдера (пути архива, каталог
пакета, §11 и §5). Правки: путь пакета без личного имени, `--dir` вместо `--batch` у свипа,
`ai path` в §5, метрики в `tools/ai_stats.py` (§6, §11 шаг 2, §12), тестовый стенд через
`EnvCase` вместо `XDG_*` (§10).

- [x] **Step 3: Записать базовую линию в журнал**

В конец `memory-bank/progress.md`:

```
Базовая линия перед WallAI (10.12 21:13, коммит 519bc2f, Xvfb 1280×800):
`Ran 420 tests in 400.464s`, `FAILED (failures=1, errors=1, skipped=4)`.
failure — страж приватности на спеке (снимается задачей 1); error —
`test_owner_edits_2811c.WindowDeck.test_the_status_row_survives_a_missing_layout`
зовёт живой `wallfit.probe()`, под Xvfb живой стол это `screen`, отсюда rc 4.
Без дисплея набор не запускается вовсе (`Gtk-WARNING: cannot open display`, rc 1).
```

- [x] **Step 4: Коммит**

```bash
git add docs/superpowers/specs/2026-12-10-wallai-giga-chat-design.md \
        docs/superpowers/plans/2026-12-10-wallai-giga-chat.md memory-bank/progress.md
git commit -m "docs(wallai): план реализации и правки спеки, базовая линия тестов"
```

---

### Task 2: `ai.py` — план пакета

**Files:**
- Create: `wallgen_app/ai.py`
- Test: `tests/test_ai_plan.py`

**Interfaces:**
- Consumes: ничего (первый модуль).
- Produces:
  - `ai.PANEL_ORDER = ("L", "C", "R")`, `ai.PROMPT_STAGES = ("base", "ref")`
  - `ai.Job` — frozen dataclass: `job: str, id: int, slug: str, panel: str, stage: str, ratio: str, prompt: str, prompt_alt: str, attach: str | None, out: str`
  - `ai.ratio_of(width: int, height: int) -> str` — вида `"4:5"`
  - `ai.ratio_tail(ratio: str) -> str` — русская фраза про пропорцию
  - `ai.alt_prompt(prompt: str) -> str`
  - `ai.plan_jobs(prompts: list[dict], sizes: dict[str, tuple[int, int]], panels=PANEL_ORDER, stages=PROMPT_STAGES, limit: int | None = None) -> list[Job]`
  - `ai.write_jobs(path: Path, jobs: list[Job]) -> None`, `ai.read_jobs(path: Path) -> list[Job]`
  - `ai.AiPlanError(RuntimeError)`, `ai.AiGeometryError(RuntimeError)`

- [x] **Step 1: Написать падающий тест**

`tests/test_ai_plan.py`:

```python
"""План пакета WallAI: пропорция из геометрии, альтернативный промпт, детерминизм."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import ai

SIZES = {"L": (1024, 1280), "C": (1920, 1080), "R": (1080, 1920)}
PROMPTS = [
    {"id": 1, "slug": "sun-disc-dawn", "panel": "L",
     "prompt": "Minimalist flat wallpaper, left panel of a three-panel triptych."},
    {"id": 1, "slug": "sun-disc-dawn", "panel": "C",
     "prompt": "Minimalist flat wallpaper, center panel of a three-panel triptych."},
    {"id": 1, "slug": "sun-disc-dawn", "panel": "R",
     "prompt": "Minimalist flat wallpaper, right panel of a three-panel triptych."},
]


class Ratio(unittest.TestCase):
    def test_monitor_sizes_become_the_ratios_we_ask_for(self):
        self.assertEqual(ai.ratio_of(1024, 1280), "4:5")
        self.assertEqual(ai.ratio_of(1920, 1080), "16:9")
        self.assertEqual(ai.ratio_of(1080, 1920), "9:16")

    def test_ratio_text_names_the_number(self):
        self.assertIn("4:5", ai.ratio_tail("4:5"))
        self.assertTrue(ai.ratio_tail("16:9").startswith(" Горизонтальный"))
        self.assertTrue(ai.ratio_tail("9:16").startswith(" Вертикальный"))


class Plan(unittest.TestCase):
    def jobs(self, **kw):
        return ai.plan_jobs(PROMPTS, SIZES, **kw)

    def test_every_prompt_gets_base_and_ref(self):
        self.assertEqual({j.job for j in self.jobs()},
                         {"f01L-base", "f01L-ref", "f01C-base", "f01C-ref",
                          "f01R-base", "f01R-ref"})

    def test_ratio_follows_the_panel_geometry(self):
        self.assertEqual({j.ratio for j in self.jobs() if j.panel == "L"}, {"4:5"})
        self.assertEqual({j.ratio for j in self.jobs() if j.panel == "C"}, {"16:9"})

    def test_ref_stage_attaches_its_own_base(self):
        ref = next(j for j in self.jobs() if j.job == "f01L-ref")
        self.assertEqual(ref.attach, "raw/f01L-base.jpg")
        self.assertEqual(ref.out, "raw/f01L-ref.jpg")

    def test_base_prompt_ends_with_the_ratio_sentence(self):
        base = next(j for j in self.jobs() if j.job == "f01C-base")
        self.assertTrue(base.prompt.endswith(ai.ratio_tail("16:9")))
        self.assertIn("Minimalist flat wallpaper", base.prompt)

    def test_ref_prompt_is_the_archive_edit_instruction(self):
        ref = next(j for j in self.jobs() if j.job == "f01C-ref")
        self.assertIn("Keep the exact same composition", ref.prompt)
        self.assertIn("Remove any grain", ref.prompt)

    def test_alt_prompt_drops_the_words_the_filter_complained_about(self):
        base = next(j for j in self.jobs() if j.job == "f01C-base")
        self.assertNotIn("triptych", base.prompt_alt.lower())
        self.assertNotIn("center panel", base.prompt_alt.lower())
        self.assertIn("Minimalist flat wallpaper", base.prompt_alt)

    def test_limit_counts_scenarios_not_rows(self):
        self.assertEqual(len(self.jobs(limit=1)), 6)

    def test_unknown_panel_is_refused(self):
        bad = PROMPTS + [{"id": 2, "slug": "x", "panel": "Z", "prompt": "p"}]
        with self.assertRaises(ai.AiPlanError):
            ai.plan_jobs(bad, SIZES)

    def test_empty_prompt_is_refused(self):
        with self.assertRaises(ai.AiPlanError):
            ai.plan_jobs([{"id": 1, "slug": "x", "panel": "L", "prompt": "  "}], SIZES)

    def test_missing_panel_refuses_the_scene(self):
        with self.assertRaises(ai.AiPlanError) as ctx:
            ai.plan_jobs(PROMPTS[:2], SIZES)
        self.assertIn("нет панели R", str(ctx.exception))

    def test_plan_is_deterministic(self):
        self.assertEqual(self.jobs(), self.jobs())


class RoundTrip(unittest.TestCase):
    def test_jobs_survive_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.jsonl"
            jobs = ai.plan_jobs(PROMPTS, SIZES)
            ai.write_jobs(path, jobs)
            self.assertEqual(ai.read_jobs(path), jobs)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 6)


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: Убедиться, что тест падает**

Run: `python3 -m unittest tests.test_ai_plan -v`
Expected: `ModuleNotFoundError: No module named 'wallgen_app.ai'`.

- [x] **Step 3: Написать `wallgen_app/ai.py`**

```python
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
```

`hashlib` в этом шаге ещё не нужен — импорт убрать (ruff его и так заметит).

- [x] **Step 4: Прогнать тест**

Run: `python3 -m unittest tests.test_ai_plan -v`
Expected: `Ran 14 tests … OK`.

- [x] **Step 5: Коммит**

```bash
git add wallgen_app/ai.py tests/test_ai_plan.py
git commit -m "feat(wallai): план пакета из prompts.jsonl с пропорцией монитора"
```

---

### Task 3: `ai.py` — манифест свипа и идемпотентность

**Files:**
- Modify: `wallgen_app/ai.py` (дописать в конец)
- Test: `tests/test_ai_manifest.py`

**Interfaces:**
- Consumes: `ai.Job` (task 2).
- Produces:
  - `ai.CDN_HOST = "gc.cdn.giga.chat"`
  - `ai.Frame` — dataclass: `job, status, src, sha256, w, h, bytes, ts, ms, reason, attempt` + свойства `cdn: bool`, `name: str`
  - `ai.read_manifest(path: Path) -> dict[str, Frame]` — **последняя** строка на job, отсутствующий файл = `{}`
  - `ai.is_done(frame: Frame | None, raw_dir: Path) -> bool`
  - `ai.pending(jobs: list[ai.Job], frames: dict[str, ai.Frame], raw_dir: Path) -> list[ai.Job]`
  - `ai.counts(jobs: list[ai.Job], frames: dict[str, ai.Frame], raw_dir: Path) -> dict`

- [x] **Step 1: Написать падающий тест**

`tests/test_ai_manifest.py`:

```python
"""Манифест свипа: последняя строка решает, отказ — не авария, чужой src не кадр."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import ai

BLOB = b"\xff\xd8fake jpeg"
SHA = hashlib.sha256(BLOB).hexdigest()
JOB = ai.Job("f01L-base", 1, "sun", "L", "base", "4:5", "p", "p", None, "raw/f01L-base.jpg")


def row(job="f01L-base", status="ok", sha=SHA, src="https://gc.cdn.giga.chat/x.jpg", **kw):
    out = {"job": job, "status": status, "src": src, "sha256": sha, "w": 1824, "h": 2272,
           "bytes": len(BLOB), "ts": 1, "ms": 1000, "reason": "", "attempt": 1}
    out.update(kw)
    return out


class Manifest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.tmp = Path(self._dir.name)
        self.raw = self.tmp / "raw"
        self.raw.mkdir()
        self.manifest = self.tmp / "manifest.jsonl"

    def write(self, *rows):
        self.manifest.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def frame(self, *rows, file=True):
        self.write(*rows)
        if file:
            (self.raw / "f01L-base.jpg").write_bytes(BLOB)
        return ai.read_manifest(self.manifest)

    def test_last_row_per_job_wins(self):
        frames = self.frame(row(status="refused", sha=""), row(status="ok"), file=False)
        (self.raw / "f01L-base.jpg").write_bytes(BLOB)
        self.assertEqual(frames["f01L-base"].status, "ok")
        self.assertEqual(frames["f01L-base"].sha256, SHA)

    def test_refused_then_ok_counts_as_done(self):
        frames = self.frame(row(status="refused", sha=""),
                            row(status="refused", sha="", attempt=2),
                            row(status="ok", attempt=3))
        self.assertTrue(ai.is_done(frames["f01L-base"], self.raw))

    def test_missing_file_means_not_done(self):
        frames = self.frame(row(), file=False)
        self.assertFalse(ai.is_done(frames["f01L-base"], self.raw))

    def test_sha_mismatch_means_not_done(self):
        frames = self.frame(row(sha=hashlib.sha256("другое".encode()).hexdigest()))
        self.assertFalse(ai.is_done(frames["f01L-base"], self.raw))

    def test_foreign_host_is_not_a_frame(self):
        frames = self.frame(row(src="https://example.com/x.jpg"))
        self.assertFalse(frames["f01L-base"].cdn)
        self.assertFalse(ai.is_done(frames["f01L-base"], self.raw))

    def test_pending_skips_done_jobs(self):
        frames = self.frame(row())
        self.assertEqual(ai.pending([JOB], frames, self.raw), [])

    def test_counts_separates_refused_from_failed(self):
        jobs = [JOB,
                ai.Job("f01L-ref", 1, "sun", "L", "ref", "4:5", "p", "p",
                       "raw/f01L-base.jpg", "raw/f01L-ref.jpg"),
                ai.Job("f01C-base", 1, "sun", "C", "base", "16:9", "p", "p",
                       None, "raw/f01C-base.jpg"),
                ai.Job("f01C-ref", 1, "sun", "C", "ref", "16:9", "p", "p",
                       "raw/f01C-base.jpg", "raw/f01C-ref.jpg")]
        self.write(row(status="refused", sha=""))
        (self.raw / "f01C-base.jpg").write_bytes(BLOB)
        self.manifest.write_text(
            self.manifest.read_text(encoding="utf-8")
            + json.dumps(row(job="f01L-ref", status="failed", reason="timeout", sha="")) + "\n"
            + json.dumps(row(job="f01C-base", sha=hashlib.sha256(BLOB).hexdigest())) + "\n",
            encoding="utf-8")
        got = ai.counts(jobs, ai.read_manifest(self.manifest), self.raw)
        self.assertEqual(got, {"jobs": 4, "ok": 1, "refused": 1, "failed": 1, "missing": 1})

    def test_absent_manifest_means_everything_missing(self):
        got = ai.counts([JOB], ai.read_manifest(self.tmp / "нет.jsonl"), self.raw)
        self.assertEqual(got["missing"], 1)
        self.assertEqual(got["ok"], 0)


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: Убедиться, что тест падает**

Run: `python3 -m unittest tests.test_ai_manifest -v`
Expected: `AttributeError: module 'wallgen_app.ai' has no attribute 'read_manifest'`.

- [x] **Step 3: Реализовать**

Дописать в `wallgen_app/ai.py`:

```python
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
```

- [x] **Step 4: Прогнать тест**

Run: `python3 -m unittest tests.test_ai_manifest tests.test_ai_plan -v`
Expected: `OK`.

- [x] **Step 5: Коммит**

```bash
git add wallgen_app/ai.py tests/test_ai_manifest.py
git commit -m "feat(wallai): чтение манифеста свипа и идемпотентность по sha256"
```

---

### Task 4: Посадка — геометрия панели и доля кропа

**Files:**
- Modify: `wallgen_app/ai.py`
- Test: `tests/test_ai_pack.py` (создать)

**Interfaces:**
- Consumes: `wallfit.PanelDesk`, `wallfit.Desk`, `ai.AiGeometryError`.
- Produces:
  - `ai.MAX_CROP = 25.0`
  - `ai.PanelFit` — frozen dataclass: `name: str, pos: tuple[int, int], target: tuple[int, int], src: tuple[int, int], crop_pct: float`
  - `ai.panel_fit(panel: wallfit.PanelDesk, src_w: int, src_h: int, max_crop: float = MAX_CROP) -> PanelFit`
  - `ai.ordered_panels(desk: wallfit.Desk) -> dict[str, wallfit.PanelDesk]` — ключи `L,C,R`
  - `ai.desk_sizes(desk: wallfit.Desk) -> dict[str, tuple[int, int]]`

- [x] **Step 1: Написать падающий тест**

`tests/test_ai_pack.py`:

```python
"""Посадка: доля кропа на замеренных кадрах, отказ на чужой пропорции, порядок панелей."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import ai, wallfit

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"


def panel(name, x, y, w, h):
    return wallfit.PanelDesk(name=name, mm_rect=(float(x), float(y), float(w), float(h)),
                             canvas=(x, y, w, h), px_per_mm=(3.5, 3.5), bezel_mm=5.0,
                             top_mm=float(y))


def desk(panels, w=4024, h=1920):
    return wallfit.Desk(canvas_w=w, canvas_h=h, left_mm=20.0, top_mm=0.0, width_mm=1203.0,
                        height_mm=530.0, panels=tuple(panels), raw={})


class PanelFit(unittest.TestCase):
    def test_measured_frames_need_almost_no_crop(self):
        """Зонд 10.12: явное соотношение в тексте даёт ≤0.4 % кропа на каждой панели."""
        for name, tw, th, sw, sh in [("L", 1024, 1280, 1824, 2272),
                                     ("C", 1920, 1080, 2720, 1536),
                                     ("R", 1080, 1920, 1152, 2048)]:
            fit = ai.panel_fit(panel(name, 0, 0, tw, th), sw, sh)
            self.assertLessEqual(fit.crop_pct, 1.0, f"{name}: {fit.crop_pct} %")
            self.assertEqual(fit.target, (tw, th))

    def test_three_over_two_landscape_needs_a_real_crop(self):
        """Без текста про пропорцию чат даёт 2496×1664 — 15.6 % по высоте."""
        fit = ai.panel_fit(panel("C", 0, 0, 1920, 1080), 2496, 1664)
        self.assertAlmostEqual(fit.crop_pct, 15.63, delta=0.3)

    def test_a_square_frame_is_refused_as_wrong_ratio(self):
        with self.assertRaises(ai.AiGeometryError) as ctx:
            ai.panel_fit(panel("C", 0, 0, 1920, 1080), 1000, 1000)
        self.assertIn("кроп", str(ctx.exception))

    def test_position_and_source_are_reported(self):
        fit = ai.panel_fit(panel("DP-2", 1024, 329, 1920, 1080), 2720, 1536)
        self.assertEqual(fit.pos, (1024, 329))
        self.assertEqual(fit.src, (2720, 1536))

    def test_zero_size_never_divides(self):
        with self.assertRaises(ai.AiGeometryError):
            ai.panel_fit(panel("C", 0, 0, 1920, 1080), 0, 0)


class DeskOrder(unittest.TestCase):
    def test_panels_are_named_left_to_right_by_canvas_x(self):
        got = ai.ordered_panels(desk([panel("HDMI-0", 2944, 0, 1080, 1920),
                                      panel("DP-5", 0, 269, 1024, 1280),
                                      panel("DP-2", 1024, 469, 1920, 1080)]))
        self.assertEqual(list(got), ["L", "C", "R"])
        self.assertEqual([p.name for p in got.values()], ["DP-5", "DP-2", "HDMI-0"])

    def test_two_monitors_are_not_a_triptych(self):
        with self.assertRaises(ai.AiGeometryError):
            ai.ordered_panels(desk([panel("DP-5", 0, 0, 1024, 1280),
                                    panel("DP-2", 1024, 0, 1920, 1080)]))

    def test_sizes_come_from_the_desk_not_constants(self):
        self.assertEqual(ai.desk_sizes(desk([panel("HDMI-0", 2944, 0, 1080, 1920),
                                             panel("DP-5", 0, 269, 1024, 1280),
                                             panel("DP-2", 1024, 469, 1920, 1080)])),
                         {"L": (1024, 1280), "C": (1920, 1080), "R": (1080, 1920)})


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: Убедиться, что тест падает**

Run: `python3 -m unittest tests.test_ai_pack -v`
Expected: `AttributeError: … has no attribute 'panel_fit'`.

- [x] **Step 3: Реализовать**

Дописать в `wallgen_app/ai.py` (импорт `from . import wallfit` — в начало модуля):

```python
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
```

- [x] **Step 4: Прогнать тест**

Run: `python3 -m unittest tests.test_ai_pack -v`
Expected: `Ran 8 tests … OK`.

- [x] **Step 5: Коммит**

```bash
git add wallgen_app/ai.py tests/test_ai_pack.py
git commit -m "feat(wallai): геометрия посадки и порог доли кропа"
```

---

### Task 5: `ai.py` — сборка холста, теги, имя файла

Замечание к шагу 3: `ai.py` начинается с `from __future__ import annotations`, поэтому
аннотация ленива, а тело функции — нет. `PIL` нужен локальным импортом и в `compose_scene`,
и в `_place`, иначе `NameError: name 'Image' is not defined` (16 ошибок прогона 10.12).

**Files:**
- Modify: `wallgen_app/ai.py`
- Test: `tests/test_ai_pack.py` (добавить класс)

**Interfaces:**
- Consumes: `ai.panel_fit`, `ai.ordered_panels`, `slicer.slug`, `slicer.digest`, `wallfit.Desk`, `Config.sliced_path`.
- Produces:
  - `ai.BG = (12, 12, 14)`, `ai.SHARPEN = (2, 50, 2)`, `ai.TAGS: tuple[str, ...]`
  - `ai.canvas_name(cfg: Config, batch: str, sid: int, scene_slug: str, opts: dict) -> Path`
  - `ai.compose_scene(cfg: Config, batch: str, desk: wallfit.Desk, scenes: dict[str, Path], slug: str, prompt_sha: str = "", dry: bool = False) -> dict` →
    `{"id", "path", "size": [w, h], "panels": [{"panel", "monitor", "src", "target", "pos", "crop_pct"}], "dry": bool}`
  - `ai.scene_tag_values(batch, sid, slug, rows, canvas, prompt_sha) -> dict[str, str]`

- [x] **Step 1: Написать падающий тест**

Добавить в `tests/test_ai_pack.py`. Сначала расширить шапку импортов файла (после `from wallgen_app import ai, wallfit`):

```python
import unittest.mock
from PIL import Image

from tests.test_slicer import EnvCase  # noqa: E402
from wallgen_app import service  # noqa: E402
```

`hashlib` и `PngImagePlugin` в шапку не идут: теги читаются через `im.info`, отпечаток в этом
файле не считается — ruff даёт `F401`. Сам блок ниже импортов не содержит, иначе `F811`.

```python
BG = (12, 12, 14)
PANELS = [panel("DP-5", 0, 269, 1024, 1280), panel("DP-2", 1024, 469, 1920, 1080),
          panel("HDMI-0", 2944, 0, 1080, 1920)]
COLORS = {"L": (200, 30, 30), "C": (30, 200, 30), "R": (30, 30, 200)}
SIZES = {"L": (1824, 2272), "C": (2720, 1536), "R": (1152, 2048)}


def jpg(tmp, name, w, h, color):
    path = tmp / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with Image.new("RGB", (w, h), color) as im:
        im.save(path, "JPEG", quality=95)
    return path


class Compose(EnvCase):
    def setUp(self):
        super().setUp()
        self.desk = desk(PANELS)
        self.scenes = {p: jpg(self.tmp, f"f01{p}.jpg", *SIZES[p], COLORS[p])
                       for p in ("L", "C", "R")}

    def compose(self, **kw):
        return ai.compose_scene(self.cfg, "t1", self.desk, self.scenes, "sun-disc-dawn", **kw)

    def test_canvas_is_exactly_the_desk(self):
        res = self.compose()
        with Image.open(res["path"]) as im:
            self.assertEqual(im.size, (4024, 1920))

    def test_every_panel_lands_where_the_desk_says(self):
        """Пиксели в центрах панелей ловят и перестановку, и неверную позицию, и масштаб."""
        res = self.compose()
        with Image.open(res["path"]) as im:
            spots = {"L": (512, 909), "C": (1984, 1009), "R": (3484, 960)}
            for key, (x, y) in spots.items():
                got = im.getpixel((x, y))
                self.assertTrue(all(abs(g - w) <= 3 for g, w in zip(got, COLORS[key])),
                                f"{key}: {got} вместо {COLORS[key]}")
            self.assertEqual(im.getpixel((5, 5)), BG)           # щель над левой панелью
            self.assertEqual(im.getpixel((1500, 100)), BG)      # щель над центральной

    def test_tags_say_ai_and_carry_no_style(self):
        res = self.compose()
        with Image.open(res["path"]) as im:
            self.assertEqual(im.info["wallgen.source"], "ai")
            self.assertEqual(im.info["wallgen.batch"], "t1")
            self.assertEqual(im.info["wallgen.slug"], "sun-disc-dawn")
            self.assertEqual(im.info["wallgen.panel"], "L,C,R")
            self.assertEqual(im.info["wallgen.canvas"], "4024x1920")
            self.assertNotIn("wallgen.style", im.info)

    def test_name_is_stable_and_lands_in_the_sliced_folder(self):
        first, second = self.compose()["path"], self.compose()["path"]
        self.assertEqual(first, second)
        self.assertEqual(Path(first).parent, self.cfg.sliced_path)
        self.assertRegex(Path(first).name, r"^ai-t1-f01-sun-disc-dawn-[0-9a-f]{8}\.png$")

    def test_library_shows_it_and_prune_leaves_it_alone(self):
        """Полотно в `sliced/` переживает чистку: этот каталог не входит в `mode_paths`."""
        self.compose()
        self.assertEqual([i.kind for i in service.library(self.cfg)
                          if i.title == "ai-t1-f01-sun-disc-dawn"], ["sliced"])
        self.assertEqual(service.prune(self.cfg, keep=0), [])

    def test_dry_run_writes_nothing(self):
        res = self.compose(dry=True)
        self.assertTrue(res["dry"])
        self.assertFalse(Path(res["path"]).exists())
        self.assertFalse(self.cfg.sliced_path.is_dir() and
                         list(self.cfg.sliced_path.glob("*.png")))

    def test_a_missing_panel_refuses_the_scene(self):
        with self.assertRaises(ai.AiGeometryError):
            ai.compose_scene(self.cfg, "t1", self.desk,
                             {k: v for k, v in self.scenes.items() if k != "C"}, "s")

    def test_wrong_ratio_panel_refuses_the_scene(self):
        scenes = dict(self.scenes, C=jpg(self.tmp, "kwadrat.jpg", 1000, 1000, (0, 0, 0)))
        with self.assertRaises(ai.AiGeometryError):
            ai.compose_scene(self.cfg, "t1", self.desk, scenes, "s", max_crop=5.0)
```

Блок вставляется в `tests/test_ai_pack.py` перед уже существующей строкой
`if __name__ == "__main__":` — второго хвоста `unittest.main()` в файле быть не должно.

- [x] **Step 2: Убедиться, что тест падает**

Run: `python3 -m unittest tests.test_ai_pack -v`
Expected: `AttributeError: … has no attribute 'compose_scene'` (предыдущие классы — зелёные).

- [x] **Step 3: Реализовать**

Дописать в `wallgen_app/ai.py` (импорты `from . import slicer` и `from .settings import Config` — в начало):

```python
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
```

`Image.Image` в сигнатуре `_place` — только аннотация: в начало модуля добавить

```python
if TYPE_CHECKING:                      # Pillow нужен при сборке холста, не при импорте плана
    from PIL import Image
```

и `from typing import TYPE_CHECKING` в импорт stdlib.

- [x] **Step 4: Прогнать тест**

Run: `python3 -m unittest tests.test_ai_pack -v`
Expected: `OK` (все классы файла).

- [x] **Step 5: Коммит**

```bash
git add wallgen_app/ai.py tests/test_ai_pack.py
git commit -m "feat(wallai): сборка холста по измеренному столу с provenance-тегами"
```

---

### Task 6: Оркестрация пакета — `make_plan`, `package_status`, `pack_batch`

**Files:**
- Modify: `wallgen_app/ai.py`
- Test: `tests/test_ai_batch.py`

**Interfaces:**
- Consumes: `ai.plan_jobs`, `ai.write_jobs`, `ai.read_manifest`, `ai.counts`, `ai.compose_scene`, `ai.scene_sources` (объявлен здесь же), `wallfit.probe`, `Config.wall_path`.
- Produces:
  - `ai.batch_dir(cfg: Config, batch: str) -> Path`
  - `ai.read_prompts(path: Path) -> list[dict]`
  - `ai.make_plan(cfg: Config, src: Path, batch: str, sizes: dict[str, tuple[int, int]], panels=PANEL_ORDER, limit=None) -> tuple[list[ai.Job], Path]`
  - `ai.package_status(cfg: Config, batch: str) -> dict` — `counts(...)` + `{"batch", "dir"}`
  - `ai.scene_sources(batch: Path, jobs: list[ai.Job], frames: dict[str, ai.Frame]) -> dict[int, dict[str, Path]]`
  - `ai.scene_slugs(jobs: list[ai.Job]) -> dict[int, str]`
  - `ai.prompt_shas(jobs: list[ai.Job]) -> dict[int, str]`
  - `ai.pack_batch(cfg: Config, batch: str, desk: wallfit.Desk, only: set[int] | None = None, dry=False, max_crop=MAX_CROP) -> tuple[list[str], int]` — `(строки отчёта, число отказов)`

- [x] **Step 1: Написать падающий тест**

`tests/test_ai_batch.py`:

```python
"""Оркестрация: путь пакета, выбор ref вместо base, отказ без плана, dry-run ничего не пишет."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image

from tests.test_slicer import EnvCase  # noqa: E402
from wallgen_app import ai, wallfit  # noqa: E402

PROMPTS = """{"id": 1, "slug": "sun-disc-dawn", "panel": "L", "prompt": "left panel of a three-panel triptych"}
{"id": 1, "slug": "sun-disc-dawn", "panel": "C", "prompt": "center panel of a three-panel triptych"}
{"id": 1, "slug": "sun-disc-dawn", "panel": "R", "prompt": "right panel of a three-panel triptych"}
"""
SIZES = {"L": (1024, 1280), "C": (1920, 1080), "R": (1080, 1920)}
FRAME = {"L": (1824, 2272), "C": (2720, 1536), "R": (1152, 2048)}


class BatchCase(EnvCase):
    def setUp(self):
        super().setUp()
        self.prompts = self.tmp / "prompts.jsonl"
        self.prompts.write_text(PROMPTS, encoding="utf-8")

    def plan(self):
        return ai.make_plan(self.cfg, self.prompts, "t1", SIZES)[1].parent

    def fill(self, batch: Path, panels=("L", "C", "R"), stage="ref"):
        rows = []
        for key in panels:
            for st in (["base", "ref"] if stage in ("both", "ref") else [stage]):
                name = f"f01{key}-{st}.jpg"
                path = batch / "raw" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with Image.new("RGB", FRAME[key], (10, 20, 30)) as im:
                    im.save(path, "JPEG", quality=95)
                blob = path.read_bytes()
                rows.append({"job": f"f01{key}-{st}", "status": "ok",
                             "src": f"https://gc.cdn.giga.chat/{name}",
                             "sha256": __import__("hashlib").sha256(blob).hexdigest(),
                             "w": FRAME[key][0], "h": FRAME[key][1], "bytes": len(blob),
                             "ts": 1, "ms": 1, "reason": "", "attempt": 1})
        (batch / "manifest.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


class MakePlan(BatchCase):
    def test_batch_dir_is_under_the_wall_folder(self):
        self.assertEqual(ai.batch_dir(self.cfg, "t1"), self.cfg.wall_path / "ai" / "t1")

    def test_junky_batch_name_is_refused(self):
        for bad in ("", "..", "a/b", "a b", "a\\b"):
            with self.subTest(batch=bad), self.assertRaises(ai.AiPlanError):
                ai.batch_dir(self.cfg, bad)

    def test_make_plan_writes_jobs_next_to_nothing_else(self):
        jobs, out = ai.make_plan(self.cfg, self.prompts, "t1", SIZES)
        self.assertEqual(len(jobs), 6)
        self.assertEqual(out, ai.batch_dir(self.cfg, "t1") / "jobs.jsonl")
        self.assertEqual(ai.read_jobs(out), jobs)

    def test_prompt_source_must_exist(self):
        with self.assertRaises(ai.AiPlanError):
            ai.make_plan(self.cfg, self.tmp / "нет.jsonl", "t1", SIZES)

    def test_status_without_plan_is_all_missing(self):
        got = ai.package_status(self.cfg, "чужой")
        self.assertEqual(got["jobs"], 0)
        self.assertIn("dir", got)


class Pack(BatchCase):
    """Все три теста идут под `env(self.echo)`: без заглушки `wallfit.probe()` лезет на живой стол."""

    def test_ref_wins_over_base(self):
        batch = self.plan()
        self.fill(batch)
        with self.env(self.echo):
            scenes = ai.scene_sources(batch, ai.read_jobs(batch / "jobs.jsonl"),
                                      ai.read_manifest(batch / "manifest.jsonl"))
        self.assertEqual({p: v.stem for p, v in scenes[1].items()},
                         {"L": "f01L-ref", "C": "f01C-ref", "R": "f01R-ref"})

    def test_fixture_desk_has_the_sizes_the_frames_expect(self):
        batch = self.plan()
        self.fill(batch)
        with self.env(self.echo):
            self.assertEqual(ai.desk_sizes(wallfit.probe()), SIZES)

    def test_incomplete_scene_never_reaches_the_canvas(self):
        batch = self.plan()
        self.fill(batch, panels=("L", "C"))
        scenes = ai.scene_sources(batch, ai.read_jobs(batch / "jobs.jsonl"),
                                  ai.read_manifest(batch / "manifest.jsonl"))
        self.assertEqual(scenes, {})

    def test_pack_batch_builds_one_png(self):
        batch = self.plan()
        self.fill(batch)
        with self.env(self.echo):
            lines, failed = ai.pack_batch(self.cfg, "t1", wallfit.probe())
        self.assertEqual(failed, 0)
        self.assertEqual(len(lines), 1)
        self.assertIn("f01", lines[0])
        self.assertEqual(len(list(self.cfg.sliced_path.glob("ai-t1-f01-*.png"))), 1)

    def test_only_selects_scenes(self):
        batch = self.plan()
        self.fill(batch)
        with self.env(self.echo):
            lines, _ = ai.pack_batch(self.cfg, "t1", wallfit.probe(), only={2})
        self.assertEqual(lines, [])

    def test_dry_run_writes_nothing(self):
        batch = self.plan()
        self.fill(batch)
        with self.env(self.echo):
            lines, failed = ai.pack_batch(self.cfg, "t1", wallfit.probe(), dry=True)
        self.assertEqual((len(lines), failed), (1, 0))
        self.assertFalse(self.cfg.sliced_path.exists() and
                         list(self.cfg.sliced_path.glob("*.png")))


if __name__ == "__main__":
    unittest.main()
```

`EnvCase` уже изолирует состояние, превью и `service.desktop.*`, а `self.echo` — это
заглушка `wallfit`, печатающая `tests/fixtures/probe-three.json`; геометрия фикстуры
(1024×1280, 1920×1080, 1080×1920) и есть `SIZES`/`FRAME` выше, поэтому кадр с `ref`-размера
сажается без отказа.

- [x] **Step 2: Убедиться, что тест падает**

Run: `python3 -m unittest tests.test_ai_batch -v`
Expected: `AttributeError: … has no attribute 'batch_dir'`.

- [x] **Step 3: Реализовать**

Дописать в `wallgen_app/ai.py`:

```python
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
```

- [x] **Step 4: Прогнать тест**

Run: `python3 -m unittest tests.test_ai_batch tests.test_ai_pack tests.test_ai_manifest tests.test_ai_plan -v`
Expected: `OK`.

- [x] **Step 5: Коммит**

```bash
git add wallgen_app/ai.py tests/test_ai_batch.py
git commit -m "feat(wallai): оркестрация пакета — план, статус, выбор кадров, сборка"
```

---

### Task 7: CLI `wallgenctl ai plan|status|pack|path`

**Files:**
- Modify: `wallgen_app/cli.py:10` (импорт), `:120` (новые команды после `cmd_sheet`), `main()` перед `b = sub.add_parser("bench", …)`
- Test: `tests/test_ai_cli.py`

**Interfaces:**
- Consumes: `ai.make_plan`, `ai.package_status`, `ai.pack_batch`, `ai.batch_dir`, `ai.desk_sizes`, `wallfit.probe`, `load_config`.
- Produces: `cli.cmd_ai_plan`, `cli.cmd_ai_status`, `cli.cmd_ai_pack`, `cli.cmd_ai_path`.

- [x] **Step 1: Написать падающий тест**

`tests/test_ai_cli.py`:

```python
"""CLI wallai: план пишет jobs.jsonl, статус печатает числа, pack отдаёт rc за отказы."""

import json
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_slicer import EnvCase  # noqa: E402
from wallgen_app import ai, cli  # noqa: E402

PROMPTS = """{"id": 1, "slug": "sun-disc-dawn", "panel": "L", "prompt": "left panel of a three-panel triptych"}
{"id": 1, "slug": "sun-disc-dawn", "panel": "C", "prompt": "center panel of a three-panel triptych"}
{"id": 1, "slug": "sun-disc-dawn", "panel": "R", "prompt": "right panel of a three-panel triptych"}
"""


class AiCli(EnvCase):
    def setUp(self):
        super().setUp()
        self.prompts = self.tmp / "prompts.jsonl"
        self.prompts.write_text(PROMPTS, encoding="utf-8")
        patcher = unittest.mock.patch.object(cli, "load_config", return_value=self.cfg)
        patcher.start()
        self.addCleanup(patcher.stop)

    def ctl(self, *argv):
        with self.env(self.echo):
            return cli.main(["ai", *argv])

    def test_plan_then_status(self):
        with unittest.mock.patch("builtins.print") as out:
            self.assertEqual(self.ctl("plan", "--from", str(self.prompts), "--batch", "t1"), 0)
            self.assertIn("6 вызовов", out.call_args[0][0])
        with unittest.mock.patch("builtins.print") as out:
            self.assertEqual(self.ctl("status", "--batch", "t1"), 0)
            self.assertIn("не запускалось 6", out.call_args[0][0])
        self.assertEqual(len(ai.read_jobs(ai.batch_dir(self.cfg, "t1") / "jobs.jsonl")), 6)

    def test_status_json_carries_the_folder(self):
        self.ctl("plan", "--from", str(self.prompts), "--batch", "t1")
        with unittest.mock.patch("builtins.print") as out:
            self.assertEqual(self.ctl("status", "--batch", "t1", "--json"), 0)
        got = json.loads(out.call_args[0][0])
        self.assertEqual((got["jobs"], got["missing"], got["ok"]), (6, 6, 0))
        self.assertTrue(Path(got["dir"]).is_dir())

    def test_path_prints_the_folder_for_scripts(self):
        with unittest.mock.patch("builtins.print") as out:
            self.assertEqual(self.ctl("path", "ai", "t1"), 0)
        self.assertEqual(Path(out.call_args[0][0]), self.cfg.wall_path / "ai" / "t1")

    def test_bad_batch_name_refuses_with_words_not_traceback(self):
        with unittest.mock.patch("sys.stderr.write") as err:
            self.assertEqual(self.ctl("status", "--batch", "../escape"), 1)
        self.assertIn("некорректное имя пакета", "".join(c[0][0] for c in err.call_args_list))

    def test_pack_without_frames_reports_in_stderr(self):
        self.ctl("plan", "--from", str(self.prompts), "--batch", "t9")
        with unittest.mock.patch("sys.stderr.write") as err:
            self.assertEqual(self.ctl("pack", "--batch", "t9"), 1)
        self.assertIn("нет ни одного готового кадра",
                      "".join(c[0][0] for c in err.call_args_list))

    def test_broken_prompt_source_is_a_one_line_refusal(self):
        bad = self.tmp / "bad.jsonl"
        bad.write_text('{"id": 1, "slug": "x", "panel": "Z", "prompt": "p"}\n', encoding="utf-8")
        with unittest.mock.patch("sys.stderr.write") as err:
            self.assertEqual(self.ctl("plan", "--from", str(bad), "--batch", "t3"), 1)
        self.assertIn("неизвестная панель", "".join(c[0][0] for c in err.call_args_list))

    def test_absent_prompt_file_is_named_in_the_refusal(self):
        with unittest.mock.patch("sys.stderr.write") as err:
            self.assertEqual(self.ctl("plan", "--from", str(self.tmp / "нет"), "--batch", "t3"), 1)
        self.assertIn("нет файла промптов", "".join(c[0][0] for c in err.call_args_list))


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: Убедиться, что тест падает**

Run: `python3 -m unittest tests.test_ai_cli -v`
Expected: `argparse` ошибка `invalid choice: 'ai'` (rc 2 → тест падает на первом же сравнении).

- [x] **Step 3: Реализовать**

В `wallgen_app/cli.py`: импорт — `from . import ai, desktop, service, wallfit`.

```python
def cmd_ai_plan(args):
    cfg = load_config()
    jobs, out = ai.make_plan(cfg, Path(args.src).expanduser(), args.batch,
                             ai.desk_sizes(wallfit.probe()),
                             panels=tuple(args.panels.split(",")), limit=args.limit)
    print(f"план: {len(jobs)} вызовов чата → {out}")
    return 0


def cmd_ai_status(args):
    got = ai.package_status(load_config(), args.batch)
    if args.json:
        _print(got)
    else:
        print(f"пакет {args.batch}: {got['jobs']} job'ов — готово {got['ok']},"
              f" отказ содержимого {got['refused']}, аварии {got['failed']},"
              f" не запускалось {got['missing']}")
    return 0


def cmd_ai_pack(args):
    cfg = load_config()
    only = {int(s) for s in args.only.split(",")} if args.only else None
    lines, failed = ai.pack_batch(cfg, args.batch, wallfit.probe(), only=only,
                                  dry=args.dry_run,
                                  max_crop=args.max_crop if args.max_crop is not None
                                  else ai.MAX_CROP)
    for line in lines:
        if line.startswith("ошибка:"):
            print(line, file=sys.stderr)
        else:
            print(line)
    if not lines:
        # кадры есть (иначе pack_batch сам отказал), но `--only` не выбрал ни одного сюжета
        print("ни один сюжет не подошёл: проверьте --only", file=sys.stderr)
        return 1
    if args.dry_run:
        print(f"проба: сюжетов собрано бы {len(lines) - failed}, отказов {failed}")
    else:
        print(f"собрано {len(lines) - failed}, отказов {failed}")
    return 1 if failed else 0


def cmd_ai_path(args):
    print(load_config().wall_path.joinpath(*args.parts))
    return 0
```

Подкоманды в `main()`:

```python
    aip = sub.add_parser("ai", help="обои из кадров внешнего чата (wallai)")
    ais = aip.add_subparsers(dest="aicmd", required=True)
    p = ais.add_parser("plan", help="prompts.jsonl → jobs.jsonl")
    p.add_argument("--from", dest="src", required=True)
    p.add_argument("--batch", required=True)
    p.add_argument("--panels", default="L,C,R")
    p.add_argument("--limit", type=int, default=None)
    p.set_defaults(func=cmd_ai_plan)
    s = ais.add_parser("status", help="сколько кадров готово")
    s.add_argument("--batch", required=True)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_ai_status)
    k = ais.add_parser("pack", help="собрать холсты из скачанных кадров")
    k.add_argument("--batch", required=True)
    k.add_argument("--only", default=None, help="номера сюжетов через запятую: 1,9")
    k.add_argument("--dry-run", action="store_true")
    k.add_argument("--max-crop", type=float, default=None,
                   help="потолок доли кропа, % (по умолчанию ai.MAX_CROP)")
    k.set_defaults(func=cmd_ai_pack)
    d = ais.add_parser("path", help="каталог пакета для внешних скриптов")
    d.add_argument("parts", nargs="*", default=["ai"])
    d.set_defaults(func=cmd_ai_path)
```

- [x] **Step 4: Прогнать тест**

Run: `python3 -m unittest tests.test_ai_cli -v`
Expected: `Ran 7 tests … OK`.

- [x] **Step 5: Проверка живьём, без стола**

```bash
cd ~/Документы/wallfit/wallgen && ./wallgenctl ai path ai drycheck
./wallgenctl ai status --batch drycheck; echo "rc=$?"
```
Expected: путь каталога пакета; строка статуса про 0 job'ов, `rc=0`. Личное имя папки в
выводе — это живой `HOME`, в репозиторий оно не попадает.

- [x] **Step 6: Коммит**

```bash
git add wallgen_app/cli.py tests/test_ai_cli.py
git commit -m "feat(wallai): CLI ai plan/status/pack/path"
```

---

### Task 8: `tools/ai_stats.py` — метрики растра (numpy вне приложения)

**Files:**
- Create: `tools/ai_stats.py`
- Test: автотеста нет — инструмент замера, как `tools/geo_probe.py`. Приёмка: числа совпадают с таблицей спеки §2 (шаг 2).

**Interfaces:**
- Consumes: `raw/*.jpg` пакета.
- Produces: stdout — по строке JSON на кадр: `{"file","size","grain","std","spread"}`, опция `--diff` добавляет `diff_mean`, `diff_frac_gt8_pct` для пар `*-base`/`*-ref`.

- [x] **Step 1: Написать инструмент**

`tools/ai_stats.py`:

```python
#!/usr/bin/env python3
"""Зерно, контраст и верность сцены для кадров WallAI.

Методика — ровно архивная (`grain_probe.py` в `oboi-tri-flat2-30-2026-12-01`): центральный
кроп 512, mean|лапласиан|, std, p95−p5; сравнение base↔ref — как `compose_tri.diff_metrics`
(448×256, средняя |разница| и доля пикселей выше 8). numpy здесь живёт только в инструменте:
приложение остаётся на одном Pillow, а `ImageFilter.Kernel` знаковый лапласиан в режиме «F»
не пропускает (проверено 10.12).

Запуск: python3 tools/ai_stats.py <папка с jpg> [--diff]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

CROP = 512
LAP = np.array([[0.0, 1.0, 0.0], [1.0, -4.0, 1.0], [0.0, 1.0, 0.0]])
DIFF_TO = (448, 256)


def stats(path: Path) -> dict:
    with Image.open(path) as handle:
        im = handle.convert("L")
    w, h = im.size
    side = min(w, h, CROP)
    a = np.asarray(im.crop(((w - side) // 2, (h - side) // 2,
                            (w + side) // 2, (h + side) // 2)), dtype=np.float64)
    p = np.pad(a, 1, mode="reflect")
    lap = sum(LAP[r, c] * p[r:r + a.shape[0], c:c + a.shape[1]]
              for r in range(3) for c in range(3))
    return {"size": [w, h],
            "grain": round(float(np.mean(np.abs(lap))), 2),
            "std": round(float(a.std()), 1),
            "spread": round(float(np.percentile(a, 95) - np.percentile(a, 5)), 1)}


def diff(base: Path, ref: Path) -> dict:
    def small(path: Path) -> np.ndarray:
        with Image.open(path) as handle:
            return np.asarray(handle.convert("RGB").resize(DIFF_TO), dtype=np.float64)
    d = np.abs(small(base) - small(ref))
    return {"diff_mean": round(float(d.mean()), 2),
            "diff_frac_gt8_pct": round(float((d.mean(axis=2) > 8).mean()) * 100.0, 1)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--diff", action="store_true")
    args = ap.parse_args()
    files = sorted(args.folder.rglob("*.jpg"))
    if not files:
        print(f"нет jpg в {args.folder}", file=sys.stderr)
        return 1
    for path in files:
        row = {"file": path.name, **stats(path)}
        if args.diff and path.name.endswith("-ref.jpg"):
            base = path.with_name(path.name[: -len("ref.jpg")] + "base.jpg")
            if base.is_file():
                row.update(diff(base, path))
        print(json.dumps(row, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [x] **Step 2: Сверить методику с архивными числами**

В `/tmp` лежат кадры зонда `g1.jpg`…`g6.jpg` (спека §2). Run: `python3 tools/ai_stats.py /tmp`
Expected: строка `g1.jpg` даёт `grain 1.28`, `std 17.8`, `spread 42.0`; `g6.jpg` — `grain 1.85`,
`std 31.2`, `spread 102.0`. Расхождение больше 0.2 значит, что методика уехала (другой кроп или
порядок свёртки) — чинить инструмент, а не ожидаемые числа.

- [x] **Step 3: Коммит**

```bash
git add tools/ai_stats.py
git commit -m "tools(wallai): метрики кадров по методике архива (numpy вне приложения)"
```

---

### Task 9: `scripts/giga_sweep.mjs` — свип через CDP

**Files:**
- Create: `scripts/giga-lib.mjs`, `scripts/giga_sweep.mjs`
- Test: живой `--limit 1` (шаг 4) + запись в `memory-bank/progress.md`. Автотеста нет: без открытой вкладки скрипт не проверяет ничего, а плодить фальшивый CDP-сервер смысла нет.

**Interfaces:**
- Consumes: `<dir>/jobs.jsonl` (задача 2), CDP `http://127.0.0.1:9333`, вкладка `giga.chat`, скрытый `input[type=file]` (accept содержит `image/jpeg`), кнопка «Остановить» как признак генерации, три строки отказа (`REFUSALS`) как прирост счётчика.
- Produces: `<dir>/manifest.jsonl` со строками под `ai.Frame` (поля — задача 3) и файлы `<dir>/raw/<job>.jpg`.

- [x] **Step 1: Написать библиотеку CDP**

`scripts/giga-lib.mjs`:

```javascript
// Минимальный CDP-клиент. Свой, а не ali-br/cdp.js: тот держит открытый таймер на 150 с
// и не завершается, из-за чего прогон висел в фоне (замер 10.12).
const BASE = process.env.GIGA_CDP || 'http://127.0.0.1:9333';

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export async function attach(filter = 'giga.chat') {
  const pages = (await (await fetch(`${BASE}/json/list`)).json()).filter((t) => t.type === 'page');
  const page = pages.find((t) => decodeURIComponent(t.url).includes(filter)
    || (t.title || '').includes(filter));
  if (!page) {
    throw new Error(`нет вкладки «${filter}»; открыто: ${pages.map((p) => p.url.slice(0, 60)).join(' | ') || 'ничего'}`);
  }
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((ok, err) => { ws.onopen = ok; ws.onerror = () => err(new Error('CDP ws не открылся')); });
  const pending = new Map();
  let seq = 0;
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
  };
  const send = (method, params = {}) => new Promise((ok, rej) => {
    const id = ++seq;
    pending.set(id, (msg) => (msg.error
      ? rej(new Error(`${method}: ${JSON.stringify(msg.error).slice(0, 200)}`))
      : ok(msg.result)));
    ws.send(JSON.stringify({ id, method, params }));
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); rej(new Error(`${method} без ответа 60 с`)); } }, 60000);
  });
  await send('Runtime.enable');
  await send('DOM.enable');
  const evaluate = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) {
      throw new Error(String(r.exceptionDetails.exception?.description || r.exceptionDetails).slice(0, 300));
    }
    return r.result.value;
  };
  return { page, send, evaluate, close: () => ws.close() };
}
```

- [x] **Step 2: Написать свип**

`scripts/giga_sweep.mjs`:

```javascript
#!/usr/bin/env node
// Прогон jobs.jsonl через открытый чат giga.chat: один job = один вызов, один кадр = одна строка манифеста.
// Сеть и браузер живут здесь; Python-ядро WallGen их не видит вовсе.
import fs from 'node:fs';
import path from 'node:path';
import { attach, sleep } from './giga-lib.mjs';

// Отказ содержимого приходит не одной строкой (замер 10.12, живой прогон live3): чат пишет
// «Запрос отклонён фильтром» и «Генерация изображения отменена», а «Не удалось сгенерировать
// изображение» — формулировка зонда 10.12 утром. Счёт вхождений, а не факт наличия: текст
// прежнего отказа остаётся в DOM и на следующем job'е дал бы ложный отказ сразу.
const REFUSALS = ['Не удалось сгенерировать изображение', 'Генерация изображения отменена',
  'Запрос отклонён фильтром'];
const argv = process.argv.slice(2);
const flag = (name, def = null) => {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 ? argv[i + 1] : def;
};

function selfAndAncestors() {
  const chain = new Set();
  let pid = process.pid;
  for (let i = 0; i < 16 && pid > 1; i += 1) {
    chain.add(pid);
    let st = '';
    try { st = fs.readFileSync(`/proc/${pid}/status`, 'utf8'); } catch { break; }
    const m = st.match(/^PPid:\s+(\d+)/m);
    pid = m ? Number(m[1]) : 0;
  }
  return chain;
}

function otherSweeps() {
  // pgrep -f по имени скрипта ловит и шелл, который эту команду запустил: сопоставляем
  // argv[0]=node с путём к свипу и исключаем себя со всеми предками.
  const mine = selfAndAncestors();
  const out = [];
  for (const name of fs.readdirSync('/proc')) {
    if (!/^\d+$/.test(name)) continue;
    const pid = Number(name);
    if (mine.has(pid)) continue;
    let argv;
    try { argv = fs.readFileSync(`/proc/${name}/cmdline`, 'utf8').split('\0').filter(Boolean); }
    catch { continue; }
    if (!argv.length || !path.basename(argv[0]).startsWith('node')) continue;
    if (argv.some((a) => a.endsWith('scripts/giga_sweep.mjs'))) out.push(pid);
  }
  return out;
}

function guardSingleRun() {
  // Два прогона на одной вкладке рассинхронивают счётчик кадров: проверка, а не привычка.
  const others = otherSweeps();
  if (others.length) {
    console.error(`уже идёт другой свип (pid ${others.join(', ')}) — одна вкладка, один процесс`);
    process.exit(3);
  }
}

const sha256 = async (buf) => {
  const digest = await crypto.subtle.digest('SHA-256', buf);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
};

const dims = (buf) => {                      // SOF0/SOF2 из JPEG: PIL приложению не нужен
  if (buf[0] !== 0xff || buf[1] !== 0xd8) return [0, 0];
  for (let i = 2; i + 9 < buf.length;) {
    if (buf[i] !== 0xff) { i += 1; continue; }
    const marker = buf[i + 1];
    if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
      return [buf.readUInt16BE(i + 7), buf.readUInt16BE(i + 5)];
    }
    i += 2 + buf.readUInt16BE(i + 2);
  }
  return [0, 0];
};

async function waitIdle(browser, pollMs, limitMs) {
  // Тишина = нет «Остановить» и текст перестал расти (замер 10.12: len 8891 → 9107 → плоско).
  let last = -1, same = 0;
  const stop = Date.now() + limitMs;
  while (Date.now() < stop) {
    const st = await browser.evaluate(`(() => ({
      busy: [...document.querySelectorAll('button,[role="button"]')]
        .some((b) => /Остановить/i.test((b.getAttribute('aria-label') || '') + (b.textContent || ''))),
      len: (document.body.innerText || '').length,
    }))()`);
    same = (!st.busy && st.len === last) ? same + 1 : 0;
    last = st.len;
    if (!st.busy && same >= 2) return true;
    await sleep(pollMs);
  }
  return false;
}

async function main() {
  const dir = path.resolve(flag('dir') || '');
  if (!dir || !fs.existsSync(path.join(dir, 'jobs.jsonl'))) {
    console.error('нужен --dir <папка пакета> с jobs.jsonl (см. wallgenctl ai path ai <batch>)');
    return 2;
  }
  guardSingleRun();
  const rawDir = path.join(dir, 'raw');
  const manifest = path.join(dir, 'manifest.jsonl');
  fs.mkdirSync(rawDir, { recursive: true });
  const timeoutMs = Number(flag('timeout', '240000'));
  const pollMs = Number(flag('poll', '5000'));
  const maxAttempts = Number(flag('attempts', '3'));
  const limit = Number(flag('limit', '0'));
  const jobs = fs.readFileSync(path.join(dir, 'jobs.jsonl'), 'utf8')
    .split('\n').filter(Boolean).map((l) => JSON.parse(l)).slice(0, limit || Infinity);

  const frames = () => {
    const out = new Map();
    if (!fs.existsSync(manifest)) return out;
    for (const line of fs.readFileSync(manifest, 'utf8').split('\n')) {
      if (line.trim()) { const r = JSON.parse(line); out.set(r.job, r); }
    }
    return out;
  };
  const append = (row) => fs.appendFileSync(manifest, JSON.stringify(row) + '\n', 'utf8');
  const done = async (job, had) => {
    const f = had.get(job.job);
    if (!f || f.status !== 'ok' || !f.src.includes('gc.cdn.giga.chat')) return false;
    const file = path.join(rawDir, `${job.job}.jpg`);
    return fs.existsSync(file) && (await sha256(fs.readFileSync(file))) === f.sha256;
  };

  const browser = await attach(flag('tab', 'giga.chat'));
  let failures = 0, ran = 0;
  for (const job of jobs) {
    const had = frames();
    if (await done(job, had)) { console.log(JSON.stringify({ job: job.job, status: 'skip' })); continue; }
    ran += 1;
    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      const t0 = Date.now();
      const prompt = attempt >= 3 ? job.prompt_alt : job.prompt;
      const before = await browser.evaluate(
        `(() => [...document.querySelectorAll('img')].filter(i => i.src.includes('gc.cdn')).length)()`);
      if (job.attach) {
        const file = path.resolve(dir, job.attach);
        if (!fs.existsSync(file)) {
          append({ job: job.job, status: 'failed', reason: 'no-attach', attempt,
                   src: '', sha256: '', w: 0, h: 0, bytes: 0, ts: Math.floor(Date.now() / 1000),
                   ms: Date.now() - t0 });
          console.log(JSON.stringify({ job: job.job, status: 'failed', reason: 'no-attach' }));
          break;
        }
        await browser.evaluate(`(() => {
          const t = [...document.querySelectorAll('input[type=file]')]
            .find((i) => /image\\/jpeg/i.test(i.getAttribute('accept') || ''));
          if (!t) return 'none';
          t.setAttribute('data-sweep', 'imgin');
          return 'ok';
        })()`);
        const doc = await browser.send('DOM.getDocument', { depth: -1 });
        const found = await browser.send('DOM.querySelector',
          { nodeId: doc.root.nodeId, selector: 'input[data-sweep="imgin"]' });
        if (!found.nodeId) throw new Error('поле загрузки файла не найдено на странице');
        await browser.send('DOM.setFileInputFiles', { files: [file], nodeId: found.nodeId });
        await sleep(2500);
      }
      const base = { src: '', sha256: '', w: 0, h: 0, bytes: 0, ms: 0, reason: '', attempt };
      // Композер глушит Enter, пока предыдущий ход ещё пишется (замер 10.12: текст остался в
      // textarea, кнопки «Отправить» нет), а React чистит value асинхронно после отправки.
      // Значит: сначала тишина, потом отправка, потом ожидание, пока поле опустеет.
      await waitIdle(browser, pollMs, 90000);
      const sent = await browser.evaluate(`(() => {
        const ta = document.querySelector('textarea');
        if (!ta) return 'no-textarea';
        ta.focus();
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(ta, ${JSON.stringify(prompt)});
        ta.dispatchEvent(new Event('input', { bubbles: true }));
        ta.dispatchEvent(new KeyboardEvent('keydown',
          { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
        return 'typed';
      })()`);
      let cleared = 'not-sent';
      for (let w = 0; w < 10 && cleared !== 'sent'; w += 1) {
        await sleep(1000);
        cleared = await browser.evaluate(
          `(() => (document.querySelector('textarea') || {}).value === '' ? 'sent' : 'not-sent')()`);
      }
      if (sent !== 'typed' || cleared !== 'sent') {
        append({ ...base, job: job.job, status: 'failed', reason: 'not-sent',
                 ts: Math.floor(Date.now() / 1000), ms: Date.now() - t0 });
        console.log(JSON.stringify({ job: job.job, status: 'failed', reason: 'not-sent', attempt }));
        if (attempt === maxAttempts) failures += 1;
        continue;
      }
      let frame = null, refused = false;
      const tally = async () => Number(await browser.evaluate(`(() => {
        const t = document.body.innerText || '';
        return ${JSON.stringify(REFUSALS)}.reduce((n, r) => n + t.split(r).length - 1, 0);
      })()`));
      const refBefore = await tally();
      const deadline = Date.now() + timeoutMs;
      while (Date.now() < deadline) {
        await sleep(pollMs);
        const state = await browser.evaluate(`(() => ({
          busy: [...document.querySelectorAll('button,[role="button"]')]
            .some((b) => /Остановить/i.test((b.getAttribute('aria-label') || '') + (b.textContent || ''))),
          src: [...document.querySelectorAll('img')].map((i) => i.src).filter((s) => s.includes('gc.cdn')),
        }))()`);
        if ((await tally()) > refBefore) { refused = true; break; }
        if (state.src.length > before && !state.busy) { frame = state.src[state.src.length - 1]; break; }
      }
      const ms = Date.now() - t0;
      if (refused) {
        // Отказ содержимого — не авария: та же строка может пройти со второй попытки (зонд 10.12),
        // поэтому с attempt >= 3 уходят prompt_alt, а манифест помнит обе правды.
        const why = await browser.evaluate(`(() => {
          const t = document.body.innerText || '';
          return ${JSON.stringify(REFUSALS)}.find((r) => t.includes(r)) || '';
        })()`);
        append({ ...base, job: job.job, status: 'refused', reason: `moderation: ${why}`,
                 ts: Math.floor(Date.now() / 1000), ms });
        console.log(JSON.stringify({ job: job.job, status: 'refused', attempt, ms }));
        if (attempt === maxAttempts) failures += 1;
        continue;
      }
      if (!frame) {
        append({ ...base, job: job.job, status: 'failed', reason: 'timeout',
                 ts: Math.floor(Date.now() / 1000), ms });
        console.log(JSON.stringify({ job: job.job, status: 'failed', reason: 'timeout', ms }));
        failures += 1;
        break;
      }
      const res = await fetch(frame);
      if (!res.ok) {
        append({ ...base, job: job.job, status: 'failed', src: frame, reason: 'http',
                 ts: Math.floor(Date.now() / 1000), ms });
        failures += 1;
        break;
      }
      const buf = Buffer.from(await res.arrayBuffer());
      const [w, h] = dims(buf);
      const file = path.join(rawDir, `${job.job}.jpg`);
      fs.writeFileSync(file, buf);
      append({ job: job.job, status: 'ok', src: frame, sha256: await sha256(buf), w, h,
               bytes: buf.length, ts: Math.floor(Date.now() / 1000), ms, reason: '', attempt });
      console.log(JSON.stringify({ job: job.job, status: 'ok', ms, w, h, bytes: buf.length }));
      failures = 0;
      break;
    }
    if (failures >= 2) {
      console.error('стоп: две аварии подряд — канал или дневной лимит, прогон продолжат не раньше сверки');
      break;
    }
  }
  browser.close();
  console.error(`прогнано кадров: ${ran}`);
  return 0;
}

main().then((rc) => process.exit(rc)).catch((err) => { console.error(`свип встал: ${err.message}`); process.exit(1); });
```

- [x] **Step 3: Синтаксис и отказ без плана**

```bash
cd ~/Документы/wallfit/wallgen
node --check scripts/giga-lib.mjs && node --check scripts/giga_sweep.mjs
node scripts/giga_sweep.mjs; echo "rc=$?"
```
Expected: `rc=2` с подсказкой про `--dir`.

Измерено на стенде: первая реализация guard'а через `pgrep -f giga_sweep.mjs` давала
ложный `rc=3` — pgrep матчит и шелл-обвязку, в argv которой есть имя скрипта. Итог:
обход `/proc` с требованием `argv[0]=node` и исключением себя со всеми предками.
Проверено в обе стороны: без `--dir` → `rc=2`, при живом втором свипе → `rc=3` с pid.

- [x] **Step 4: Живой один кадр**

Владелец держит открытую вкладку `giga.chat` в Chromium 158 (логин и капча — только его руки).

```bash
./wallgenctl ai plan --from "$(./wallgenctl ai path sliced oboi-tri-flat2-30-2026-12-01)/prompts.jsonl" --batch live1 --limit 1
node scripts/giga_sweep.mjs --dir "$(./wallgenctl ai path ai live1)" --limit 1
./wallgenctl ai status --batch live1 --json
```
Expected: одна строка `{"job":"f01C-base","status":"ok","ms":…,"w":…,"h":…}`, в статусе
`"ok": 1, "jobs": 6`. Если `refused` — повторить ту же команду свипа (resume пропустит
готовые job'ы и возьмётся за этот же). Если `not-sent`/`timeout` — посмотреть снимок окна
(`DISPLAY=:0 import -window $(DISPLAY=:0 wmctrl -l | grep -i chrom | awk '{print $1}') /tmp/sweep.png`) и прочитать, что на самом деле на экране.

Пройдено 10.12.2026 в 22:26 (пакет `live1`, `--limit 1`): кадр `f01L-base` вышел за 95.2 с,
`1824×2272` (0.803 ≈ 4:5 у левой панели 1024×1280), 280 832 байт. Первая же живая попытка
вскрыла дефект плана: в `send()` не было `ws.send(...)` — клиент ждал ответа на сообщение,
которое не отправил (`Runtime.enable без ответа 60 с`). Правка в блоке шага 1.

- [x] **Step 5: Коммит**

```bash
git add scripts/giga_sweep.mjs scripts/giga-lib.mjs
git commit -m "feat(wallai): Node-свип jobs.jsonl через CDP с различением отказа и аварии"
```

---

### Task 10: Страница WallAI в GUI

**Files:**
- Modify: `wallgen_app/settings.py` (поля), `wallgen_app/gui.py` (`_build_ai_section`, импорты stdlib),
  `tests/test_config_fields.py` (таблица WIDGET + число полей), `tests/test_modes.py`
  (проверка заглушки → проверка живой кнопки)
- Test: `tests/test_ai_fields.py`

**Interfaces:**
- Consumes: `ai.make_plan`, `ai.package_status`, `ai.pack_batch`, `wallfit.probe`, `cli.main`.
- Produces: `Config.ai_batch: str = ""`, `Config.ai_prompts: str = ""`, виджеты
  `ai_batch_entry`, `ai_prompts_entry`, кнопки `ai_plan_btn`, `ai_sweep_btn`, `ai_pack_btn`,
  метка `ai_status_label`, методы `_on_ai_plan`, `_on_ai_sweep`, `_on_ai_pack`, `_ai_refresh_status`.

- [x] **Step 1: Написать падающий тест**

В `tests/test_ai_fields.py` расширить константы и добавить класс (каркас `AiFieldsTest`,
`make_window`, `entries`, `write_config` переиспользуется как есть):

```python
FIELDS = ("ai_provider", "ai_model", "ai_prompt", "ai_size", "ai_batch", "ai_prompts")
TYPED = {
    "ai_provider": "giga.chat (web)",
    "ai_model": "Кандинский 3.1",
    "ai_prompt": "горизонт в тумане",
    "ai_size": "4024x1920",
    "ai_batch": "осенний",
    "ai_prompts": "/tmp/prompts.jsonl",
}
```

```python
    # ------------------------------------------------------------ кнопка/свип

    def test_sweep_button_needs_node_on_the_machine(self):
        import shutil

        self.assertEqual(self.make_window().ai_sweep_btn.get_sensitive(),
                         shutil.which("node") is not None)

    def test_status_line_reports_the_package(self):
        """Статус читается без сети: это манифест на диске, а не запрос в чат."""
        win = self.make_window()
        win.ai_batch_entry.set_text("стенд")
        win._ai_refresh_status()
        self.assertIn("0/0", win.ai_status_label.get_text())

    def test_the_page_still_admits_the_backend_is_external(self):
        win = self.make_window()
        page = win.pages.get_child_by_name("wallai")
        texts = " ".join(w.get_text() for w in _walk(page, self.Gtk)
                         if isinstance(w, self.Gtk.Label) and w.get_text()).lower()
        for word in ("сохраня", "не подключ", "браузер"):
            with self.subTest(word=word):
                self.assertIn(word, texts)

    def test_the_page_makes_no_network_requests_itself(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("gui.py", "ai.py"):
            src = (root / "wallgen_app" / name).read_text(encoding="utf-8")
            for banned in ("urllib.request", "http.client", "socket.socket", "requests."):
                with self.subTest(module=name, banned=banned):
                    self.assertNotIn(banned, src)
```

Тесты запускаются под Xvfb: `xvfb-run -a python3 -m unittest tests.test_ai_fields -v` (в
`setUp` уже есть `skipTest` без дисплея — в таком случае они считаются skipped, и это
известное поведение набора).

- [x] **Step 2: Убедиться, что тест падает**

Run: `xvfb-run -a python3 -m unittest tests.test_ai_fields -v`
Expected: `AttributeError: 'MainWindow' object has no attribute 'ai_batch_entry'` и
`AssertionError` на полях, которых нет в конфиге.

- [x] **Step 3: Реализовать**

`wallgen_app/settings.py` — сразу после `ai_size: str = ""`:

```python
    ai_batch: str = ""
    ai_prompts: str = ""
```

(`load_config` копирует только ключи из `cfg.as_dict()`, поэтому новые поля dataclass
подхватываются без правок сериализации — проверить шагом 4.)

`wallgen_app/gui.py` — в импорт stdlib добавить `import os`, `import shutil`,
`import subprocess` (`os` нужен для `os.path.expanduser` в `_on_ai_plan`); вместо
`_build_ai_section` целиком:

```python
    def _build_ai_section(self):
        box = self.sections["ai"]
        box.pack_start(
            self._label("Кадр приносит внешний чат: AI-бэкенд не подключён внутри окна, "
                        "сети здесь нет. Поля сохраняются в конфиг, кнопка «свип» запускает "
                        "браузер и не ждёт его."),
            False, False, 0)
        self.ai_provider_entry = self._ai_field(box, "провайдер", "giga.chat (web)", "ai_provider")
        self.ai_model_entry = self._ai_field(box, "модель", "Кандинский 3.1", "ai_model")
        self.ai_prompts_entry = self._ai_field(box, "промпты", "prompts.jsonl", "ai_prompts")
        self.ai_batch_entry = self._ai_field(box, "пакет", "имя пакета", "ai_batch")
        self.ai_prompt_entry = self._ai_field(box, "подпись", "что рисуем", "ai_prompt")
        self.ai_size_entry = self._ai_field(box, "размер", "например, 4024x1920", "ai_size")

        self.ai_plan_btn = Gtk.Button(label="план пакета")
        self.ai_plan_btn.connect("clicked", self._on_ai_plan)
        self.ai_sweep_btn = Gtk.Button(label="свип (браузер)")
        self.ai_sweep_btn.connect("clicked", self._on_ai_sweep)
        self.ai_pack_btn = Gtk.Button(label="упаковать в обои")
        self.ai_pack_btn.get_style_context().add_class("suggested-action")
        self.ai_pack_btn.connect("clicked", self._on_ai_pack)
        # Три кнопки одной строкой выносят рельс за 340 px (замер: min 391).
        self._row(box, self.ai_plan_btn, self.ai_sweep_btn)
        self._row(box, self.ai_pack_btn)

        self.ai_status_label = self._label("", "mono")
        box.pack_start(self.ai_status_label, False, False, 0)
        self.ai_sweep_btn.set_sensitive(bool(shutil.which("node")))
        self.ai_sweep_btn.set_tooltip_text(
            "нужен node и открытая вкладка giga.chat в Chromium 158: логин и капча — за вами")
        self._ai_refresh_status()

    def _ai_batch(self) -> str:
        return self.ai_batch_entry.get_text().strip() or "gui"

    def _on_ai_plan(self, *_):
        from . import ai
        try:
            _, out = ai.make_plan(self.cfg, Path(os.path.expanduser(
                self.ai_prompts_entry.get_text().strip())), self._ai_batch(),
                ai.desk_sizes(wallfit.probe()))
            self.ai_status_label.set_text(f"план записан: {out.name}")
        except (ai.AiPlanError, ai.AiGeometryError, wallfit.WallfitMissing) as exc:
            self.ai_status_label.set_text(f"план не собран: {exc}")
        save_config(self.cfg)

    def _on_ai_sweep(self, *_):
        from . import ai
        script = Path(__file__).resolve().parents[1] / "scripts" / "giga_sweep.mjs"
        if not script.is_file():
            self.ai_status_label.set_text(f"нет скрипта свипа: {script}")
            return
        subprocess.Popen(["node", str(script), "--dir", str(ai.batch_dir(self.cfg, self._ai_batch()))])
        self.ai_status_label.set_text("свип запущен, статус обновится сам")

    def _ai_refresh_status(self):
        from . import ai
        try:
            got = ai.package_status(self.cfg, self._ai_batch())
        except ai.AiPlanError as exc:
            self.ai_status_label.set_text(str(exc))
            return
        self.ai_status_label.set_text(
            f"{got['ok']}/{got['jobs']} кадров · отказов {got['refused']} · аварий {got['failed']}")

    def _on_ai_pack(self, *_):
        from . import ai
        try:
            lines, failed = ai.pack_batch(self.cfg, self._ai_batch(), wallfit.probe())
        except (ai.AiPlanError, ai.AiGeometryError, wallfit.WallfitMissing) as exc:
            self.ai_status_label.set_text(f"упаковка не вышла: {exc}")
            return
        for line in lines:
            print(line)
        self._ai_refresh_status()
        self.refresh_library()
        if failed:
            self.ai_status_label.set_text(f"собрано, отказов {failed}")
```

Четыре правки вне списка плана всплыли на стенде:

1. `tests/test_config_fields.py:37` сверяет `len(Config)` с таблицей `WIDGET` — новые поля
   ломают её, поэтому туда добавляются `ai_batch`/`ai_prompts`, а проверка
   `test_field_split_is_seven_plus_one_plus_three_plus_four` становится `..._plus_six` на 17
   полях. Это тот же гейт, который ловил потерю `top_mm` (R183): поле конфига без виджета —
   дефект, а не деталь.
2. `tests/test_modes.py:89` утверждал, что `ai_run_btn` неактивна (заглушка). Кнопки-заглушки
   на странице больше нет, поэтому проверка становится честной: `ai_pack_btn` активна, потому
   что упаковка готовых кадров не требует сети.
3. `tests/test_ai_fields.py` уже содержал `test_the_stub_says_the_fields_are_saved_and_the_backend_is_absent`
   с теми же двумя словами, что и новая проверка `test_the_page_still_admits_the_backend_is_external`;
   оставлена только новая — она строже (плюс «браузер»), дубль coverage не добавляет.

4. Три кнопки одной строкой (`self._row(box, план, свип, упаковка)`) выносят рельс за 340 px:
   `tests/test_window_sizing.py` падает на `min 391` — гейт измеряет минимум содержимого, а не
   текст. Итог: две строки (`план` + `свип`, затем `упаковать`), рельс снова 299 px.

`refresh_library()` — существующий метод окна (`wallgen_app/gui.py:2652`), он перечитывает
`service.library()` и перерисовывает дека: полотно появляется в списке без перезапуска.
Локальные импорты `from . import ai` держатся внутри методов намеренно: `ai` тянет
`wallfit`, а `wallfit` — `subprocess`; на времени сборки окна это не сказывается, но
циклического импорта в модуле gui так нет.

- [x] **Step 4: Прогнать тест**

```bash
cd ~/Документы/wallfit/wallgen
xvfb-run -a python3 -m unittest tests.test_ai_fields tests.test_config_fields \
    tests.test_config_tops tests.test_modes -v
```
Expected: `OK` (на стенде — 36 тестов). Поля `ai_batch`/`ai_prompts` переживают перезапись файла конфига — это и есть
существующие проверки `FIELDS`; новые строки конфига не должны ломать прежний набор.

- [x] **Step 5: Коммит**

```bash
git add wallgen_app/settings.py wallgen_app/gui.py tests/test_ai_fields.py \
    tests/test_config_fields.py tests/test_modes.py
git commit -m "feat(wallai): страница wallai собирает план, зовёт свип и упаковывает кадры"
```

---

### Task 11: Документация и честный контракт «без сети»

**Files:**
- Modify: `README.md` (шапка, таблица стека, описание страницы, «Требования», таблица конфига,
  новый раздел «WallAI»), `memory-bank/techContext.md`, `memory-bank/activeContext.md`,
  `memory-bank/projectbrief.md` (там же абзац «без сети» — иначе документы расходятся)

**Interfaces:**
- Consumes: готовые команды `wallgenctl ai …`.
- Produces: формулировка, которая не врёт после появления свипа, и описание пакетов WallAI.

- [x] **Step 1: Найти, что именно обещает README**

Run: `grep -n "сеть, GPU\|без сети\|ML не используются" README.md`
Expected: строки вида «сеть, GPU и ML не используются вообще».

- [x] **Step 2: Переформулировать на два утверждения**

Абсолютное обещание заменить на (точные строки подогнать по месту, смысл — дословно):

```
Приложение работает без сети: ни один из двух движков не делает запросов, ротация по
таймеру тоже. Отдельный необязательный скрипт `scripts/giga_sweep.mjs` приносит кадры из
веб-чата — его запускает человек; в `tick` и в systemd-таймере сети нет.
```

- [x] **Step 3: Раздел «WallAI» в README**

Коротко: что нужно (открытая вкладка `giga.chat`, `node`), пять команд
(`ai plan`, свип через `scripts/giga_sweep.mjs --dir "$(wallgenctl ai path ai <batch>)"`,
`ai status`, `ai pack`, `list`/`apply`), путь пакета `~/<папка>/WallGen/ai/<batch>/`
(плейсхолдер обязателен — см. Global Constraints), что полотна лежат в `sliced/` и не
удаляются чисткой, и ссылка на спеку. Таблица пропорций из замера (1024×1280 → 4:5,
1920×1080 → 16:9, 1080×1920 → 9:16) и честная доля отказов содержимого (~14 % на попытку
по зонду 10.12, лечится повтором).

- [x] **Step 4: memory-bank**

`activeContext.md` — состояние: спека `519bc2f`, этот план, ссылки на коммиты задач;
`techContext.md` — замеренные свойства чата (пропорция только текстом, прямой неподписанный
CDN, отказ содержимого стохастический и исчезает из DOM через ~5 мин, латентность 25–139 с,
JPG 184–286 КБ без EXIF) со ссылкой на спеку §2.

- [x] **Step 5: Коммит**

```bash
git add README.md memory-bank/techContext.md memory-bank/activeContext.md \
    memory-bank/projectbrief.md
git commit -m "docs(wallai): контракт без сети переформулирован, команды и замеры чата"
```

---

### Task 12: Малый живой пакет (приёмка шагов 1–4 спеки)

**Files:**
- Create: `docs/superpowers/plans/2026-12-10-wallai-run-log.md`

**Interfaces:**
- Consumes: всё из задач 1–11.
- Produces: три холста в `sliced/` и журнал чисел.

- [x] **Step 1: План на 3 сюжета**

```bash
cd ~/Документы/wallfit/wallgen
./wallgenctl ai plan \
  --from "$(./wallgenctl ai path sliced oboi-tri-flat2-30-2026-12-01)/prompts.jsonl" \
  --batch live3 --limit 3
./wallgenctl ai status --batch live3 --json
```
Expected: `"jobs": 18`.

- [x] **Step 2: Свип**

```bash
node scripts/giga_sweep.mjs --dir "$(./wallgenctl ai path ai live3)"
./wallgenctl ai status --batch live3 --json | tee /tmp/live3-status.json
```
Expected: `"ok": 18`; при `refused > 0` — повтор той же команды свипа (resume берёт
неготовые). Ориентир по времени: 25–139 с на кадр, то есть 18 кадров ≈ 8–42 мин. Прогон — в окно 08:00–17:30
(когда владельца нет за ноутбуком) и при пустом `pgrep -f 'node .*giga_sweep.mjs'`.

Правка 10.12 23:50: прежде здесь стояло «вне окна 08:00–17:30» — наоборот к правилу
владельца (живой стол трогают, когда владельца за ним нет). Фактически свип шёл
22:31–23:31, то есть вне окна; стола он не касался — только своё окно браузера.

- [x] **Step 3: Метрики кадров**

```bash
python3 tools/ai_stats.py "$(./wallgenctl ai path ai live3)/raw" --diff | tee /tmp/live3-stats.txt
```
Expected (по слову владельца 10.12): относительный гейт — у каждой `-ref` строки
`std ≥ 0.9·std(base)` и `spread ≥ 0.9·spread(base)` той же панели; плюс прежний diff —
`diff_mean ≤ 16.79` и `diff_frac_gt8_pct ≤ 83.3` (архивный p90, спека §11 шаг 3).
Абсолютный `std ≥ 25`/`spread ≥ 60` из гейта снят.

Факт 10.12 23:10 (`/tmp/live3-stats.txt`, 18 кадров): гейт по `diff` пройден целиком — у всех
9 `-ref` `diff_mean` 4.76–9.83 и `diff_frac_gt8_pct` 4.5–58.6. Из исходного абсолютного порога
`std ≥ 25`/`spread ≥ 60` выполнялось 3 из 9: у плоских сюжетов зерно низкое и у base, и у ref
(f01R 3.5→3.5, f02L 3.3→3.9, f02R 2.1→3.3, f03L 6.6→8.4). Относительные пары base→ref по
первому замеру: std ×1.25 / ×1.49 / ×1.00 / ×2.67 / ×1.18 / ×1.57 / ×0.94 / ×1.27 / ×1.37,
spread ×1.27 / ×1.43 / ×1.00 / ×1.29 / **×0.80** / ×1.14 / ×0.90 / ×1.04 / ×1.76 — то есть
std проходит 9/9 с допуском, spread 8/9: у `f02L` 5.0→4.0. Кадр доснят отдельно (см. ниже),
лазейка «base почти без зерна» не вводилась.

- [x] **Step 4: Упаковка**

```bash
./wallgenctl ai pack --batch live3
```
Expected: 3 строки вида `f01 sun-disc-dawn кроп: L 0.4% C 0.4% R 0.0% → …/ai-t1-….png`,
rc 0. Любой кроп > 1 % = чат перестал слушать пропорцию: прекратить, не упаковывать.

Замер 10.12 23:40: `f01/f02/f03 … кроп: L 0.4% C 0.0% R 0.0%`, `собрано 3, отказов 0`. После
решения по `f02L` (панель из base) упаковка переснята: f01 побайтно совпал с прежним холстом
(`68d61d045f2f266f416eae31d416fd03`), значит сборка детерминирована; f02 стал
`3ce3dc6404e1fe577559475bf189618d`, f03 — `ee35e6fa675a2a338665f0e910f7311b`.

- [x] **Step 5: Библиотека и чистка**

```bash
./wallgenctl list | grep -c 'ai-live3'
./wallgenctl prune --keep 1
./wallgenctl list | grep -c 'ai-live3'
```
Expected: `3` до и `3` после.

Замер 10.12 23:20: `3` → `3`, `prune --keep 1` ответил `удалено: ничего`, файлов в `sliced/`
65 → 65. Причина неслучайная: `service._generated_files()` обходит только `cfg.mode_paths`
(`modern/`, `classic/` — оба пусты) и берёт файлы, у которых `_png_meta` возвращает стиль;
у холстов `ai-live3-*` он `(None, None)`, так что под удаление они не попадают вообще.

- [x] **Step 6: Стол**

Замер 10.12 23:18: `Gdk.pixbuf_get_from_window(root, 0, 0, 4024, 1920)` отдаёт всё полотно
(плюс выборки 1080×1920+2944+0 и 1280×800+0+0), то есть приёмку можно доказать числом без
визуального осмотра: снимок полотна после `apply` сравнивается с собранным холстом. Окно
08:00–17:30 — когда владельца нет за ноутбуком; в 23:18 он вне окна, поэтому `apply` отложен.

`./wallgenctl apply "$(./wallgenctl ai path sliced)/ai-live3-f01-…png"`, осмотреть живое окно
трёх мониторов (вне 08:00–17:30), снять `gsettings`-фон обратно на прежний файл. Это
единственный шаг всего плана, который трогает рабочий стол.

Исполнено 11.12 00:5x: окно снято словом владельца («Я ухожу от компьютера. Делай, что нужно,
не дожидаясь окна»). Числа приёмки — в `2026-12-10-wallai-run-log.md`, шаг 6: снимок после
`apply` против файла холста `diff_mean` 1,58 / 1,1 % пикселей >8 (холст 4024×1920 = полотно,
`picture-options: 'spanned'`), против снимка «до» — 107,98 / 68,8 %; возврат на
`f27-koi-ripples-desk.png` — 0,30 / 1,1 %, `current_path()` снова указывает на прежний файл.

- [x] **Step 7: Полный набор тестов**

```bash
xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest discover -s tests -t .
```
Expected: `Ran ≥ 461 tests` (420 базовых + новые), `FAILED (errors=1)` с единственным
известным Xvfb-отклонением из Global Constraints; `test_public_hygiene` — зелёный.

- [x] **Step 8: Журнал**

В `docs/superpowers/plans/2026-12-10-wallai-run-log.md`: хеш HEAD, вывод `Ran N tests in T s`,
числа шага 2 (`ok`/`refused`/`failed`, медиана `ms`), медианы `std`/`spread`/`diff_mean` из
шага 3, доли кропа из шага 4, два счётчика шага 5, `md5sum` одного холста, время прогона.
Только вывод команд; ничего расчётного.

- [x] **Step 9: Коммит**

```bash
git add docs/superpowers/plans/2026-12-10-wallai-run-log.md memory-bank/progress.md
git commit -m "docs(wallai): журнал живого пакета live3 — 18 кадров, 3 холста"
```

---

## Self-Review

- **Покрытие спеки:** §2 → задачи 4, 8, 9 (пороги и метрики из замеров); §3–§5 → задачи 2–3, 6–7;
  §6 → задача 9; §7 → задачи 4–6; §8 → задача 10; §9 (`tick` не трогается) — Global Constraints +
  `test_library_shows_it_and_prune_leaves_it_alone` (задача 5); §10 → задачи 2–6, 10;
  §11 → задачи 1, 12; §12 (риски) → `refused` в задачах 3 и 9, `sha256`-идемпотентность в 3,
  `pgrep`-guard в 9, «стоп после двух аварий» в 9; §13 — ничего сверх списка не добавлено.
- **Отступление от спеки (осознанное):** метрики `grain`/`std`/`spread` считаются не в `pack`,
  а в `tools/ai_stats.py` — Pillow не пропускает знаковый лапласиан через `ImageFilter.Kernel`
  в режиме `F` (`ValueError: image has wrong mode`, проверено 10.12), а `numpy` в приложение
  добавлять нельзя. В теге `wallgen.metrics` лежат доли кропа и размеры источников; зерно
  измеряется инструментом по желанию. Спека поправлена той же правкой: §6 и шаг 2
  приёмки в §11 ссылаются на `tools/ai_stats.py` (коммит `f8a69d2`).
- **Placeholder-скан:** буквальных «TBD/сделать позже/по образцу задачи N» нет; два места,
  где исполнитель обязан посмотреть по месту, — это живой вывод команд (шаг 4 задачи 9 и шаг 3
  задачи 12), а не отсутствующий код.
- **Типы и имена:** `Job` (звено 2) → `Frame` (3) → `PanelFit` (4) → `compose_scene(..., scenes,
  slug, prompt_sha, dry, max_crop)` (5) переиспользуются в 6, 7, 10 без переименований;
  `pack_batch` возвращает `(list[str], int)` и в CLI (7), и в GUI (10); путь пакета Node знает
  только через `--dir`, который печатает `wallgenctl ai path` — общего литерала личной папки в
  скриптах нет.
