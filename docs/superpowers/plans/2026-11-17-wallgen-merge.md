# Слияние WallFit и WallGen в одно приложение — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** собрать WallFit (Rust-движок геометрии и рендера) и WallGen (python/GTK3) в один репозиторий и одно приложение, в котором геометрия стола живёт ровно в одном месте, демосцена видит все панели, а таймера и расписания смены обоев нет.

**Architecture:** контейнер — репозиторий wallfit, в него `git subtree add --prefix=app` втягивает WallGen без `--squash`. Python-порт миллиметровой геометрии удаляется и заменяется адаптером `app/wallgen_app/wallfit.py`, который вызывает бинарь `wallfit probe --json --monitors <файл>` и отказывается работать по устаревшей раскладке. Дальше по слоям: демосцена переводится с двух панелей на N, расписание вычищается из GUI → CLI → настроек, палитры становятся входом демосцены, имена стилей меняются, упаковка и документы закрывают пакет.

**Tech Stack:** Rust 1.85 (cargo, nextest, proptest), Python 3.12 + Pillow + GTK3 (PyGObject), unittest из stdlib (pytest в системном python3 отсутствует), bash-гейты, git subtree 2.43.0.

**Spec:** `docs/superpowers/specs/2026-11-17-wallgen-merge-design.md` — этот план аргументирован из неё; §9 шагов 0…8 соответствует задачам 0…12 ниже.

## Global Constraints

- Контейнер — репозиторий wallfit, **его история не переписывается**; WallGen входит под префикс `app/` командой `git subtree add --prefix=app <локальный wallgen> main` **без `--squash`**; `git filter-repo` на машине нет, и он не нужен.
- Имя продукта — **WallGen**. Переименование GitHub-репозитория контейнера (`wallfit` → `wallgen`) — **только после зелёной приёмки** и **только по слову пользователя**. Архивация прежнего `oblvsp/wallgen` и снос `~/Документы/MintRicing` / `~/Документы/WallPaperExtend` — **не разрешены**, ни одна ветка кода их не исполняет.
- Геометрия: единственный источник миллиметров — Rust-движок. Честные мм берутся из файла раскладки, и **каждый** вызов несёт `--monitors`; поля `monitor_mm` в `config.json` не появляется; фолбэка на python-геометрию нет — нет бинаря ⇒ внятный отказ, а не стол «наугад».
- Файл раскладки по умолчанию — `~/.local/share/wallgen-app/live-layout.json`, переопределение — переменной окружения `WALLFIT_MONITORS`. Расхождение `x`/`y` любой панели между файлом и живым столом **≥ 1 px ⇒ отказ** с именем панели, числом пикселей и командой пересъёмки.
- Живой стол на 17.11.2026 (переснят живым `xrandr --listmonitors`): полотно **4024×1920**, панели `1024×1280 @0+195`, `1920×1080 @1024+314`, `1080×1920 @2944+0`; стол **1200,4 × 527,0 мм**, верхи `top_mm` = 65,00 / 71,00 / 0,00. Раскладка по `y` уезжала на 16 px за 34 минуты, поэтому **любая задача, которая цитирует эти числа, обязана снять их своим вызовом** и записать измеренное значение, а не процитированное.
- Коды возврата движка (`src/error.rs:44-49`): 3 — `ConfigInvalid`/`BezelOutOfRange`, 4 — `GeometryUnavailable`, 5 — `ImageDecode`/`ImageEncode`, 6 — `Io`, 7 — `XrandrMissing`, 8 — `SourceTooSmall`/`FrameNotCovered`; 1 и 2 добавляет `main`.
- Демосцена остаётся python: 1075 строк Pillow-пресетов не переписываются на Rust, меняется только модель панелей.
- Имена: правятся ровно **38 `title`** по таблице §6.1 спеки (14 modern + 20 classic + 4 палитры); **слага не меняются**, `LEGACY_NAMES` и тестов миграции не заводятся. Легальные исключения для скана смешанных письменностей: латиница в `PETSCII` и `ZX`, цифры в ГОСТ-индексах.
- Полей `Config` после задачи 6 — **11** (измерено `dataclasses.fields`: 13 минус `interval_minutes` и `schedule_enabled`), осиротевших без виджета — **0**; приёмка разложения = **7** виджетов (`regenerate`, `keep`, `styles`, `mode`, `palette`, `comfort`, `bezels`) + 1 только чтение (`top_mm`) + 3 вне GUI (`version`, `wall_dir`, `generated_subdir`) = 11. В §5 спеки в этом разборе опечатка: «8 имеют виджет» при семи перечисленных именах и сумма «8 + 1 + 3 = 11»; правильная строка — 7 + 1 + 3, она и есть приёмочная (правка §5 — задача 12).
- Гейты: `python3 -m unittest discover -s app/tests -t app`, `cargo nextest run`, `cargo clippy --all-targets -- -D warnings`. Арифметика python-тестов по задачам (цепочка этого плана, каждое число переснимается строкой `^Ran`): 32 → **+9** задача 2 (41) → **−15** задача 3 (`test_desk_geometry` 11 + `test_layout_detect` 4, три `test_layout_plumbing` переписываются и остаются) = 26 → **+7** задача 4 = 33 → **+2** задача 5 = 35 → **−3 + 5 + 3** задача 6 = 40 → **+3** задача 7 = 43 → **+4** задача 9 = 47 → **+5** задача 10 = 52 → **+2** задача 11 = 54. Порог §8 «не меньше 19» выполняется с запасом; в отчёт писать **измеренное** число, а не ожидание из спеки.
- Не делаем: packaging (`pyproject.toml`, wheel), CI, достройку поля (её нет с 15.01.2026), перешивку фикстуры `three-monitors-l1933s.json` и дампа `LIVE` в `tools/wallfit-desk.html`, любые правки файлов обоев, регулировку ножек и герцовки.
- Правила репозитория: коммит — заголовок `тип(область): что` по-русски и ID задачи в теле; машинное состояние (кто запущен, где лежит бинарь) в тело коммита не писать; после любой записи кириллицы — скан смешанных письменностей (0 внутрисловных смесей, 0 иероглифов) по файлу **и по сообщению коммита**; `--no-verify` и `--no-gpg-sign` не применять (подписи в этом репо нет, флаги ничего не делают, но лишними быть не должны).
- Слова пользователя, обязательные к исполнению: `tick` остаётся **ручной командой**, автоматического пуска не остаётся ни в каком виде; юниты `wallgen-app-rotate.{service,timer}` уже сняты 17.11 и лежат в `~/Документы/архив/wallfit/units-2026-11-17/`.
- Исполнитель задачи не порождает субагентов и не зовёт рецензентов; вызов `cross-reviewer` — вне плана, по отдельному слову пользователя. Долгоживущие процессы — только через `systemd-run --user`, никогда из шелла агента.
- Пуш, теги, force, слияния и `gh repo rename` — только по слову. Коммит своей задачи — разрешён стоячим словом.

---

## Файлы пакета (что создаётся и что уезжает)

| путь | роль | задача |
|---|---|---|
| `app/` (всё дерево WallGen) | WallGen целиком, 8 коммитов с новыми хешами | 1 |
| `app/wallgen_app/wallfit.py` | адаптер поверх бинаря: `find_binary`, `probe`, `layout`, `fit`, проверка свежести | 2 |
| `app/tests/fixtures/probe-three.json` | записанный вывод `wallfit probe --json --monitors` на трёхпанельной фикстуре | 2 |
| `app/tests/test_wallfit_adapter.py` | модель панелей равна JSON движка; отказ без бинаря; отказ по устаревшей раскладке | 2 |
| `app/wallgen_app/engine.py` | задача 2 добавляет поле `Layout.desk`; задача 3 снимает `Layout.detect`, `top_for`, `panel_mm`, `Monitor.dpi`, `desk_geometry`, `measured_tops`, `DeskGeometryError`-ветки расчёта, `Desk`/`DeskPanel`, `MAX_TOP_SPAN_MM`. `bezel_for` **остаётся** — его зовёт `gui.py:940` | 2, 3 |
| `app/scripts/verify-geometry.py`, `app/tests/test_desk_geometry.py` (11 тестов), `app/tests/test_layout_detect.py` (4) | удаляются | 3 |
| `app/tests/test_layout_plumbing.py` (3 теста) | переписываются с заглушки `xrandr` на заглушку бинаря | 3 |
| `.preflight` в корне, `app/.preflight` | один гейт из трёх вызовов вместо двух хуков; ветка сверки геометрии исчезает | 3 |
| `app/wallgen_app/classic.py` | `Geometry.from_desk` на N панелей, `panel_geometry`, `compose`, `render_classic` | 4 |
| `app/wallgen_app/gui.py` | страница «Расписание» уходит, хозяйственная карточка переезжает на «Генерацию», `refresh_status` и `autostart_item` лишаются веток | 5 |
| `app/wallgen_app/{cli,desktop,service,settings}.py` | `cmd_schedule`, `cmd_migrate`, юниты, `schedule_status`, `interval_minutes`, `schedule_enabled` | 6 |
| `app/tests/test_schedule_info.py` (3 теста) | удаляется | 6 |
| `app/tests/test_config_fields.py` | приёмка осиротевших полей: 11 = 7 виджетов + 1 read-only + 3 вне-GUI | 6 |
| `app/tests/test_schedule_is_gone.py` | страж: ни слова о расписании в пакете, ни подкоманд в парсере, ни полей в `Config` | 5 |
| `app/wallgen_app/service.py:225-234` + `app/tests/test_restore_guard.py` | проверка существования файла перед записью в gsettings | 7 |
| `app/tools/accent_probe.py`, `docs/superpowers/tables/2026-11-18-accent-claims.md`, `…-accent-roles.json` | измеренная таблица «пресет → трогает палитру» и кадры до/после; продукт не меняется | 8 |
| `app/wallgen_app/classic.py` (`ACCENT_ROLES`, `ink_palette`, `render_classic(variant=)`), `app/wallgen_app/{service,cli}.py` + `app/tests/test_palette_accent.py` | вариант палитры как вход демосцены | 9 |
| `app/wallgen_app/engine.py:986-1005`, `classic.py:951-972`, `palette.json`, `gui.py:366` + `app/tests/test_names.py` | 38 `title` по таблице §6.1 спеки и поиск по слагам; сверка бренда в `test_names.py` добавляется задачей 11 | 10, 11 |
| `app/wallgen_app/gui.py:233,1050-1056`, `app/wallgen_app/__init__.py`, `app/tools/install-menu.py`, симлинки `~/.local/bin` | одно имя приложения, `.desktop` без обещания ротации, версия из одного места, переезд каталога | 11 |
| `README.md` в корне, `docs/superpowers/specs/2026-11-17-wallgen-merge-design.md` §5, журнал и память (вне git) | общий для двух движков текст, исправление двух дефектов спеки, запись R190+ | 12 |

---
## Задача 0: страховка обоих деревьев и исходное состояние

**Files:**
- Create: `~/Документы/архив/wallfit/bundles-2026-11-18/wallfit.bundle`, `…/wallgen.bundle`
- Modify: нет (репозитории не трогаются)

**Interfaces:**
- Consumes: ничего.
- Produces: два читаемых бандла и зафиксированные хеши `HEAD` — доказательство прежней истории для задачи 11 (переименование хешей после subtree) и для отказа от переписывания истории.

- [ ] **Step 1: Убедиться, что оба дерева чистые, и записать их `HEAD`**

Run:
```bash
for d in ~/Документы/WallPaperExtend ~/Документы/MintRicing; do
  echo "== $d"; git -C "$d" status --short; git -C "$d" log -1 --format='%H %s'; git -C "$d" rev-list --count HEAD
done
```
Expected: обе строки `status --short` пустые; `WallPaperExtend` — `main`, `MintRicing` — `4801e0e` и 8 коммитов. Если в `MintRicing` есть незакоммиченное — **остановиться и показать diff пользователю**: subtree читает коммиты как есть, и чужая правка молча не попадёт в слияние (§9 шаг 0).

- [ ] **Step 2: Собрать бандлы**

Run:
```bash
umask 077; mkdir -p ~/Документы/архив/wallfit/bundles-2026-11-18
git -C ~/Документы/WallPaperExtend bundle create ~/Документы/архив/wallfit/bundles-2026-11-18/wallfit.bundle --all
git -C ~/Документы/MintRicing  bundle create ~/Документы/архив/wallfit/bundles-2026-11-18/wallgen.bundle  --all
```

- [ ] **Step 3: Проверить годность бандлов составом, а не размером**

Run:
```bash
cd ~/Документы/архив/wallfit/bundles-2026-11-18
for b in wallfit.bundle wallgen.bundle; do echo "== $b"; git bundle verify "$b"; done
ls -l
```
Expected: у каждого `verify` печатает «The bundle contains these N objects» и «…records N refs», и заканчивается строкой, что_history_ достаточна; `git bundle verify` отдаёт rc 0. Затем **контроль содержимого**: `git -c advice.detachedHead=false clone --no-checkout wallgen.bundle /tmp/bundle-check-$$ 2>&1 | tail -2`, внутри — `git log --oneline | wc -l` = 8, и `rm -rf /tmp/bundle-check-$$`. Цифру 8 записывать из этого прогона, а не из спеки.

- [ ] **Step 4: Записать в журнал SDD строку «исходное состояние застраховано»**

Добавить в `~/Документы/архив/wallfit/sdd-2026-11-12-wallfit/progress.md` запись R190 с обоими `HEAD`, числом объектов из `bundle verify` и числом коммитов из клона бандла. В git этот файл не входит (журнал живёт вне репозитория по правилу пакета).

---

## Задача 1: subtree-слияние в отдельном клоне

**Files:**
- Create: `~/Документы/wallgen-merge` (клон wallfit, ветка `merge/wallgen`)
- Create: `app/**` — 33 файла WallGen под префиксом
- Modify: `README.md` (корневой) — только если subtree принесёт конфликт; по замеру конфликтов путей нет, общий `README.md` правится в задаче 12

**Interfaces:**
- Consumes: бандлы и чистые деревья из задачи 0.
- Produces: одно рабочее дерево, где `cargo`-сторона живёт в корне (`src/`, `tests/`, `tools/`), а python-сторона — в `app/` (`app/wallgen_app/`, `app/tests/`, `app/scripts/`). Все пути в задачах 2…12 относительно этого дерева: корень репозитория = `~/Документы/wallgen-merge`, корень python-пакета = `app/`.

- [ ] **Step 1: Клон и ветка**

Run:
```bash
git clone ~/Документы/WallPaperExtend ~/Документы/wallgen-merge
cd ~/Документы/wallgen-merge && git checkout -b merge/wallgen && git log -1 --format='%H %s'
```
Expected: клон без сети по локальному пути; `HEAD` совпадает с результатом задачи 0 Step 1.

- [ ] **Step 2: Подчитать WallGen как удалённый реп и втянуть под `app/`**

Run:
```bash
git remote add wallgen-local ~/Документы/MintRicing && git fetch wallgen-local main
git subtree add --prefix=app wallgen-local main
```
Expected: без `--squash`; последние строки — `added directory app` и `Merge app/ from commit <hash>`. **Никаких** `git merge --squash`, `filter-repo` и ручного копирования: требование «8 коммитов WallGen сохраняются как коммиты» проверяется только так.

- [ ] **Step 3: Проверить форму дерева и число принесённых коммитов**

Run:
```bash
git log --oneline --graph -12 | head -14
git rev-list --count HEAD..wallgen-local/main   # сколько старых коммитов не видно
ls app/ && ls tests/fixtures/stubs/ && test -f app/wallgen_app/gui.py && echo GUI_OK
git log --oneline | grep -c "^\w* \(WallGen\|feat\|fix\|docs\|chore\)" || true
```
Expected: `GUI_OK`; `app/wallgen_app/` и `app/tests/` существуют; в корне остались `Cargo.toml`, `src/`, `tests/fixtures/stubs/xrandr` (это rust-фикстуры, они не переезжают); граф показывает ветку из 8 коммитов WallGen. Отдельно зафиксировать число: `git log --oneline -- app/ | wc -l` — ожидаем 8 мерж-коммитов плюс сам merge; цифру записать в журнал.

- [ ] **Step 4: Убедиться, что `.gitignore` не потерял ни одной стороны**

Run: `cat .gitignore; echo ---; cat app/.gitignore; git status --short`
Expected: `git status --short` пустой. Если обе стороны игнорировали разное (например `target/` только в корне), добавить в корневой `.gitignore` строки `app/target/` и `__pycache__/` — и только эти, не переписывая чужой файл.

- [ ] **Step 5: Гейты обеих сторон в новом дереве**

Run:
```bash
cargo nextest run 2>&1 | tail -3
cargo clippy --all-targets -- -D warnings >/dev/null 2>&1; echo "clippy_rc=$?"
cd app && python3 -m unittest discover -s tests 2>&1 | tail -3
```
Expected: `275 tests run: 275 passed`; `clippy_rc=0`; `Ran 32 tests … OK`. Эти числа — базовая линия слияния; откладывать их в README нельзя, потому что дальше они меняются по задачам.

- [ ] **Step 6: Коммит не нужен**

Subtree уже сделал два коммита (`add` + `Merge`). Если Step 4 требовал правки `.gitignore` — коммит `chore(merge): корневой .gitignore под слитое дерево` с ID задачи в теле.

---

## Задача 2: адаптер `app/wallgen_app/wallfit.py`

**Files:**
- Create: `app/wallgen_app/wallfit.py` (~120 строк)
- Create: `app/tests/fixtures/probe-three.json`
- Create: `app/tests/test_wallfit_adapter.py`
- Modify: `app/wallgen_app/engine.py` — у `Layout` появляется поле `desk` (`:219-225`); это единственная правка движка в этой задаче, удаления — в задаче 3
- Не трогаем: `app/wallgen_app/settings.py` — нового поля `Config` не появляется (ни `monitor_mm`, ни пути к файлу раскладки: §2)

**Interfaces:**
- Consumes: `wallfit probe --json [--monitors <файл>]`, `wallfit fit --json --monitors <файл> -i <вход> -o <выход>`; rc-таблица из Global Constraints; `~/.local/share/wallgen-app/live-layout.json` как файл по умолчанию.
- Produces (все последующие задачи зовут только это):
  - `wallfit.LAYOUT_JSON: Path`, `wallfit.FRESHNESS_TOL_PX = 1`
  - `wallfit.find_binary() -> Path`, `wallfit.monitors_file() -> Path`
  - `wallfit.probe(monitors: Path | None = None) -> Desk`
  - `wallfit.fit(photo: Path, out: Path, monitors: Path | None = None, **опции) -> dict`
  - `wallfit.layout(desk: Desk | None = None) -> engine.Layout` — мост, который наполняет замороженную запись `Monitor` из `probe`; рамок и верхов в аргументах нет (§2: движок читает `config.json` сам, второй копии этих чисел в python не будет)
  - `wallfit.Desk(canvas_w, canvas_h, left_mm, top_mm, width_mm, height_mm, panels, raw)`, `wallfit.PanelDesk(name, mm_rect, canvas, px_per_mm, bezel_mm, top_mm)` — имена полей повторяют `probe --json` (поле `raw` хранит неразобранный ответ движка, чтобы сверка `status.layout` ↔ `probe --json` из §8 была побайтовой)
  - исключения `WallfitMissing(RuntimeError)`, `WallfitRefused(rc, message)`, `WallfitGeometry(rc, message)` — последний наследник `engine.DeskGeometryError` (обоснование в шаге 3)

- [ ] **Step 1: Снять фикстуру живым движком, а не сочинить её**

Run (из корня слитого дерева):
```bash
cargo build --release 2>&1 | tail -2
mkdir -p app/tests/fixtures/stubs
./target/release/wallfit probe --json --monitors tests/fixtures/three-monitors-l1933s.json \
  > app/tests/fixtures/probe-three.json
python3 -c "import json;d=json.load(open('app/tests/fixtures/probe-three.json'));print(d['canvas'],[p['name'] for p in d['desk']['panels']])"
```
Expected: `{'w': 4224, 'h': 1280}` и `['HDMI-0', 'DP-2', 'DP-5']` — те же три панели, что в §2 спеки. Если вывод отличается — останавливаться и править спеку, а не тест.

- [ ] **Step 2: Записать тест «модель панелей равна JSON движка» и увидеть его падение**

`app/tests/test_wallfit_adapter.py`:
```python
"""Адаптер обязан отдавать ровно то, что посчитал движок, а не своё мнение о столе."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import wallfit

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"


def stub(script: str, tmp: Path) -> Path:
    """Заглушка бинаря: печатает заранее снятый вывод wallfit."""
    path = tmp / "wallfit"
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path


class ProbeThree(unittest.TestCase):
    def setUp(self):
        raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.raw = raw

    def test_canvas_and_panel_count(self):
        desk = wallfit.parse_desk(self.raw)
        self.assertEqual((desk.canvas_w, desk.canvas_h), (4224, 1280))
        self.assertEqual(len(desk.panels), 3)

    def test_panel_canvas_equals_engine_json(self):
        desk = wallfit.parse_desk(self.raw)
        by_name = {p.name: p for p in desk.panels}
        for panel in self.raw["desk"]["panels"]:
            p = by_name[panel["name"]]
            self.assertEqual(tuple(p.canvas), (
                panel["canvas"]["x"], panel["canvas"]["y"],
                panel["canvas"]["w"], panel["canvas"]["h"]))
            self.assertEqual(tuple(p.mm_rect), tuple(panel["mm_rect"]))

    def test_panel_scalars_come_from_monitors_array(self):
        """px_per_mm, bezel_mm и top_mm лежат в monitors[] и склеиваются по name."""
        desk = wallfit.parse_desk(self.raw)
        by_name = {m["name"]: m for m in self.raw["monitors"]}
        for p in desk.panels:
            src = by_name[p.name]
            self.assertEqual(p.bezel_mm, src["bezel_mm"])
            self.assertEqual(p.top_mm, src["top_mm"])
            self.assertEqual(p.px_per_mm, tuple(src["px_per_mm"]))


class MissingBinary(unittest.TestCase):
    def test_no_binary_is_a_plain_refusal(self):
        with unittest.mock.patch.dict(wallfit.os.environ, {"WALLFIT_BIN": "/nonexistent/wallfit"}):
            with self.assertRaises(wallfit.WallfitMissing) as ctx:
                wallfit.find_binary()
        self.assertIn("cargo build --release", str(ctx.exception))
```
Run: `python3 -m unittest discover -s app/tests -t app`
Expected: FAIL (или ERROR) — `No module named 'wallgen_app.wallfit'` / `module 'wallgen_app' has no attribute 'wallfit'`. Это и есть RED: модуля нет. Строку падения сохранить в отчёт задачи, «тест упал как ожидался» без цитаты не принимается.

- [ ] **Step 3: Написать модуль целиком**

`app/wallgen_app/wallfit.py` — реализовать ровно эти части (порядок внутри файла свободный):

```python
"""Адаптер поверх бинаря wallfit — единственный источник миллиметров в приложении.

Правила, ради которых этот файл существует:
— честные мм живут в файле раскладки, и каждый вызов несёт --monitors;
— файл отстал от живого стола хотя бы на пиксель — отказ, а не тихий рендер;
— фолбэка на python-геометрию нет: без бинаря не рисуем ничего похожего на стол.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .engine import DeskGeometryError

LAYOUT_JSON = Path(os.path.expanduser("~/.local/share/wallgen-app/live-layout.json"))
FRESHNESS_TOL_PX = 1
# rc движка (src/error.rs:44-49): 4 и 7 — это «стола нет», остальное — отказ по входу.
_RC_GEOMETRY = (4, 7)


class WallfitMissing(RuntimeError):
    """Бинарь wallfit не найден. Фолбэка на python-геометрию нет намеренно."""


class WallfitRefused(RuntimeError):
    """Движок отказался рисовать: rc и его текст сохранены, GUI показывает слово CLI."""

    def __init__(self, rc: int, message: str):
        super().__init__(f"wallfit, rc {rc}: {message}")
        self.rc, self.message = rc, message


class WallfitGeometry(DeskGeometryError):
    """Стол посчитать нельзя: нет xrandr, нет файла раскладки, файл устарел.

    Наследник DeskGeometryError намеренно: отказов «стола нет» в WallGen ровно один
    класс (engine.py:357), его ловят cli.py, service.py и tests/test_cli_refusal.py.
    Новый отдельный класс заставил бы переписывать все три места ради слияния, а
    приёмка §8 требует ровно тех же слов отказа, что печатает CLI.
    """

    def __init__(self, rc: int, message: str):
        super().__init__(f"wallfit, rc {rc}: {message}")
        self.rc, self.message = rc, message


@dataclass(frozen=True)
class PanelDesk:
    name: str
    mm_rect: tuple[float, float, float, float]      # left, top, width, height
    canvas: tuple[int, int, int, int]               # x, y, w, h
    px_per_mm: tuple[float, float]
    bezel_mm: float
    top_mm: float | None


@dataclass(frozen=True)
class Desk:
    canvas_w: int
    canvas_h: int
    left_mm: float
    top_mm: float
    width_mm: float
    height_mm: float
    panels: tuple[PanelDesk, ...]
    raw: dict = field(default_factory=dict)   # неразобранный ответ probe --json, для сверки §8

    @property
    def aspect(self) -> float:
        return self.width_mm / max(1e-6, self.height_mm)


def find_binary() -> Path:
    """WALLFIT_BIN → PATH → target/release движка этого же дерева."""
    env = os.environ.get("WALLFIT_BIN")
    if env:
        cand = Path(env).expanduser()
        if cand.exists():
            return cand
        raise WallfitMissing(
            f"wallfit не найден по WALLFIT_BIN={env}. Соберите: cargo build --release")
    which = shutil.which("wallfit")
    if which:
        return Path(which)
    root = Path(__file__).resolve().parents[2]        # <корень репозитория>/app/wallgen_app/
    cand = root / "target" / "release" / "wallfit"
    if cand.exists():
        return cand
    raise WallfitMissing(
        f"wallfit не найден (искали {cand}). Соберите: cargo build --release")


def monitors_file() -> Path:
    """Файл раскладки. По умолчанию — живой дамп стола, переопределение — WALLFIT_MONITORS."""
    return Path(os.path.expanduser(os.environ.get("WALLFIT_MONITORS") or LAYOUT_JSON))


def _run(args: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run([str(find_binary()), *args], capture_output=True, text=True)
    return proc.returncode, proc.stdout, proc.stderr


def _call_json(args: list[str]) -> dict:
    rc, out, err = _run(args)
    if rc != 0:
        text = (err or out).strip() or f"пустой вывод (rc {rc})"
        raise (WallfitGeometry if rc in _RC_GEOMETRY else WallfitRefused)(rc, text)
    try:
        return json.loads(out)
    except ValueError as exc:
        raise WallfitGeometry(4, f"wallfit {' '.join(args[:1])} отдал не JSON: {exc}") from None


def _positions(raw: dict) -> dict[str, tuple[int, int]]:
    return {m["name"]: (int(m["x"]), int(m["y"])) for m in raw.get("monitors") or []}


def check_freshness(declared: dict, live: dict) -> list[str]:
    """Список претензий к файлу раскладки; пусто — файл свеж."""
    bad = []
    for name, (x, y) in declared.items():
        if name not in live:
            bad.append(f"{name}: в файле раскладки есть, живьём не подключён")
            continue
        lx, ly = live[name]
        dx, dy = abs(x - lx), abs(y - ly)
        if max(dx, dy) >= FRESHNESS_TOL_PX:
            bad.append(f"{name}: файл {x}+{y}, живой стол {lx}+{ly}, расхождение {dx} px по x и {dy} px по y")
    for name in live:
        if name not in declared:
            bad.append(f"{name}: живой стол знает этот монитор, файл раскладки — нет")
    return bad


def _guard(monitors: Path) -> None:
    """Свежесть файла против живого стола. Парсер xrandr в python не заводим: живой
    стол берём из того же движка, но без --monitors (правило §2 — мм в python не выводятся)."""
    if not monitors.exists():
        raise WallfitGeometry(4, f"нет файла раскладки {monitors}. Переснимите: "
                                 f"wallfit probe -o {monitors}")
    declared = _positions(_call_json(["probe", "--json"]))
    file_raw = json.loads(monitors.read_text(encoding="utf-8"))
    bad = check_freshness(_positions(file_raw), declared)
    if bad:
        raise WallfitGeometry(4, "файл раскладки отстаёт от живого стола: " + "; ".join(bad) +
                              f". Переснимите: wallfit probe -o {monitors}")


def parse_desk(raw: dict) -> Desk:
    desk, canvas = raw["desk"], raw["canvas"]
    scalars = {m["name"]: m for m in raw.get("monitors") or []}
    panels = []
    for p in desk["panels"]:
        src = scalars[p["name"]]
        panels.append(PanelDesk(
            name=p["name"],
            mm_rect=tuple(float(v) for v in p["mm_rect"]),
            canvas=(p["canvas"]["x"], p["canvas"]["y"], p["canvas"]["w"], p["canvas"]["h"]),
            px_per_mm=tuple(src["px_per_mm"]),
            bezel_mm=float(src["bezel_mm"]),
            top_mm=None if src.get("top_mm") is None else float(src["top_mm"]),
        ))
    return Desk(canvas_w=canvas["w"], canvas_h=canvas["h"],
                left_mm=float(desk["left_mm"]), top_mm=float(desk["top_mm"]),
                width_mm=float(desk["width_mm"]), height_mm=float(desk["height_mm"]),
                panels=tuple(panels), raw=raw)


def probe(monitors: Path | None = None) -> Desk:
    path = monitors_file() if monitors is None else Path(monitors)
    _guard(path)
    return parse_desk(_call_json(["probe", "--json", "--monitors", str(path)]))


def fit(photo: Path, out: Path, monitors: Path | None = None, **опции) -> dict:
    path = monitors_file() if monitors is None else Path(monitors)
    _guard(path)
    args = ["fit", "--json", "--monitors", str(path), "--input", str(photo), "--out", str(out)]
    args += _option_args(опции)
    return _call_json(args)
```

`_option_args(опции)` — последний кусок модуля: отображает именованные опции python в флаги движка, **одним словарём**, а не разбросанными `if`:
```python
_FLAG = {
    "config": "--config", "bezels": "--bezels", "focus": "--focus",
    "gravity": "--gravity", "shift": "--shift", "mm_per_px": "--mm-per-px",
    "allow_upscale": "--allow-upscale", "band_mm": "--band-mm",
    "band_color": "--band-color", "band_edge_color": "--band-edge-color",
    "preview": "--preview", "preview_px_per_mm": "--preview-px-per-mm",
}

def _option_args(opts: dict) -> list[str]:
    out = []
    for key, value in opts.items():
        if value is None:
            continue
        if key not in _FLAG:
            raise WallfitRefused(3, f"опция {key} движком не предусмотрена")
        out += [_FLAG[key], str(value)]
    return out
```

- [ ] **Step 4: Прогнать тест и увидеть GREEN**

Run: `python3 -m unittest discover -s app/tests -t app`
Expected: PASS по трём тестам `ProbeThree` и одному `MissingBinary`. `MissingBinary` требует `import unittest.mock` в начале файла — если падает с `module 'unittest' has no attribute 'mock'`, добавить импорт (это дефект теста, не кода).

- [ ] **Step 5: Мост в замороженные записи `engine.Layout`**

Сначала — единственная правка движка в этой задаче: у замороженной записи `Layout` появляется поле `desk` (`app/wallgen_app/engine.py:219-225`). `Monitor` и `Layout` остаются единственными формами, которые видят 25 функций-стилей (§2), а стол в них заносит адаптер:
```python
if TYPE_CHECKING:                      # в начале engine.py, вместе с прочими импортами
    from .wallfit import Desk

@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    monitors: tuple[Monitor, ...]
    bezels: dict[str, float] = field(default_factory=dict)
    tops: dict[str, float] = field(default_factory=dict)
    desk: "Desk | None" = None         # миллиметры из wallfit probe --json; в python они не считаются
```
`as_dict()` (`:306-313`) дополняется строкой `"desk": None if self.desk is None else self.desk.raw` — это то, чем приёмка §8 «стол в приложении» сверяет `wallgenctl status` с `probe --json` без пересборки чисел. Поля `bezels`/`tops` здесь живы одну задачу: их снимает задача 3.

В том же модуле добавить `layout()`, который наполняет `Monitor`/`Layout` из `probe` — это единственное место, где python узнаёт имена и геометрию панелей:
```python
def layout(desk: Desk | None = None) -> "engine.Layout":
    """Layout, у которого миллиметры взяты из probe --json, а не выведены из пикселей.

    Ни рамок, ни верхов в аргументах нет: их применяет движок, читая тот же
    config.json (§2) — вторая копия этих чисел в python была бы второй источник
    правды, а слияние затем и делается, чтобы источник был один.
    """
    from .engine import Layout, Monitor
    d = probe() if desk is None else desk
    monitors = tuple(
        Monitor(name=p.name, x=p.canvas[0], y=p.canvas[1], w=p.canvas[2], h=p.canvas[3],
                mm_w=p.mm_rect[2], mm_h=p.mm_rect[3],
                bezel_mm=p.bezel_mm, top_mm=p.top_mm)
        for p in d.panels
    )
    return Layout(width=d.canvas_w, height=d.canvas_h, monitors=monitors, desk=d)
```
(аннотация возврата — строка `«engine.Layout»`; `engine` в этот импорт не импортируется на уровне модуля, кроме `DeskGeometryError`, чтобы не зациклить `engine` ↔ `wallfit`.)

Тест в `app/tests/test_wallfit_adapter.py`:
```python
    def test_layout_bridge_fills_engine_records_from_probe(self):
        lay = wallfit.layout()
        self.assertEqual(lay.width, 4224)
        self.assertEqual({m.name for m in lay.monitors}, {"HDMI-0", "DP-2", "DP-5"})
        self.assertIs(lay.desk.raw, lay.desk.raw)      # desk тот же объект, что и в Layout
        self.assertEqual(lay.as_dict()["desk"]["canvas"], {"w": 4224, "h": 1280})
```
`self.assertIs(lay.desk.raw, …)` ничего не доказывает — вместо него две осмысленные строки: `self.assertEqual(lay.monitors[0].bezel_mm, wallfit.parse_desk(raw).panels[0].bezel_mm)` и `self.assertEqual(lay.as_dict()["desk"]["canvas"], {"w": 4224, "h": 1280})`. Первая проверяет, что мост не потерял значения движка, вторая — что `status` отдаёт полотно из той же фикстуры.

Заглушка подключается через `WALLFIT_BIN` (шаг 2 уже дал функцию `stub`): тест поднимает `os.environ["WALLFIT_BIN"]` на скрипт, который печатает `probe-three.json` и на `probe --json --monitors <что угодно>`, и на `probe --json` без флага — иначе `_guard` не пройдёт, а именно его молчание и есть тот дефект, который §2 запрещает. Ожидаемый результат: PASS.

- [ ] **Step 6: Тест отказа по устаревшему файлу раскладки (§8 строка «свежесть раскладки»)**

Скопировать фикстуру в песочницу с правлеными `y`: `211 → 195` и `330 → 314` (ровно та пара, что измерена в R187), живой стол — как в фикстуре. Тогда:
```python
class StaleLayout(unittest.TestCase):
    def test_refusal_names_panel_and_pixels(self):
        declared = {"DP-2": (1024, 330), "HDMI-0": (0, 211), "DP-1": (2944, 0)}
        live = {"DP-2": (1024, 314), "HDMI-0": (0, 195), "DP-1": (2944, 0)}
        bad = wallfit.check_freshness(declared, live)
        self.assertEqual(len(bad), 2)
        self.assertTrue(any("DP-2" in line and "16 px" in line for line in bad))
        self.assertTrue(any("HDMI-0" in line and "16 px" in line for line in bad))

    def test_extra_live_monitor_is_also_a_refusal(self):
        self.assertEqual(len(wallfit.check_freshness({"DP-2": (0, 0)}, {"DP-2": (0, 0), "DP-1": (0, 0)})), 1)
```
Два теста на чистую функцию сверки (числа — живая пара из R187: `211 ↔ 195` и `330 ↔ 314`, ровно те 16 px, на которых расходятся полотна):
```python
class StaleLayout(unittest.TestCase):
    def test_refusal_names_panel_and_pixels(self):
        declared = {"DP-2": (1024, 330), "HDMI-0": (0, 211), "DP-1": (2944, 0)}
        live = {"DP-2": (1024, 314), "HDMI-0": (0, 195), "DP-1": (2944, 0)}
        bad = wallfit.check_freshness(declared, live)
        self.assertEqual(len(bad), 2)
        self.assertTrue(any("DP-2" in line and "16 px" in line for line in bad))
        self.assertTrue(any("HDMI-0" in line and "16 px" in line for line in bad))

    def test_extra_live_monitor_is_also_a_refusal(self):
        self.assertEqual(
            len(wallfit.check_freshness({"DP-2": (0, 0)}, {"DP-2": (0, 0), "DP-1": (0, 0)})), 1)
```
Третий тест идёт через `_guard`, чтобы отказ был не только у функции, но и у `probe()`: в песочницу пишется копия `probe-three.json`, у которой `monitors[].y` сдвинут на `+16`, заглушка `WALLFIT_BIN` отвечает на `probe --json` (без флага) **несдвинутыми** числами, а `WALLFIT_MONITORS` указывает на копию. Тогда:
```python
    def test_probe_refuses_stale_file_and_tells_the_command(self):
        with self.assertRaises(wallfit.WallfitGeometry) as ctx:
            wallfit.probe()
        text = str(ctx.exception)
        self.assertIn("16 px", text)
        self.assertIn("wallfit probe -o", text)     # сообщение обязано давать команду пересъёмки
        self.assertEqual(ctx.exception.rc, 4)
```
Отдельно — отказ без файла раскладки (`_guard`: `raise WallfitGeometry(4, "нет файла раскладки …")`): тест указывает `WALLFIT_MONITORS` на несуществующий путь и ждёт `rc 4` и путь в сообщении.

Run: `python3 -m unittest discover -s app/tests -t app -v 2>&1 | tail -12`
Expected: PASS, и в списке имён — `test_refusal_names_panel_and_pixels`, `test_probe_refuses_stale_file_and_tells_the_command`. Эти тесты и есть строка §8 «свежесть раскладки»: расхождение 16 px, панели названы по имени, названа команда пересъёмки.

- [ ] **Step 7: Контроль, что тесты ловят удаление проверки**

Выполнить временную правку: в `_guard` закомментировать `if bad: raise …`, прогнать `python3 -m unittest discover -s app/tests -t app`.
Expected: **FAIL** ровно трёх тестов (`test_probe_refuses_stale_file_and_tells_the_command` и двух, что зовут `probe()`/`layout()` через заглушку со сдвигом). Если `layout()`-тест остаётся зелёным — заглушка отвечает одинаковыми числами, и проверка ничем не подтверждена: починить фикстуру, а не тест. Вернуть правку, убедиться, что `git diff` по `wallfit.py` пуст.

- [ ] **Step 8: Гейты и коммит**

Run: `python3 -m unittest discover -s app/tests -t app` (ожидаем 32 + 9 = 41, OK) и `cargo nextest run 2>&1 | tail -2` (275/275 — движок не менялся, менялась только аннотация `Layout.desk`).
Коммит: `feat(wallgen): адаптер wallfit с проверкой свежести раскладки` + в теле `Задача #114.` и числа тестов; скан смешанных письменностей по файлу **и по сообщению**.

---

## Задача 3: удалить python-геометрию и оставить один гейт

**Files:**
- Modify: `app/wallgen_app/engine.py` — удалить `Monitor.dpi` (`:180-185`), `top_for` (`:195-198`), `panel_mm` (`:201-216`), `Layout.detect` (`:227-289`), `MAX_TOP_SPAN_MM` (`:354`), `DeskPanel`/`Desk` (`:316-352`), `measured_tops` (`:361-390`), `desk_geometry` (`:393-433`); переписать `desk_scale` (`:1139-1150`), `render_desk` (`:1153-1182`), `render` (`:1194-1195`); убрать мёртвые импорты `subprocess`/`re`; `Layout.bezels`/`Layout.tops` (`:224-225`) и их строки в `as_dict` (`:311-312`); у `Monitor` расширить `mm_w`/`mm_h` до `float`
- Modify: `app/wallgen_app/service.py:36-38` — `layout_for()` становится однострочным мостом в адаптер
- Modify: `app/wallgen_app/classic.py:1040` — тот же мост
- Delete: `app/scripts/verify-geometry.py`, `app/tests/test_desk_geometry.py`, `app/tests/test_layout_detect.py`, `app/.preflight`
- Rewrite: `app/tests/test_layout_plumbing.py` (3 теста)
- Create: `.preflight` в корне репозитория

**Interfaces:**
- Consumes: `wallfit.layout(desk=None) -> engine.Layout`, `wallfit.parse_desk(raw) -> wallfit.Desk`, `wallfit.Desk/PanelDesk`, `WallfitGeometry(rc, message)` (задача 2).
- Produces: `engine.Layout(width, height, monitors, desk=None)` — ровно четыре поля; `engine.render(style, seed, out_path, layout, comfort=True)` берёт `layout.desk`; `service.layout_for(cfg) -> Layout`; корневой `.preflight` из трёх вызовов.

- [ ] **Step 1: Переписать `test_layout_plumbing.py` на заглушку бинаря и увидеть падение**

Прежние три теста подменяли `engine.subprocess.run` выводом `xrandr` — этот код удаляется, поэтому тесты перевести на ту же заглушку, что уже построена в `app/tests/test_wallfit_adapter.py`. Полностью:
```python
"""Конфиг доходит до рендера: полотно и стол приходят из движка, а не из xrandr."""

import dataclasses
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import engine, service, wallfit
from wallgen_app.settings import Config

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"


class StubBinary(unittest.TestCase):
    """Весь геометрующий путь — через подставный wallfit, живого стола тест не касается."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="wallgen-test-")
        self.addCleanup(tmp.cleanup)
        self.bin = Path(tmp.name) / "wallfit"
        self.bin.write_text(
            "#!/bin/sh\n" f"cat {FIXTURE}\n", encoding="utf-8")
        self.bin.chmod(0o755)
        for name, value in (("WALLFIT_BIN", str(self.bin)),
                            ("WALLFIT_MONITORS", str(FIXTURE))):
            patch = mock.patch.dict(wallfit.os.environ, {name: value})
            patch.start()
            self.addCleanup(patch.stop)
        self.cfg = Config(wall_dir=tmp.name)


class LayoutFor(StubBinary):
    def test_layout_comes_from_the_engine_json(self):
        layout = service.layout_for(self.cfg)
        self.assertEqual(layout.width, 4224)
        self.assertEqual({m.name for m in layout.monitors}, {"HDMI-0", "DP-2", "DP-5"})
        self.assertEqual(layout.desk.width_mm, 1281.0)      # из фикстуры probe --json

    def test_layout_no_longer_carries_bezels_or_tops(self):
        """Второй копии рамок и верхов в python нет (§2): полей просто не существует."""
        names = {f.name for f in dataclasses.fields(engine.Layout)}
        self.assertEqual(names, {"width", "height", "monitors", "desk"})


class GenerateTakesLayout(StubBinary):
    def test_generate_without_explicit_layout(self):
        seen = {}

        class Stop(Exception):
            pass

        def spy(style, seed, out_path, layout=None, comfort=True):
            seen["layout"] = layout
            raise Stop

        with mock.patch.object(service, "render", spy):
            with self.assertRaises(Stop):
                service.generate(self.cfg, "dune", seed=1)
        self.assertIsNotNone(seen["layout"], "генерация осталась без полотна из движка")
        self.assertEqual(seen["layout"].width, 4224)
```
Значение `desk.width_mm` взять из снятой фикстуры командой `python3 -c "import json;print(json.load(open('app/tests/fixtures/probe-three.json'))['desk']['width_mm'])"` и записать **измеренное**, а не 1281.0 из примера.
Run: `python3 -m unittest discover -s app/tests -t app 2>&1 | tail -20`
Expected: падают ровно три теста, и все — по настоящей причине, а не из-за опечатки: `test_layout_comes_from_the_engine_json` и `test_generate_without_explicit_layout` с `AssertionError: 4024 != 4224` (`layout_for()` ещё зовёт `Layout.detect()` и меряет живой стол вместо фикстуры), `test_layout_no_longer_carries_bezels_or_tops` с `AssertionError`, где в списке полей ещё видны `bezels` и `tops`. Остальные 38 тестов остаются зелёными. Цитату падения записать в отчёт — это RED, и он подтверждает, что живой `xrandr` до сих пор участвует в сборке полотна.

- [ ] **Step 2: Выполнить удаления в `engine.py`**

Порядок, при котором ни один шаг не оставляет висячей ссылки:
1. `Monitor`: удалить свойство `dpi` (`:180-185`), типы `mm_w`/`mm_h` сделать `float` (адаптер кладёт дробные миллиметры из `mm_rect`).
2. Удалить `panel_mm` (`:201-216`) и `top_for` (`:195-198`). **`bezel_for` остаётся** — его зовёт живая карточка рамок в GUI (`gui.py:940`), а это словарь из `Config`, а не геометрия стола.
3. Удалить `Layout.detect` (`:227-289`) вместе с импортами `subprocess` и `re` (после удаления проверить: `grep -n "subprocess\|re\." app/wallgen_app/engine.py` обязан не найти ничего, кроме `Resampling`/`resize`-слов).
4. У `Layout` удалить `bezels` и `tops` (`:224-225`) и соответствующие строки `as_dict` (`:311-312`), добавив вместо них `"desk": None if self.desk is None else self.desk.raw`.
5. Удалить `DeskPanel`, `Desk` (`:316-352`), `MAX_TOP_SPAN_MM` (`:354`), `measured_tops` (`:361-390`), `desk_geometry` (`:393-433`). `DeskGeometryError` (`:357-358`) **остаётся** — от него наследуется `wallfit.WallfitGeometry`, и его ловят `cli.py`, `service.py` и `tests/test_cli_refusal.py`.
6. `desk_scale(desk, layout)`: `p.px_per_mm_x`/`p.px_per_mm_y` → `max(p.px_per_mm)`; `desk.width_mm`/`desk.height_mm`/`desk.left_mm`/`desk.top_mm` у адаптерного `Desk` называются так же, поэтому правка касается только строки `need` и сигнатурного аннотация-типа.
7. `render_desk`: `desk.panels` теперь `PanelDesk`, поэтому `x0 = (p.mm_rect[0] - desk.left_mm) / desk.width_mm * w`, `y0 = (p.mm_rect[1] - desk.top_mm) / desk.height_mm * h`, правый/нижний край — `+ p.mm_rect[2]`/`+ p.mm_rect[3]`, а блит — `canvas.paste(tile, (p.canvas[0], p.canvas[1]))` с размером `(p.canvas[2], p.canvas[3])`. Строка `desk_layout = Layout(w, h, layout.monitors, layout.bezels, layout.tops)` → `Layout(w, h, layout.monitors, desk=layout.desk)`.
8. `render` (`:1194-1195`): `desk = layout.desk`; если он `None` — `raise DeskGeometryError("полотно без миллиметров: Layout собран не из wallfit.probe")`. Ветка `if desk is None: _render_at(...)` в `draw()` удаляется: с этого момента «картинка в пикселях без стола» — не режим работы, а дефект сборки.

Run после правок: `python3 -c "import sys;sys.path.insert(0,'app');from wallgen_app import engine, wallfit;print('ok')"`
Expected: `ok` (импортов `Desk` из engine больше ни у кого нет — проверить `grep -rn "from .engine import\|engine\.Desk" app/wallgen_app app/tests`, ожидаем ноль вхождений `engine.Desk`).

- [ ] **Step 3: Мост в `service.py` и `classic.py`**

`app/wallgen_app/service.py:36-38`:
```python
def layout_for(cfg: Config) -> Layout:
    """Полотно и миллиметры стола — из движка, единственный источник (спека §2)."""
    return wallfit.layout()
```
`cfg` в сигнатуре остаётся: у функции 8 вызывающих мест (`cli.py:174,252`, `gui.py:684,907`, `service.py:141,173,300,343`), и рамки/верха движок читает из `config.json` сам. В `classic.py:1040` — `layout = layout or wallfit.layout()` (строку `from .engine import Layout` выше удалить, она больше не нужна).
Run: `python3 -m unittest discover -s app/tests -t app 2>&1 | tail -5`
Expected: FAIL только там, где ещё живы удалённые тесты: `test_desk_geometry` и `test_layout_detect` валятся с `ImportError`/`AttributeError` — их следующий шаг удаляет. `test_layout_plumbing` обязан стать зелёным.

- [ ] **Step 4: Удалить python-сверку геометрии и собрать один гейт**

```bash
git rm app/scripts/verify-geometry.py app/tests/test_desk_geometry.py app/tests/test_layout_detect.py app/.preflight
cat > .preflight <<'EOF'
#!/usr/bin/env bash
# Один гейт на слитое дерево: python-тесты, rust-тесты, rust-lint. Ветка сверки
# геометрии удалена вместе с самой второй реализацией (спека слияния §2 и §7).
set -u
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$root" || exit 2
fail=0
echo "== python: unittest"
python3 -m unittest discover -s app/tests -t app 2>&1 | tail -4 || fail=1
echo "== rust: nextest"
cargo nextest run 2>&1 | tail -4 || fail=1
echo "== rust: clippy"
cargo clippy --all-targets -- -D warnings 2>&1 | tail -4 || fail=1
[ "$fail" = 0 ] && echo "PASS" || echo "FAIL: смотри вывод выше"
exit "$fail"
EOF
chmod +x .preflight
```
Expected: `.preflight` завершается `PASS`, rc 0. Если `bash app/scripts/preflight.sh` всё ещё зовёт старый хук в `app/` — это шаг 5.

- [ ] **Step 5: Проверить, что бегунок находит корневой хук**

Run: `bash app/scripts/preflight.sh 2>&1 | tail -8; echo rc=$?`
Expected: бегунок определяет оба стека и вызывает **корневой** `.preflight`. Прежняя ветка Python в нём ищет `pyproject.toml`/`tests/*.py` в корне запуска, а тесты лежат в `app/tests`: если бегунок падает до вызова хука — править его ветки поиска так, чтобы единственными исполнительными командами остались те же три из `.preflight` (и `cargo test` в нём быть не должно: §8 меряет `nextest`, 275 тестов).

- [ ] **Step 6: Живая приёмка «один источник миллиметров»**

Оба числа — из этого прогона, файл раскладки на 18.11 обязан быть свежим (иначе шаг 2 задачи 2 уже не проходит).
```bash
./target/release/wallfit probe --json --monitors ~/.local/share/wallgen-app/live-layout.json \
  | python3 -c "import json,sys;d=json.load(sys.stdin)['desk'];print('cli %.1f x %.3f'%(d['width_mm'],d['height_mm']))"
python3 -c "
import sys;sys.path.insert(0,'app')
from wallgen_app import wallfit
d=wallfit.probe();print('app %.1f x %.3f'%(d.width_mm,d.height_mm))"
grep -rn "xrandr" app/wallgen_app/ | wc -l
```
Expected: обе строки дают **одни и те же** числа (на 17.11 это 1200,4 × 527,0 мм, но писать в отчёт надо замер 18.11); `grep` по `xrandr` в python-пакете — **0** вхождений. Это и есть проверка требования 1: в приложении не осталось места, где мм выводятся из пикселей.

- [ ] **Step 7: Гейты и коммит**

Run: `python3 -m unittest discover -s app/tests -t app 2>&1 | grep "^Ran"`, `cargo nextest run 2>&1 | tail -2`, `cargo clippy --all-targets -- -D warnings; echo rc=$?`.
Expected: `Ran 26 tests` (41 − 15), OK; 275/275; rc 0.
Коммит: `refactor(wallgen): миллиметры стола остаются только в движке` + тело с `Задача #114.`, числом тестов и измеренными мм.

---

## Задача 4: демосцена на N панелях

**Files:**
- Modify: `app/wallgen_app/classic.py:96-158` — `Geometry` с двух именованных панелей на список
- Modify: `app/wallgen_app/classic.py:482,629,707,744,752,753,816,823,824,887,888` — обращения `geo.left_step`/`geo.right_step`/`geo.left_low`
- Modify: `app/wallgen_app/classic.py:1000-1026` — `compose`, генерализация затухания вне экрана
- Modify: `app/wallgen_app/classic.py:1041-1045` — цикл по панелям вместо пары `left`/`right`
- Create: `app/tests/test_classic_three_panels.py`

**Interfaces:**
- Consumes: `wallfit.Desk.panels: tuple[PanelDesk]`, `PanelDesk.canvas == (x, y, w, h)`.
- Produces: `classic.Panel(x, y, w, h, step)`, `classic.Geometry(canvas_w, canvas_h, panels)`, `Geometry.low(i) -> (w, h)`, `Geometry.panel_geometry(i) -> (x, y, w, h, step)`, `Geometry.from_desk(desk) -> Geometry`, `compose(tiles: list, geo, scanlines=True)`.

- [ ] **Step 1: Тест на то, чего не умеет прежняя модель, и его падение**

`app/tests/test_classic_three_panels.py`:
```python
"""Демосцена обязана видеть все панели, а не «левую и правую»."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import classic, wallfit

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"


def desk():
    import json
    return wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))


class GeometryPanels(unittest.TestCase):
    def setUp(self):
        self.geo = classic.Geometry.from_desk(desk())
        self.panels = desk().panels

    def test_one_geometry_entry_per_panel(self):
        self.assertEqual(len(self.geo.panels), 3)

    def test_panel_rects_equal_engine_canvas_rects(self):
        for i, p in enumerate(self.panels):
            g = self.geo.panels[i]
            self.assertEqual((g.x, g.y, g.w, g.h), tuple(p.canvas))

    def test_step_is_a_panel_rule_not_a_pair_rule(self):
        for i, p in enumerate(self.panels):
            self.assertIn(self.geo.panels[i].step, (6, 8))
            self.assertEqual(self.geo.panels[i].step, 6 if p.canvas[2] >= p.canvas[3] else 8)

    def test_low_buffers_differ_per_panel(self):
        lows = [self.geo.low(i) for i in range(3)]
        self.assertEqual(len(set(lows)), 3, "низкие буферы совпали — панели слились в две")

    def test_bbox_of_panels_is_the_canvas(self):
        g = self.geo
        right = max(p.x + p.w for p in g.panels)
        bottom = max(p.y + p.h for p in g.panels)
        self.assertLessEqual(right, g.canvas_w)
        self.assertLessEqual(bottom, g.canvas_h)
        self.assertEqual((right, bottom), (g.canvas_w, g.canvas_h))

    def test_panels_do_not_overlap(self):
        for i in range(3):
            for j in range(i + 1, 3):
                a, b = self.geo.panels[i], self.geo.panels[j]
                overlap = max(0, min(a.x + a.w, b.x + b.w) - max(a.x, b.x)) * \
                          max(0, min(a.y + a.h, b.y + b.h) - max(a.y, b.y))
                self.assertEqual(overlap, 0, f"панели {i} и {j} пересекаются на {overlap} px")


class ComposeThree(unittest.TestCase):
    def test_three_tiles_land_on_three_places(self):
        d = desk()
        geo = classic.Geometry.from_desk(d)
        tiles = [classic.TECH["copper_sky"](*geo.low(i), 7, i, classic.SYNTH, geo)
                 for i in range(3)]
        im = classic.compose(tiles, geo, scanlines=False)
        self.assertEqual(im.size, (geo.canvas_w, geo.canvas_h))
        seen = [im.crop(tuple(p.canvas)).tobytes() for p in geo.panels]
        self.assertEqual(len(set(seen)), 3, "вырезанные панели байтово совпали")
```
Run: `python3 -m unittest discover -s app/tests -t app -k classic_three 2>&1 | tail -12`
Expected: FAIL/ERROR — `AttributeError: type object 'Geometry' has no attribute 'from_desk'`. Цитату — в отчёт.

- [ ] **Step 2: Новая модель панелей**

Заменить `classic.py:96-158` (от `@dataclass(frozen=True)\nclass Geometry` до конца `from_layout`) на:
```python
@dataclass(frozen=True)
class Panel:
    """Одна панель на полотне: её канвас-прямоугольник и шаг низкого буфера."""

    x: int
    y: int
    w: int
    h: int
    step: int

    @property
    def low(self) -> tuple[int, int]:
        return self.w // self.step, self.h // self.step


@dataclass(frozen=True)
class Geometry:
    canvas_w: int
    canvas_h: int
    panels: tuple[Panel, ...]

    def low(self, panel: int) -> tuple[int, int]:
        return self.panels[panel].low

    def panel_geometry(self, panel: int) -> tuple[int, int, int, int, int]:
        p = self.panels[panel]
        return p.x, p.y, p.w, p.h, p.step

    def canvas_row(self, frac: float, panel: int) -> int:
        p = self.panels[panel]
        return int((frac * self.canvas_h - p.y) / p.step)

    def canvas_frac(self, y: int, panel: int) -> float:
        p = self.panels[panel]
        return max(0.0, min(1.0, (p.y + y * p.step) / self.canvas_h))

    @classmethod
    def from_desk(cls, desk) -> "Geometry":
        """Панели берутся из probe --json по порядку канваса; третья — такая же, как первые две.

        Правила прежней пары («левая на всю высоту полотна», `half = width // 2`)
        здесь ломаются на самих числах: портретная панель выше всех, а её `y`
        вообще равен нулю, так что высота каждой панели берётся из её же rect.
        """
        panels = sorted(desk.panels, key=lambda p: (p.canvas[0], p.canvas[1]))
        return cls(
            desk.canvas_w,
            desk.canvas_h,
            tuple(
                Panel(p.canvas[0], p.canvas[1], p.canvas[2], p.canvas[3],
                      6 if p.canvas[2] >= p.canvas[3] else 8)
                for p in panels
            ),
        )
```

- [ ] **Step 3: Перевести потребителей**

Точечные замены (номера — из `grep -n`, перечитать после шага 2, строки сдвинутся):
- `:823` `step = geo.right_step if panel else geo.left_step` → `step = geo.panels[panel].step`
- `:824` `ref_w, ref_h = geo.left_low` → `ref_w, ref_h = geo.low(0)`
- `:629` и `:887` `geo.panel_geometry(panel)[0], [1], [4]` → `ox, oy, step = geo.panel_geometry(panel)[:2] + geo.panel_geometry(panel)[4:5]` **не** оставлять тройным вызовом: заменить на `ox, oy, _w, _h, step = geo.panel_geometry(panel)`
- `:482,707,744,752,753,816,888` — имена методов те же, правка не нужна (`canvas_row`/`canvas_frac` уже принимают `panel: int`)
- Проверка полноты: `grep -n "left_low\|right_low\|left_step\|right_step\|left_x\|left_y\|right_x\|right_y\|left_w\|left_h\|right_w\|right_h\|from_layout" app/wallgen_app/classic.py` → **0** вхождений (кроме закомментированных исторических строк, которых быть не должно).

- [ ] **Step 4: `compose` и `render_classic` на цикл по панелям**

`compose(left_rows, right_rows, geo, …)` → `compose(tiles, geo, scanlines=True)`; тело:
```python
def compose(tiles, geo: Geometry, scanlines: bool = True) -> Image.Image:
    """Низкие буферы увеличиваются в свои канвас-прямоугольники, остальное — чёрный.

    Чёрный вне панелей — это не недоработка: достройки поля нет (§10 спеки), а
    прежнее «растянуть левую панель на всю высоту» на живом столе рисовало
    картинку там, где экрана нет.
    """
    canvas = Image.new("RGB", (geo.canvas_w, geo.canvas_h), (0, 0, 0))
    for i, rows in enumerate(tiles):
        p = geo.panels[i]
        im = _rows_to_image(rows, *p.low).resize((p.w, p.h), Image.Resampling.NEAREST)
        if p.y > 0:
            # полоса над панелью (вне экрана): затухание от фона панели в чёрный
            first = im.crop((0, 0, min(32, im.width), 1)).tobytes()
            n = max(1, len(first) // 3)
            avg = tuple(sum(first[k * 3 + c] for k in range(n)) // n for c in range(3))
            buf = bytearray()
            for y in range(p.y):
                f = 1.0 - y / max(1, p.y - 1)
                buf += bytes(int(c * f) for c in avg) * p.w
            canvas.paste(Image.frombytes("RGB", (p.w, p.y), bytes(buf)), (p.x, 0))
        canvas.paste(im, (p.x, p.y))
    if scanlines:
        canvas = _scanlines(canvas)
    return canvas
```
`render_classic` (`:1041-1045`): `geo = Geometry.from_desk(layout.desk)`; `tiles = [TECH[tech](*geo.low(i), seed, i, pal, geo) for i in range(len(geo.panels))]`; `im = compose(tiles, geo, scanlines=scanlines)`.
Важно: `from_desk` читает `layout.desk`, а не `layout.monitors` — `Monitor` не несёт канвас-высоты панели отдельно от `mm_rect`, и единственный честный источник прямоугольников — `probe --json`.

- [ ] **Step 5: Прогнать тесты демосцены**

Run: `python3 -m unittest discover -s app/tests -t app 2>&1 | tail -6`
Expected: `Ran 33 tests` (26 + 7 новых в `test_classic_three_panels.py`), OK. Число проверять по выводу `^Ran`, а не по этой строке: если его нет, значит один из семи тестов не собрался.

- [ ] **Step 6: Живой прогон и пересъёмка бюджета (§8 строка «бюджет»)**

Базовой меры для трёх панелей нет, поэтому числа снимаются здесь и ложатся в отчёт и в README (задача 12). Один пресет на живом столе, время по `time`, RSS по `/usr/bin/time -v` или `ps` после:
```bash
mkdir -p /tmp/wfit-4panels && /usr/bin/time -v python3 -c "
import sys, time; sys.path.insert(0,'app')
from pathlib import Path
from wallgen_app import classic, wallfit
lay = wallfit.layout()
t0 = time.time()
r = classic.render_classic('20-copper-sky', 11, Path('/tmp/wfit-4panels/a.png'), layout=lay)
print('elapsed %.3f s, canvas %sx%s, size %d' % (r['elapsed'], r['width'], r['height'], r['size']))
print('wall %.3f s' % (time.time() - t0))
" 2>&1 | egrep "elapsed|wall|Maximum resident"
```
Expected: файл есть, его размер == 4024×1920 (проверить `python3 -c "from PIL import Image;print(Image.open('/tmp/wfit-4panels/a.png').size)"` — замер, а не цитата), `Maximum resident set size` и `elapsed` записаны числом. Для справки: базовая мера двухпанельного рендера движка — 0.68 с и пик RSS ≈ 312 МБ (R185), но это не приёмка этой задачи.
Затем три панели визуально: `python3 -c` с `contact sheet` не нужен — достаточно трёх вырезов `im.crop(p.canvas)` в `/tmp/wfit-4panels/panel{i}.png`, их md5 должны попарно различаться (то же, что в тесте, но на живом столе).

- [ ] **Step 7: Гейты и коммит**

Run: `python3 -m unittest discover -s app/tests -t app`, `cargo nextest run 2>&1 | tail -2`, `bash .preflight`.
Коммит: `feat(wallgen): демосцена видит все панели стола` + тело с числом тестов, временем и пиком RSS живого прогона.

---

## Задача 5: убрать расписание из GUI и перевезти хозяйственную карточку

**Files:**
- Modify: `app/wallgen_app/gui.py:203` (регистрация страницы), `:247-249` + `:866-884` (`autostart_item`), `:280-282` (`schedule_label`), `:727-884` (`_build_schedule`, `_sync_schedule_form`, `_migrate_legacy`, `_save_schedule`, `_on_autostart_toggled`), `:1094-1129` (`refresh_status`), `:53` (`_schedule_info_text`), константа `INTERVALS`
- Modify: `app/wallgen_app/gui.py:503-535` — `_build_generate` принимает переехавшие виджеты

**Interfaces:**
- Consumes: `cfg.keep`, `cfg.regenerate`, `cfg.styles` (виджетов лишаються нельзя — §5 требует ноль осиротевших полей), `self._tick_now` (`:889`).
- Produces: страница `Генерация` с карточкой «ОБОРОТ» (`keep_spin`, `regen_check`, `style_box`/`style_checks`, кнопки «Сохранить и применить» → `_save_generation` и «Сменить сейчас» → `_tick_now`); `refresh_status()` без `desktop.schedule_status()`, `legacy_active()`, `schedule_label`, `schedule_info`, `auto_switch`, `legacy_btn`, `autostart_item`; `_rebuild_style_checks()` вызывается из `_on_mode_changed`.

- [ ] **Step 1: Тест-страж на то, что слов расписания в пакете не остаётся**

Задача меряет только GUI: `cli.py`, `desktop.py` и `settings.py` вычищаются задачей 6, поэтому тест-страж на всё дерево появится там, а здесь проверяется `gui.py` и `refresh_status`.

Новый `app/tests/test_schedule_is_gone.py`:
```python
"""Расписания не должно остаться в интерфейсе; на всё дерево пакетом — задача 6."""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

GUI = Path(__file__).resolve().parents[1] / "wallgen_app" / "gui.py"
FORBIDDEN = re.compile(r"schedule|interval|autostart|legacy_active|INTERVALS", re.IGNORECASE)


class GuiWords(unittest.TestCase):
    def test_gui_has_no_schedule_words(self):
        hits = [f"{n}: {line.strip()}"
                for n, line in enumerate(GUI.read_text(encoding="utf-8").splitlines(), 1)
                if FORBIDDEN.search(line)]
        self.assertEqual(hits, [], "в gui остались пути к таймеру:\n" + "\n".join(hits))


class RefreshStatus(unittest.TestCase):
    def test_refresh_status_does_not_ask_systemd(self):
        src = GUI.read_text(encoding="utf-8")
        body = src[src.index("def refresh_status"):]
        body = body[:body.index("\n    def ") + 1] if "\n    def " in body[len("def refresh_status"):] else body
        self.assertNotIn("schedule_status", body)
        self.assertNotIn("legacy_active", body)
        self.assertIn("state.last_tick", body, "строка про последний пуск обязана остаться")
```
Run: `python3 -m unittest discover -s app/tests -t app -k schedule_is_gone 2>&1 | tail -25`
Expected: FAIL в обоих тестах: первый печатает список попаданий (`_build_schedule`, `_save_schedule`, `autostart_item`, `schedule_label`, `INTERVALS`), второй — `AssertionError` на `schedule_status`. Первые две строки списка записать в отчёт как RED; длина списка — это объём работы задачи в числах.

- [ ] **Step 2: Перевезти карточку, не меняя её виджетов**

В `_build_generate` после сетки с `Режим`/`Палитра`/`Стиль`/`Количество` (конец — перед кнопкой «Сгенерировать») вложить блок, собранный из строк `:748-774` без изменений имён виджетов:
```python
        оборот = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        оборот.get_style_context().add_class("card")
        otitle = Gtk.Label(label="ОБОРОТ")
        otitle.get_style_context().add_class("card-title")
        otitle.set_xalign(0)
        оборот.pack_start(otitle, False, False, 0)

        grid2 = Gtk.Grid(column_spacing=12, row_spacing=10)
        grid2.attach(Gtk.Label(label="Хранить файлов", xalign=0), 0, 0, 1, 1)
        self.keep_spin = Gtk.SpinButton.new_with_range(1, 200, 1)
        self.keep_spin.set_value(self.cfg.keep)
        grid2.attach(self.keep_spin, 1, 0, 1, 1)
        оборот.pack_start(grid2, False, False, 0)

        self.regen_check = Gtk.CheckButton(label="Перегенерировать обои при каждой смене")
        self.regen_check.set_active(self.cfg.regenerate)
        оборот.pack_start(self.regen_check, False, False, 0)

        self.style_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        style_scroll = Gtk.ScrolledWindow()
        style_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        style_scroll.set_size_request(-1, 210)
        style_scroll.add(self.style_box)
        оборот.pack_start(style_scroll, False, False, 0)
        self.style_checks = {}
        self._rebuild_style_checks()

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        save = Gtk.Button(label="Сохранить оборот")
        save.get_style_context().add_class("suggested-action")
        save.connect("clicked", self._save_generation)
        buttons.pack_start(save, True, True, 0)
        now = Gtk.Button(label="Сменить сейчас")
        now.set_tooltip_text("сгенерировать и поставить следующий кадр вручную")
        now.connect("clicked", self._tick_now)
        buttons.pack_start(now, True, True, 0)
        оборот.pack_start(buttons, False, False, 0)
        outer.pack_start(оборот, False, False, 0)
```
`_save_schedule` переименовать в `_save_generation` и вычистить из него расписание (`:845`, `:852-863`):
```python
    def _save_generation(self, *_):
        cfg = self.cfg
        cfg.keep = self.keep_spin.get_value_as_int()
        cfg.regenerate = self.regen_check.get_active()
        cfg.styles = [slug for slug, chk in self.style_checks.items() if chk.get_active()]
        if not cfg.styles:
            self._say("нужен хотя бы один стиль в ротации")
            return
        save_config(cfg)
        self.refresh_status()
        self._say("оборот сохранён")
```
`_sync_schedule_form` (`:806-816`) теряет смысл целиком — два его оставшихся значения (`keep`, `regenerate`) читаются прямо в конструкторе карточки; функция удаляется вместе с обоими вызовами (`:803`).

- [ ] **Step 3: Удалить страницу, пункт меню и ветки `refresh_status`**

- `:203` — строка `self.stack.add_titled(self._build_schedule(), "schedule", "Расписание")`.
- `:727-804` — весь `_build_schedule` вместе с карточкой «СОСТОЯНИЕ СИСТЕМЫ» (`schedule_info`, `legacy_btn`); `:831-841` `_migrate_legacy`; `:866-884` `_on_autostart_toggled`; `:247-249` `autostart_item` (это **третий** путь включить таймер, и §5 его не перечислял — найден при раскладке задач, правка §5 идёт задачей 12).
- `:280-282` — `schedule_label` в статус-баре.
- `refresh_status` (`:1104-1132`) — построчно удалить `sch = desktop.schedule_status()`, `legacy = desktop.legacy_active()`, `if legacy: parts.append("старые таймеры активны — отключить?")`, и вызовы `self.schedule_label.set_text(…)`, `self.schedule_info.set_text(…)`, блок `self.syncing = True … autostart_item.set_active(…) … syncing = False`, `self.legacy_btn.set_sensitive(…)`/`set_label(…)`. После правки тело обязано читать `cur`, `state`, собирать `parts` (три прежние строки: «сейчас», «всего», «режим») и писать только `self.status_label`.
  Четвёртая строка `parts` — то, что §5 просит сохранить вместе с `tick`, но в исходном виде она жила только внутри `_schedule_info_text`, поэтому её надо перенести явно. `State.last_tick` — `float` (`settings.py:103`), метка времени, а не текст: формат брать из удалённой `:65` строки (`time.strftime`), иначе статус-бар печатает `пуск: 1763…` raw epoch:
```python
        parts.append(
            "пуск: " + (time.strftime("%Y-%m-%d %H:%M", time.localtime(state.last_tick))
                        if state.last_tick else "—")
        )
```
  Проверить `grep -n "^import time\|import time$" app/wallgen_app/gui.py` — если модуля `time` в импортах нет, добавить (в исходном файле `time` импортирован ради `_schedule_info_text`, поэтому после её удаления импорт может остаться неиспользуемым: оставить его, он нужен новой строке).
- `_schedule_info_text` (`:53-70`) и `INTERVALS` удаляются как ставшие неиспользуемыми; проверить `grep -n "_schedule_info_text\|INTERVALS\|schedule_label\|auto_switch\|legacy_btn\|autostart" app/wallgen_app/gui.py` → 0 вхождений.

- [ ] **Step 4: Живой прогон окна (правило пользователя: вёрстка проверяется в реальном окне)**

GUI под unittest нет (`app/tests/` не тянет GTK), поэтому проверка визуальная и обязательная:
```bash
setsid python3 app/wallgen-gui >/tmp/wallgen-5.log 2>&1 &
sleep 4; import -window root /tmp/wallgen-5.png 2>/dev/null || gnome-screenshot -f /tmp/wallgen-5.png
```
Окно открывается (`HeaderBar` с двумя страницами: «Библиотека», «Генерация»), третьей страницы нет, на «Генерации» видна карточка «ОБОРОТ» с `Хранить файлов`, чекбоксом перегенерации, списком стилей и двумя кнопками; в статус-баре нет «таймер: …»; в меню нет «Автозапуск по таймеру». Переключить режим `modern → классика` и убедиться, что список стилей перестроился (`_rebuild_style_checks` вызывается из `_on_mode_changed`) и сохранение не падает. `wc -c /tmp/wallgen-5.log` = 0 и в нём нет `Traceback`. Все четыре факта — в отчёт словами «проверено в окне» + размер лога числом; скриншот оставить в `/tmp` до конца задачи.
Затем `grep -c "systemctl" /proc/$(pgrep -f wallgen-gui | head -1)/task/*/children 2>/dev/null` не применять; вместо него — `strace`-лёгкий контроль: за 40 с ожидания в логе и в `journalctl --user --since "-40s" _COMM=systemctl` не должно появиться записей о вызовах `systemctl` из этого PID (было 5 вызовов на рефреш × рефреш раз в 30 с, §5). Если `journalctl` недоступен — записать «не проверено», а не «проверено».

- [ ] **Step 5: Гейты и коммит**

Run: `python3 -m unittest discover -s app/tests -t app 2>&1 | grep -E "^Ran|OK|FAILED"`, `python3 -c "import sys;sys.path.insert(0,'app');import wallgen_app.gui;print('gui import ok')"` (без дисплея импорт обязан проходить — тест на то, что удаление не оставило висящего имени уровня модуля).
Expected: `Ran 35 tests` (33 после задачи 4 + 2 новых), OK; `gui import ok`.
Коммит: `refactor(wallgen): из интерфейса убраны расписание и автозапуск` + тело.

---

## Задача 6: убрать расписание из CLI, systemd и настроек

**Files:**
- Modify: `app/wallgen_app/cli.py:93-117` (`cmd_schedule`), `:124-129` (`cmd_migrate`), парсеры `:227`, `:235` и их `help`
- Modify: `app/wallgen_app/desktop.py:15-21` (`UNIT`, пути юнитов), `:83-114` (`unit_path`, шаблоны), `:117-196` (`write_units`, `enable_schedule`, `disable_schedule`, `schedule_status`, `last_run_result`, `migrate_legacy`, `legacy_active`)
- Modify: `app/wallgen_app/service.py:344` (ключ `"schedule"` в `status()`)
- Modify: `app/wallgen_app/settings.py:58` (`interval_minutes`), `:63` (`schedule_enabled`), клампы `:146`
- Delete: `app/tests/test_schedule_info.py`
- Create: `app/tests/test_config_fields.py`

**Interfaces:**
- Consumes: `wallgenctl tick` (остаётся), `service.tick()` (`:291-323`, остаётся), `State.last_tick` (остаётся).
- Produces: `cli` без подкоманд `schedule` и `migrate-legacy`; `desktop` без `systemctl` вообще; `Config` из 11 полей; `status()` без ключа `"schedule"`.

- [ ] **Step 1: Тест «ни одного поля без места в интерфейсе» и его падение**

`app/tests/test_config_fields.py` — приёмка §5 разбором, а не «виджет найден»:
```python
"""Ни одно выжившее поле Config не должно остаться без места: осиротевшая настройка —
это тот же класс дефекта, что потеря top_mm при записи конфига (R183)."""

import dataclasses
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app.settings import Config

GUI = Path(__file__).resolve().parents[1] / "wallgen_app" / "gui.py"
README = Path(__file__).resolve().parents[2] / "README.md"

WIDGET = {                      # поле -> имя виджета, которое обязано быть в gui.py
    "regenerate": "regen_check",
    "keep": "keep_spin",
    "styles": "style_checks",
    "mode": "mode_combo",
    "palette": "palette_menu",
    "comfort": "comfort_check",
    "bezels": "bezel_spin",
}
READ_ONLY = {"top_mm"}          # печать через _tops_summary, поля ввода нет
DOCUMENTED = {"version", "wall_dir", "generated_subdir"}


class Orphans(unittest.TestCase):
    def setUp(self):
        self.fields = {f.name for f in dataclasses.fields(Config)}

    def test_field_split_is_seven_plus_one_plus_three(self):
        self.assertEqual(len(self.fields), 11)
        self.assertEqual(self.fields, set(WIDGET) | READ_ONLY | DOCUMENTED)

    def test_every_widget_field_has_a_widget(self):
        src = GUI.read_text(encoding="utf-8")
        missing = [f"{k}:{v}" for k, v in WIDGET.items() if f"self.{v}" not in src]
        self.assertEqual(missing, [])

    def test_read_only_field_is_printed(self):
        src = GUI.read_text(encoding="utf-8")
        self.assertIn("def _tops_summary", src)
        self.assertIn("_tops_summary(", src)

    def test_documented_fields_are_listed_in_readme(self):
        text = README.read_text(encoding="utf-8") if README.exists() else ""
        for name in DOCUMENTED:
            self.assertIn(name, text, f"{name} не помянут в README как вне-GUI")

    def test_no_field_of_state_leaks_into_config(self):
        self.assertNotIn("last_tick", self.fields)
```
Run: `python3 -m unittest discover -s app/tests -t app -k config_fields 2>&1 | tail -20`
Expected: FAIL — `test_field_split…: 13 != 11` (оба расписательных поля ещё живы) и `test_documented_fields…` (в README слова `wall_dir` нет в нужном виде — это правка задачи 12, поэтому допустить её временно нельзя: правку README сделать **в этом же** шаге, абзацем «Поля настройки, которых нет в интерфейсе»: `version`, `wall_dir`, `generated_subdir`). Тогда останется падение по 13 != 11 — это и есть RED этой задачи.

- [ ] **Step 2: Расширить страж на всё дерево и парсер**

К `app/tests/test_schedule_is_gone.py` добавляются три теста (тот же файл, потому что правило одно: «пути включить таймер не осталось нигде»):
```python
class PackageWords(unittest.TestCase):
    PKG = Path(__file__).resolve().parents[1] / "wallgen_app"

    def test_no_schedule_words_in_the_package(self):
        hits = []
        for path in sorted(self.PKG.glob("*.py")):
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if FORBIDDEN.search(line):
                    hits.append(f"{path.name}:{n}: {line.strip()[:90]}")
        self.assertEqual(hits, [])


class Parser(unittest.TestCase):
    def test_help_has_no_schedule_or_migrate(self):
        import contextlib, io
        from wallgen_app import cli
        buf = io.StringIO()
        with contextlib.suppress(SystemExit), contextlib.redirect_stdout(buf):
            cli.main(["--help"])
        text = buf.getvalue()
        self.assertNotIn("schedule", text)
        self.assertNotIn("migrate-legacy", text)
        self.assertIn("tick", text)          # ручная команда остаётся (рашинг §5)


class Fields(unittest.TestCase):
    def test_config_and_state_fields(self):
        import dataclasses
        from wallgen_app import settings
        cfg = {f.name for f in dataclasses.fields(settings.Config)}
        self.assertNotIn("interval_minutes", cfg)
        self.assertNotIn("schedule_enabled", cfg)
        state = {f.name for f in dataclasses.fields(settings.State)}
        self.assertIn("last_tick", state)         # ручная смена обязана помнить пуск
        self.assertNotIn("legacy_migrated", state)  # мёртвое поле (см. шаг 3)
```
Run: `python3 -m unittest discover -s app/tests -t app -k schedule_is_gone 2>&1 | tail -20`
Expected: FAIL — `PackageWords` печатает попадания в `cli.py` (`cmd_schedule`, `cmd_migrate`), `desktop.py` (`schedule_status`, `enable_schedule`, `UNIT`), `service.py` (`"schedule":`), `settings.py` (`interval_minutes`); `Parser` падает на `"schedule" in text`; `Fields` — на `assertNotIn`. Это RED шага 3, и он записывается до правок.

- [ ] **Step 3: Вычистить CLI, desktop, service, settings**

- `cli.py`: удалить `cmd_schedule` (`:93-117`), `cmd_migrate` (`:124-129`) и их `add_parser`-блоки (`:227`, `:235`) со строками `help`. Проверить, что `_print`/импорт `desktop` остались нужны другим командам (`grep -n "desktop\." app/wallgen_app/cli.py`).
- `desktop.py`: удалить `UNIT`, `unit_path`, шаблоны юнитов, `write_units`, `enable_schedule`, `disable_schedule`, `schedule_status`, `last_run_result`, `migrate_legacy`, `legacy_active`. `ensure_launchers()` (`:198`) остаётся — он про `.desktop`-файл меню, а не про таймер; если он зовёт `_run(["systemctl", …])` — удалить только этот вызов (`daemon-reload` больше не для чего).
- `service.py`: из `status()` (`:344`) убрать `"schedule": desktop.schedule_status(),`; `tick()` не трогать.
- `settings.py`: удалить поля `interval_minutes` (`:58`) и `schedule_enabled` (`:63`), их клампы (`:146`) и всё, что их читает (`grep -n "interval_minutes\|schedule_enabled" app/wallgen_app` → 0 вхождений после правки). Третьим удаляется `State.legacy_migrated` (`:105`): `grep -rn legacy_migrated app/wallgen_app` даёт единственное вхождение — само объявление поля, то есть оно мёртво уже сейчас, а с `cmd_migrate` (`cli.py:124-129`) умирает последний гипотетический потребитель. `State` после правки — 5 полей (`history`, `current`, `original_uri`, `last_tick`, `rotation_index`), и `rotation_index` остаётся: его читает и двигает `service.tick` (`:286-287`, `:322`). Версию конфига не поднимать: `load_config()` игнорирует незнакомые ключи, поэтому живой `config.json` с двумя лишними ключами читается как есть, а при ближайшей записи они исчезнут сами (это же поле ведёт себя иначе у WallGen — см. запись в памяти про потерю `top_mm`; теперь обоих источников нет).

- [ ] **Step 4: Удалить тест расписания и прогнать тесты**

```bash
git rm app/tests/test_schedule_info.py
python3 -m unittest discover -s app/tests -t app 2>&1 | grep -E "^Ran|OK|FAILED"
```
Expected: `Ran 40 tests` (35 − 3 удалённых `test_schedule_info` + 5 из `test_config_fields` + 3 добавленных в `test_schedule_is_gone`); верить фактической строке `^Ran`, расхождение записать.

- [ ] **Step 5: Живая приёмка «расписания нет», §8**

```bash
python3 app/wallgenctl --help 2>&1 | tr ',' '\n' | grep -Ec "schedule|migrate-legacy"
python3 app/wallgenctl tick >/dev/null 2>&1; echo "tick_rc=$?"
systemctl --user list-unit-files 'wallgen*' | wc -l
systemctl --user list-timers 'wallgen*' | wc -l
find ~/.config/systemd/user -name 'wallgen*' 2>/dev/null | wc -l
grep -rn "systemctl" app/wallgen_app/ | wc -l
```
Expected: `0`, `tick_rc=0`, `0`, `0`, `0`, `0`. Пятая строка — то, ради чего §5 считал вызовы `systemctl`: приложение больше **не способно** поднять юнит, поэтому строка приёмки §8 про пустой список перестаёт быть временной. Если `tick_rc` ≠ 0 — смотреть текст отказа: после задачи 3 `tick` без бинаря даёт rc 1 со словами адаптера, и это правильно.

- [ ] **Step 6: Гейты и коммит**

Run: `bash .preflight` (ожидаем `PASS`), `python3 -m unittest discover -s app/tests -t app 2>&1 | grep "^Ran"`.
Коммит: `feat(wallgen): расписание, таймер и миграция убраны из приложения` + тело с шестью числами шага 5.

---

## Задача 7: отказ отката, если исходного фона больше нет

**Files:**
- Modify: `app/wallgen_app/service.py:225-234` (`restore_original`)
- Create: `app/tests/test_restore_guard.py`

**Interfaces:**
- Consumes: `State.original_uri` (`file://…`), `desktop.restore_uri(uri)`, `desktop.legacy_original_uri()`.
- Produces: `service.restore_original(cfg=None) -> str` бросает `RuntimeError` с путем отсутствующего файла **до** записи в gsettings; `wallgenctl restore` по-прежнему отдаёт rc 1 и строку `ошибка: …` (`cli.py:256-259` ловит `RuntimeError`).

- [ ] **Step 1: Тест на несуществующий файл и его падение**

```python
"""Откат обязан проверить файл, а не повереть строке из gsettings (§7)."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import desktop, service, settings


class RestoreGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wallgen-restore-")
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "state.json"
        self.patch = mock.patch.object(settings, "STATE_PATH", self.state)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.calls = []
        self.spy = mock.patch.object(
            desktop, "restore_uri", lambda uri: self.calls.append(uri))
        self.spy.start()
        self.addCleanup(self.spy.stop)

    def write_state(self, uri):
        self.state.write_text('{"original_uri": %s}' % ('null' if uri is None else '"%s"' % uri),
                              encoding="utf-8")

    def test_missing_file_refuses_before_gsettings(self):
        self.write_state("file:///tmp/takogo-fayla-net.png")
        with self.assertRaises(RuntimeError) as ctx:
            service.restore_original()
        self.assertIn("/tmp/takogo-fayla-net.png", str(ctx.exception))
        self.assertEqual(self.calls, [], "gsettings всё равно записали")

    def test_existing_file_restores(self):
        live = Path(self.tmp.name) / "was.png"
        live.write_bytes(b"\x89PNG")
        self.write_state(live.as_uri())
        uri = service.restore_original()
        self.assertEqual(uri, live.as_uri())
        self.assertEqual(self.calls, [live.as_uri()])

    def test_no_uri_at_all_still_refuses(self):
        self.write_state(None)
        with mock.patch.object(desktop, "legacy_original_uri", lambda: None):
            with self.assertRaises(RuntimeError):
                service.restore_original()
        self.assertEqual(self.calls, [])
```
Если `settings` не экспортирует `STATE_PATH` (проверить `grep -n "state.json" app/wallgen_app/settings.py` и подставить фактическое имя константы) — патчить то имя, что нашлось, и записать в отчёт, как оно называется.
Run: `python3 -m unittest discover -s app/tests -t app -k restore_guard 2>&1 | tail -15`
Expected: FAIL — `test_missing_file_refuses_before_gsettings`: `AssertionError: Lists differ: [] != ['file:///tmp/takogo-fayla-net.png']`, то есть запись в gsettings **произошла**. Это ровно тот дефект, который §7 описывает как «возврат к несуществующему URI останется невидимым».

- [ ] **Step 2: Минимальная правка**

```python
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
```

- [ ] **Step 3: Прогон и живая проверка отката**

Run: `python3 -m unittest discover -s app/tests -t app 2>&1 | grep -E "^Ran|OK"`.
Expected: PASS, `Ran 43 tests` (40 + 3).
Живьём (только чтение + штатный путь приложения, обои не меняются, если `current` = null):
```bash
cp ~/.local/share/wallgen/state.json /tmp/state-7.bak 2>/dev/null || true
python3 -c "import json;print(json.load(open('/home/<user>/.local/share/wallgen/state.json'))['original_uri'])"
gsettings get org.cinnamon.desktop.background picture-uri
python3 app/wallgenctl restore; echo "rc=$?"
gsettings get org.cinnamon.desktop.background picture-uri
```
Expected: `rc=0`; две строки `picture-uri` **посимвольно** равны (это приёмка §7); в отчёт — путь из `original_uri` и факт равенства. Если `rc=1` с текстом про исчезнувший файл — это новый путь, и он обязан быть записан отдельной строкой в отчёте, а состояние не должно измениться (`diff /tmp/state-7.bak ~/.local/share/wallgen/state.json` пустой).

- [ ] **Step 4: Гейт и коммит**

Run: `bash .preflight` → `PASS`.
Коммит: `fix(wallgen): откат обоев проверяет файл до записи в gsettings` + тело с rc прогона.

---
## Задача 8: таблица «пресет → трогает палитру» и кадры до/после

Стоп-задача: она **не меняет продукт** и заканчивается не кодом, а таблицей, которую утверждает пользователь (§4: «кто объявляет акцент — решается не мной молча»). Задача 9 не начинается без слова на эту таблицу.

**Измерено 18.11.2026 этим планом** (классификация по фактическому телу каждой `t_*`, а не по объявленной палитре):

| класс | число | пресеты |
|---|---|---|
| только `ramp(pal, t)` — палитра расходуется как структурный градиент | **13** | 01-copper, 03-plasma, 04-fire, 05-starfield, 06-tunnel, 07-rotozoom, 08-twister, 11-metaballs, 12-xor, 13-mandelbrot, 14-mode7, 16-vectors, 20-copper-sky |
| дискретные `pal[индекс]` — есть чернила, которые можно взять из палитры | **6** | 02-raster, 09-glenz, 15-petscii, 17-vu, 18-palette, 19-zx-clash |
| `pal` не читается вовсе, цвета литералами | **1** | **10-boing** (несёт `C64`, но шарик рисует `(255,0,0)`/белым) |

13 + 6 + 1 = 20 — схождение покрывает все `PRESETS`, поэтому в таблице ниже нет строк «неизвестно».

**Files:**
- Create: `app/tools/accent_probe.py`
- Create: `docs/superpowers/tables/2026-11-18-accent-claims.md` (вне git-дерева продукта, в разделе `docs/`)
- Create (временное): `docs/superpowers/tables/accent-frames/*.png`

**Interfaces:**
- Consumes: `classic.TECH`, `classic.PRESETS`, `palettes.get(slug).rgb(token)`, `Geometry` из задачи 4 (`Geometry.from_desk(desk)`), `wallfit.parse_desk(raw)` из задачи 2, фикстура `app/tests/fixtures/probe-three.json` из задачи 2.
- Produces: `ACCENT_ROLES: dict[str, dict[int, str]]` — утверждённая таблица, которую читает задача 9; формат: `slug → {индекс в pal: имя токена палитры}`.

- [ ] **Step 1: Считатель чернил — чтобы таблица была измерена, а не предложена**

`app/tools/accent_probe.py`:
```python
#!/usr/bin/env python3
"""Считает, как каждый из 20 пресетов расходует палитру, и рисует кадры до/после.

Запуск:  python3 app/tools/accent_probe.py [--variants v1,v3] [--frames 09-glenz,15-petscii,17-vu]
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wallgen_app import classic, palettes, wallfit   # noqa: E402
from wallgen_app.classic import Geometry              # noqa: E402


def uses(fn):
    """(число ramp-вызовов, список выражений внутри pal[...]) без строки def."""
    body = "\n".join(inspect.getsource(fn).splitlines()[1:])
    return len(re.findall(r"ramp\(pal", body)), re.findall(r"pal\[([^\]]+)\]", body)


def geo_fixture():
    """Три панели из записанного `probe --json` (задача 2), буфер ~240 px по ширине."""
    raw = json.loads((ROOT / "tests" / "fixtures" / "probe-three.json")
                     .read_text(encoding="utf-8"))
    return Geometry.from_desk(wallfit.parse_desk(raw))


def ink(pal, roles, variant):
    """Подмена объявленных индексов; длина и порядок списка сохраняются."""
    out = list(pal)
    for idx, token in roles.items():
        out[int(idx)] = variant.rgb(token)
    assert len(out) == len(pal), "число цветов поменялось — узнаваемость сломана"
    return out


def render(tech, pal, geo, seed=7):
    w, h = geo.low(0)
    return classic.TECH[tech](w, h, seed, 0, pal, geo)


def md5_rows(rows):
    h = hashlib.md5()
    for r in rows:
        h.update(bytes(r))
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", default="v1,v3")
    ap.add_argument("--frames", default="09-glenz,15-petscii,17-vu")
    ap.add_argument("--roles", default="{}", help="json: slug -> {index: token}")
    args = ap.parse_args()
    roles_all = json.loads(Path(args.roles).read_text(encoding="utf-8")) if args.roles != "{}" \
        else json.loads(args.roles)
    geo = geo_fixture()
    print(f"{'slug':14s} {'палитра':7s} {'n':>3s} {'ramp':>4s} {'индексы':28s} объявляет")
    for slug, title, tech, pal in classic.PRESETS:
        r, idx = uses(classic.TECH[tech])
        roles = {int(k): v for k, v in (roles_all.get(slug) or {}).items()}
        base = md5_rows(render(tech, pal, geo))
        marks = []
        for vslug in args.variants.split(","):
            if roles:
                marks.append(f"{vslug}=" + md5_rows(
                    render(tech, ink(pal, roles, palettes.get(vslug)), geo))[:8])
        print(f"{slug:14s} {pal.__class__.__name__:7s} {len(pal):3d} {r:4d} "
              f"{str(idx):28s} {'да' if roles else 'нет'}  {' '.join(marks)}  base={base[:8]}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Прогон без ролей — базовая строка таблицы**

Run: `python3 app/tools/accent_probe.py | tee /tmp/accent-base.txt`
Expected: 20 строк; в столбце `объявляет` у всех `нет`; значения `base` для одной и той же строки стабильны между двумя прогонами (проверить: `python3 app/tools/accent_probe.py > /tmp/accent-base2.txt; diff /tmp/accent-base.txt /tmp/accent-base2.txt` → пусто). Пустой diff — доказательство, что `md5_rows` детерминирован и приёмка §4 («разные md5 у объявивших, одинаковые у остальных») на этом механизме осмысленна. Если diff не пуст — детерминизм теряется в `geo_fixture` (прочитать фикстуру ещё раз) и дальше приёмку строить нельзя.

- [ ] **Step 3: Роли по дискретным чернилам — предложение, а не решение**

Для 6 «дискретных» пресетов взять самые светлые/акцентные индексы и записать предложение в `docs/superpowers/tables/2026-11-18-accent-roles.json`:
```json
{
  "09-glenz":   {"15": "accent"},
  "15-petscii": {"14": "accent", "0": "bg"},
  "17-vu":      {"15": "accent", "8": "muted"},
  "18-palette": {"3": "accent"},
  "19-zx-clash":{"0": "bg"},
  "02-raster":  {}
}
```
Run: `python3 app/tools/accent_probe.py --roles docs/superpowers/tables/2026-11-18-accent-roles.json > /tmp/accent-roles.txt`
Expected: 5 строк с `да`, из них 4 имеют два разных префикса `v1=`/`v3=`; `02-raster` остаётся `нет`, потому что его `pal[order[...]]` — перестановка по всему списку, и подмена индекса меняет не акцент, а весь цветовой цикл (это надо **проверить**, а не утверждать: прогнать `--roles '{"02-raster": {"15": "accent"}}'` и записать в таблицу, сколько из 16 цветов сменились числом). `18-palette` с одним индексом `3` меняется — записать дельту байт (`cmp -l` по двум буферам или разницу двух `md5`-префиксов словами «различается»).

- [ ] **Step 4: Кадры до/после на трёх пресетах**

Для `09-glenz`, `15-petscii`, `17-vu` сохранить по два PNG на варианте `v3` (самом далёком от `v1` — `accent` `#bd93f9` против `#87b491`, посчитать дельту по каналам и записать числом) в `docs/superpowers/tables/accent-frames/`:
```python
# внутри accent_probe.py, флаг --dump-frames КАТ
im = Image.frombytes("RGB", (w, h), b"".join(bytes(r) for r in rows))
im = im.resize((w * 4, h * 4), Image.Resampling.NEAREST)   # 4x, чтобы глаз видел чернила
im.save(out_dir / f"{slug}-{variant}-{tag}.png")
```
Expected: 12 файлов (3 пресета × 2 варианта × до/после). Дозволено добавить флаг `--dump-frames` в тот же скрипт — это единственная правка скрипта после шага 1, и она обязана быть в diff коммита.

- [ ] **Step 5: Таблица для пользователя**

`docs/superpowers/tables/2026-11-18-accent-claims.md`: 20 строк `slug | объявленная палитра | сколько цветов | ramp-вызовов | дискретные индексы | предложение (да/нет) | почему`. В колонке «почему» для 13 «ramp» — одна формулировка («палитра = структурный градиент, подмена перекрашивает весь кадр и снимает узнаваемость»), для `10-boing` — «через палитру не рисуется вообще; чтобы объявить акцент, надо убрать литералы шарика, это правка структуры, а не палитры». Отдельным абзацем — три пары кадров и измеренная дельта `v1`/`v3` по каналам.
Коммит: `docs(wallgen): таблица объявлений акцента и кадры до/после` (в коммит входит скрипт, JSON ролей и md-таблица; PNG в `docs/` **не** коммитить — добавить `docs/superpowers/tables/accent-frames/` в `.gitignore` и сказать это в теле).
**После коммита — остановка и ожидание слова пользователя на таблицу.**

---

## Задача 9: палитра как вход демосцены (после слова на таблицу)

**Files:**
- Modify: `app/wallgen_app/classic.py` — `ACCENT_ROLES`, `ink_palette()`, сигнатура и тело `render_classic()` (`:1030-1075`)
- Modify: `app/wallgen_app/service.py:147` — передать вариант палитры в `render_classic`
- Modify: `app/wallgen_app/cli.py:151` — тот же вариант для `classic`-ветки `wallgenctl generate`
- Create: `app/tests/test_palette_accent.py`

**Interfaces:**
- Consumes: утверждённые `ACCENT_ROLES` (задача 8), `palettes.get(slug) -> Variant`, `Variant.rgb(token) -> tuple[int,int,int]`, `cfg.palette`.
- Produces: `classic.render_classic(slug, seed, out_path, layout=None, scanlines=True, variant=None)`; `classic.ACCENT_ROLES: dict[str, dict[int, str]]`; `classic.ink_palette(pal, variant, slug) -> list`.

- [ ] **Step 1: RED — объявившие различаются, остальные бит-в-бит**

```python
"""§4: seed фиксирован — объявившие акцент различаются по вариантам палитры,
необъявившие совпадают побайтово."""

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import classic, palettes
from wallgen_app.classic import Geometry

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"
SEED = 7


def geo():
    import json
    from wallgen_app import wallfit
    return Geometry.from_desk(wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8"))))


def md5_of(slug, variant):
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / f"{slug}.png"
        classic.render_classic(slug, SEED, out, layout=None, scanlines=False,
                               variant=palettes.get(variant))
        return hashlib.md5(out.read_bytes()).hexdigest()


class Accent(unittest.TestCase):
    def test_declaring_presets_change_with_variant(self):
        for slug in sorted(classic.ACCENT_ROLES):
            self.assertNotEqual(md5_of(slug, "v1"), md5_of(slug, "v3"), slug)

    def test_other_presets_are_bit_identical(self):
        for slug, _t, _tech, _pal in classic.PRESETS:
            if slug in classic.ACCENT_ROLES:
                continue
            self.assertEqual(md5_of(slug, "v1"), md5_of(slug, "v3"), slug)

    def test_number_of_colors_is_never_changed(self):
        for slug, _t, _tech, pal in classic.PRESETS:
            got = classic.ink_palette(pal, palettes.get("v3"), slug)
            self.assertEqual(len(got), len(pal), slug)

    def test_title_chunk_reports_the_variant(self):
        """Метаданные обязан нести выбранный вариант, а не имя встроенного набора."""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "x.png"
            classic.render_classic("17-vu", SEED, out, scanlines=False,
                                   variant=palettes.get("v2"))
        from PIL import PngImagePlugin
        # читается через PIL: tEXt wallgen.palette
        import PIL.Image as I
        im = I.open(out)
        self.assertEqual(im.text["wallgen.palette"], "V2 · Сад")
```
Run: `python3 -m unittest discover -s app/tests -t app -k palette_accent 2>&1 | tail -20`
Expected: FAIL — `AttributeError: module 'wallgen_app.classic' has no attribute 'ACCENT_ROLES'` (первые два теста) и `TypeError: render_classic() got an unexpected keyword argument 'variant'`. В отчёт — какая строка упала первой; остальные тесты после первой ошибки не считаются снятыми.

- [ ] **Step 2: GREEN — роли, подмена, проброс варианта**

```python
ACCENT_ROLES: dict[str, dict[int, str]] = {          # из утверждённой таблицы задачи 8
    "09-glenz": {15: "accent"},
    "15-petscii": {14: "accent", 0: "bg"},
    "17-vu": {15: "accent", 8: "muted"},
    "18-palette": {3: "accent"},
    "19-zx-clash": {0: "bg"},
}


def ink_palette(pal: list, variant, slug: str) -> list:
    """Чернила объявленного пресета берутся из варианта палитры.

    Длина и порядок списка не меняются: `ramp()` интерполирует по индексу,
    поэтому перестановка или доводка размера перекрасила бы весь кадр.
    """
    roles = ACCENT_ROLES.get(slug)
    if variant is None or not roles:
        return list(pal)
    out = list(pal)
    for idx, token in roles.items():
        out[idx] = variant.rgb(token)
    return out
```
В `render_classic`: добавить параметр `variant=None`, заменить `title, tech, pal = CLASSIC_STYLES[slug]` на
```python
    title, tech, pal = CLASSIC_STYLES[slug]
    if variant is None:
        variant = palettes.get(None)
    pal = ink_palette(pal, variant, slug)
```
и заменить `info.add_text("wallgen.palette", title)` / `"palette": title` на `variant.title` — иначе метаданные врут о том, чем нарисовано (правило §6.2: `title` уходит в tEXt и в `--json`). Выбор импорта измерен, а не угадан: `palettes.py` импортирует только `json`, `dataclasses`, `pathlib` (`:8-12`), то есть цикла с `classic.py` нет, поэтому в начале `classic.py` ставится обычный `from . import palettes` — как в `service.py:13`, где адаптер уже используется через `palettes.get(...)`. Альтернатива `from .palettes import get as get_variant` отвергается: она размывает источник имени `palettes.get`, которое §4 и §6.2 цитируют по модулю.

- [ ] **Step 3: Проброс из service и cli**

`service.py:147` → `res = classic.render_classic(style, use_seed, path, layout=layout, variant=palettes.get(cfg.palette))`.
`cli.py:151` (modern-ветка уже зовёт `palettes.get(cfg.palette)`) → в classic-ветке передать тот же объект в `render_classic`. Проверить `grep -n "render_classic(" app/wallgen_app/*.py`: все вызовы, кроме теста, обязаны носить `variant=`.

- [ ] **Step 4: Прогон и живые байты**

Run: `python3 -m unittest discover -s app/tests -t app 2>&1 | grep -E "^Ran|OK|FAILED"` → PASS, `Ran 47 tests` (43 + 4).
Живьём, один и тот же seed, два варианта, на **актуальном** файле раскладки:
Флагов `--mode`/`--palette`/`--out` у `wallgenctl generate` нет (парсер `cli.py:205-210`: только `--style`, `--seed`, `--apply`, `--sheet`; режим и палитра читаются из конфига), поэтому живой прогон идёт напрямую через `render_classic`:
```bash
for v in v1 v3; do
  PYTHONPATH=app python3 -c "
from wallgen_app import classic, palettes
classic.render_classic('17-vu', 7, '/tmp/9-$v.png', scanlines=False, variant=palettes.get('$v'))"
done
md5sum /tmp/9-v1.png /tmp/9-v3.png
for v in v1 v3; do
  PYTHONPATH=app python3 -c "
from wallgen_app import classic, palettes
classic.render_classic('12-xor', 7, '/tmp/9x-$v.png', scanlines=False, variant=palettes.get('$v'))"
done
md5sum /tmp/9x-v1.png /tmp/9x-v3.png
```
Expected: первая пара — два разных md5 (строка «демосцена + палитра» из §8), вторая пара — побайтово одинаковые. Числа (четыре md5 и дельта размера в байтах) — в отчёт и в тело коммита. Проброс через `service.py:147` доказывается отдельно и без правки живого конфига: временный `Config(mode="classic", palette="v3")` в `python3 -c`, `service.generate(cfg, "17-vu", seed=7)` без `apply_after`, и md5 полученного файла обязан совпасть с `/tmp/9-v3.png`.

- [ ] **Step 5: Гейты и коммит**

Run: `bash .preflight` → `PASS`.
Коммит: `feat(wallgen): демосцена берёт акцентные чернила из выбранной палитры` + тело (5 объявленных slugs, 15 необъявленных, пара md5 с шага 4).

---

## Задача 10: 38 имён и поиск по слагу

**Files:**
- Modify: `app/wallgen_app/engine.py:986-1005` — 14 полей `title` в `STYLES`
- Modify: `app/wallgen_app/classic.py:951-972` — второй элемент кортежа `PRESETS` (20 имён)
- Modify: `app/wallgen_app/palette.json` — 4 `variants.*.title`
- Modify: `app/wallgen_app/gui.py:366` — фильтр поиска
- Create: `app/tests/test_names.py`

**Interfaces:**
- Consumes: таблица §6.1 спеки (38 строк, слага не меняются), `Item.style` (уже содержит slug — нового поля не нужно).
- Produces: `engine.STYLES[...].title`, `classic.PRESETS`, `palette.json` с русскими заголовками; поиск в библиотеке находит и «ОСАДКИ», и «rain».

- [ ] **Step 1: RED — тест-сверка ровно по таблице спеки**

```python
"""38 имён из §6.1 — проверка против таблицы, а не против кода."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import classic, engine, settings

MODERN = {
    "aurora": "СИЯНИЕ-01", "deepfield": "ПОЛЕ-07", "orbit": "ОРБИТА-12",
    "gridhorizon": "СЕТКА-04", "dune": "ГРЯДА-09", "rain": "ОСАДКИ-02",
    "marble": "ПРОЖИЛКИ-06", "mist": "СЛОЙ-03", "lattice": "РОМБ-08",
    "bokeh": "ПЯТНО-05", "ridge": "ХРЕБЕТ-10", "ripple": "ВОЛНА-11",
    "mesh": "МЕШ-13", "strata": "ПОРОДА-14",
}
CLASSIC = {
    "01-copper": "Медь", "02-raster": "Растровые полосы", "03-plasma": "Плазма",
    "04-fire": "Огонь", "05-starfield": "Звёздное поле", "06-tunnel": "Туннель",
    "07-rotozoom": "Ротозум", "08-twister": "Вихрь", "09-glenz": "Гленц",
    "10-boing": "Бойнг", "11-metaballs": "Метасферы", "12-xor": "Исключающее ИЛИ",
    "13-mandelbrot": "Мандельброт", "14-mode7": "Режим 7", "15-petscii": "PETSCII",
    "16-vectors": "Векторы", "17-vu": "Индикатор уровня",
    "18-palette": "Лестница палитры", "19-zx-clash": "Стычка на ZX",
    "20-copper-sky": "Медное небо",
}
PALETTE = {"v0": "V0 · Натив", "v1": "V1 · Мятный", "v2": "V2 · Сад", "v3": "V3 · Сумерки"}


class Modern(unittest.TestCase):
    def test_fourteen_titles(self):
        self.assertEqual({s: st.title for s, st in engine.STYLES.items()}, MODERN)

    def test_counts(self):
        """`styles_for()` в дереве нет: modern = `settings.ALL_STYLES` (`:27-41`),
        classic = `classic.CLASSIC_TITLES`, объединение = `settings.known_styles()` (`:46-50`).
        """
        self.assertEqual(len(settings.ALL_STYLES), 14)
        self.assertEqual(len(classic.CLASSIC_TITLES), 20)
        self.assertEqual(len(settings.known_styles()), 34)
        self.assertEqual(len(MODERN) + len(CLASSIC), 34)


class Classic(unittest.TestCase):
    def test_twenty_titles_and_unchanged_slugs(self):
        self.assertEqual({slug: title for slug, title, _t, _p in classic.PRESETS}, CLASSIC)
        self.assertEqual([slug for slug, _t, _tech, _p in classic.PRESETS],
                         sorted(CLASSIC, key=lambda s: int(s.split("-")[0])),
                         "числовой префикс = порядок показа, сортировка не менялась")


class PaletteFile(unittest.TestCase):
    def test_four_variant_titles(self):
        raw = json.loads((Path(__file__).resolve().parents[1] / "wallgen_app" / "palette.json")
                         .read_text(encoding="utf-8"))
        self.assertEqual({k: v["title"] for k, v in raw["variants"].items()}, PALETTE)
        self.assertEqual(raw["recommended"], "v1")
        for v in raw["variants"].values():          # происхождение и лицензия не тронуты
            self.assertIn("license", v)


class Search(unittest.TestCase):
    def test_filter_matches_both_slug_and_title(self):
        src = (Path(__file__).resolve().parents[1] / "wallgen_app" / "gui.py").read_text(
            encoding="utf-8")
        line = next(l for l in src.splitlines() if "item.path.name.lower()" in l)
        self.assertIn("item.style", line, "поиск не сравнивает запрос со слагом")
```
Run: `python3 -m unittest discover -s app/tests -t app -k names 2>&1 | tail -25`
Expected: FAIL — 4 класса падают: `{...} != MODERN` с английскими именами слева, `20 != 20` по составу у `CLASSIC`, `V0 · Native != V0 · Натив`, и `AssertionError: поиск не сравнивает запрос со слагом`. Все четыре строки падения — в отчёт (они доказывают, что тест сверяется с таблицей, а не с текущим кодом).

- [ ] **Step 2: GREEN — правки имён**

14 `title` в `engine.STYLES` по колонке «стало»; второй элемент 20 кортежей `PRESETS`; 4 `variants.*.title` в `palette.json` (регистр `V0 · …` — как в файле). `slug`, `tech`, `tag`, `source`, `license`, `recommended`, `note` — не трогать.

- [ ] **Step 3: Поиск по слагу**

`gui.py:366` сейчас:
```python
            if query and query not in item.path.name.lower() and query not in item.title.lower():
```
→
```python
            hay = f"{item.path.name} {item.title} {item.style}".lower()
            if query and query not in hay:
                continue
```
`item.style` = slug (`service.py:91-93` восстанавливает его из tEXt), поэтому «aurora» находит старый файл `rain-…` только если слаг действительно `rain` — это и есть обещанная в §6.2 цена варианта T, закрытая одной строкой.

- [ ] **Step 4: Проверка живьём + байтовый сдвиг новых рендеров**

```bash
python3 -m unittest discover -s app/tests -t app 2>&1 | grep -E "^Ran|OK"
PYTHONPATH=app python3 -c "
from wallgen_app import classic
classic.render_classic('03-plasma', 7, '/tmp/10.png', scanlines=False)
from PIL import Image; print(Image.open('/tmp/10.png').text['wallgen.palette'])"
```
Expected: PASS, `Ran 52 tests` (47 + 5; в `test_names.py` пять методов: два в `Modern`, по одному в `Classic`, `PaletteFile`, `Search`); верить фактической строке `^Ran`. `Плазма` (не `Plasma`). Отдельно записать в отчёт, что tEXt-чанк меняет байты **новых** файлов, а прежние на диске не переписываются (§10) — проверять `git grep -c "wallgen.palette" app/tests` = 0 до этой задачи (то есть ни один прежний тест на имена не опирался).
Живой GUI: открыть «Библиотеку», набрать `aurora` и `СИЯНИЕ` — оба поиска обязаны вернуть непустой поток (число карточек записать); правило «вёрстка в реальном окне» сюда не распространяется, это поведение фильтра, но проверка делается в окне, а не только grep'ом.

- [ ] **Step 5: Гейты и коммит**

Run: `bash .preflight` → `PASS` (nextest 275 не тронут — имена только в python-иерархии; `grep -rE "[а-яё][a-zA-Z]{3,}[а-яё]" app/wallgen_app` → 3 легальных попадания: `PETSCII`, `ZX`, цифры в ГОСТ-индексах — они объявлены исключениями §6.2 и их править нельзя).
Коммит: `feat(wallgen): 38 имён стилей и палитр из таблицы, поиск по слагам` + тело (34 + 4, два примера поиска, md5 файла `/tmp/10.png`).

---

## Задача 11: упаковка — одно имя, один гейт, один каталог

**Files:**
- Modify: `app/wallgen_app/gui.py:233` (подзаголовок), `:1052-1056` (About)
- Modify: `app/wallgen_app/__init__.py:1` (docstring со словом `MintRicing`)
- Modify: `app/tools/install-menu.py:28-30` (`Comment=` без «ротация»)
- Modify: `app/wallgen_app/desktop.py:198-215` (`ensure_launchers` — проверка, что цель теперь `app/`)
- Modify: `app/memory-bank/projectbrief.md:1` (заголовок)
- Move (вне git): `~/Документы/wallgen-merge` → `~/Документы/wallgen`

**Interfaces:**
- Consumes: результат задачи 1 (дерево `app/`), живые симлинки `~/.local/bin/{wallgenctl,wallgen-gui}` (на 18.11 указывают на `~/Документы/MintRicing/<файл>`, а не на `app/`).
- Produces: интерфейс и меню не содержат слова `MintRicing`; `.desktop` не обещает ротацию; один `.preflight` в корне (задача 3) остаётся единственным гейтом.

- [ ] **Step 1: Тест, что имени прежнего проекта в интерфейсе нет**

Добавить в `app/tests/test_names.py` (он уже про имена):
```python
class Branding(unittest.TestCase):
    SRC = Path(__file__).resolve().parents[1] / "wallgen_app"

    def test_no_mintricing_in_the_ui(self):
        hits = []
        for path in sorted(self.SRC.glob("*.py")):
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if "MintRicing" in line:
                    hits.append(f"{path.name}:{n}")
        self.assertEqual(hits, [])

    def test_about_version_comes_from_one_place(self):
        from wallgen_app import __version__
        src = (self.SRC / "gui.py").read_text(encoding="utf-8")
        self.assertIn("set_version(__version__)", src)
        self.assertNotIn('set_version("1.1")', src)
```
Run: `python3 -m unittest discover -s app/tests -t app -k names 2>&1 | tail -12`
Expected: FAIL — `['gui.py:233', 'gui.py:1054', '__init__.py:1'] != []` и `AssertionError` на `set_version`. Второе падение — найденный дефект: `__init__.py` говорит `1.0.0`, а диалог «О программе» — `1.1`; живое окно показывает `1.1`, `wallgenctl --version` — `1.0.0`. Лечится одним источником (`__version__`), а не подгонкой строк.

- [ ] **Step 2: Правки строк**

```python
# gui.py:233
        hb.props.subtitle = "процедурные обои · Rust-геометрия + демосцена"
# gui.py:1050-1056
        dialog.set_program_name("WallGen")
        dialog.set_version(__version__)
        dialog.set_comments(
            "Процедурные обои для Linux Mint / Cinnamon.\n"
            "Геометрия стола — один движок (Rust), стили — два: современный Python "
            "и 20 демосцена-техник. Без сети, GPU и моделей.\n"
        )
# __init__.py:1
"""WallGen: процедурные обои для Linux Mint."""
# install-menu.py DESKTOP_ENTRY
Comment=Процедурная генерация и установка обоев
Comment[ru]=Процедурная генерация и установка обоев
```
В `gui.py` добавить `from . import __version__` (или расширить существующий импорт пакета) — проверить, что модуль ещё не импортирует его иначе.

- [ ] **Step 3: Прогон установщика меню и сверка файла**

```bash
python3 app/tools/install-menu.py | tee /tmp/menu.txt
grep -c MintRicing ~/.local/share/applications/wallgen.desktop
grep -E "^(Exec|Comment)=" ~/.local/share/applications/wallgen.desktop
ls -l ~/.local/bin/wallgen-gui
```
Expected: в выводе три строки «запускатель/иконка/пункт меню»; `grep -c` = `0`; `Exec=/home/<user>/.local/bin/wallgen-gui` (не изменился — `.desktop` ссылается на `~/.local/bin`, поэтому переезд каталога его не трогает, §7); симлинк указывает внутрь нового каталога (`readlink` содержит `wallgen/`, а не `MintRicing/`). Комментировать `install-menu.py` нельзя без слова пользователя: он перезаписывает пользовательский файл в `~/.local/share/applications` — это отдельное разрешение, и его надо попросить **до** запуска шага.

- [ ] **Step 4: Переезд каталога и пересъёмка симлинков**

Только после зелёной приёмки предыдущих задач и **по слову пользователя**:
```bash
mv ~/Документы/wallgen-merge ~/Документы/wallgen
python3 ~/Документы/wallgen/app/tools/install-menu.py
readlink ~/.local/bin/wallgenctl ~/.local/bin/wallgen-gui
cd ~/Документы/wallgen && bash .preflight
```
Expected: оба `readlink` = `/home/<user>/Документы/wallgen/app/{wallgenctl,wallgen-gui}`; `.preflight` → `PASS` уже с нового места (это проверка, что пути в гейте не привязаны к каталогу). Прежние `~/Документы/MintRicing` и `~/Документы/WallPaperExtend` **не трогать** (§10).
Переименование GitHub-репо (`gh repo rename wallgen`) — вне этого шага, только по отдельному слову, с проверкой `git ls-remote` после (сухой прогон §11).

- [ ] **Step 5: Гейты и коммит**

Run: `python3 -m unittest discover -s app/tests -t app 2>&1 | grep -E "^Ran|OK"` → `Ran 54 tests` (52 + 2), OK; `bash .preflight` → `PASS`; `grep -rn MintRicing app/wallgen_app app/tools app/memory-bank | wc -l` → `0`.
Коммит: `fix(wallgen): одно имя приложения в интерфейсе, меню и метаданных` + тело (три строки правок, `0` вхождений прежнего имени, версия из одного места).

---

## Задача 12: README, журнал, память и правка спеки

**Files:**
- Modify: `README.md` (корень контейнера) — разделы «Что это», «Как запустить», «Приёмка»
- Modify: `docs/superpowers/specs/2026-11-17-wallgen-merge-design.md` — §5 (арифметика 7+1+3 и третий путь автозапуска)
- Create (вне git): `~/Документы/архив/wallfit/sdd-2026-11-17-wallgen-merge/progress.md` — журнал R190+
- Modify (вне git): `/home/<user>/.qoder/projects/.../memory/MEMORY.md` + файл проекта

**Interfaces:**
- Consumes: все измеренные числа задач 0…11.
- Produces: документ, в котором каждое число имеет источник (команда или строка вывода), и исправленная спека.

- [ ] **Step 1: Правка спеки §5 — два дефекта, найденные планом**

(а) «8 имеют виджет» перечисляет 7 имён, а «8 + 1 + 3 = 11» даёт 12 — заменить разбором на `7 + 1 + 3 = 11` (7 виджетов: `regenerate`, `keep`, `styles`, `mode`, `palette`, `comfort`, `bezels`; 1 read-only: `top_mm`; 3 вне-GUI: `version`, `wall_dir`, `generated_subdir`) и сослаться на `app/tests/test_config_fields.py` как на носителя разбора.
(б) Третий путь включить таймер — пункт меню «Автозапуск по таймеру» (`gui.py:247-249`, обработчик `:866-884`, синхронизация в `refresh_status` `:1125`) — добавить в перечень удаляемого; в §5 его не было.
Коммит: `docs(wallgen): спека исправлена по тому, что нашёл план` + тело с двумя пунктами.

- [ ] **Step 2: README**

Обязательные к переписыванию места (найдены grep'ом): строка «…и ротация по таймеру» (абзац «Что это» и шапка-бейджи), «4 палитры» (остаётся верным), «14 современных стилей» (остаётся), всё про `wallgenctl schedule` и systemd-юниты, `--pos 2944+203` (xrandr-рецепт из R178 — на 17.11 живые верха `195 / 314`, рецепт обязан использовать `wallfit probe`/`fit`, а не литерал из памяти), число стола (взять из свежего `probe --json`, а не из спеки). Добавить/переписать разделы так, чтобы каждое число имело команду-источник рядом. Готовый текст раздела «Что это» (правится по факту принятых задач только в местах, помеченных `⟨переснять⟩`; все остальные числа уже измерены в этом пакете):
```markdown
## Что это
Одно приложение WallGen: геометрию стола считает Rust-движок `wallfit`, картинки —
два python-движка: 14 современных стилей и 20 демосцена-техник. Палитра (4 варианта)
влияет и на интерфейс, и на акцентные чернила демосцены. Смена обоев — ручная команда
`wallgenctl tick`: таймера, расписания и systemd-юнитов в приложении больше нет.

| часть | чем доказано |
|---|---|
| стол ⟨переснять⟩ × ⟨переснять⟩ мм | `wallfit probe --json --monitors ~/.local/share/wallgen-app/live-layout.json` |
| styles: 14 + 20 = 34 | `PYTHONPATH=app python3 -c "from wallgen_app import settings;print(len(settings.ALL_STYLES),len(settings.known_styles()))"` |
| палитры: 4 | `python3 -c "import sys;sys.path.insert(0,'app');from wallgen_app import palettes;print(len(palettes.SLUGS))"` |
| тесты: ⟨переснять⟩ python, 275 Rust | `bash .preflight` |
| бюджет: ⟨переснять⟩ с на 14 стилей, пик RSS ⟨переснять⟩ МБ | `python3 app/wallgenctl bench` (печатает «полотно WxH, стили: N», строку на стиль и «итого …s на все стили, пик RSS … МБ») |
```

Правило приёмки README: каждая числовая строка обязана быть воспроизведена командой, которая написана в той же строке или в соседней; `grep -c "Ротация\|ротация\|по таймеру" README.md` → `0` после правки (кроме слов в разделе «Чего не делаем»). Проверка смешанных письменностей: `grep -nE "[а-яё][a-zA-Z]{3,}[а-яё]" README.md` → 0 (легальных исключений здесь нет: `PETSCII` и `ZX` в README допускаются только внутри обратных кавычек слагов, и это надо подтвердить выводом grep с цитатами).

- [ ] **Step 3: Журнал и память**

Журнал SDD вне git (`~/Документы/архив/wallfit/sdd-2026-11-17-wallgen-merge/progress.md`): записи R190+ по одной на задачу, формат — прежний (что измерено, каким числом, чем заменено прежнее). Память проекта: новый файл `project-wallgen-merge-2026-11-18.md` + строка в `MEMORY.md`; **обновить 8 упоминаний хеша `4801e0e`** (пересчитаны §11: `MEMORY.md` 2, `project-wallgen-geometry-bridge.md` 3, `project-wallfit-state.md` 1, `reference-wallgen-config-save-drops-unknown-keys.md` 1, `project-desk-rebuild-2026-11-17.md` 1) — после `git subtree add` без `--squash` хеши WallGen **не переписываются**, поэтому правка состоит не в замене хешей, а в одной фразе «коммиты WallGen перенесены как есть; `4801e0e` живёт в истории контейнера под тем же хешем» плюс ссылка на бандл из задачи 0 как доказательство. Если же какой-то из перенесённых хешей всё-таки разошёлся (`git cat-file -e 4801e0e^{commit}` после слияния) — это блокер, и память правится только после его объяснения.

- [ ] **Step 4: Чистка scratch**

Удалить только свои файлы: `/tmp/9-*.png`, `/tmp/10.png`, `/tmp/wallgen-5.*`, `/tmp/accent-*.txt`, `/tmp/menu.txt`, `/tmp/state-7.bak` (последний — если он был создан, а исходный `state.json` не менялся). Кадры `docs/superpowers/tables/accent-frames/` остаются до решения пользователя по таблице (задача 8), потом — по слову.

- [ ] **Step 5: Итоговая приёмка §8 всем пакетом**

```bash
bash .preflight                                  # unittest + nextest + clippy
python3 app/wallgenctl status --json | python3 -c "import json,sys;d=json.load(sys.stdin)['layout']['desk'];print(d['width_mm'],d['height_mm'])"
wallfit probe --json --monitors ~/.local/share/wallgen-app/live-layout.json | python3 -c "import json,sys;d=json.load(sys.stdin)['desk'];print(d['width_mm'],d['height_mm'])"
python3 app/wallgenctl --help 2>&1 | grep -Ec "schedule|migrate-legacy"
systemctl --user list-unit-files 'wallgen*' | wc -l
```
Expected: `PASS`; две строки про стол — **побайтово равные** между собой и равные `1200.4 527.0` (переснять: §8 обязан показывать число из прогона, а не из спеки); `0`; `0`. Время и RSS — штатной командой `python3 app/wallgenctl bench`: она даёт wallclock и пик RSS на стиль (`cli.py:170-196`) и строку «полотно WxH», которая заодно подтверждает, что бенч идёт на трёх панелях. В README — три числа: полотно, «итого …s», «пик RSS … МБ». `bench` перебирает только modern-`STYLES`, поэтому для classic-пресета берётся вторая мера: `/usr/bin/time -v` вокруг `render_classic('03-plasma', 7, …)`. Строка «бюджет» §8 говорит, что базовой меры для трёх панелей нет, — эти две меры её закрывают.
Коммит: `docs(wallgen): README, журнал и память под единое приложение` + тело со всеми числами шага 5.

---

## Самопроверка плана (выполнена автором до коммита)

**1. Покрытие спеки.** Шаги §9 0…8 → задачи: 0→0, 1→1, 2→2, 3→4, 4→5+6+7, 5→8+9, 6→10, 7→11, 8→12. Разделы спеки: §1→задача 0/1, §2→2/3, §3→4, §4→8/9, §5→5/6 (+пункт «проверка существования файла» §7 → задача 7), §6→10, §7→3 (гейт) + 11 (имя, каталог, симлинки) + 7 (откат), §8→контрольные числа в шагах «Приёмка» каждой задачи, §10→Global Constraints, §11→задача 0 (бандлы как доказательство хешей) и задача 11 (сухой `ls-remote`).
Не покрыто сознательно: дамп `LIVE` редактора (`tools/wallfit-desk.html`) — §7 прямо выносит его в #110; `LEGACY_NAMES` — вариант T.

**2. Скан на заглушки.** `grep -nE "TBD|TODO|заполнить|аналогично предыдущ|см\. выше|и т\.д\."` по этому файлу → 0 попаданий. Оставшиеся в тексте слова `placeholder` и `TBD` есть только в этом абзаце как цитата самого шаблона запрета. Все незакрытые числа помечены `⟨переснять⟩` и имеют рядом команду, которая их закрывает: геометрия стола, `Ran NN tests`, время/RSS, дельта вариантов палитры, число карточек поиска. Это не «дописать потом», а запрет на запись числа, которого план ещё не измерял в этом прогоне.

**2а. Дефект строк, найденный сканом по дереву WallGen.** `python3` -скан склейки кириллицы с латиницей без пробела даёт одно попадание: `wallgen_app/classic.py:5` — «растягиваетсяNearest». Правится задачей 12, шаг 2 (строка docstring → «растягивается по NEAREST»), потому что в задачах 2…11 этот файл уже меняется и лишняя строка diff там только мешает чтению.

**3. Типы и имена.** `Desk`/`PanelDesk`/`Geometry`/`ACCENT_ROLES`/`ink_palette`/`wallfit.layout()`/`wallfit.probe()` — определения: задачи 2 (адаптер), 4 (панельная геометрия `classic.Geometry.from_desk`), 9 (роли). Проверено, что `Layout.desk` заводится задачей 2 и читается задачей 3 (`render_desk`, `render`), а `wallfit.probe` не зовётся из задачи 4 напрямую — задача 4 берёт фикстуру из `app/tests/fixtures/`, поэтому порядок 2→3→4 не обязателен внутри python-геометрии, но 3 без 2 не проходит (нет адаптера).
Одно имя, которое план сначала использовал, а потом измерил: `settings.styles_for(mode)` **в дереве отсутствует** — есть `settings.ALL_STYLES` (`:27-41`, 14 modern), `classic.CLASSIC_TITLES` (20) и `settings.known_styles()` (`:46-50`, объединение 34); задача 10 переписана на них. `Item.style` существует (`service.py:42-49`) и уже содержит slug, поэтому новых полей задача 10 не вводит. Так же проверено и исправлено: у `wallgenctl generate` нет флагов `--mode/--palette/--out` (парсер `cli.py:205-210`), поэтому байтовая приёмка задач 9 и 10 идёт через `render_classic`, а бюджет задачи 12 — через штатный `wallgenctl bench` (`cli.py:170-196`).

**4. Найденные расхождения спеки, внесённые правкой задачи 12** (не мои решения, а дефекты текста спеки): §5 «8 имеют виджет» при списке из 7 имён и сумме 8+1+3=11; §5 не перечисляет пункт меню «Автозапуск по таймеру» как третий путь включить таймер.

**5. Числа, которые план обязан переснять при исполнении** (записаны в задачах как «переснять», а не как ожидаемые): геометрия живого стола (17.11: 1200,4 × 527,0 мм, верха 65/71/0; `y` канвы живёт сутки), `Ran NN tests` на каждом шаге (цепочка этого плана: 32 → 41 → 26 → 33 → 35 → 40 → 43 → 47 → 52 → 54; каждое `Expected` переснимается по фактической строке `^Ran`, а §8 требует лишь «не меньше 19»), время/RSS трёхпанельного пресета, дельта `v1`/`v3` по каналам, число карточек в поиске.

