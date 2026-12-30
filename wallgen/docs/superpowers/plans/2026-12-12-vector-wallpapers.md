# Векторные обои WallGen — план реализации

> **СНЯТ 30.12.2026.** Векторный режим удалён из приложения по слову владельца вместе с
> `wallgen_app/vector_engine.py`, `vector_render.py` и пятью файлами тестов; оболочка снова
> из двух режимов (`modern`, `classic`), `inkscape` приложению не нужен. Документ оставлен
> как история решения, шаги ниже не выполнять.

> **Для агентных исполнителей:** REQUIRED SUB-SKILL: использовать superpowers:subagent-driven-development
> (рекомендуется) или superpowers:executing-plans, выполняя план задача-задачей. Шаги с чекбоксами `- [ ]`.

**Цель:** третья ось генерации в WallGen — параметрический SVG 4024×1920 на геометрии `wallfit probe --json`,
рендер голым `inkscape --actions`, кроп по пиксельным Rect'ам панелей и три PNG с чанками
`wallgen.style` / `wallgen.seed` в библиотеке, все 30 сюжетов сразу.

**Архитектура:** `wallgen_app/vector_engine.py` держит реестр 30 сюжетов (слаг, описание, палитра,
набор примитивов) и превращает его плюс `wallfit.Desk` в SVG — источник истины
`~/.local/share/wallgen-app/vector/`. `wallgen_app/vector_render.py` гонит SVG через `/usr/bin/inkscape`,
режет холст Pillow'ом по `panel.canvas` и кладёт три PNG в `cfg.vector_path` с provenance-чанками.
`settings.MODES`, `gui.MODES`, `mode_paths`, `service.styles_for()`, `service.library()` и `gui.ORIGINS`
получают третью ветку; ось рельса не меняется.

**Стек:** Python 3.12, Pillow 13 (кроп и PNG-чанки), stdlib `unittest`, PyGObject/GTK 3.24,
Inkscape 1.2.2 (`/usr/bin/inkscape`) только как подпроцесс. **numpy в приложении запрещён** —
метрики резкости живут в приборе вне репозитория.

**Спека:** `wallgen/docs/superpowers/specs/2026-12-12-vector-wallpapers-design.md` (коммит `f93b839`).

## Глобальные ограничения

- **Гигиена.** `wallgen/tests/test_public_hygiene.py` держит `FORBIDDEN_HISTORY` (5 паттернов,
  строки 30–44) и `FORBIDDEN_TREE` (те же 5 плюс «голое имя личной папки», строки 48–52).
  В этом плане и в слепах личных путей нет: только `~/<папка>/`. Слово, которое ловит правило
  «голое имя личной папки» (строка 50), в коде берётся из `settings` (`wallgen_app/settings.py`),
  в тексте — `~/<папка>/WallGen/prompts.txt`. Проверка — задача 1 шаг 1; этот же прогон краснеет
  на текст плана, если правило нарушено.
- **Дисплей.** Тесты с GTK — под `xvfb-run -a -s "-screen 0 1280x800x24"`. Под xvfb `_guard()`
  (`wallgen_app/wallfit.py:143`) падает по построению: виртуальный дисплей отдаёт один монитор
  с именем `screen` (спека §2.3). Любой тест, зовущий живой стол, обязан ставить `self.skipTest(...)`
  при отсутствии бинаря `wallfit` (`wallfit.find_binary()`, `wallgen_app/wallfit.py:81`)
  и при `WallfitGeometry`.
- **Базовая линия (12.12, замер спеки §8):** `Ran 412 tests`, `FAILED (errors=1, skipped=4)`
  за 200,5 с; единственная ошибка — `_guard` под xvfb. План нигде не утверждает, что сюита зелёная.
  Команды: из корня `wallfit` — `python3 -m unittest discover -s wallgen/tests -t wallgen`,
  плюс корневой `.preflight` (`cargo nextest run`, `cargo clippy --all-targets -- -D warnings`,
  `python3 -m compileall -q wallgen`).
- **Счётчик сюиты — одна таблица, все шаги на неё ссылаются.** Число новых тестов посчитано
  по блокам тестов самого плана (`grep -c "    def test_"`), а не похоже на правду:

| Задача | Новых тестов | Сюита после задачи |
|---|---|---|
| базовая линия 12.12 | — | 412 |
| 2 — `settings.MODES`, `vector_path`, `mode_paths` | 5 | 417 |
| 3 — реестр 30 сюжетов и палитры | 5 | 422 |
| 4 — примитивы и `build_svg()` | 11 | **433** (замерено) |
| 5 — рендер Inkscape и кроп | 9 | **442** (замерено) |
| 6 — библиотека, `generated_path`, `generate()` | 8 | 450 |
| 7 — комбобокс режима и метка макета | 1 | 451 |
| 8 — MCP-контур (вне репозитория) | 0 | 451 |
| 9 — приёмка 90 кадров (прибор вне репозитория) | 0 | 451 |

Число задачи 4 выросло с 8 до 11 правками контролёра после ревью: round-trip
`primitive_count(build_svg(...)) >= 4` для всех 30, форма примитива на импорте и стол
иного размера. Число задачи 5 выросло с 7 до 9 правками контролёра после ревью: устаревший
холст снимается до запуска inkscape, частичные кадры и холст убираются при отказе. Строки
6–9 — предсказания, они сдвинутся на те же +2; факт каждой задачи замеряется своим прогоном,
а не берётся из этой колонки.
- **`LC_ALL=C`** перед долгими прогонами и сборками.
- **Никаких `git add -A` / `git add .`** — в рабочем дереве untracked `vibe_images/`
  (1686 файлов, 4,4 ГБ, не в `.gitignore`). Только явные пути.
- **Два рабочих каталога, и команды их не смешивают.** Прогоны тестов — из `~/Документы/wallfit/wallgen`
  (`python3 -m unittest tests.test_x` требует этот каталог как корень `sys.path`). Любая `git`-команда
  в плане написана с явным `git -C ~/Документы/wallfit` (корень репозитория, пути начинаются с `wallgen/`),
  поэтому от текущего каталога не зависит. Пути в prose даны относительно `wallgen/`.
- **Отказ вслух.** Фолбэков нет ни на одном шаге: ни librsvg, ни Pillow-рендер,
  ни «первый попавшийся пресет» (спека §1 граница 3, §5).
- **Имя выхода** векторного PNG оканчивается на `desk.png` (`sharp_check.py:59`, сэмпл `fs[:6]`
  на строке 65).
- **Две разные `MODES`, не одна.** `settings.MODES` (`wallgen_app/settings.py:61`) — кортеж строк
  `("modern", "classic")`, его проверяет валидация конфига (`settings.py:164`). `gui.MODES`
  (`wallgen_app/gui.py:35-38`) — список **пар** `(slug, подпись)`, который раскладывается
  в комбобокс `mode_combo` (`gui.py:1911` `for slug, text in MODES`) и в `dict(MODES)`
  (`gui.py:2043`, `gui.py:2645`). Третий элемент вводится в обе, но в `gui.MODES` — только парой:
  голая строка там ломает распаковку на строке 1911.
- Тексты интерфейса, докстринги и сообщения отказов — по-русски, стиль `service.py` / `wallfit.py`.
- Сеть в приложение не возвращается; MCP-сервер (спека §7) живёт отдельно, в код `wallgen_app/` не входит.

## Спорный выбор (единственный)

| Вариант | Что физически меняется | Плюсы | Минусы | Цена | Достоинства | Недостатки | Рекомендация |
|---|---|---|---|---|---|---|---|
| **A. Измерить палитры 16 сюжетов по существующим кадрам** | скрипт-замер (код задачи 3) + таблица hex в `vector_engine.py`; метод — опознанный по спеке §4: источник `gigachat minimal`, кроп по панелям, кромка `#0C0C0E` исключена, корзины шага 8, представитель `v*8+4`, фон = самая частая корзина, акценты — две самые дальние от фона при доле ≥ 0,5 % (f10/f17 — 0,05 %) | 30/30 палитр воспроизводимы прогоном; 14/14 фонов таблицы §4 совпали дословно, доли в 0,1–0,4 п.п. | нужен доступ к готовой библиотеке обоев (`~/<папка>/WallGen`) и прогон по 16 сюжетам; арифметика только в широком типе (`uint8 << 10` обнуляет красный канал) | 1 прибор (уже создан, `best_contrast.py`), 30 сюжетов замера, ~0,2 с на кадр | палитра не выдумана; ни один hex не авторское мнение | если кадра по сюжете нет — шаг встаёт (тогда B) | **да** — единственный путь, где hex не авторское мнение |
| **B. Вывести hex из слов промпта вручную** | таблица hex пишется руками по цветовым словам `prompts.txt` | не нужны кадры, 15 минут | 16 палитр — догадка; гейт «валидный hex» пройдёт, но числа из реальных кадров не совпадёт | 0 прогонов, 16 решений на вкус | быстро | скрытая ложь: реестр выглядит измеренным | нет |
| **C. Ничего не менять** | реестр остаётся на 14 измеренных сюжетах | 0 работы | 16 из 30 сюжетов не могут быть отрисованы; объём «все 30 сразу» (спека §1) не выполнен | — | — | объём спеки не закрыт | нет |

**Изменение 12.12 после предполётного замера (решение владельца «Давай А»).** Гейт
`contrast(palette[0], palette[1]) >= 3:1` из задачи 3 **снят**: на измеренных кадрах он
выполняется для 14 из 30 сюжетов, а при выборе акцента по максимуму контраста — для 15 из 30.
Порог пришёл в спеку из требования про читаемость иконок, которого в обоях 4024×1920 нет.
Читательскость первого планового цвета становится критерием 6 приёмки рендера (спека §8) —
отчёт пофайлово плюс зрительный лист 30 кадров 1:1. Тесты задачи 3 остаются структурными:
30 сюжетов, валидный hex, ≥ 2 цвета без дубликатов, заполненные `title`/`note`, пин
измеренных палитр.

**Рекомендация — A:** спека сама задаёт воспроизводимый критерий между двумя источниками палитры (§4),
и только A даёт 30/30 без авторского вкуса.

## Структура файлов

| Файл | Что делает |
|---|---|
| `wallgen_app/vector_engine.py` (создать) | реестр 30 сюжетов, набор примитивов, `build_svg()` → SVG `viewBox="0 0 4024 1920"`; отказы `SceneError`, `VectorGeometryError` |
| `wallgen_app/vector_render.py` (создать) | `render_desk()` — Inkscape CLI → холст → кроп по `panel.canvas` → три `*desk.png` с чанками; `metrics`. Два каталога: SVG-источник истины `SVG_DIR = ~/.local/share/wallgen-app/vector/`, PNG-кадры библиотеки — `cfg.vector_path` (разделены намеренно, уборка библиотеки SVG не трогает) |
| `wallgen_app/settings.py` (изменить) | `MODES` (:61) += `"vector"`; свойство `vector_path`; `mode_paths` (:115) → три пути; `generated_path` (:92-95) при `mode="vector"` → `vector_path` |
| `wallgen_app/service.py` (изменить) | `styles_for()` (:27) — третья ветка; `library()` (:129), цикл обхода папок (:148) — третья папка с `mode="vector"`; `generate()` (:208) — третья ветка и `_vector_apply_refusal`; `generate_many()` (:235) — тот же отказ до цикла |
| `wallgen_app/gui.py` (изменить) | `MODES` (:35) += пару `("vector", …)`; `ORIGINS` (:76) += `"vector": "вектор"` |
| `tools/wallfit-desk.html` (корень репозитория `wallfit`) | `libBadge()` (:1542–1546), ветка `kind` (:1544) — метка «вектор». Ветку `/ai/i` не трогаем (открытый вопрос 5 спеки) |
| `wallgen/tests/test_vector_palette.py`, `test_vector_engine.py`, `test_vector_modes.py`, `test_vector_render.py`, `test_vector_origin.py` (создать) | приёмка по таблице спеки §8 |

---

## Задача 1. Зафиксировать базу и правила прогона

**Файлы:** менять ничего; читать `wallgen/tests/test_public_hygiene.py`.
**Интерфейсы:** производит — записанную базовую линию, от неё зависят счётчики тестов всех последующих задач.

- [ ] **Шаг 1: страж приватности зелёный.**
  `cd ~/Документы/wallfit/wallgen && LC_ALL=C python3 -m unittest tests.test_public_hygiene -v`
  Ожидаем `OK` во всех пяти классах: `HistoryHygiene` (:133), `PublicHygiene` (:155),
  `GuardSeesItself` (:163), `GuardWorks` (:171), `GuardListsSplit` (:203). Если краснеет на тексте
  этого плана — ищем hit его же выводом (`файл:строка: что`) и заменяем на `~/<папка>/`.
- [ ] **Шаг 2: базовая линия сюиты.**
  `LC_ALL=C xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest discover -s wallgen/tests -t wallgen`
  Ожидаем `Ran 412 tests`, `FAILED (errors=1, skipped=4)`, время 180–230 с, единственная ошибка —
  тест, зовущий `_guard()` под xvfb. Записать дословно в `memory-bank/progress.md`.
- [ ] **Шаг 3: форма `MODES` в GUI — замер, не догадка.**
  `sed -n '35,38p' wallgen_app/gui.py && grep -n 'MODES' wallgen_app/gui.py`
  Ожидаем дословно (замерено 12.12):
  ```python
  MODES = [
      ("modern", "Modern — спокойные градиенты"),
      ("classic", "Classic — демосцена"),
  ]
  ```
  и четыре использования: `:1911` `for slug, text in MODES` (распаковка пары — значит третий
  элемент обязан быть парой), `:2043` и `:2645` `dict(MODES)` (значит подпись — вторая строка пары),
  `:35` объявление. Записать в `memory-bank/progress.md` строкой `gui MODES: список пар (slug, подпись)`.
  Эта строка — вход задачи 7.
- [ ] **Шаг 4: коммит.**
  ```bash
  git -C ~/Документы/wallfit add wallgen/docs/superpowers/plans/2026-12-12-vector-wallpapers.md wallgen/memory-bank/progress.md
  git commit -m "docs(vector): план реализации, базовая линия сюиты 12.12"
  ```

**Числовой критерий приёмки:** `Ran 412 tests` и `errors=1` воспроизведены; форма `gui.MODES`
зафиксирована в `progress.md` дословным текстом объявления.

---

## Задача 2. `settings.MODES`, `vector_path`, трёхкомпонентный `mode_paths`

**Файлы:**
- Изменить: `wallgen_app/settings.py:61` (`MODES`), `wallgen_app/settings.py:114-117` (`mode_paths`),
  рядом с `sliced_path` (:105-112) — новое свойство.
- Создать тест: `wallgen/tests/test_vector_modes.py`.

**Интерфейсы:**
- Потребляет: `settings.MODES`, `settings.Config`.
- Производит: `settings.MODES == ("modern", "classic", "vector")`;
  `Config.vector_path -> Path` (`wall_path / "vector"`);
  `Config.mode_paths -> tuple[Path, Path, Path]`;
  `service._generated_files(cfg)` теперь обходит три папки (меняется в задаче 6, сигнатура та же).

- [ ] **Шаг 1: падающий тест.** `wallgen/tests/test_vector_modes.py`:

```python
"""Третья ось генерации: режим vector, его папка и mode_paths из трёх путей."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import settings


class Modes(unittest.TestCase):
    def test_modes_has_a_third_axis(self):
        self.assertEqual(settings.MODES[:2], ("modern", "classic"))
        self.assertIn("vector", settings.MODES)
        self.assertEqual(len(settings.MODES), 3)

    def test_vector_passes_config_validation(self):
        cfg = settings.Config()
        cfg.mode = "vector"
        self.assertIn(cfg.mode, settings.MODES)

    def test_mode_paths_are_three_folders(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-test")
        paths = cfg.mode_paths
        self.assertEqual(len(paths), 3)
        self.assertEqual(paths[-1], cfg.vector_path)
        self.assertEqual(cfg.vector_path, cfg.wall_path / "vector")

    def test_vector_folder_is_not_sliced(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-test")
        self.assertNotIn(cfg.sliced_path, cfg.mode_paths)

    def test_generated_files_iterates_three_paths(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-test")
        for folder in cfg.mode_paths:          # service.py:343 итерирует
            self.assertIsInstance(folder, Path)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Шаг 2: показать падение.** `LC_ALL=C python3 -m unittest tests.test_vector_modes -v`
  Ожидаем `FAILED (failures=3)` — и это не «4 падения», а именно так:
  `test_modes_has_a_third_axis` и `test_vector_passes_config_validation` падают на
  `'vector' not in ('modern', 'classic')`, а `test_mode_paths_are_three_folders` — на
  `assertEqual(len(paths), 3)` против `2`. Ещё два теста зелёные уже до правки:
  `test_vector_folder_is_not_sliced` обращается только к `cfg.sliced_path` и `cfg.mode_paths`,
  а `test_generated_files_iterates_three_paths` — к существующему `mode_paths` (:114-117),
  который итерируется, просто отдаёт два пути.
  **Категории `errors` здесь быть не должно.** Первая редакция этого шага обещала
  `FAILED (failures=3, errors=1)` и приписывала `AttributeError: 'Config' object has no
  attribute 'vector_path'` тесту `test_vector_folder_is_not_sliced` — неверно дважды:
  этот тест к `vector_path` не обращается вовсе, а единственный тест, который к нему
  обращается (`test_mode_paths_are_three_folders`), раньше падает на проверке длины
  `assertEqual(len(paths), 3)` и до обращения за атрибутом не доходит. Предсказание
  исправлено 12.12 по фактическому прогону задачи 2 (коммит `c99d2ac`).
- [ ] **Шаг 3: правка.**
  `settings.py:61` → `MODES = ("modern", "classic", "vector")`
  После `sliced_path` (:112):
```python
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
```
- [ ] **Шаг 4: прогон.** `LC_ALL=C python3 -m unittest tests.test_vector_modes -v` → `Ran 5 tests … OK`.
  Затем `LC_ALL=C xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest discover -s wallgen/tests -t wallgen`
  → `Ran 417 tests`, `errors=1` (та же xvfb-ошибка), новых падений нет.
- [ ] **Шаг 5: коммит.**
```bash
git -C ~/Документы/wallfit add wallgen/wallgen_app/settings.py wallgen/tests/test_vector_modes.py
git commit -m "feat(vector): режим vector, cfg.vector_path и mode_paths из трёх путей"
```

**Числовой критерий:** `len(cfg.mode_paths) == 3`; сюита 412 → 417 тестов, `errors=1`.

---

## Задача 3. Реестр 30 сюжетов и палитры

**Файлы:**
- Создать: `wallgen_app/vector_engine.py` (только таблица и валидация, без рендера).
- Создать тест: `wallgen/tests/test_vector_palette.py`.
- Замер (вне репозитория): `~/.cache/wallgen-evidence/svg-probe/measure_palettes.py`.

**Интерфейсы:**
- Потребляет: `~/<папка>/WallGen/prompts.txt`, кадры готовой библиотеки.
- Производит: `vector_engine.SCENES: dict[str, Scene]`;
  `Scene = frozen dataclass(slug, title, note, palette: tuple[str, ...], ops: tuple)`;
  `vector_engine.SceneError(RuntimeError)`;
  `vector_engine.CANVAS_W`, `vector_engine.CANVAS_H`.

- [ ] **Шаг 1: падающий тест.** `wallgen/tests/test_vector_palette.py`:

```python
"""Реестр 30 сюжетов: слаг, палитра в hex, у каждого есть фон и хотя бы один акцент.

Контрастного гейта здесь нет намеренно (спека §4, решение владельца 12.12 «Давай А»):
на измеренных кадрах >= 3:1 выполняется для 14 из 30 сюжетов, поэтому читательскость
первого планового цвета становится отчётом в приёмке рендера (задача 9), а не тестом
таблицы hex. Скрипт приёмки задачи 9 считает яркости сам, своей функцией.
"""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import vector_engine

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
SLUGS = [f"f{i:02d}" for i in range(1, 31)]


class Registry(unittest.TestCase):
    def test_thirty_scenes_and_no_gaps(self):
        self.assertEqual(sorted(vector_engine.SCENES), sorted(SLUGS))
        self.assertEqual(len(vector_engine.SCENES), 30)

    def test_every_color_is_a_hex(self):
        for slug, sc in vector_engine.SCENES.items():
            for hx in sc.palette:
                self.assertRegex(hx, HEX, f"{slug}: {hx}")

    def test_every_scene_has_a_background_and_an_accent(self):
        for slug, sc in vector_engine.SCENES.items():
            self.assertGreaterEqual(len(sc.palette), 2, f"{slug}: палитра из {len(sc.palette)} цветов")
            self.assertEqual(len(set(sc.palette)), len(sc.palette), f"{slug}: дубликат цвета")

    def test_title_and_note_are_filled(self):
        # источник — prompts.txt, раздел `== gigachat minimal ==` (Ruling 8 в ledger):
        # title из заголовка `fNN name`, note из base-промпта левой панели
        for slug, sc in vector_engine.SCENES.items():
            self.assertTrue(sc.title.strip(), f"{slug}: пустой title")
            self.assertTrue(sc.note.strip(), f"{slug}: пустой note")
            self.assertIn(slug, sc.title, f"{slug}: title не содержит слаг")

    def test_measured_palettes_are_untouched(self):
        # 4 сюжета, где hex снят прогоном 12.12 и воспроизведён дословно (спека §4)
        self.assertEqual(vector_engine.SCENES["f12"].palette[:2], ("#FCF4DC", "#ECBC5C"))
        self.assertEqual(vector_engine.SCENES["f22"].palette[:2], ("#FCF4E4", "#E4C49C"))
        self.assertEqual(vector_engine.SCENES["f30"].palette[:2], ("#040C24", "#041C3C"))
        self.assertEqual(vector_engine.SCENES["f07"].palette[:2], ("#FCECD4", "#042C64"))


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Шаг 2: показать падение.** `LC_ALL=C python3 -m unittest tests.test_vector_palette -v`
  Ожидаем `ModuleNotFoundError: No module named 'wallgen_app.vector_engine'`.
- [ ] **Шаг 3: замер палитр 16 сюжетов.** Шаг **обязателен**, а не «если нужно»: файл
  `~/.cache/wallgen-evidence/svg-probe/palettes.log`, на который ссылается шаг 4, на 12.12
  отсутствовал (лог лежал в `/tmp` и умирал вместе с ним — поэтому постоянный путь в каталоге
  прибора). Прибор уже создан и проверен контролёром —
  `~/.cache/wallgen-evidence/svg-probe/best_contrast.py` (вне git, numpy
  разрешён: он во внешнем приборе, в `wallgen_app` numpy запрещён). Метод спеки §4 **опознан и
  воспроизведён**: 14/14 фонов таблицы совпали дословно, доли в 0,1–0,4 п.п.

  Что обязательно в методе (иначе таблица §4 не воспроизводится — дефекты 3-А/3-В/3-Ж в ledger):
  - источник — **только** папка `gigachat minimal`, не сводка шести генераторов;
  - кроп по трём панельным Rect'ам `(0,214,1024,1494)`, `(1024,329,2944,1409)`, `(2944,0,4024,1920)`;
  - пиксели цвета кромки `#0C0C0E` исключены из выборки (у `imagegen minimal` внутри панелей лежат
    тёмные полосы кромки — 325 120 px, 4,21 %; они маскируют дефицит контраста);
  - корзины **шага 8** (32 на канал), представитель корзин = среднее `v*8+4`. Плановая формула
    `BINS=8; STEP=32; hexof=v*32+16` даёт сетку 16/48/…/240, а hex спеки лежат на сетке ≡4 (mod 8) —
    она таблицу не воспроизводит ни при каком кропе;
  - фон — самая частая корзина; акценты — **две самые дальние от фона** корзины с долей ≥ порога
    (0,5 %, у f10 и f17 — 0,05 %). Порядок в таблице §4 — по убыванию доли, набор — по дистанции;
  - арифметика только в широком типе: `uint8 << 10` переполняется по модулю 256 в ноль, и красный
    канал молча заглушается во всех корзинах (дефект 3-Б — первая редакция дала ложное «30/30 OK»).

  Прогон и сырой лог:
```bash
LC_ALL=C python3 ~/.cache/wallgen-evidence/svg-probe/best_contrast.py 2>&1 | tee ~/.cache/wallgen-evidence/svg-probe/palettes.log
```

- [ ] **Шаг 4: перенести таблицу в реестр.** В `wallgen_app/vector_engine.py`:

```python
"""Реестр 30 векторных сюжетов (спека §4): слаг, фраза, палитра, набор примитивов.

Сюжеты и палитры — дословно из готовой библиотеки обоев; hex для 14 сюжетов снят
прогоном 12.12 (спека §4), для остальных 16 — тем же замером по их кадрам.
"""
from __future__ import annotations

from dataclasses import dataclass

CANVAS_W, CANVAS_H = 4024, 1920


class SceneError(RuntimeError):
    """Сюжет или его примитивы не годятся: отказ вслух, фолбэка нет (спека §5)."""


class VectorGeometryError(RuntimeError):
    """Геометрия стола не получена: SVG не строится вовсе."""


@dataclass(frozen=True)
class Scene:
    slug: str
    title: str
    note: str
    palette: tuple[str, ...]
    ops: tuple = ()
```

и далее по одному блоку на сюжет: палитра — из `~/.cache/wallgen-evidence/svg-probe/palettes.log`,
для 14 сюжетов таблицы §4 — дословно оттуда же (тест `test_measured_palettes_are_untouched`
держит f07/f12/f22/f30).
`title` — имя из заголовка `fNN name` в `prompts.txt`, раздел `== gigachat minimal ==`;
`note` — первая описательная строка base-промпта левой панели того же блока (Ruling 8 в ledger).

- [ ] **Шаг 5: прогон.** `LC_ALL=C python3 -m unittest tests.test_vector_palette -v` → `Ran 5 tests … OK`.
  Если по какому-то сюжете в библиотеке нет кадров — тест `test_thirty_scenes_and_no_gaps` остаётся
  красным: это остановка, а не «взять первый попавшийся».
- [ ] **Шаг 6: коммит.**
```bash
git -C ~/Документы/wallfit add wallgen/wallgen_app/vector_engine.py wallgen/tests/test_vector_palette.py
git commit -m "feat(vector): реестр 30 сюжетов с палитрами, замеренными по кадрам"
```

**Числовой критерий:** `len(SCENES) == 30`; 30/30 палитр из валидных hex; у каждого сюжета ≥ 2
цвета без дубликатов; у каждого заполнены `title` и `note`; 5 тестов зелёные.
Контраст первого планового цвета **в этот критерий не входит** (решение владельца 12.12,
спека §4): он печатается в отчёте задачи 9 пофайлово. Ожидаемый факт на измеренных кадрах —
≥ 3:1 для 14 из 30 сюжетов, и это не провал задачи 3.

---

## Задача 4. Примитивы и `build_svg()`

**Файлы:**
- Изменить: `wallgen_app/vector_engine.py` (после таблицы).
- Создать тест: `wallgen/tests/test_vector_engine.py`.

**Интерфейсы:**
- Потребляет: `SCENES` (задача 3), `wallfit.Desk` (`wallgen_app/wallfit.py:66`, поля `canvas_w/h`,
  `panels[].canvas`), `wallfit.PanelDesk` (`:56`, поля `name`, `mm_rect`, `canvas`, `px_per_mm`,
  `bezel_mm`, `top_mm`).
- Produces:
  - `vector_engine.build_svg(slug: str, desk: wallfit.Desk) -> str`
  - `vector_engine.primitive_count(svg_text: str) -> int`
  - `vector_engine.PANEL_GUIDES: dict[str, tuple[str, ...]]` — какие элементы «входят с края»
    (контракт спеки §3, отдаётся агенту через MCP)
  - Отказы: `SceneError` на неизвестный слаг и на долю примитива вне −1…2 (`_frac`);
    `VectorGeometryError`, если число панелей `!= 3` или любой Rect панели выходит за холст.

Формат примитива — кортеж; координаты в долях холста, толщины в пикселях:
`("bg",) · ("disc", cx, cy, r, k) · ("ring", cx, cy, r, w, k) · ("band", y0, y1, k) ·
("hline", y, w, k) · ("poly", [(x,y)…], k) · ("line", [(x,y)…], w, k) ·
("dots", step, r, k, n_acc, k2)`; `k` — индекс в `Scene.palette` (0 = фон).

- [ ] **Шаг 1: падающий тест.** `wallgen/tests/test_vector_engine.py`:

```python
"""SVG из пресета и геометрии: 30 сюжетов, валидный viewBox, координаты в холсте,
отказы на неизвестный слаг, стол не из трёх панелей, Rect вне холста и долю вне холста."""

import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import vector_engine, wallfit


class Desk3:
    """Геометрия стенда без бинаря: три панели, как в замере 12.12 (спека §2.3)."""
    canvas_w, canvas_h = 4024, 1920
    width_mm, height_mm, left_mm, top_mm = 1203.0, 530.0, 0.0, 0.0
    panels = (
        wallfit.PanelDesk("DP-5", (20.0, 66.0, 270.0, 340.0), (0, 214, 1024, 1280),
                          (3.8, 3.8), 20.0, None),
        wallfit.PanelDesk("DP-2", (315.0, 72.0, 598.0, 336.0), (1024, 329, 1920, 1080),
                          (3.2, 3.2), 20.0, None),
        wallfit.PanelDesk("HDMI-0", (923.0, 0.0, 300.0, 530.0), (2944, 0, 1080, 1920),
                          (3.6, 3.6), 20.0, None),
    )


def numbers(el):
    out = []
    for key in ("x", "y", "cx", "cy", "r", "width", "height", "x1", "y1", "x2", "y2"):
        val = el.get(key)
        if val:
            out.append(float(val))
    for attr in ("points", "d"):
        val = el.get(attr)
        if val:
            out += [float(t) for t in val.replace(",", " ").split()]
    return out


class Svg(unittest.TestCase):
    def test_all_thirty_scenes_render_valid_svg(self):
        for slug in sorted(vector_engine.SCENES):
            text = vector_engine.build_svg(slug, Desk3())
            root = ET.fromstring(text)
            self.assertEqual(root.get("viewBox"), "0 0 4024 1920", slug)
            self.assertEqual((root.get("width"), root.get("height")), ("4024", "1920"), slug)
            self.assertGreater(len(list(root.iter())), 3, slug)

    def test_coordinates_stay_inside_the_canvas(self):
        for slug in sorted(vector_engine.SCENES):
            root = ET.fromstring(vector_engine.build_svg(slug, Desk3()))
            for el in root.iter():
                for n in numbers(el):
                    self.assertLessEqual(abs(n), 20000.0, f"{slug}: {n}")

    def test_only_palette_colors_are_used(self):
        for slug, sc in vector_engine.SCENES.items():
            allowed = {c.lower() for c in sc.palette}
            text = vector_engine.build_svg(slug, Desk3()).lower()
            for tok in {t for t in text.replace('"', " ").split() if t.startswith("#")}:
                self.assertIn(tok, allowed, f"{slug}: цвет {tok} вне палитры")

    def test_unknown_slug_is_refused_by_name(self):
        with self.assertRaises(vector_engine.SceneError) as cm:
            vector_engine.build_svg("f99 nowhere", Desk3())
        self.assertIn("f99 nowhere", str(cm.exception))

    def test_geometry_that_is_not_three_panels_is_refused(self):
        class Desk2:
            canvas_w, canvas_h = 4024, 1920
            panels = Desk3.panels[:2]
        with self.assertRaises(vector_engine.VectorGeometryError):
            vector_engine.build_svg("f01", Desk2())

    def test_panel_rect_outside_the_canvas_is_refused(self):
        # y + h = 214 + 1900 = 2114 > 1920: кроп вернул бы чёрные поля
        bad = wallfit.PanelDesk("DP-5", (20.0, 66.0, 270.0, 340.0),
                                (0, 214, 1024, 1900), (3.8, 3.8), 20.0, None)

        class DeskBad:
            canvas_w, canvas_h = 4024, 1920
            panels = (bad,) + Desk3.panels[1:]

        with self.assertRaises(vector_engine.VectorGeometryError) as cm:
            vector_engine.build_svg("f01", DeskBad())
        self.assertIn("чёрные поля", str(cm.exception))

    def test_fraction_outside_the_canvas_is_refused(self):
        bad = vector_engine.Scene("f99", "щуп", "доля вне холста",
                                  ("#FFFFFF", "#000000"),
                                  (("bg",), ("disc", 5.0, 0.5, 0.1, 1)))
        with mock.patch.dict(vector_engine.SCENES, {"f99": bad}):
            with self.assertRaises(vector_engine.SceneError) as cm:
                vector_engine.build_svg("f99", Desk3())
        self.assertIn("вне долей холста", str(cm.exception))


class LiveDesk(unittest.TestCase):
    def test_geometry_from_the_live_binary_or_skip(self):
        try:
            wallfit.find_binary()
            desk = wallfit.probe()
        except Exception as exc:            # xvfb: _guard падает по построению (спека §2.3)
            self.skipTest(f"живой стол недоступен: {exc}")
        text = vector_engine.build_svg("f01", desk)
        self.assertIn('viewBox="0 0 4024 1920"', text)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Шаг 2: показать падение.** `LC_ALL=C python3 -m unittest tests.test_vector_engine -v`
  Ожидаем `FAILED (errors=8)`: все восемь тестов зовут `build_svg`, которого в модуле ещё нет,
  первый текст — `AttributeError: module 'wallgen_app.vector_engine' has no attribute 'build_svg'`.
  `LiveDesk` даёт тот же `AttributeError`, а не `skipTest`: его `try` закрывает только
  `find_binary()` и `probe()`.
- [ ] **Шаг 3: реализация примитивов** (в `vector_engine.py`, конец файла):

```python
def _check(desk) -> None:
    """Стол обязан быть из трёх панелей, и каждая — внутри холста.

    Проверяются границы, а не сумма площадей: сумма ловит только избыток и молча
    пропускает выход Rect'а за холст, при котором кроп вернул бы чёрные поля.
    """
    if len(desk.panels) != 3:
        raise VectorGeometryError(
            f"векторный холст рассчитан на три панели, получено {len(desk.panels)}")
    for p in desk.panels:
        x, y, w, h = p.canvas
        if x < 0 or y < 0 or x + w > desk.canvas_w or y + h > desk.canvas_h:
            raise VectorGeometryError(
                f"прямоугольник панели {p.name} {(x, y, w, h)} выходит за холст "
                f"{desk.canvas_w}×{desk.canvas_h}: кроп вернул бы чёрные поля, "
                "геометрия разошлась с тем, на чём рисовался SVG")


def _frac(v: float, what: str) -> float:
    if not -1.0 <= v <= 2.0:
        raise SceneError(f"координата {what}={v} вне долей холста (-1…2): "
                         "пресет написан неверно, кадр не рисуем")
    return v


def _x(f): return round(_frac(f, "x") * CANVAS_W, 2)
def _y(f): return round(_frac(f, "y") * CANVAS_H, 2)
def _r(f): return round(_frac(f, "r") * CANVAS_H, 2)


def _emit(op, pal):
    kind = op[0]
    if kind == "bg":
        return f'<rect x="0" y="0" width="{CANVAS_W}" height="{CANVAS_H}" fill="{pal[0]}"/>'
    if kind == "disc":
        _, cx, cy, r, k = op
        return f'<circle cx="{_x(cx)}" cy="{_y(cy)}" r="{_r(r)}" fill="{pal[k]}"/>'
    if kind == "ring":
        _, cx, cy, r, w, k = op
        return (f'<circle cx="{_x(cx)}" cy="{_y(cy)}" r="{_r(r)}" fill="none" '
                f'stroke="{pal[k]}" stroke-width="{w}"/>')
    if kind == "band":
        _, y0, y1, k = op
        return (f'<rect x="0" y="{_y(y0)}" width="{CANVAS_W}" '
                f'height="{_y(y1) - _y(y0)}" fill="{pal[k]}"/>')
    if kind == "hline":
        _, y, w, k = op
        return (f'<rect x="0" y="{_y(y) - w // 2}" width="{CANVAS_W}" '
                f'height="{w}" fill="{pal[k]}"/>')
    if kind == "poly":
        _, pts, k = op
        d = " ".join(f"{_x(px)},{_y(py)}" for px, py in pts)
        return f'<polygon points="{d}" fill="{pal[k]}"/>'
    if kind == "line":
        _, pts, w, k = op
        d = " ".join(f"{_x(px)},{_y(py)}" for px, py in pts)
        return (f'<polyline points="{d}" fill="none" stroke="{pal[k]}" '
                f'stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>')
    if kind == "dots":
        _, step, r, k, n_acc, k2 = op
        out = []
        cols, rows = max(2, int(CANVAS_W / step)), max(2, int(CANVAS_H / step))
        for iy in range(rows):
            for ix in range(cols):
                accent = n_acc > 0 and (ix * 7 + iy * 13) % (cols * rows) < n_acc
                out.append(f'<circle cx="{_x((ix + 0.5) / cols)}" cy="{_y((iy + 0.5) / rows)}" '
                           f'r="{_r(r)}" fill="{pal[k2 if accent else k]}"/>')
        return "".join(out)
    raise SceneError(f"примитив {op!r} не предусмотрен реестром")


def build_svg(slug: str, desk) -> str:
    """SVG-источник истины: один холст 4024×1920, палитра сюжета, примитивы пресета.

    Фолбэка нет: неизвестный слаг и стол не из трёх панелей — отказ вслух (спека §5).
    """
    scene = SCENES.get(slug)
    if scene is None:
        raise SceneError(f"сюжет {slug!r} не найден в реестре из 30 (доступны f01…f30)")
    _check(desk)
    body = "".join(_emit(op, scene.palette) for op in scene.ops)
    count = body.count("<")
    if count < 4:
        raise SceneError(f"сюжет {slug!r} не содержит примитивов — пустой кадр не рисуем")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_W}" height="{CANVAS_H}" '
            f'viewBox="0 0 {CANVAS_W} {CANVAS_H}" data-wallgen-style="{slug}" '
            f'data-primitives="{count}">{body}</svg>')


def primitive_count(svg_text: str) -> int:
    head = svg_text.split(">", 1)[0]
    return int(head.split('data-primitives="')[1].split('"')[0])
```

Таблица `SCENES` дополняется полем `ops` для всех 30 сюжетов; формат — те же восемь примитивов,
координаты в долях 0…1. Опорные строки (остальные 26 добавляются в том же формате, каждый сюжет
2–5 примитивов, ни одного цвета вне `palette`):

**Откуда берётся содержимое остальных 26, а не «придумается».** Два источника, оба читаются
исполнителем перед правкой: палитра — строка сюжета в `~/.cache/wallgen-evidence/svg-probe/palettes.log`
(вывод шага 3 задачи 3),
что изображено — строка сюжета `fNN` в `~/<папка>/WallGen/prompts.txt`. `ops` описывает именно
то, что названо в промпте (диск, полосы, кольца, волны, точки, многоугольник), а не «чтобы было
4 примитива». Выдуманный сюжет под чужой слаг — тот же дефект, что выдуманная палитра (спека §4).

```python
SCENES = {
    # Палитры здесь — дословно из закоммиченного реестра задачи 3 (проверено тестом
    # `test_measured_palettes_are_untouched`). `title`/`note` в этом блоке — иллюстрация
    # формата; в реестре они другие (слаг + английское имя, base-промпт левой панели)
    # и не меняются: задача 4 добавляет только `ops=`.
    "f01": Scene("f01", "Диск солнца на рассвете", "диск над линией горизонта",
                 ("#BCA48C", "#FCE4BC", "#FCDCBC"),
                 (("bg",), ("band", 0.55, 1.0, 2), ("hline", 0.55, 4, 2),
                  ("disc", 0.50, 0.38, 0.18, 1),
                  ("poly", [(0.0, 0.55), (0.18, 0.47), (0.30, 0.55)], 2))),
    "f07": Scene("f07", "Двухтонный круг", "плакат баухаус",
                 ("#FCECD4", "#042C64", "#042C6C"),
                 (("bg",),
                  ("poly", [(0.0, 0.0), (0.3, 0.0), (0.3, 1.0), (0.0, 1.0)], 1),
                  ("poly", [(0.7, 0.0), (1.0, 0.0), (1.0, 1.0), (0.7, 1.0)], 2),
                  ("disc", 0.48, 0.45, 0.28, 1))),
    "f30": Scene("f30", "Орбитальные кольца", "кольца вокруг точки-планеты",
                 ("#040C24", "#041C3C", "#04143C"),
                 (("bg",), ("ring", 0.50, 0.50, 0.12, 2, 1), ("ring", 0.50, 0.50, 0.22, 2, 1),
                  ("ring", 0.50, 0.50, 0.34, 2, 1), ("disc", 0.50, 0.50, 0.02, 1))),
    # f02…f06, f08…f29 — по одному блоку в том же формате, палитра из задачи 3
}
```

- [ ] **Шаг 4: прогон.** `LC_ALL=C python3 -m unittest tests.test_vector_engine -v` → `Ran 8 tests`,
  из них `1 skipped` под xvfb (живой стол), `OK` на живом столе.
- [ ] **Шаг 5: коммит.**
```bash
git -C ~/Документы/wallfit add wallgen/wallgen_app/vector_engine.py wallgen/tests/test_vector_engine.py
git commit -m "feat(vector): примитивы и build_svg для 30 сюжетов"
```

**Числовой критерий:** 30/30 сюжетов дают SVG с `viewBox="0 0 4024 1920"`; `primitive_count() >= 4`
для каждого; 0 цветов вне палитры в тексте SVG; 8 тестов, 0 падений на живом столе.

---

## Задача 5. Рендер Inkscape и кроп по панелям

**Файлы:**
- Создать: `wallgen_app/vector_render.py`.
- Создать тест: `wallgen/tests/test_vector_render.py`.

**Интерфейсы:**
- Потребляет: `vector_engine.build_svg`, `wallfit.Desk.panels[].canvas`, Pillow.
- Produces:
  - `vector_render.InkscapeMissing(RuntimeError)`, `vector_render.RenderRefused(RuntimeError)`
  - `vector_render.find_inkscape() -> Path`
  - `vector_render.SVG_DIR: Path` — каталог источника истины (`~/.local/share/wallgen-app/vector/`)
  - `vector_render.crop_panels(canvas: Path, desk, out_dir: Path, pnginfo=None,
    stem: str | None = None) -> tuple[Path, ...]`
  - `vector_render.render_desk(slug: str, desk, out_dir: Path, seed: int = 0,
    style: str | None = None, svg_dir: Path | None = None) -> dict` с ключами `svg: Path`,
    `panels: tuple[Path, ...]`, `metrics: dict` (`export_s`, `svg_bytes`, `primitives`)

**Чего в `metrics` намеренно нет.** Спека §5 (строки 258-259) перечисляет в `metrics` пять чисел,
и два из них — «ширина фронта края» и «доля пикселей вне палитры» — в приложении не считаются:
они требуют numpy, а numpy в приложении запрещён (спека §1 граница 5). Долю пикселей вне палитры
мерит внешний прибор — колонка `offpal%` в `sharp_all30.py`, задача 9 шаг 4, по палитре
`vector_engine.SCENES[slug].palette`; порог — спека §8, строка 346. Ширину фронта края не мерит
ни прибор, ни обходчик: определения фронта края нет ни у `sharp_check.py`, ни у `sharp_all30.py`,
поэтому в задаче 9 она не заявлена — см. открытый вопрос 7 (порог ≤ 2 px — спека §8, строка 345).

- [ ] **Шаг 1: падающий тест.** `wallgen/tests/test_vector_render.py`:

```python
"""Рендер и кроп: размер выхода, детерминизм md5, имя *desk.png, чанки provenance."""

import hashlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import vector_render
from tests.test_vector_engine import Desk3


class Refusal(unittest.TestCase):
    """Отказ вслух проверяется без самого Inkscape: подменяется только поиск бинаря."""

    def test_missing_inkscape_is_refused_by_name(self):
        with mock.patch.object(vector_render.shutil, "which", return_value=None):
            with self.assertRaises(vector_render.InkscapeMissing) as cm:
                vector_render.find_inkscape()
        self.assertIn("apt install inkscape", str(cm.exception))
        self.assertIn("librsvg", str(cm.exception))


@unittest.skipUnless(Path("/usr/bin/inkscape").exists(), "нет /usr/bin/inkscape")
class Render(unittest.TestCase):
    def setUp(self):
        # Временный каталог, а не `.tmp-render` внутри репозитория: иначе в
        # `git status` висит неотслеживаемый каталог с 90 кадрами.
        self.tmp = Path(tempfile.mkdtemp(prefix="wallgen-vector-"))
        self.svg = self.tmp / "svg"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def md5(self, path):
        return hashlib.md5(path.read_bytes()).hexdigest()[:12]

    def render(self, slug="f07", seed=1):
        return vector_render.render_desk(slug, Desk3(), self.tmp, seed=seed,
                                         svg_dir=self.svg)

    def test_two_runs_give_one_md5(self):
        first = {p: self.md5(p) for p in self.render()["panels"]}
        self.assertEqual(first, {p: self.md5(p) for p in self.render()["panels"]})

    def test_names_end_with_desk_png(self):
        res = self.render()
        self.assertEqual(len(res["panels"]), 3)
        for p in res["panels"]:
            self.assertTrue(p.name.endswith("desk.png"), p.name)
            self.assertTrue(p.name.startswith("f07-"), p.name)

    def test_sizes_equal_the_panel_rects(self):
        for p, panel in zip(self.render()["panels"], Desk3.panels):
            with Image.open(p) as im:
                self.assertEqual(im.size, (panel.canvas[2], panel.canvas[3]))

    def test_chunks_are_present(self):
        res = self.render(seed=7)
        with Image.open(res["panels"][1]) as im:
            self.assertEqual(im.info.get("wallgen.style"), "f07")
            self.assertEqual(str(im.info.get("wallgen.seed")), "7")

    def test_svg_lands_in_the_source_of_truth_dir(self):
        res = self.render()
        self.assertEqual(res["svg"], self.svg / "f07.svg")
        self.assertTrue(res["svg"].is_file())

    def test_crop_refuses_a_canvas_of_the_wrong_size(self):
        # Холст не 4024x1920 — значит Rect'ы панелей относятся к другой геометрии
        bad = self.tmp / "bad_canvas.png"
        Image.new("RGB", (100, 50), "#FCECD4").save(bad)
        with self.assertRaises(vector_render.RenderRefused) as cm:
            vector_render.crop_panels(bad, Desk3(), self.tmp / "out")
        self.assertIn("кроп по панелям", str(cm.exception))
        self.assertEqual(list((self.tmp / "out").glob("*.png")), [])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Шаг 2: показать падение.** `LC_ALL=C python3 -m unittest tests.test_vector_render -v`
  Ожидаем `ModuleNotFoundError: No module named 'wallgen_app.vector_render'`.
- [ ] **Шаг 3: сверить argv Inkscape по факту, а не по памяти.**
  `LC_ALL=C /usr/bin/inkscape --version` → ожидаем `Inkscape 1.2.2`. Затем пробный рендер фикстуры
  **в замеренной форме спеки §2.1** — всё внутри `--actions`, без legacy-флагов:
  ```bash
  cd ~/Документы/wallfit/wallgen && LC_ALL=C python3 -c "
  from wallgen_app import vector_engine
  from tests.test_vector_engine import Desk3
  open('/tmp/probe.svg','w').write(vector_engine.build_svg('f07', Desk3()))"
  LC_ALL=C time inkscape --actions="select-all;export-type:png;export-filename:/tmp/probe.png;export-do" \
      /tmp/probe.svg
  python3 -c "from PIL import Image; print(Image.open('/tmp/probe.png').size)"
  ```
  Ожидаем: `real 0m0.7s` (±0,3; медиана замеренного 0,69 с) и `(4024, 1920)`.
  **Legacy-флаги `--export-type/--export-width/--export-height` с `--actions` не смешивать:**
  в Inkscape 1.2 это устаревший путь, размер берётся из действия и из самого документа,
  а `build_svg` сам пишет `width="4024" height="1920"`. Смешанная форма опасна тем, что тест
  на размер проходит *случайно* и маскирует расхождение. Если замеренная форма не принята —
  печатать отказ шага и остановиться: флаги не угадываются.
- [ ] **Шаг 4: реализация.** `wallgen_app/vector_render.py`:

```python
"""Рендер векторного холста: голый CLI Inkscape, затем кроп Pillow по Rect'ам панелей.

Фолбэков нет ни на одном шаге (спека §1 граница 3, развилка №8): нет бинаря,
rc != 0 или геометрия разошлась — отказ вслух, PNG «на авось» не пишется.
"""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from PIL import Image, PngImagePlugin

from . import vector_engine

CANVAS = (vector_engine.CANVAS_W, vector_engine.CANVAS_H)

# Источник истины SVG — каталог данных приложения (спека §1, развилка №6). Это НЕ
# `cfg.vector_path`: там живут PNG-кадры библиотеки. Два каталога разделены намеренно,
# уборка библиотеки SVG не удаляет (спека §6).
SVG_DIR = Path("~/.local/share/wallgen-app/vector").expanduser()


class InkscapeMissing(RuntimeError):
    pass


class RenderRefused(RuntimeError):
    pass


def find_inkscape() -> Path:
    which = shutil.which("inkscape")
    if not which:
        raise InkscapeMissing(
            "inkscape не найден в PATH: рендер векторных обоев невозможен, "
            "фолбэка на librsvg или Pillow нет. Пакет: apt install inkscape")
    return Path(which)


def render_canvas(svg: Path, out: Path) -> float:
    t0 = time.time()
    proc = subprocess.run(
        [str(find_inkscape()),
         f"--actions=select-all;export-type:png;export-filename:{out};export-do",
         str(svg)],
        capture_output=True, text=True)
    if proc.returncode != 0:
        raise RenderRefused(f"inkscape, rc {proc.returncode}: {(proc.stderr or '').strip()}\n"
                            f"источник: {svg}")
    if not out.is_file():
        raise RenderRefused(f"inkscape отработал (rc 0), но файл не создан: {out}")
    return time.time() - t0


def crop_panels(canvas: Path, desk, out_dir: Path, pnginfo=None,
                stem: str | None = None) -> tuple[Path, ...]:
    """Кроп холста по пиксельным Rect'ам панелей. Размер не сошёлся — отказ, не «обрезать что есть».

    `stem` задаёт имя кадра `<slug>-<панель>_desk.png`; без него берётся имя холста,
    а промежуточный холст называется `<slug>_canvas.png`, поэтому суффикс `_canvas`
    в именах кадров был бы мусором.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    base = stem or canvas.stem
    with Image.open(canvas) as im:
        if im.size != CANVAS:
            raise RenderRefused(f"холст {im.size} != {CANVAS}: кроп по панелям "
                                "не имеет смысла, геометрия изменилась между рендером и кропом")
        out = []
        for panel in desk.panels:
            x, y, w, h = panel.canvas
            path = out_dir / f"{base}-{panel.name}_desk.png"
            im.crop((x, y, x + w, y + h)).save(path, "PNG", pnginfo=pnginfo)
            out.append(path)
        return tuple(out)


def render_desk(slug: str, desk, out_dir: Path, seed: int = 0, style: str | None = None,
                svg_dir: Path | None = None) -> dict:
    scene = vector_engine.SCENES.get(slug)
    if scene is None:
        raise vector_engine.SceneError(f"сюжет {slug!r} не найден в реестре из 30")
    out_dir.mkdir(parents=True, exist_ok=True)
    src_dir = svg_dir or SVG_DIR
    src_dir.mkdir(parents=True, exist_ok=True)
    svg = src_dir / f"{slug}.svg"
    svg.write_text(vector_engine.build_svg(slug, desk), encoding="utf-8")
    canvas = out_dir / f"{slug}_canvas.png"
    export_s = render_canvas(svg, canvas)
    meta = PngImagePlugin.PngInfo()
    meta.add_text("wallgen.style", style or slug)
    meta.add_text("wallgen.seed", str(seed))
    panels = crop_panels(canvas, desk, out_dir, pnginfo=meta, stem=slug)
    canvas.unlink(missing_ok=True)
    # Промежуточный холст удалён, поэтому в контракте его пути нет: возвращаются
    # только источник истины и кадры панелей.
    return {"svg": svg, "panels": panels,
            "metrics": {"export_s": round(export_s, 3),
                        "svg_bytes": svg.stat().st_size,
                        "primitives": vector_engine.primitive_count(svg.read_text())}}
```

Тесты задача 5 обязаны передавать `svg_dir=self.tmp`, иначе прогон тронет настоящий каталог
данных приложения `~/.local/share/wallgen-app/vector/`.

- [ ] **Шаг 5: прогон.** `LC_ALL=C python3 -m unittest tests.test_vector_render -v` → `Ran 7 tests … OK`
  (1 в `Refusal` без Inkscape + 6 в `Render`), время 5–10 с: 6 экспортов (тест md5 рендерит
  дважды) по ~0,7–1,1 с и 5 кропов по 3 панели, 0,14–0,22 с на каждый.
- [ ] **Шаг 6: коммит.**
```bash
git -C ~/Документы/wallfit add wallgen/wallgen_app/vector_render.py wallgen/tests/test_vector_render.py
git commit -m "feat(vector): рендер Inkscape, кроп по панелям, чанки wallgen.style/seed"
```

**Числовой критерий:** выход ровно `(4024, 1920)` на холсте и `(1024,1280) / (1920,1080) / (1080,1920)`
на панелях; md5 двух прогонов совпадает (12 символов); 3/3 имени оканчиваются на `desk.png`;
чанки `wallgen.style == "f07"`, `wallgen.seed == "7"`; экспорт ≤ 1,5 с.

---

## Задача 6. Библиотека: третья папка и метка происхождения

**Файлы:**
- Изменить: `wallgen_app/settings.py:92-95` (`generated_path`).
- Изменить: `wallgen_app/service.py:27-33` (`styles_for`), `wallgen_app/service.py:129` (`library`)
  и цикл обхода папок внутри него `:148-170`, `wallgen_app/service.py:208-232` (`generate`),
  `wallgen_app/service.py:235-262` (`generate_many`).
- Создать тест: `wallgen/tests/test_vector_origin.py`.

**Интерфейсы:**
- Потребляет: `cfg.vector_path` (задача 2), `vector_engine.SCENES` (задача 3),
  `vector_render.render_desk` (задача 5), `service._png_meta` (:66), `service._generated_files` (:340),
  `engine.Layout.desk` (`engine.py:190-195` — `render_desk` нужен `wallfit.Desk`, а не `Layout`).
- Produces:
  - `service.styles_for("vector") -> dict[slug, (title, note)]`, 30 записей;
  - `service.library()` отдаёт `Item(..., mode="vector", style=<slug>)`;
  - `service._generated_files(cfg)` видит векторные файлы;
  - `gui.ORIGINS["vector"] == "вектор"`;
  - `Config.generated_path` при `mode="vector"` равен `cfg.vector_path` (иначе `generate()`
    писал бы векторные кадры в папку modern-движка);
  - `service.generate(cfg, style, seed=…, apply_after=False, layout=…)` при `mode="vector"`
    возвращает dict с ключами `path: str` (первый кадр панелей — контракт `cli.cmd_generate:33`
    и `gui.py:2092` требует один путь), `style: str`, `seed: int`, `elapsed: float`,
    `size: int` (байты трёх кадров), `metrics: {"mean": float, "p95": float}`,
    `panels: list[str]`, `svg: str`;
  - `service._vector_apply_refusal(cfg, apply_after) -> None` — отказ **до первого экспорта**.

**Почему `metrics` обязан содержать `mean` и `p95`.** Оба потребителя читают их безусловно:
`cli.py:33` — `res['metrics']['mean']` и `res['metrics']['p95']` в f-строке, `gui.py:2094` —
`m['mean']` после проверки `if m`. Dict метрик из задачи 5 (`export_s`, `svg_bytes`, `primitives`)
этих ключей не имеет, поэтому векторная ветка считает свои две метрики по гистограмме яркости
(`_vector_lum`, ниже) и не выдаёт метрики рендера наружу: они остаются в `render_desk`
для приёмки задачи 9.

- [ ] **Шаг 1: падающий тест.** `wallgen/tests/test_vector_origin.py`:

```python
"""Метка vector: styles_for, library с mode='vector', уборка видит векторную папку,
generate() в векторном режиме пишет три кадра и отказывается применять их."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import engine, gui, service, settings, vector_render
from tests.test_vector_engine import Desk3


class Origin(unittest.TestCase):
    def test_origin_label_exists(self):
        self.assertEqual(gui.ORIGINS["vector"], "вектор")

    def test_styles_for_vector_lists_thirty_scenes(self):
        styles = service.styles_for("vector")
        self.assertEqual(len(styles), 30)
        self.assertIn("f01", styles)

    def test_library_finds_vector_items(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-lib")
        folder = cfg.vector_path
        folder.mkdir(parents=True, exist_ok=True)
        meta = PngImagePlugin.PngInfo()
        meta.add_text("wallgen.style", "f07")
        meta.add_text("wallgen.seed", "3")
        Image.new("RGB", (64, 32), "#FCECD4").save(folder / "f07-DP-2_desk.png", pnginfo=meta)
        items = [i for i in service.library(cfg) if i.mode == "vector"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].style, "f07")

    def test_file_without_chunk_is_not_ours(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-lib2")
        cfg.vector_path.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (8, 8), "#FFFFFF").save(cfg.vector_path / "chuzhoy_desk.png")
        self.assertEqual(service._generated_files(cfg), [])

    def test_generated_path_follows_the_mode(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-lib3")
        self.assertEqual(cfg.mode, "modern")
        self.assertEqual(cfg.generated_path, cfg.modern_path)
        cfg.mode = "classic"
        self.assertEqual(cfg.generated_path, cfg.classic_path)
        cfg.mode = "vector"
        self.assertEqual(cfg.generated_path, cfg.vector_path)


# Геометрия стенда без бинаря: `render_desk` нужен `wallfit.Desk`, а `generate`
# получает `Layout`, у которого стол лежит в поле `desk` (engine.py:194).
LAYOUT3 = engine.Layout(width=4024, height=1920, monitors=(), desk=Desk3())


class Generate(unittest.TestCase):
    def test_generate_in_vector_mode_refuses_to_apply(self):
        # отказ обязан быть ДО первого экспорта: `generate_many` зовёт `generate`
        # в цикле, и отказ на последнем кадре означал бы 29 отрендеренных впустую
        cfg = settings.Config(wall_dir=tempfile.mkdtemp(prefix="wallgen-vector-gen-"))
        cfg.mode = "vector"
        with self.assertRaises(ValueError) as cm:
            service.generate(cfg, "f07", seed=7, apply_after=True, layout=LAYOUT3)
        self.assertIn("picture-uri", str(cm.exception))
        self.assertEqual(list(cfg.vector_path.glob("*.png")), [])

    def test_generate_many_refuses_apply_before_any_render(self):
        tmp = Path(tempfile.mkdtemp(prefix="wallgen-vector-many-"))
        cfg = settings.Config(wall_dir=str(tmp))
        cfg.mode = "vector"
        # Без проверки текста этот тест зелёный и до правки: `generate` бросает
        # `ValueError("неизвестный стиль: f07")`, а `assertRaises(ValueError)` его принимает.
        with self.assertRaises(ValueError) as cm:
            service.generate_many(cfg, ["f01", "f07"], count=2, apply_after=True,
                                  layout=LAYOUT3)
        self.assertIn("picture-uri", str(cm.exception))
        self.assertEqual(list(cfg.vector_path.glob("*.png")), [])
        self.assertEqual(list(cfg.modern_path.glob("*.png")), [])

    @unittest.skipUnless(shutil.which("inkscape"), "нет inkscape")
    def test_generate_in_vector_mode_writes_three_frames(self):
        tmp = Path(tempfile.mkdtemp(prefix="wallgen-vector-render-"))
        cfg = settings.Config(wall_dir=str(tmp))
        cfg.mode = "vector"
        # SVG уходит в каталог данных приложения; в тесте он подменён, иначе прогон
        # тронет настоящий `~/.local/share/wallgen-app/vector/`
        with mock.patch.object(vector_render, "SVG_DIR", tmp / "svg"):
            res = service.generate(cfg, "f07", seed=7, layout=LAYOUT3)
        self.assertEqual(sorted(Path(p).name for p in res["panels"]),
                         ["f07-DP-2_desk.png", "f07-DP-5_desk.png", "f07-HDMI-0_desk.png"])
        self.assertTrue((tmp / "svg" / "f07.svg").is_file())
        style, seed = service._png_meta(Path(res["panels"][0]))
        self.assertEqual((style, seed), ("f07", "7"))
        self.assertEqual(res["seed"], 7)
        self.assertEqual(res["style"], "f07")
        self.assertGreater(res["size"], 0)
        self.assertGreaterEqual(res["elapsed"], 0.0)
        self.assertIn("mean", res["metrics"])
        self.assertIn("p95", res["metrics"])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Шаг 2: показать падение.**
  `LC_ALL=C xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest tests.test_vector_origin -v`
  Ожидаем `Ran 8 tests`, `FAILED (failures=5, errors=2)` при установленном Inkscape
  (`FAILED (failures=5, errors=1, skipped=1)` без него), и именно так по каждому:
  - `test_origin_label_exists` — `error`, `KeyError: 'vector'` (`gui.ORIGINS` ещё двухкомпонентный);
  - `test_styles_for_vector_lists_thirty_scenes` — `failure`, `30 != len(styles_for("vector"))`,
    потому что ветка `vector` в `styles_for` ещё нет и отдаются modern-стили;
  - `test_library_finds_vector_items` — `failure`, `1 != 0`: цикл обхода (`service.py:148`) знает
    только modern и classic;
  - `test_generated_path_follows_the_mode` — `failure`: `generated_path` (:92-95) для любого
    режима кроме classic отдаёт `modern_path`;
  - `test_generate_in_vector_mode_refuses_to_apply` и
    `test_generate_many_refuses_apply_before_any_render` — `failure` по тексту сообщения:
    `generate()` падает раньше, на `ValueError("неизвестный стиль: f07")` из ветки `else`
    (:224-226), и `assertRaises(ValueError)` это приняло бы, если не проверять текст;
  - `test_generate_in_vector_mode_writes_three_frames` — `error`, тот же
    `ValueError: неизвестный стиль: f07`;
  - `test_file_without_chunk_is_not_ours` — **уже зелёный**: `mode_paths` из задачи 2 включает
    `vector_path`, а файл без чанка `wallgen.style` отбрасывается на `service.py:349`.
- [ ] **Шаг 3: правки.** `service.py:27`:
```python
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
```
`service.py:148` — расширить кортеж обхода третьей папкой и добавить ветку заголовка:
```python
    for mode, folder in (("modern", cfg.modern_path), ("classic", cfg.classic_path),
                         ("vector", cfg.vector_path)):
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.png")):
            st = path.stat()
            taken.add(str(path.resolve()))
            style, seed = _png_meta(path)
            if mode == "vector":
                title = _vector_title(style, path.stem)
            elif style in STYLES:
                title = STYLES[style].title
            else:
                title = classic.CLASSIC_TITLES.get(style or "", path.stem)
```
с помощником рядом (`service.py`):
```python
def _vector_title(style, fallback: str) -> str:
    """Название векторного кадра из реестра; слаг не найден — имя файла, не отказ."""
    from .vector_engine import SCENES
    scene = SCENES.get(style or "")
    return scene.title if scene else fallback
```
`gui.py:76`:
```python
ORIGINS = {"sliced": "нарезка", "modern": "wallgen", "classic": "wallgen",
           "legacy": "wallgen", "vector": "вектор"}
```
`settings.py:92-95` — `generated_path` знает про третью ось:
```python
    @property
    def generated_path(self) -> Path:
        """Куда пишет `generate()`. Для vector это ровно `vector_path`: иначе кадры
        легли бы в папку modern-движка, а библиотека и уборка смотрят в `vector_path`.
        """
        sub = {"classic": "classic", "vector": "vector"}.get(self.mode, self.generated_subdir)
        return self.wall_path / sub
```
`service.py:208` — два помощника и третья ветка `generate()`:
```python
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
    """Средняя яркость и p95 по кадрам — те же две метрики, что печатает `cli.py:33`.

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
```
Тело `generate()` (`service.py:215-226`) — отказ первой строкой, затем ветка vector:
```python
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
        ...  # без изменений, строки 224-232
```
Первая строка тела `generate_many` (перед `service.py:245`, сразу после docstring `:244`) —
тот же отказ, иначе пакет отрендерится целиком и упадёт на последнем кадре:
```python
    _vector_apply_refusal(cfg, apply_after)
```
- [ ] **Шаг 4: прогон.**
  `LC_ALL=C xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest tests.test_vector_origin -v`
  → `Ran 8 tests … OK` (без Inkscape — `1 skipped`); затем вся сюита →
  `Ran 450 tests`, `errors=1`, `skipped` = базовые 4 плюс по одному на каждый тест, зависящий
  от живого стола или Inkscape (после задачи 4 замерено `skipped=5`: добавился `LiveDesk`).
- [ ] **Шаг 5: коммит.**
```bash
git -C ~/Документы/wallfit add wallgen/wallgen_app/settings.py wallgen/wallgen_app/service.py \
    wallgen/wallgen_app/gui.py wallgen/tests/test_vector_origin.py
git commit -m "feat(vector): библиотека, третья ось generated_path и метка происхождения кадров"
```

**Числовой критерий:** `len(styles_for("vector")) == 30`; `library()` отдаёт 1 элемент с
`mode="vector"`; `_generated_files()` на файл без чанка даёт `[]`;
`generated_path` при `mode="vector"` равен `vector_path`; `generate()` в векторном режиме
отказывается применять фон до первого экспорта; 8 тестов зелёные; сюита 442 → 450 теста
(442 — замер после задачи 5).

---

## Задача 7. Комбобокс режима и метка в макете

**Файлы:**
- Изменить: `wallgen_app/gui.py:35-38` (`MODES` — список пар, форма замерена в задаче 1 шаг 3).
- Изменить: `tools/wallfit-desk.html` в корне репозитория `wallfit` — `libBadge()` строки 1542–1546,
  ветка `kind` строка 1544.
- Тест: расширить `wallgen/tests/test_vector_origin.py` (не создавать заново).

**Интерфейсы:** потребляет форму `gui.MODES` из задачи 1 шаг 3; производит: при `cfg.mode == "vector"`
комбобокс `mode_combo` показывает векторный режим, `_rebuild_style_combo()` (:1987) берёт
`service.styles_for(self.cfg.mode)` и сам подхватывает 30 векторных сюжетов, макет показывает метку «вектор».

- [ ] **Шаг 1: добавить падающий тест** (в `test_vector_origin.py`, класс `Origin`):
```python
    def test_gui_modes_offers_the_vector_axis(self):
        slugs = [slug for slug, _ in gui.MODES]
        self.assertEqual(slugs, ["modern", "classic", "vector"])
        for _, label in gui.MODES:
            self.assertTrue(label.strip(), f"пустая подпись режима {slugs}")
```
- [ ] **Шаг 2: показать падение.**
  `LC_ALL=C xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest tests.test_vector_origin -v`
  Ожидаем `AssertionError: Lists differ` на `['modern', 'classic']` против трёх.
- [ ] **Шаг 3: правка `gui.py:35-38`** — третий элемент обязательно парой, иначе
  `gui.py:1911` (`for slug, text in MODES`) падает на распаковке, а `gui.py:2043` / `:2645`
  (`dict(MODES)`) — на длине элемента:
```python
MODES = [
    ("modern", "Modern — спокойные градиенты"),
    ("classic", "Classic — демосцена"),
    ("vector", "Vector — векторные обои 4024×1920"),
]
```
  `_rebuild_style_combo()` (:1987-1995) правки не требует: он уже берёт
  `service.styles_for(self.cfg.mode)` (:1990), а векторная ветка появилась в задаче 6.
- [ ] **Шаг 4: метка в макете.** В `tools/wallfit-desk.html` в ветке `kind` (строка 1544) добавить
  случай `"vector" → "вектор"` до существующей ветки `/ai/i`. Ветку `/ai/i` не трогать: это
  открытый вопрос 5 спеки, слово владельца.
- [ ] **Шаг 5: гейты рельса целы.**
```bash
LC_ALL=C xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest \
    tests.test_modes tests.test_owner_edits_2911c tests.test_owner_edits_2811b -v
```
  Ожидаем `OK` без правок в этих трёх файлах: `tests/test_modes.py:21` (`MODES = ("wallfit","wallgen")`
  — имена страниц, не режимы генерации), `tests/test_modes.py:106` (`len(labels) == len(MODES) + 1`),
  `tests/test_owner_edits_2911c.py:87` (`table = js_body(src, "const MODE_BTN")` — таблица режимов
  макета обязана остаться одной), `tests/test_owner_edits_2811b.py:136`
  (`len(re.findall(r'class="libBadge"', body)) == 4`) — ветка `"vector"` в `libBadge()` добавляет
  новый случай switch, но не новый элемент `#libGrid`, поэтому счётчик бэйджей не меняется. Если
  `2811b` покраснел — правка ушла в разметку макета, а не в `libBadge()`.
- [ ] **Шаг 6: коммит.**
```bash
git -C ~/Документы/wallfit add wallgen/wallgen_app/gui.py wallgen/tests/test_vector_origin.py
git -C ~/Документы/wallfit add tools/wallfit-desk.html
git commit -m "feat(vector): комбобокс режима и метка 'вектор' в libBadge макета"
```

**Числовой критерий:** `tests.test_modes` + `tests.test_owner_edits_2911c` — `OK`, 0 правок в этих
файлах; `[slug for slug, _ in gui.MODES] == ["modern", "classic", "vector"]`.

---

## Задача 8. MCP-контур вне приложения (спека §7)

**Файлы:** менять ничего в репозитории; создать `~/.local/bin/inkscape-mcp`,
venv `~/.local/share/wallgen-app/mcp-venv`, правка `~/.config/inkscape_mcp/config.yaml`.
**Интерфейсы:** потребляет каталог источника истины `~/.local/share/wallgen-app/vector/`;
производит для агента 8 инструментов и `allowed_directories` на этот каталог.

- [ ] **Шаг 1: venv без sudo.**
```bash
LC_ALL=C uv venv --python /usr/bin/python3 --system-site-packages ~/.local/share/wallgen-app/mcp-venv
LC_ALL=C ~/.local/share/wallgen-app/mcp-venv/bin/python -c "import gi; print(gi.__version__)"
LC_ALL=C uv pip install --python ~/.local/share/wallgen-app/mcp-venv/bin/python --no-deps inkscape-mcp inkex
LC_ALL=C uv pip install --python ~/.local/share/wallgen-app/mcp-venv/bin/python \
    fastmcp mcp lxml pillow scour pydantic jeepney loguru pyyaml prefab-ui \
    pyparsing tinycss2 cssselect numpy packaging pyserial
```
  Ожидаем `3.48.2` (системный `gi`) и объём каталога ≈ 166 МБ (`du -sh`).
  Если `uvx` — не использовать: замер 12.12 показал падение на `girepository-2.0`.
- [ ] **Шаг 2: обёртка.** `~/.local/bin/inkscape-mcp`:
```bash
#!/bin/sh
export FASTMCP_CHECK_FOR_UPDATES=off
exec "$HOME/.local/share/wallgen-app/mcp-venv/bin/python" -m inkscape_mcp "$@"
```
  `chmod +x`. Ожидаем `initialize` ≈ 1,2 с (замер: 3,1 с без флага) и 0 обращений к `pypi.org`.
- [ ] **Шаг 3: `allowed_directories`.** В `~/.config/inkscape_mcp/config.yaml` раскомментировать ключ
  и указать `~/.local/share/wallgen-app/vector/`. Проверка: `diagnostics` → `all_passed: true`,
  бинарь `/usr/bin/inkscape`.
- [ ] **Шаг 4: побайтовая эквивалентность CLI и MCP.** Отрендерить один SVG обоими путями и сверить
  `md5sum` обеих PNG между собой (замер спеки §2.2 дал совпадение на фикстуре `6a4b33324146`;
  на другой фикстуре сверяем MCP с CLI, а не с числом спеки).
- [ ] **Шаг 5: коммит не требуется** — контур вне репозитория. Записать в `memory-bank/progress.md`
  фактические объёмы и тайминги; при необходимости коммитить только этот файл явным путём.

**Числовой критерий:** `diagnostics.all_passed == true`; 8 инструментов; `initialize` ≤ 2,0 с;
venv ≤ 200 МБ; md5 CLI == md5 MCP.

---

## Задача 9. Приёмка «sharp & clean» на все 30 сюжетов

**Файлы:** менять ничего в приложении; создать `~/.cache/wallgen-evidence/svg-probe/render_all30.py`
и `~/.cache/wallgen-evidence/svg-probe/sharp_all30.py`.
**Интерфейсы:** потребляет `service.generate` (задача 6 — контракт её `Produces`: ключи
`elapsed`, `size`, `metrics.mean`, `metrics.p95`, `panels`, `svg`; это dict `generate()`, а не
`metrics` из `vector_render.render_desk`, где лежат `export_s`/`svg_bytes`/`primitives`),
`service.layout_for(cfg)` (существует до плана, `service.py:36-38`, возвращает `engine.Layout`
с полем `desk`), геометрию живого стола (`wallfit.Desk`), палитры `vector_engine.SCENES`
(задача 3) и функции прибора `sharp_check.py` — только `lap_var` и `sharp_frac` (в репозитории
его нет); производит 90 кадров `*desk.png` в `cfg.vector_path` и отчёт
`~/.cache/wallgen-evidence/svg-probe/report-30.txt` с колонками чистоты палитры `offpx`/`offpal%`
и читательскости акцента `acc` (отчёт, не гейт — решение владельца 12.12, спека §8 критерий 6).

**Почему рендер — отдельный шаг.** Задачи 1–7 рендерят по одному сюжету в тестовый каталог,
поэтому 90 кадров, которые требует приёмка, на диске не появляется: без шага 2 обходчик
останавливается на `assert len(frames) == 90`. Пакетный рендер идёт через `service.generate`,
то есть меряет тот же путь, что и кнопка в GUI, а не отдельный скрипт рядом с приложением.

- [ ] **Шаг 1: узнать настоящий API прибора и его ловушку импорта.**
  `grep -n "^def \|^PANELS\|^ROOT\|fs\[:6\]\|__main__" ~/.cache/wallgen-evidence/svg-probe/sharp_check.py`
  Ожидаем имена `lap_var` (:20), `sharp_frac(a, thr=18.0)` (:31), `rows(path)` (:36),
  `PANELS` (:17), `ROOT` (:15) и `fs[:6]` (:65). **Ловушка, замеренная 12.12:** в файле нет
  `if __name__ == "__main__"` — обход каталога на строках 53+ исполняется при импорте. Поэтому
  `import sharp_check` из обходчика запустит полный базовый прогон по `ROOT`
  (`~/<папка>/WallGen`) прежде, чем вернёт функции. Шаг 4 этот обход исключает.
  **Вторая ловушка того же замера:** `rows(path)` режет из входа полные Rect'ы холста, а кадры
  задачи 5 — уже вырезанные панели, поэтому `rows` в шаге 4 не зовётся (иначе PIL доливает чёрный
  за краями кадра и метрики считаются по чёрному полю). Берутся только `lap_var` и `sharp_frac`.
- [ ] **Шаг 2: пакетный рендер всех 30 сюжетов — 90 кадров.**
  `~/.cache/wallgen-evidence/svg-probe/render_all30.py`:
```python
"""90 векторных кадров: 30 сюжетов x 3 панели через тот же service.generate, что и кнопка GUI.

Запуск — на живом столе, не под xvfb: `wallfit probe` под виртуальным дисплеем
возвращает один монитор и `_guard()` падает (спека §2.3). Окно 08:00–17:30 YEKT.
"""
import os
import sys
import time
from pathlib import Path

APP = Path(os.path.expanduser("~/Документы/wallfit/wallgen"))
sys.path.insert(0, str(APP))

from wallgen_app import service, settings, vector_engine

cfg = settings.load_config()
cfg.mode = "vector"            # только в памяти: конфиг на диске не переписываем
layout = service.layout_for(cfg)
if layout.desk is None:
    raise SystemExit("нет геометрии стола: wallfit probe не вернул Desk")
print(f"холст {layout.width}x{layout.height}, панелей {len(layout.desk.panels)}")
for p in layout.desk.panels:
    print(f"  {p.name}: Rect {tuple(p.canvas)}")

t0 = time.time()
for i, slug in enumerate(sorted(vector_engine.SCENES), 1):
    res = service.generate(cfg, slug, seed=i, layout=layout)
    print(f"{i:2d}/30 {slug} {res['elapsed']:5.2f} c  {res['size'] // 1024:6d} KiB  "
          f"средняя {res['metrics']['mean']:6.1f}  p95 {res['metrics']['p95']:6.1f}",
          flush=True)

frames = list(cfg.vector_path.glob("*desk.png"))
print(f"итого {time.time() - t0:.1f} c, кадров {len(frames)} (ожидаем 90)")
assert len(frames) == 90, f"кадров {len(frames)}, ожидалось 90"
```
  Прогон:
  `cd ~/Документы/wallfit/wallgen && LC_ALL=C python3 ~/.cache/wallgen-evidence/svg-probe/render_all30.py`
  Ожидаем `итого … c, кадров 90 (ожидаем 90)` и 30 строк по ~0,7–1,1 с экспорта
  (замер 12.12: `file/convert` 4024×1920 = 1,08–1,10 с) — порядок минуты.
  `service.generate_many` для пакета **не годится**: `MAX_BATCH = 20` (`service.py:24`)
  обрезает 30 сюжетов до 20 молча.
  **Отдельная проверка — геометрия.** Три напечатанных Rect'а обязаны совпасть с `PANELS` из шага 1
  (замер xrandr 11.12: `(0, 214, 1024, 1494)`, `(1024, 329, 2944, 1409)`, `(2944, 0, 4024, 1920)`).
  При расхождении шаг 4 **не запускать**: кадры режутся по одной геометрии, а базовая линия
  (`lap_var` 139.7/346.0/110.3) замерена по другой, и числа будут несравнимы. Шаг 4 ловит только
  расхождение размера, не смещения, поэтому сверка здесь — ручная и обязательная.
- [ ] **Шаг 3: кадрами владеет библиотека, а не этот шаг.** Проверка, что 90 кадров видны
  приложению и что уборка их не боится:
  `cd ~/Документы/wallfit/wallgen && LC_ALL=C python3 -c "from wallgen_app import service, settings; cfg = settings.load_config(); items = [i for i in service.library(cfg) if i.mode == 'vector']; print(len(items), items[0].title, items[0].path.name); print('уборка видит', len(service._generated_files(cfg)))"`
  Ожидаем `90` в первой строке и `90` (плюс modern/classic-кадры, если они есть) во второй.
- [ ] **Шаг 4: мерить готовый кадр, а не кропить его заново.** `sharp_all30.py` читает исходник
  прибора и исполняет только объявления функций и константы — так обход каталога не выполняется.
  **Ловушка, из-за которой прибор нельзя звать как есть:** `rows(path)` (прибор `:36-49`) режет из
  входного файла полные Rect'ы холста `PANELS` и переводит кадр в `"L"`. Кадры задачи 5 — уже
  вырезанные панели (`crop_panels` пишет `<slug>-<панель>_desk.png` размером ровно с Rect панели),
  поэтому `rows(f)` на них кропит **пустоту**: PIL при координатах за краем доливает чёрный, и
  `lap_var`/`sharp_frac` считаются по чёрному полю, а не по обоям. Значит `rows` не зовётся вовсе —
  берутся из `ns` только `lap_var` (:20) и `sharp_frac` (:31), а панель определяется по размеру
  кадра. Сверху добавляются две колонки чистоты палитры — `offpx` (целое число) и `offpal%`:
  чистоту палитры в приборе нет, а порог «0 пикселей вне палитры» (спека §8, строка 346) без них
  нечем измерить. Процент сам по себе не годится в гейт: замер 12.12 на кадре 1920×1080 — 4 грязных
  пикселя это 0,0002 % и в `%.2f` печатаются как «0.00», то есть гейт молча зелёный:
```python
import ast
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

SRC = Path.home() / ".cache/wallgen-evidence/svg-probe/sharp_check.py"
LISTING = {"iterdir", "glob", "rglob", "listdir", "scandir"}


def walks_a_directory(node):
    """Есть ли внутри значения вызов обхода каталога.

    По имени `PANELS` отбирать нельзя: его значение — присваивание на строке 17, а фильтр
    «только FunctionDef и Import» выбрасывает все присваивания — получается `KeyError: PANELS`
    на первом же кадре из 90. По всем присваиваниям брать тоже нельзя: строка 53
    (`sets = ROOT.iterdir()`) в этом случае исполнится при импорте, и обход по личному каталогу
    запустится раньше, чем вернётся первая строка отчёта.
    """
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr in LISTING for n in ast.walk(node))


tree = ast.parse(SRC.read_text(encoding="utf-8"))
keep = [n for n in tree.body
        if isinstance(n, (ast.Import, ast.ImportFrom, ast.FunctionDef))
        or (isinstance(n, ast.Assign) and not walks_a_directory(n.value))]
ns: dict = {}
exec(compile(ast.Module(body=keep, type_ignores=[]), str(SRC), "exec"), ns)
assert "PANELS" in ns and "lap_var" in ns and "sharp_frac" in ns, \
    "прибор изменился: PANELS, lap_var или sharp_frac не объявлены"
PANELS, lap_var, sharp_frac = ns["PANELS"], ns["lap_var"], ns["sharp_frac"]

# Панель узнаётся по размеру кадра: Rect'ы прибора не пересекаются ни по ширине, ни по высоте
BY_SIZE = {(x1 - x0, y1 - y0): name for name, (x0, y0, x1, y1) in PANELS.items()}
assert len(BY_SIZE) == 3, f"размеры панелей не различаются, сопоставление по размеру невозможно: {BY_SIZE}"

# Палитра сюжета берётся из реестра приложения; рендер здесь не зовётся, только числа
sys.path.insert(0, str(Path(os.path.expanduser("~/Документы/wallfit/wallgen"))))
from wallgen_app import vector_engine                     # noqa: E402

TOL = 1     # допуск ±1 на канал (спека §8): квантование экспорта не считается грязью


def contrast_lum(rgb):
    """WCAG-яркость линейного RGB-кортежа 0..1 — для колонки читательскости `acc`."""
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])

frames = sorted(Path(sys.argv[1]).rglob("*desk.png"))
assert len(frames) == 90, f"ожидаем 30 сюжетов x 3 панели = 90 кадров, нашли {len(frames)}"
for f in frames:
    scene = vector_engine.SCENES[f.name[:f.name.index("-")]]
    pal = np.array([[int(hx[j:j + 2], 16) for j in (1, 3, 5)] for hx in scene.palette],
                   dtype=np.int16)
    rgb = Image.open(f).convert("RGB")
    name = BY_SIZE.get(rgb.size)
    assert name is not None, \
        f"{f.name}: размер {rgb.size} не равен ни одному Rect'у прибора {PANELS} — геометрия стола разошлась"
    # резкость — по «L», как в теле `rows()` прибора: базовая линия замерена так же
    gray = np.asarray(rgb.convert("L"), dtype=np.float32)
    lv, _ = lap_var(gray)
    sf = sharp_frac(gray)
    # контрольное мыло: тот же кадр 2x вниз и обратно (тело `rows()` прибора, строки 44-48)
    w, h = rgb.size
    small = Image.fromarray(gray.astype(np.uint8)).resize((w // 2, h // 2), Image.Resampling.LANCZOS)
    back = np.asarray(small.resize((w, h), Image.Resampling.LANCZOS), dtype=np.float32)
    lv2, _ = lap_var(back)
    keep_ratio = 100.0 * lv2 / max(lv, 1e-6)
    # чистота палитры — по RGB. Крок по цветам, а не broadcast (H, W, K, 3): замер 12.12 на
    # панели C 1920x1080 — broadcast пик 74,6 МБ, цикл по K цветам 27,0 МБ, результат равен
    a = np.asarray(rgb, dtype=np.int16)
    near = np.zeros(a.shape[:2], dtype=bool)
    for c in pal:
        near |= np.all(np.abs(a - c) <= TOL, axis=2)
    # антиалиасинг кромок: пиксель в радиусе 1 от «чистого» вне счёта (спека §8, строка 346)
    p = np.pad(near, 1)
    near_or_edge = near.copy()
    for dy in range(3):
        for dx in range(3):
            near_or_edge |= p[dy:dy + near.shape[0], dx:dx + near.shape[1]]
    dirty = ~near_or_edge
    offpx = int(dirty.sum())
    off = 100.0 * float(dirty.mean())
    # читательскость акцента (спека §8, критерий 6) — ОТЧЁТ, не гейт (решение владельца
    # 12.12 «Давай А»). Меряется по фактическим пикселям рендера, а не по таблице hex:
    # фон — самый частый цвет кадра, акцент — самый дальний от него цвет палитры сюжета.
    bg_i = np.bincount(a.reshape(-1, 3).astype(np.int64) @ np.array([65536, 256, 1]),
                       minlength=1 << 24).argmax()
    bg_rgb = np.array([(bg_i >> 16) & 255, (bg_i >> 8) & 255, bg_i & 255], dtype=np.float64) / 255.0
    acc_best, acc_c = 0.0, 0.0
    for c in pal:
        cf = c.astype(np.float64) / 255.0
        k = contrast_lum(cf)
        b = contrast_lum(bg_rgb)
        c_ratio = (max(k, b) + 0.05) / (min(k, b) + 0.05)
        if c_ratio > acc_c:
            acc_c, acc_best = c_ratio, float(np.hypot(*(cf - bg_rgb)))
    # offpx — целым числом, а не только процентом: замер 12.12 на кадре 1920x1080, 4 грязных
    # пикселя дают 0.0002 % и в формате "%.2f%" печатаются как «0.00», то есть гейт молча зелёный
    print(f"{f.name}\t{name}\t{w}x{h}\t{lv:.1f}\t{sf:.2f}%\t{keep_ratio:.1f}%\t{offpx}\t{off:.4f}%\t{acc_c:.2f}")
```

  (`contrast_lum` объявлена в том же скрипте сразу после `TOL` — вытаскивать её из прибора
  нельзя: `sharp_check.py` яркостей не считает, а без этой функции скрипт падает на первом
  кадре из 90 с `NameError`. Колонка контраста печатается по каждому из 90 кадров, то есть
  трижды на сюжет — по одной на панель. Это намеренно: фон на панели может отличаться, и
  усреднение по трём панелям скрыло бы сюжеты, где читательскости нет ни на одной.
  Ожидаемый факт по решению владельца —
  у 15 сюжетов из 30 контраст ниже 3:1, и это **не** провал приёмки: гейтом остаются только
  `lap_var`, `sharp_frac` и `offpx = 0`.)
  ( Слаг берётся из имени до первого `-`: имена кадра пишет `crop_panels` (`<slug>-<панель>_desk.png`,
  задача 5 шаг 3), панель содержит `-` (`DP-2`, `HDMI-0`), поэтому `index("-")` даёт `f07`.
  Что осталось в `ns`: импорты `:7-12`, `Image.MAX_IMAGE_PIXELS` `:14`, `ROOT` `:15`, `PANELS` `:17`,
  функции `lap_var` `:20`, `sharp_frac` `:31` — присваивание `:53` отсеяно вызовом `iterdir()`,
  цикл `:55` не входит в `keep`, а `rows` `:36` остаётся в `ns`, но не зовётся.
  **Чего этот assert не проверяет:** совпадение размера не доказывает совпадение смещения Rect'а.
  Поэтому шаг 2 печатает Rect'ы живого стола, и они сверяются с `PANELS` из шага 1; при расхождении
  базовая линия несравнима и прогон останавливается, а не выдаёт числа.)
- [ ] **Шаг 5: прогнать 90 кадров.** Предусловие — задачи 1-6 выполнены: `Config.vector_path`
  вводит задача 2 (сейчас в `settings.py` его нет, `grep vector_path` даёт 0 совпадений).
  Каталог кадров берётся из конфига, а не прописан литералом:
```bash
VECTOR_DIR=$(cd ~/Документы/wallfit/wallgen && LC_ALL=C python3 -c \
    "from wallgen_app import settings; print(settings.load_config().vector_path)")
LC_ALL=C python3 ~/.cache/wallgen-evidence/svg-probe/sharp_all30.py "$VECTOR_DIR" \
    | tee ~/.cache/wallgen-evidence/svg-probe/report-30.txt
```
  Ожидаем 90 строк — по одной на кадр, потому что кадр и есть панель (`<slug>-<панель>_desk.png`),
  а не полный холст: 30 сюжетов × 3 панели. Колонок 8: имя, панель, WxH, `lap_var`, `sharp_frac`,
  «осталось после 2×», `offpx`, `offpal%`. Ни одной ошибки импорта прибора.
  Пик памяти — 27,0 МБ на панель (замер 12.12, `tracemalloc`, панель C 1920×1080, без входного `a`
  12,4 МБ); broadcast-форма `(H, W, K, 3)` дала бы 74,6 МБ при том же результате, поэтому в шаге 4
  стоит цикл по цветам палитры. Параллелить по ядрам не нужно.
  **Про личные пути в тексте плана — замер, а не предположение.** `FORBIDDEN_TREE`
  (`test_public_hygiene.py:48-52`) ловит `/home/<имя>/`, LAN-адреса, ключи, почту и голое имя
  личной папки снимков; слова `Документы` в списке нет. Прогон `scan_bytes` по этому файлу 12.12:
  **0 попаданий**; в дереве уже 14 трекаемых файлов со словом `Документы`
  (`git ls-files | xargs grep -l`), включая обе спеки wallgen. Поэтому команды в плане писаны
  с рабочим путём — они исполнимы, а гейт их не красит. Маскировка `~/<папка>/` (спека §6,
  строки 289-291) нужна там, где путь ведёт в личную папку снимков.
  **Ловушка, на которую этот абзац сам наткнулся:** первая редакция называла личное слово
  литералом, и `scan_bytes` по файлу давал 2 попадания («голое имя личной папки»). Гейт байтовый,
  поэтому описание правила не может содержать само правило: в этой редакции слово не
  воспроизводится литералом ни разу.
- [ ] **Шаг 6: сверить с порогоми.** Ожидаем по каждому из 90 кадров:
  `lap_var` L ≥ 139.7, C ≥ 346.0, R ≥ 110.3 (минимум замеренной базовой линии `imagegen minimal`) —
  это **замер**; `sharp_frac` ≥ 1.4 % на каждой панели (спека §8, строка 344) — тоже замер;
  `offpx` = 0 (спека §8, строка 346: «0 пикселей», допуск ±1 на канал, пиксели в радиусе 1 px
  от палитрового вне счёта) — **норматив по построению, не замер**, он станет фактом после первого
  прогона. Гейтом служит именно `offpx`, а не `offpal%`: процент с двумя знаками прячет несколько
  пикселей (замер 12.12 — 4 пикселя на кадре 1920×1080 печатаются как «0.00»).
  **Что блокирует, а что нет:** `lap_var` и `sharp_frac` ниже порогов — прогон не принят, правится
  пресет. `offpx > 0` — не «красная сюита», но и не тихий пропуск: все строки с ненулевым `offpx`
  перечисляются пофайлово (имя кадра, панель, число пикселей, процент) и выносятся владельцу на
  решение — расширить допуск ±N или дилатацию 3×3 → 5×5; без этого решения задача 9 не принята.
  Усреднение по 90 кадрам запрещено (спека §8, строка 346). Колонка «осталось после 2×» — диагностика
  (растр 13.7–42.3 %), гейтом не является. **Порог «фронт края ≤ 2 px на край» (спека §8, строка 345,
  помечен «норматив») в этой приёмке снят**: прибора для него нет ни в `sharp_check.py`, ни в
  `sharp_all30.py`. Это понижение критерия спеки, а не молчаливая замена — решение по трём вариантам
  вынесено в открытый вопрос 7 и до его ответа задача 9 принята без этого порога.
- [ ] **Шаг 7: полная сюита и preflight.**
```bash
cd ~/Документы/wallfit && LC_ALL=C xvfb-run -a -s "-screen 0 1280x800x24" \
    python3 -m unittest discover -s wallgen/tests -t wallgen
LC_ALL=C ./.preflight
```
  Ожидаем `Ran 451 tests`, `FAILED (errors=1, skipped=…)` — пропуски: базовые 4 плюс по одному
  на каждый тест, зависящий от живого стола или Inkscape (после задачи 4 замерено `skipped=5`),
  где единственная ошибка — та же `_guard`
  под xvfb; `.preflight` — `cargo nextest run` и `cargo clippy --all-targets -- -D warnings` зелёные,
  `compileall -q` молчит.
- [ ] **Шаг 8: отчёт и запись.** Отчёт `report-30.txt` и числа базовой линии — в
  `memory-bank/progress.md`, файл репозитория не коммитится (прибор жив вне репозитория).

**Числовой критерий:** 90 кадров в `cfg.vector_path` после шага 2; 90 строк в отчёте
(по одной на кадр: кадр = панель, а не холст); все `lap_var` и `sharp_frac` не ниже порогов
базовой линии; `offpx` = 0 ровно по всем 90 кадрам — иначе пофайловый список ненулевых строк
(без усреднения) и решение владельца по допуску, прогон не принят; `library()` видит 90 элементов
с `mode="vector"`; сюита `Ran 451 tests`, `errors=1` — только xvfb-`_guard`.
Колонка контраста (`acc`, последняя) — **отчёт, не гейт**: по решению владельца 12.12 («Давай А»)
читательскость первого планового цвета не входит в приёмку числом, потому что на измеренных
кадрах ≥ 3:1 выполняется для 14 из 30 сюжетов. В отчёте она печатается пофайлово, чтобы дефицит
был виден до захода на живой стол; вместе с отчётом владельцу выдаётся зрительный лист 30 кадров 1:1.

---

## Риски и откат

- **Форма `gui.MODES`** — единственная правка, способная сломать запуск окна: `gui.py:1911`
  распаковывает пару, `:2043` и `:2645` строят `dict`. Откат задачи 7 — `git revert` одного коммита.
  Откат задачи 2 — `git revert` одного коммита, `mode_paths` возвращается к двум элементам,
  потребители `service.py:343` / `:381` совместимы в обе стороны.
- **argv Inkscape** (шаг 3 задачи 5) — если замеренная форма `--actions="select-all;export-type:png;
  export-filename:…;export-do"` не принята Inkscape 1.2.2, дальше идти нельзя: все последующие
  задачи опираются на рендер. Legacy-флаги `--export-type/--export-width/--export-height` не
  подстраховка, а второй источник правды о размере. Откат: задача 5 revert'ится, задачи 2–4
  остаются валидными (они про SVG и настройки).
- **Палитры 16 сюжетов** (задача 3): при отсутствии кадров по сюжете вариант A встаёт — это
  остановка, а не подмена палитры.
- **Импорт прибора** (задача 9 шаг 4): без обхода через `ast` импорт `sharp_check` исполняет
  полный базовый прогон по личному каталогу — замер пойдёт не туда и займёт минуты. Фильтр
  «только `FunctionDef` и `Import`» ломает обратным образом: `PANELS` (:17) — присваивание,
  и `ns["PANELS"]` падает на `KeyError` на первом кадре из 90.
- **Двойной кроп** (задача 9 шаг 4): `rows(path)` прибора режет из входа полные Rect'ы холста,
  а кадры задачи 5 — уже вырезанные панели. Вызов `rows(f)` на кадре дал бы чёрное поле за краями
  (PIL доливает его при координатах за границей кадра) и метрики по чёрному, то есть тихую ложь
  в отчёте. Поэтому шаг 4 берёт из прибора только `lap_var` и `sharp_frac`, а панель узнаёт
  по размеру кадра.
- **`MAX_BATCH = 20`** (`service.py:24`): пакетный рендер 30 сюжетов через `generate_many`
  молча обрезался бы до 20 сюжетов = 60 кадров, и приёмка упала бы на `assert len(frames) == 90`
  уже после минуты рендера. Поэтому шаг 2 задачи 9 обходит `sorted(SCENES)` сам.
- **Живой стол для задачи 9:** шаг 2 требует `wallfit probe` с настоящими мониторами, под xvfb
  вернётся один монитор и `_guard()` упадёт. Прогон — в окне 08:00–17:30 YEKT (правило ноутбука hive).
- **Применение векторных обоев на стол** сознательно не входит в задачи 1–9: `generate()` в
  векторном режиме отказывается применять фон до первого экспорта (открытый вопрос 6).
- **Порядок зависимостей:** 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8/9. Задачи 8 и 9 независимы друг от друга,
  но обе требуют задачи 5, а задача 9 дополнительно требует задачи 6 (пакетный рендер идёт
  через `service.generate`).
- **Дорогое в конец:** задачи 8 (сборка venv, 166 МБ) и 9 (90 экспортов + полная сюита ~200 с) —
  их нельзя делать первыми, иначе любая правка реестра обнуляет замеры.

## Открытые вопросы (не блокируют задачи 1–7; вопросы 6–7 меняют приёмку задачи 9)

1. **Хексы 16 сюжетов** — в спеке есть дословные цветовые слова для всех 30, но hex измерены
   только для 14 (§4). Вариант A плана требует кадров готовой библиотеки по каждому сюжете;
   если кадров нет — нужен отдельный замер, спекой не покрытый.
2. **Точные имена функций прибора `sharp_check.py`** — в репозитории его нет. План требует `grep`
   (задача 9 шаг 1) вместо имени из памяти; имена `lap_var`, `sharp_frac`, `rows`, `PANELS`, `ROOT`
   и отсутствие `__main__`-стража замерены 12.12.
3. **Набор примитивов на 26 сюжетов** — спека §4 прямо отдаёт это «деталью реализации пресета».
   План фиксирует формат и опорные сюжеты; приёмка держится числами (валидный `viewBox`,
   координаты в холсте, 0 цветов вне палитры), а не соответствием описанию. Содержимое `ops`
   берётся из строки сюжета в `prompts.txt`, а не придумывается (шаг 4 задачи 3).
4. **Регистрация `inkscape_mcp` как MCP-коннектора в настройках Qoder** — правка настроек
   приложения, заголовок задачи 8 её не выполняет. Нужно слово владельца.
5. **Мёртвая ветка «AI» в `libBadge()`** (`tools/wallfit-desk.html:1544`) и сортировка хлама
   вокруг репозитория: `vibe_images/` (1686 файлов, 4,4 ГБ, вне `.gitignore`), устаревшая копия
   `~/Документы/wallgen`, worktree `.worktrees/wallai`. Задача 7 трогает только случай `"vector"`.
6. **Применение векторных обоев на стол.** В задачах 1–9 `generate()` в векторном режиме
   отказывается применять фон (`_vector_apply_refusal`): три кадра по панелям не становятся
   одним `picture-uri`. Три варианта, решение за владельцем:
   - **ничего не менять** — отказ остаётся, применение отложен; цена 0, но кнопка «сгенерировать
     и применить» в векторном режиме всегда заканчивается текстом отказа;
   - **применять холст 4024×1920** — второй экспорт (`render_canvas`, замер 1,08–1,10 с) и файл
     вне `cfg.vector_path`: в папке библиотеки он попал бы в `library()` дважды — через обход
     папки и через `_discover` по размеру холста. Каталог `SVG_DIR` подходит: он не под `wall_path`;
   - **применение по панелям** — требует per-monitor фона, которого в `desktop.py` нет
     (`apply_picture:40-49` пишет один `picture-uri` плюс `options spanned`); это новая функция,
     не правка векторного контура.
7. **Ширина фронта края (`edge_px`) — понижение критерия спеки, нужно слово владельца.**
   Мета имени — спека §5 (строки 258-259), порог «≤ 2 px на каждый из 3 краёв пресета» —
   спека §8, строка 345, помечен «норматив». Прибора для него нет ни в `sharp_check.py`
   (возвращает `(name, w, h, lap_var, sharp_frac, lap_var_2x, keep_ratio)`), ни в обходчике
   задачи 9 шаг 4, поэтому план идёт без этого порога — и это не молчаливая замена: до ответа
   задача 9 считается принятой без него. Варианты:
   - **снять порог из приёмки** — цена 0, `offpal%`/`lap_var`/`sharp_frac` остаются; риск: «мыло»
     на кромке SVG-контуров (тонкие 1-px линии, замер 11.12) не ловится;
   - **измерять по растровой производной** — ширина фронта = число смежных пикселей с
     `|gradient| > 18` на вертикальном скане через кромку; прибор новый (в репозитории),
     порог 2 px придётся калибровать на первом прогоне;
   - **смотреть глазами** — лист 1:1 по 30 сюжетам, как приёмка холста в замере 12.12
     (sharp% у плоского минимализма вердиктом не был); цена — 30 кадров просмотра владельцем.
