"""Графический интерфейс WallStudio (GTK3).

Раскладка повторяет `tools/wallfit-desk.html`: слева рельс шириной 340 px, справа
стадия (стол в миллиметрах) и под ней полоса статуса, а под стадией — дека с
транспортом (фото/папка/‹ ›/WallSlice), центрированная по оси центрального монитора.
Между блоками и от края окна — один физический сантиметр стола (`deskview.cm_px`), не
аппаратные 96 dpi. В рельсе — страница одного из двух режимов с полями («wallfit» —
нарезка, «wallgen» — генерация); третий режим «библиотека» рельс не меняет, он
занимает место предпросмотра сеткой четырёх готовых ковров.
Режим и библиотека обоев лежат в списке кнопки режима в шапке, раскладка стола —
в меню «⋮» рядом с «о программе», полоса прокрутки не видна нигде (правки владельца
28.11.2026, утро и вечер, п. 1–6; подпись кнопки — текущий режим, правка 29.11).
Математика стадии — в `deskview` (без GTK, тестируется без дисплея); здесь только
виджеты и отрисовка.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
import cairo  # noqa: E402  # правила заливки вуали «это отрежется»
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from . import __version__, desktop, deskview, engine, palettes, service, settings, slicer, wallfit  # noqa: E402
from .engine import apply_palette  # noqa: E402
from .settings import load_config, load_state, save_config  # noqa: E402

MODES = [
    ("modern", "Modern — спокойные градиенты"),
    ("classic", "Classic — демосцена"),
]

# страницы рельса: (имя режима, ((ключ секции, заголовок), ...)). Порядок = порядок на экране.
PAGES = (
    ("wallfit", (("frame", "кадр"), ("desk", "стол"), ("layers", "слои"),
                 ("read", ""))),
    ("wallgen", (("generate", "генерация"),)),
)
# Правка владельца 28.11.2026 (вечер), п. 3: библиотека — четвёртый режим, но своей
# страницы в рельсе у неё нет: в макете `library` меняет не панель инструментов, а
# место предпросмотра (`#stage` ↔ `#libGrid`), поэтому список режимов шире страниц.
LIBRARY_MODE = "library"
MODE_NAMES = tuple(name for name, _ in PAGES) + (LIBRARY_MODE,)

# Подписи режимов — одной таблицей (правка владельца 29.11, ночь, вторая партия):
# список кнопки и сама кнопка показывают те же имена, что `MODE_BTN` в макете;
# режим `wallai` снят 12.12 и из макета, и из приложения.
# Русские пояснения в скобках убраны — режимы различаются по имени, а не по описанию;
# две таблицы (`MODE_TITLES` + `MODE_BTN_LABELS`) расходились при каждой правке.
MODE_LABELS = {
    "wallfit": "WallFit",
    "wallgen": "WallGen",
    LIBRARY_MODE: "WallVault",
}

# Вывеска (правка 29.11). Только отображаемое имя: `application_id`, каталог конфига
# `wallgen-app`, пакет `wallgen_app`, шимы и `Icon=` — поведение, а не вывеска.
APP_NAME = "WallStudio"

# библиотека — вне страниц и вне рельса: список обоев живёт в списке шапки (п. 1),
# а ковры — на месте предпросмотра (п. 3)
LIBRARY_TITLE = "библиотека"
POP_W = 296           # `#studioPop { width:296px }`
LIB_LIST_H = 184      # `#libList { max-height:184px }`
LIB_CARPETS = 4       # `#libGrid`: «только не 1, а можно по 4 на одном экране»
DEFAULT_MODE = "wallfit"

# Метка происхождения ковра = `libBadge` из макета: откуда обои, а не только имя.
ORIGINS = {"sliced": "нарезка", "modern": "wallgen", "classic": "wallgen",
           "legacy": "wallgen"}

# Вуаль «это отрежется» (п. 3) и затемнение вне окна стола на превью (п. 5) —
# те же два слоя, что `mask("#0d0f12", …)` при `globalAlpha = .55` и `#0000008c`.
CUT_VEIL = "#0d0f12"
CUT_VEIL_ALPHA = 0.55
THUMB_DIM = 0x8C / 255.0

# Жест (тяга и колесо) рисуется по замеру 31.12.2026 на DeskMin: событие с полного
# источника 6000x4000 стоит 215,41 мс (4,6 кадра/с), с копии 1400x1000 и фильтром
# FAST — 4,38 мс. Копия длинной стороной 1400 px: сборка NEAREST стоит 2,03 мс один
# раз, BILINEAR — 47,73 мс, и hitch'а не скрыть. Меньше 1400 источник не уменьшают
# вовсе: на 1280x1024 копия дороже пользы (25,90 мс против 24,02 мс).
LOD_MAX_PX = 1400
# У колеса нет release — концом жеста считает тишину.
GESTURE_QUIET_MS = 120

# Штриховка «стол вне кадра» = `hatch()` макета (832): тайл 12 px, линия 4 px,
# #ff3b30 поверх всего со globalAlpha .55. Сплошной красный читался бы как
# «здесь достроят», полосатый — как запрет, чем rc 8 и является.
HATCH_TILE = 12
HATCH_COLOR = "#ff3b30"
HATCH_WIDTH = 4
HATCH_ALPHA = 0.55
# Пустое состояние строки состояния и таблицы — литералы разметки, а не выдумка окна.
RC_EMPTY = deskview.RC_EMPTY
READ_KEYS = ("апскейл", "источник", "вне кадра", "обрезать", "пропуск", "вердикт", "кадр")
READ_KEY_W = 139      # колонка ярлыков `#read` в рельсе 340 px (замер docs/editor.md)


def _bezel_summary(cfg) -> str:
    """Человеческое описание ширины рамок: по мониторам или сразу для всех."""
    bezels = cfg.bezels or {}
    if "*" in bezels:
        return f"все мониторы {bezels['*']:g} мм"
    if not bezels:
        return "не заданы"
    return ", ".join(f"{name} {value:g} мм" for name, value in sorted(bezels.items()))


def _tops_summary(cfg) -> str:
    """Как задан верх панелей: измеренные числа или признание, что не мерили."""
    tops = cfg.top_mm or {}
    if not tops:
        return "не измерен — стол считается по строкам канвы"
    return ", ".join(f"{name} {value:g} мм" for name, value in sorted(tops.items()))


def origin_badge(item, selected: bool) -> str:
    """Метка происхождения ковра = `libBadge`: откуда обои и какой из них выбран."""
    kind = ORIGINS.get(item.mode, "фото")
    return f"{kind} · {item.path.name}" + (" · выбран" if selected else "")


# Токены — из :root и правил `tools/wallfit-desk.html`; палитра обоев на них не
# влияет (окно оболочки не перекрашивается от выбора цвета картинки).
# `font:` со слэшем GTK3 не понимает, поэтому размер и семейство отдельными
# свойствами — иначе провайдер падает на первой строке и окно остаётся светлым.
CSS = """
window, .background { background-color: #14161a; color: #d8dce3;
  font-family: system-ui, sans-serif; font-size: 13px; }

/* рельс: поле по горизонтали = `aside { padding:14px 16px 16px }` (правка 28.11,
   вечер, п. 1) — блок инструментов центрирован в треке 340 px симметрично. */
.rail { background-color: #14161a; padding: 14px 16px 16px; }
.rail section { margin-top: 16px; }
.section-title { color: #8b93a1; font-size: 11px; letter-spacing: 1px; }
.dim { color: #8b93a1; }
.note { color: #8b93a1; font-size: 11px; }
.row { margin-top: 7px; margin-bottom: 7px; }
.mono { font-family: ui-monospace, monospace; font-size: 11px; }
.hint { color: #8b93a1; font-size: 11px; }

/* стадия и статус */
.stage { background-color: #101216; }
/* превью кадра (п. 5) = `#thumb`: фиксированный размер, чтобы листание папки не
   дергало рельс на разных пропорциях кадра. */
.thumb { background-color: #101318; border: 1px solid #2b2f37; border-radius: 4px; }
.statusbar { background-color: #11141a; color: #8b93a1; padding: 9px 14px;
  font-family: ui-monospace, monospace; font-size: 11px; }
.bad { color: #ff6b57; }
.good { color: #4ec27f; }
entry.bad, spinbutton.bad { border: 1px solid #ff6b57; }

/* Дека (правка владельца 28.11, вечер, п. 2) = `#deck`: ширину по содержимому и
   центр на оси центрального монитора задаёт не CSS, а `deskview.deck_margins` —
   GTK не умеет `width:max-content` + `translateX(-50%)` одним свойством. */
.deck { background-color: #11141a; border: 1px solid #2b2f37; border-radius: 6px;
  padding: 8px 10px; }
.deck button { min-width: 44px; padding: 8px 10px; }
/* Счётчик — второй ряд, а не хвост ряда кнопок: с `margin-left` он расширил бы
   панель и утащил бы центр кнопок от оси (`.deck label` без отступа). */
.deck label { color: #8b93a1; font-size: 11px; }
separator.deck-sep { background-color: #2b2f37; min-width: 1px; margin: 0 4px; }

/* Библиотека как режим (п. 3) = `#libGrid` + `.libItem`: карточка с меткой
   происхождения над мини-столом; выделенный ковёр — тем же зелёным, что рамки. */
.libitem { background-color: #11141a; border: 1px solid #2b2f37; border-radius: 6px;
  padding: 8px; }
.libitem:hover { border-color: #4a5364; }
.libitem.on { border-color: #4ec27f; }
.libbadge { color: #8b93a1; font-size: 11px; }
.libitem.on .libbadge { color: #4ec27f; }

/* таблицы: одна колонка с значением, как `td.v` в оболочке */
treeview.view { background-color: #14161a; color: #d8dce3;
  font-family: ui-monospace, monospace; font-size: 11px; }
treeview.view:hover { background-color: #1e222a; }
treeview.view:selected { background-color: #1e222a; color: #3fa7ff; }

headerbar { background-color: #1e222a; border-bottom: 1px solid #2b2f37; }
headerbar title { color: #d8dce3; }
headerbar subtitle { color: #8b93a1; }
headerbar button { background-color: transparent; color: #d8dce3;
  border: 1px solid transparent; }
headerbar button:hover { background-color: #2b2f37; }

button { background-image: none; background-color: #1e222a; color: #d8dce3;
  border: 1px solid #2b2f37; border-radius: 4px; padding: 5px 10px; }
button:hover { border-color: #4a5364; background-color: #1e222a; color: #d8dce3; }
button:disabled { color: #8b93a1; }
button.suggested-action { background-color: #18251d; border-color: #2f5c43; color: #4ec27f; }
button.suggested-action:hover { border-color: #4ec27f; }
button.destructive { color: #ff6b57; }
button.flat { background-color: transparent; border-color: transparent; color: #d8dce3; }

entry, spinbutton, combobox { background-color: #1e222a; color: #d8dce3;
  border: 1px solid #2b2f37; border-radius: 4px; }
entry:focus, spinbutton:focus { border-color: #3fa7ff; }
combobox button { background-color: #1e222a; color: #d8dce3; border: 1px solid #2b2f37; }

checkbutton label { color: #d8dce3; }
separator { background-color: #2b2f37; }

/* Слои (макет 171): `button.on { border-color:var(--ok); color:var(--ok) }`.
   Столбцы таблицы «что видно» — как `td.k { width:44% }` (202): узкая колонка
   ярлыков не едет от содержимого. */
button.on { border-color: #4ec27f; color: #4ec27f; }
.k { color: #8b93a1; }

menu, .menu, popover.background, .popup-menu {
  background-color: #1e222a; color: #d8dce3; border: 1px solid #2b2f37; }
menuitem, .menuitem { color: #d8dce3; background-color: #1e222a; padding: 5px 12px; }
menuitem:hover, .menuitem:hover { background-color: #2b2f37; color: #d8dce3; }
menuitem:disabled { color: #8b93a1; }
menuseparator { color: #2b2f37; }

dialog { background-color: #14161a; color: #d8dce3; }
dialog label { color: #d8dce3; }
dialog label.secondary { color: #8b93a1; }
"""


def build_css() -> bytes:
    """Вид окна: одни токены на любую палитру обоев.

    Метод проверяет, что CSS вообще разборщик GTK принимает: провайдер с ошибкой
    молча оставляет окно светлым, а тест на подстроку этого не заметит.
    """
    data = CSS.encode("utf-8")
    provider = Gtk.CssProvider()
    provider.load_from_data(data)
    return data


class WallGenApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="io.github.vsp.wallgen")

    def do_activate(self):
        """Повторный запуск поднимает существующее окно, а не добавляет второе.

        Приложение уникальное (`application_id`), так что второй запуск
        `/usr/bin/wallgen-gui` не создаёт процесса, а будит уже висящий. Новый
        `MainWindow` на каждую активацию означал два окна `WallStudio` на один
        процесс и окно, которое нечем убить: приёмка 31.12.2026 оставила живое
        на 7 ч 47 мин, потому что `kill` по pid запущенного процесса бил по
        обёртке, вышедшей сразу после пробуждения основного инстанса.
        """
        win = next(iter(self.get_windows()), None)
        if win is None:
            win = MainWindow(self)
            self.add_window(win)
            win.show_all()
            win.refresh_all()
        win.present()


def _pixbuf(path: Path, width: int, height: int):
    try:
        return GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), width, height, True)
    except Exception:
        return None


def _rgb(spec: str):
    """`#rrggbb` -> (r, g, b) в долях; кривой ввод — серый, без исключения."""
    s = (spec or "").strip().lstrip("#")
    if len(s) != 6:
        return (0.5, 0.5, 0.5)
    try:
        return tuple(int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return (0.5, 0.5, 0.5)


def _bare_scroll(scrolled: Gtk.ScrolledWindow) -> Gtk.ScrolledWindow:
    """Полоса прокрутки не видна, прокрутка остаётся (правка владельца 28.11, п. 4).

    Замер 28.11: `NEVER` снимает и полосу, и прокрутку (upper == page_size, колесо
    даёт value 0); `EXTERNAL` прокрутку оставляет, но скроллбар всё ещё `mapped`.
    Скрытый виджет при том же `EXTERNAL` — `mapped=False`, колесо по-прежнему
    двигает полосу (0 → 44.8). Ровно это и есть `scrollbar-width:none` из макета.
    """
    scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
    for bar in (scrolled.get_hscrollbar(), scrolled.get_vscrollbar()):
        bar.set_no_show_all(True)
        bar.hide()
    return scrolled


class MainWindow(Gtk.ApplicationWindow):
    MIN_SIZE = (880, 620)
    START_SIZE = (960, 800)

    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME)
        # 960x800 — чтобы стартовый размер влезал и в узкую панель 1024 px, и в
        # низкую 1080 px вместе с тенью CSD (+52 по каждой оси).
        self.set_default_size(*self.START_SIZE)
        # Минимум через geometry hints, а не set_size_request: последний задаёт и
        # желаемый размер тоже, поэтому снятие maximize сбрасывало окно к минимуму.
        hints = Gdk.Geometry()
        hints.min_width, hints.min_height = self.MIN_SIZE
        self.set_geometry_hints(None, hints, Gdk.WindowHints.MIN_SIZE)
        self.cfg = load_config()
        self.items = []
        self.selected = None
        self.preview = None       # что показывает стадия: фото листания или обои
        self.folder_files = []    # список папки под нарезку, порядок зафиксирован
        self._frame_ok = {}       # последняя разобранная версия полей кадра (рецензия 29.11, §3.1)
        self.folder_index = 0
        self.folder_root = None   # None, когда список пришёл одиночным файлом
        self._restoring_lib = False
        self.thumbs = {}
        self.css_provider = None
        self.syncing = True
        self.desk = None          # измеренный стол (wallfit probe)
        self.desk_failed = False  # W-008: отказ probe кэшируется до пересъёмки
        self.desk_error = ""      # текст последнего отказа probe, повторяется в ряду статуса
        self.pixmap = None        # полотно обоев: сбрасывается при смене источника
        self.pixmap_path = None
        self._folded = None
        self._stage_size = (0, 0)  # последний видимый размер стадии — для оси деки
        self._drag = None         # (x, y, кадр) на время тяги стадии
        self._gesture = False     # тяга или колесо: стадия рисует быстро, а не красиво
        self._gesture_timer = 0   # тишина колеса, по которой жест считается конченным
        self._lod = None          # уменьшенная копия источника для жеста
        self._lod_src = None      # от какого полотна она собрана
        self.snap_marks = ()      # края, к которым встал кадр, — `S.snapMark` макета
        self._snap_key = None     # напечатанный рецепт, для которого сняты метки
        self._settings_dlg = None
        # Правка владельца 28.11.2026 (вечер): п. 3 — библиотека занимает место
        # предпросмотра; п. 6 — раскладка больше не поле рельса, а выбор из меню «⋮»,
        # и по умолчанию это живой снимок стола (`wallfit.monitors_file()`).
        self.library_mode = False
        self._slicing = False       # прогонов нарезки у кнопки деки не перебивают
        self.carpets = []
        self.lib_page = 0    # страница сетки WallVault, по `LIB_CARPETS` (правка 29.11)
        self._carpet_pixbufs = {}
        self.layout_path = str(wallfit.monitors_file())

        self.variant = palettes.get(self.cfg.palette)
        apply_palette(self.variant.tokens)
        self._apply_theme()

        self.root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.rail.get_style_context().add_class("rail")
        self.rail.set_size_request(deskview.RAIL_W, -1)
        # Пин обеих осей, а не только ширины: `GtkBox` делит слабину по
        # `compute_expand`, а тот наследуется от содержимого (скролл-панель и ряды
        # полей сами `hexpand`/`vexpand=True`). Без пина рельс считается тянущимся,
        # забирает половину слабины и центрируется в ней — на `DP-2` дало `x=265`
        # вместо поля в 1 см и предпросмотр 1018 px вместо 1484 (замер 28.11.2026).
        self.rail.set_hexpand(False)
        self.rail.set_vexpand(False)
        self.rail_scroll = _bare_scroll(Gtk.ScrolledWindow())
        # Полоса скрыта, прокрутка осталась — как `scrollbar-width:none` в макете (п. 4).
        self.rail_scroll.set_vexpand(True)
        self.stage_column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        # `#stagecol { gap:10px }`: предпросмотр, ковры и дека лежат в одной колонке
        self.stage_column.set_spacing(10)
        self.stage_column.set_vexpand(True)
        self.stage = Gtk.DrawingArea()
        self.stage.get_style_context().add_class("stage")
        self.stage.set_hexpand(True)
        self.stage.set_vexpand(True)
        self.stage.set_size_request(-1, deskview.STAGE_MIN_H)
        self.stage.connect("draw", self._on_stage_draw)
        # Стадия — не только картинка: на странице нарезки её тянут и крутят колесом.
        self.stage.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_MOTION_MASK
            | Gdk.EventMask.SCROLL_MASK)
        self.stage.connect("button-press-event", self._on_stage_press)
        self.stage.connect("button-release-event", self._on_stage_release)
        self.stage.connect("motion-notify-event", self._on_stage_motion)
        self.stage.connect("scroll-event", self._on_stage_scroll)
        self._enable_drop()

        self.status_strip = self._build_status()
        self.lib_grid = self._build_library_grid()
        self.deck = self._build_deck()
        self.vault_deck = self._build_vault_deck()
        # Порядок как в макете: `#stage` (с `#status` внутри) → `#libGrid` → `#deck`.
        self.stage_column.pack_start(self.stage, True, True, 0)
        self.stage_column.pack_start(self.status_strip, False, False, 0)
        self.stage_column.pack_start(self.lib_grid, True, True, 0)
        self.stage_column.pack_start(self.deck, False, False, 0)
        self.stage_column.pack_start(self.vault_deck, False, False, 0)

        self.sections = {}
        self.pages = Gtk.Stack()
        self.pages.set_transition_type(Gtk.StackTransitionType.NONE)
        for name, sections in PAGES:
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            for key, title in sections:
                self.sections[key] = self._section(title, page)
            self.pages.add_named(page, name)
        self.pages.set_visible_child_name(DEFAULT_MODE)
        self.rail_scroll.add(self.pages)
        self.rail.pack_start(self.rail_scroll, True, True, 0)
        self._build_frame_section()
        self._build_desk_section()
        self._build_layers_section()
        self._build_read_section()
        self._build_generate_section()
        self._build_library_section()

        self._fullscreen = False
        self.header = self._build_header()
        self.root.pack_start(self.rail, False, False, 0)
        self.root.pack_start(self.stage_column, True, True, 0)
        # Шапка — ряд содержимого, а не CSD-титулбар: в fullscreen GTK не рисует
        # титулбар (замер 28.11.2026: `get_titlebar().get_mapped()` — `False`), а в
        # нём живут список режимов и меню «⋮» с «раскладка…». Пересадка в рантайме
        # невозможна — `gtk_window_set_titlebar()` на реальзованном окне даёт
        # «called on a realized window», — поэтому шапка лежит здесь всегда.
        self.shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.shell.pack_start(self.header, False, False, 0)
        self.shell.pack_start(self.root, True, True, 0)
        self.add(self.shell)

        self._apply_layout(*self.START_SIZE)
        # Меряем не окно, а `shell`: с шапкой внутри содержимого высота окна больше
        # не совпадает с высотой, которую делят рельс и стадия (в fullscreen раньше
        # титулбар не отнимал ни пикселя).
        self.shell.connect("size-allocate", self._on_size_allocate)
        self.connect("focus-in-event", self._on_focus_in)
        self.connect("window-state-event", self._on_window_state)
        self.connect("key-press-event", self._on_key)
        GLib.timeout_add_seconds(30, self._on_tick_refresh)
        self._sync_header()
        self.syncing = False

    # ------------------------------------------------------------------
    # Шапка и состояние окна

    def _on_window_state(self, _win, event):
        """Fullscreen — не то, что просит код, а то, что вернул оконный менеджер."""
        self._fullscreen = bool(event.new_window_state & Gdk.WindowState.FULLSCREEN)
        self._sync_header()
        return False

    def _sync_header(self):
        """Оконный режим: имя и кнопки несёт титлбар WM (`_NET_FRAME_EXTENTS
        0,0,32,0`), поэтому наша строка их повторяет только в fullscreen, где GTK
        титулбар не рисует вовсе (правка 29.11, п. A — по скриншоту с двумя
        «WallGen» и двумя парами `– ▢ ✕`)."""
        self.header.set_show_close_button(self._fullscreen)
        self.header.props.title = APP_NAME if self._fullscreen else ""

    # ------------------------------------------------------------------
    # Каркас

    def _apply_theme(self):
        """Вид окна: один CSS на все палитры обоев — как у оболочки без переключателя тем."""
        provider = Gtk.CssProvider()
        provider.load_from_data(build_css())
        screen = Gdk.Screen.get_default()
        if self.css_provider is not None:
            Gtk.StyleContext.remove_provider_for_screen(screen, self.css_provider)
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.css_provider = provider

    def _build_header(self):
        """Шапка = переключатель режима слева, заголовок и меню справа."""
        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        hb.props.title = APP_NAME

        self._build_mode_button()
        hb.pack_start(self.mode_btn)

        menu = Gtk.MenuButton()
        menu.set_tooltip_text("Действия")
        image = Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON)
        menu.add(image)
        menu_menu = Gtk.Menu()
        items = {}
        for label, handler in (
            ("сгенерировать по всем стилям", self._generate_all),
            ("сменить сейчас", self._tick_now),
            ("настройки…", self._open_settings),
            ("обновить", lambda *_: self.refresh_all()),
            ("переснять стол", self._reprobe),
            ("открыть папку обоев", lambda *_: desktop.open_folder(self.cfg.wall_path)),
            ("вернуть исходный фон", self._restore_original),
            ("удалить все сгенерированные", self._delete_all),
            ("пересобрать превью", self._rebuild_thumbs),
            # Правка владельца 28.11.2026 (вечер), п. 6: раскладка ушла из рельса
            # сюда — окно с ней работает на том же правиле «протухла = отказ».
            ("раскладка…", self._pick_layout),
            ("о программе", self._about),
        ):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", handler)
            menu_menu.append(item)
            items[label] = item
        self.menu_delete_all = items["удалить все сгенерированные"]
        menu_menu.show_all()
        menu.set_popup(menu_menu)
        self.menu_btn = menu
        hb.pack_end(menu)
        return hb

    def _build_mode_button(self):
        """Кнопка режима с подписью текущего режима: в её списке — режимы и библиотека.

        Правка владельца 28.11.2026, п. 1–2: кнопка в accent-стиле главных действий
        (в макете `#studioBtn` и `#wfSave` делят `#18251d`/`#2f5c43`/`--ok`), потому
        что «w» не говорила, что внутри. Список несёт библиотеку: в рельсе под
        складкой на 299 px от неё оставалось две строки полей. Правка 29.11: подпись
        = текущий режим (`MODE_LABELS`), имя программы — в заголовке окна.
        """
        btn = Gtk.MenuButton()
        # до построения списка: `set_active` ниже вызывает `_apply_mode`, а тот читает подпись
        self.mode_btn = btn
        btn.set_label(MODE_LABELS[DEFAULT_MODE])
        btn.get_style_context().add_class("suggested-action")
        btn.set_tooltip_text("Режим и библиотека обоев")

        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_size_request(POP_W, -1)
        box.pack_start(self._label("РЕЖИМ", "section-title"), False, False, 0)
        self.mode_radios = {}
        first = None
        for name in MODE_NAMES:
            radio = Gtk.RadioButton.new_with_label_from_widget(first, MODE_LABELS[name])
            first = first or radio
            radio.connect("toggled", self._on_mode_toggled, name)
            self.mode_radios[name] = radio
            box.pack_start(radio, False, False, 0)
        box.pack_start(self._label(LIBRARY_TITLE.upper(), "section-title"), False, False, 0)
        box.pack_start(self.lib_box, False, False, 0)
        pop.add(box)
        box.show_all()
        self.mode_radios[DEFAULT_MODE].set_active(True)
        btn.set_popover(pop)
        self.lib_popover = pop
        return btn

    def _on_mode_toggled(self, radio, name: str):
        """Кнопка и страница расходятся только через этот сигнал: снятие не режим."""
        if radio.get_active():
            self.set_mode(name)

    def set_mode(self, name: str):
        """Режим списка кнопки: остальные меняют страницу рельса, библиотека —
        место предпросмотра (правка 28.11, вечер, п. 3), поэтому рельс при ней
        остаётся таким, каким был."""
        self.library_mode = name == LIBRARY_MODE
        if not self.library_mode:
            self.pages.set_visible_child_name(name)
        self._apply_mode()
        self._say(f"режим: {name}")
        self._repaint()
        return False

    def current_mode(self) -> str:
        """Режим для логики окна, а не имя видимой страницы стека."""
        return LIBRARY_MODE if self.library_mode else self.pages.get_visible_child_name()

    def _apply_mode(self):
        """`applyMode` макета: рельс, холст ↔ сетка ковров и дека своего режима.

        Правка владельца 29.11 (ночь, вторая партия): в WallVault рельс скрыт целиком
        (`main.vault #railL { display:none }`), поэтому кадровая дека уступает место
        деке листания. Акцент деки нарезки больше не переименовывается: «поставить»
        живёт в своей деке и называется `WallPlace`.
        """
        lib = self.library_mode
        self.rail.set_visible(not lib)
        self.stage.set_visible(not lib)
        self.status_strip.set_visible(not lib)
        # Транспорт — про кадр: в «генерации» и «AI» ни фото, ни нарезки нет, а в
        # WallVault листают сетку, поэтому дека уходит целиком, а не резервирует
        # высоту (правка 28.11, п. 2 + 29.11).
        if not lib and self.current_mode() == "wallfit":
            self.deck.show()
        else:
            self.deck.hide()
        if lib:
            self.vault_deck.show()
        else:
            self.vault_deck.hide()
            self.lib_grid.hide()
        self.mode_btn.set_label(MODE_LABELS[self.current_mode()])
        # Судья один: `renderStatus` макета глушит WallSlice при rc 8, а не только
        # прогон нарезки (правка 29.11 — «фон не меняется никогда на отказе генератора»).
        self._apply_verdict()

    def deck_action(self):
        """Одна кнопка деки на два режима: в библиотеке она ставит, вне — режет."""
        if self.library_mode:
            self._apply_selected()
        else:
            self._slice_run()

    def _build_status(self):
        """Полоса под стадией: что нарисовано, чем ответила нарезка, по одному числу в строке.

        `#status` макета (329) — одна flex-строка `rc` + `.k` (`align-items:baseline`,
        `flex-wrap:wrap`), а не два ряда: второй ряд добавлял полосе 28 px и поднимал
        минимум колонки стадии с 326 до 368 px. Все три ярлыка однострочные
        с многоточием — перенос здесь означал бы вторую строку.
        """
        strip = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        strip.get_style_context().add_class("statusbar")

        line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.status_thumb = Gtk.Image()
        self.status_thumb.set_size_request(96, 42)
        line.pack_start(self.status_thumb, False, False, 0)
        # Порядок рядов = порядок span'ов `#status`: `#rc`, `.k #dsize`, последняя
        # строка. GTK снимает ширину с конца ряда, поэтому вердикт первым — иначе в
        # узком окне многоточие съедало причину rc 8 раньше «сейчас: …».
        self.verdict_label = Gtk.Label(label=RC_EMPTY)
        self.verdict_label.set_xalign(0)
        self.verdict_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.verdict_label.get_style_context().add_class("mono")
        line.pack_start(self.verdict_label, False, True, 0)
        self.dsize_label = Gtk.Label(label="")
        self.dsize_label.set_xalign(0)
        self.dsize_label.set_ellipsize(Pango.EllipsizeMode.END)
        # Ряд стадии уже 686 px при окне 1150: без потолка габарит стола выиграл бы
        # ширину у причины rc (замер 29.11 — 238 px против 394). В макете `.k` —
        # приглушённый `--dim`, и `flex-wrap` уносит его же; те же числа есть в
        # рельсе («стол …») и в таблице («кадр»), поэтому здесь он короче.
        self.dsize_label.set_max_width_chars(14)
        self.dsize_label.get_style_context().add_class("k")
        line.pack_start(self.dsize_label, False, False, 0)
        self.status_label = Gtk.Label(label="загрузка…")
        self.status_label.set_xalign(0)
        self.status_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.status_label.set_hexpand(True)
        line.pack_start(self.status_label, True, True, 0)
        strip.pack_start(line, False, False, 0)
        return strip

    # ------------------------------------------------------------------
    # Дека: транспорт под предпросмотром (правка 28.11, вечер, п. 2)

    def _build_deck(self):
        """Дека = `#deck`: панель кассетного плеера под холстом, без подписей.

        Сюда переехали `фото`, `папка`, `‹ ›`, счётчик папки и сама нарезка: в
        рельсе они были последними рядами и пропадали за складкой. Подписей нет по
        той же причине, по которой владелец просил убрать их вообще, — у каждой
        кнопки `title` на русском.

        Два ряда, как в макете: кнопки в своём, счётчик — во втором и по центру.
        Одной строю счётчик добавил бы панели свою ширину, а `deck_margins`
        центрирует панель целиком, поэтому ряд уехал бы от оси на половину этой
        ширины (замер 28.11, 21:26 — 66 px).
        """
        deck = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        deck.get_style_context().add_class("deck")
        # центр держат поля из `deskview.deck_margins`, а не `translateX(-50%)`
        deck.set_halign(Gtk.Align.CENTER)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.set_halign(Gtk.Align.CENTER)

        self.pick_photo_btn = self._deck_icon("image-x-generic-symbolic", "фото")
        self.pick_photo_btn.connect(
            "clicked", lambda *_: self._pick_file(self.slice_entry, save=False))
        self.pick_folder_btn = self._deck_icon("folder-open-symbolic", "папка")
        self.pick_folder_btn.connect("clicked", lambda *_: self._pick_folder())
        self.prev_btn = Gtk.Button(label="‹")
        self.prev_btn.set_tooltip_text("назад")
        self.next_btn = Gtk.Button(label="›")
        self.next_btn.set_tooltip_text("вперёд")
        for btn, delta in ((self.prev_btn, -1), (self.next_btn, 1)):
            btn.connect("clicked", lambda _w, d=delta: self._step_file(d))
            btn.set_sensitive(False)
        self.slice_run_btn = Gtk.Button(label="WallSlice")
        self.slice_run_btn.get_style_context().add_class("suggested-action")
        self.slice_run_btn.connect("clicked", lambda *_: self.deck_action())
        self.folder_count = self._label(slicer.count_label(0, 0, None), "dim")
        self.folder_count.set_halign(Gtk.Align.CENTER)

        for widget in (self.pick_photo_btn, self.pick_folder_btn, self._deck_sep(),
                       self.prev_btn, self.next_btn, self._deck_sep(),
                       self.slice_run_btn):
            row.pack_start(widget, False, False, 0)
        deck.pack_start(row, False, False, 0)
        deck.pack_start(self.folder_count, False, False, 0)
        # Дети видны всегда, а самой декой владеет `_apply_mode`. Порядок важен:
        # `show_all()` на виджете с поднятым `no_show_all` не показывает ничего
        # (проверено на GTK 3.24), поэтому ряд виден до того, как флаг поднят.
        deck.show_all()
        deck.set_no_show_all(True)
        return deck

    def _build_vault_deck(self) -> Gtk.Box:
        """Дека WallVault = `#vaultDeck`: «↑ WallPlace ↓» и счётчик страниц.

        Она отдельная, а не переписанная кадровая: транспорт деки относится к кадру.
        `фото` и `папка` сюда не переезжают — слова владельца: в WallVault источники
        подхватываются сами.
        """
        deck = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        deck.get_style_context().add_class("deck")
        # центр — по окну: в WallVault полей нет (`main.vault { padding:0 }`), а ось
        # стола в `_apply_gutters` отключена
        deck.set_halign(Gtk.Align.CENTER)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.set_halign(Gtk.Align.CENTER)
        self.vault_prev_btn = self._deck_icon("pan-up-symbolic", "вверх")
        self.vault_place_btn = Gtk.Button(label="WallPlace")
        self.vault_place_btn.get_style_context().add_class("suggested-action")
        self.vault_place_btn.set_tooltip_text("поставить выбранный ковёр на фон")
        self.vault_place_btn.connect("clicked", lambda *_: self._apply_selected())
        self.vault_next_btn = self._deck_icon("pan-down-symbolic", "вниз")
        for btn, delta in ((self.vault_prev_btn, -1), (self.vault_next_btn, 1)):
            btn.connect("clicked", lambda _w, d=delta: self._vault_page(d))
            btn.set_sensitive(False)
        self.vault_count = self._label("ковров не найдено", "dim")
        self.vault_count.set_halign(Gtk.Align.CENTER)

        for widget in (self.vault_prev_btn, self.vault_place_btn, self.vault_next_btn):
            row.pack_start(widget, False, False, 0)
        deck.pack_start(row, False, False, 0)
        deck.pack_start(self.vault_count, False, False, 0)
        # Порядок как в `_build_deck`: ряд виден до того, как поднят флаг, иначе
        # `show_all()` на виджете с `no_show_all` не показывает ничего.
        deck.show_all()
        deck.set_no_show_all(True)
        self.vault_place_btn.set_sensitive(False)
        return deck

    def _vault_page(self, delta: int):
        """`vaultPage`: страница сетки по четыре ковра; за границы её режет `_lib_page`.

        Перерисовка общая с предпросмотром (`_repaint`), иначе выбор ковра и счётчик
        разъедутся: сетка пересобирается именно там.
        """
        self.lib_page = self._lib_page() + delta
        self._repaint()

    def _deck_icon(self, icon: str, tip: str) -> Gtk.Button:
        """Кнопка деки с глифом вместо текста: `.gl.pic`/`.gl.dir` рисует рамки, не шрифт."""
        btn = Gtk.Button()
        btn.add(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
        btn.set_tooltip_text(tip)
        return btn

    @staticmethod
    def _deck_sep() -> Gtk.Separator:
        """`#deck .sep` — вертикальная черта между группами кнопок."""
        sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        sep.get_style_context().add_class("deck-sep")
        return sep

    # ------------------------------------------------------------------
    # Библиотека как режим: четыре ковра (правка 28.11, вечер, п. 3)

    def _build_library_grid(self) -> Gtk.Grid:
        """`#libGrid`: две колонки карточек на месте предпросмотра.

        `set_no_show_all` обязателен: `root.show_all()` на смене складки показал бы
        ковры вместе с холстом, и под четырьмя коврами лежал бы пятый, пустой.
        """
        grid = Gtk.Grid()
        grid.set_column_homogeneous(True)
        grid.set_row_homogeneous(True)
        grid.set_hexpand(True)
        grid.set_vexpand(True)
        grid.set_no_show_all(True)
        return grid

    def _lib_shown(self):
        """Ковры по фильтру = `libShown` макета: порядок списка, не алфавит папки."""
        query = (self.filter_entry.get_text() or "").strip().lower()
        return [item for item in self.items if not query
                or query in f"{item.path.name} {item.title} {item.style}".lower()]

    def _lib_page(self, total=None) -> int:
        """`libPage`: страница в границах списка.

        Срез обязателен: после удаления единственного ковра второй страницы не
        существует, а «вверх» вела бы в пустоту.
        """
        if total is None:
            total = len(self._lib_shown())
        pages = max(1, -(-total // LIB_CARPETS))
        self.lib_page = max(0, min(self.lib_page, pages - 1))
        return self.lib_page

    def _paint_library(self):
        """`paintLibGrid`: четыре ковра текущей страницы (правка 29.11, п. 2).

        Рамки считаются от того же стола, что и холст (`fit_mm` + `panel_boxes`),
        иначе ковёр разъедется с предпросмотром на первых же миллиметрах.
        """
        for child in self.lib_grid.get_children():
            self.lib_grid.remove(child)
        self.carpets = []
        gap = self.cm_px()
        self.lib_grid.set_column_spacing(gap)
        self.lib_grid.set_row_spacing(gap)
        shown = self._lib_shown()
        page = self._lib_page(len(shown))
        page_items = shown[page * LIB_CARPETS:(page + 1) * LIB_CARPETS]
        for pos, item in enumerate(page_items):
            self.lib_grid.attach(self._carpet_card(item), pos % 2, pos // 2, 1, 1)
            self.carpets.append(item)
        if not self.carpets:
            note = self._label("библиотека пуста: обоев в папке нет", "note")
            note.set_valign(Gtk.Align.START)
            self.lib_grid.attach(note, 0, 0, 2, 1)
        keep = {str(item.path) for item in shown}
        self._carpet_pixbufs = {k: v for k, v in self._carpet_pixbufs.items()
                                if k[0] in keep}
        # `show_all()` сам grid не показывает — за этим на нём и стоит `no_show_all`.
        # Поэтому дети раскрываются по одному, а сетку выводит в видимые `show()`.
        for child in self.lib_grid.get_children():
            child.show_all()
        self.lib_grid.show()
        self._sync_vault(len(shown))

    def _sync_vault(self, total: int):
        """`syncVault`: счётчик «ковры 5–8 из 9 · страница 2 из 3», границы листания.

        WallPlace живёт ровно тем же, чем жил акцент деки в библиотеке: выбором
        ковра. rc 8 нарезки к нему отношения не имеет.
        """
        pages = max(1, -(-total // LIB_CARPETS))
        self.vault_prev_btn.set_sensitive(self.lib_page > 0)
        self.vault_next_btn.set_sensitive(self.lib_page < pages - 1)
        first = self.lib_page * LIB_CARPETS + 1 if total else 0
        last = min(total, (self.lib_page + 1) * LIB_CARPETS)
        self.vault_count.set_text(
            f"ковры {first}–{last} из {total} · страница {self.lib_page + 1} из {pages}"
            if total else "ковров не найдено")
        self.vault_place_btn.set_sensitive(self.selected is not None)

    def _carpet_card(self, item) -> Gtk.EventBox:
        """Карточка ковра: метка происхождения сверху, мини-стол под ней."""
        card = Gtk.EventBox()
        card.get_style_context().add_class("libitem")
        if item is self.selected:
            card.get_style_context().add_class("on")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        badge = Gtk.Label(label=origin_badge(item, item is self.selected))
        badge.set_xalign(0)
        badge.set_ellipsize(Pango.EllipsizeMode.END)
        badge.get_style_context().add_class("libbadge")
        area = Gtk.DrawingArea()
        area.set_hexpand(True)
        area.set_vexpand(True)
        area.set_size_request(-1, deskview.STAGE_MIN_H)
        area.connect("draw", self._on_carpet_draw, item)
        box.pack_start(badge, False, False, 0)
        box.pack_start(area, True, True, 0)
        card.add(box)
        card.connect("button-press-event", lambda *_: self.pick_carpet(item))
        return card

    def pick_carpet(self, item):
        """Клик по ковру = выбор обоев: `it.onclick = () => pickLib(o.i)`.

        Перерисовка сетки — внутри `select_item` → `_repaint`, поэтому здесь только
        прогон выбора: иначе карточки собирались бы дважды на каждый клик.
        """
        self.select_item(item)
        return True

    def _on_carpet_draw(self, area, cr, item):
        alloc = area.get_allocation()
        desk = self.desk
        if desk is None:
            return False
        view = deskview.fit_mm(desk, alloc.width, alloc.height)
        cr.set_source_rgb(*_rgb("#0d0f12"))
        cr.rectangle(view.x(desk.left_mm), view.y(desk.top_mm),
                     desk.width_mm * view.scale, desk.height_mm * view.scale)
        cr.fill()
        boxes = deskview.panel_boxes(desk, view)
        image = self._carpet_image(item, int(desk.width_mm * view.scale))
        if image is not None:
            pixbuf, k = image
            for box in boxes:
                self._blit(cr, pixbuf, box, tuple(v * k for v in box.crop))
        cr.set_line_width(1)
        cr.set_source_rgb(*_rgb("#4ec27f"))
        for box in boxes:
            cr.rectangle(box.x, box.y, box.w, box.h)
            cr.stroke()
        return False

    def _carpet_image(self, item, box_w: int):
        """Полотно обоев, уменьшенное под карточку: полный растр на четыре ковра — сотни МиБ.

        Окна панелей (`panel.canvas`) заданы в пикселях холста, поэтому вместе с
        картинкой возвращается множитель: `_blit` должен кроить уже уменьшенное
        полотно тем же числом, а не тем, что просили у GdkPixbuf.
        """
        desk = self.desk
        w = max(64, int(box_w))
        key = (str(item.path), w)
        if key not in self._carpet_pixbufs:
            self._carpet_pixbufs[key] = _pixbuf(
                item.path, w, max(1, round(w * desk.canvas_h / desk.canvas_w)))
        pixbuf = self._carpet_pixbufs[key]
        if pixbuf is None:
            return None
        return pixbuf, pixbuf.get_width() / desk.canvas_w

    def _section(self, title: str, parent: Gtk.Widget = None) -> Gtk.Box:
        """Блок рельса; пустой `title` — блок без заголовка, как в макете.

        Таблица «что видно» лежит в своём `<section>` без `<h2>` (306–308), поэтому
        и в окне у неё нет титула: заголовок, которого нет в макете, — расхождение.
        """
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        if title:
            head = Gtk.Label(label=title.upper())
            head.get_style_context().add_class("section-title")
            head.set_xalign(0)
            box.pack_start(head, False, False, 0)
        (parent if parent is not None else self.rail).pack_start(box, False, False, 0)
        box.show_all()
        return box

    def _row(self, box: Gtk.Box, *widgets) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.get_style_context().add_class("row")
        for w in widgets:
            row.pack_start(w, True, True, 0)
        box.pack_start(row, False, False, 0)
        return row

    def _label(self, text: str, cls: str = "note") -> Gtk.Label:
        label = Gtk.Label(label=text)
        label.set_xalign(0)
        label.set_line_wrap(True)
        label.get_style_context().add_class(cls)
        return label

    def _apply_layout(self, width: int, height: int):
        """Складка как `@media (max-width:1080px)`: рельс сверху, стадия ниже.

        Стадию не просим ничего: `set_size_request` — это минимум, и с минимумом
        2/3 высоты окно нельзя было бы уменьшить. Рельс держит полосу
        `deskview.rail_height`, всё остальное забирает стадия через vexpand — ровно
        как `1fr`/`2fr` в CSS. В полосе остаются только страницы режимов: библиотека
        с тех пор живёт в списке шапки и высоту рельса не отнимает.
        """
        folded = deskview.is_folded(width)
        if folded == self._folded:
            if folded:
                self.rail.set_size_request(-1, deskview.rail_height(height))
            self._apply_gutters()
            return
        self._folded = folded
        for child in self.root.get_children():
            self.root.remove(child)
        self.rail_scroll.set_size_request(-1, -1)
        if folded:
            self.root.set_orientation(Gtk.Orientation.VERTICAL)
            self.rail.set_size_request(-1, deskview.rail_height(height))
        else:
            self.root.set_orientation(Gtk.Orientation.HORIZONTAL)
            self.rail.set_size_request(deskview.RAIL_W, -1)
        self.stage_column.set_size_request(-1, -1)
        self.root.pack_start(self.rail, False, False, 0)
        self.root.pack_start(self.stage_column, True, True, 0)
        self.root.show_all()
        # `show_all` показыв бы и сетку ковров, и холст под ней: режим применяем
        # после него, иначе в библиотеке под коврами остался бы пустой холст.
        self._apply_mode()
        self._apply_gutters()
        self._repaint()

    def cm_px(self) -> int:
        """Сантиметр стола в пикселях окна (`--cm` макета), целыми.

        До замера стола числа нет — берётся зафиксированное в макете 32 px; с
        аппаратных 96 dpi вышли бы 38 px вместо измеренных 32, и «1 см от края»
        превратился бы в 1,2 см.
        """
        return round(deskview.cm_px(self.desk)) if self.desk is not None else deskview.CM_DEFAULT

    def _stage_box(self) -> tuple[int, int]:
        """Последний видимый размер стадии.

        В режиме библиотеки холст свёрнут, а ось деки обязана остаться той же, что
        была в предпросмотре: в макете за это отвечает `--axis`, который `syncAxis`
        пишет из последнего `draw()` и в библиотеке не трогает.
        """
        alloc = self.stage.get_allocation()
        if alloc.width > 1 and alloc.height > 1:
            self._stage_size = (alloc.width, alloc.height)
        return self._stage_size

    def _apply_gutters(self):
        """Поля `main { gap:var(--cm); padding:0 var(--cm) }` и ось деки (п. 1–2).

        Три поля по одному сантиметру — край окна, рельс↔предпросмотр, правый край —
        и дека центром на оси центрального монитора. Считается раз на аллокацию и
        только при изменении числа: `set_margin*` сам провоцирует следующую
        аллокацию, и без проверки раскрутился бы цикл.

        В WallVault полей нет вовсе (`main.vault { padding:0 }`), а центром служит
        окно: рельса там нет, и ось стола уводила бы деку вбок.
        """
        cm = 0 if self.library_mode else self.cm_px()
        if self.root.get_spacing() != cm:
            self.root.set_spacing(cm)
            self.root.set_margin_start(cm)
            self.root.set_margin_end(cm)
        if self.library_mode:
            return
        stage_w, stage_h = self._stage_box()
        if self.desk is None or stage_w < 2 or stage_h < 2:
            return
        axis = deskview.deck_axis_x(stage_w, stage_h, self.desk)
        margins = deskview.deck_margins(stage_w, axis)
        if (self.deck.get_margin_start(), self.deck.get_margin_end()) != margins:
            self.deck.set_margin_start(margins[0])
            self.deck.set_margin_end(margins[1])

    def _on_size_allocate(self, _widget, alloc):
        self._apply_layout(alloc.width, alloc.height)
        return False

    # ------------------------------------------------------------------
    # Стадия: стол в миллиметрах

    def _enable_drop(self):
        target = Gtk.TargetEntry.new("text/uri-list", 0, 0)
        self.stage.drag_dest_set(Gtk.DestDefaults.ALL, [target], Gdk.DragAction.COPY)
        self.stage.connect("drag-data-received", self._on_drop)

    def _on_drop(self, _widget, _ctx, _x, _y, data, _info, _time):
        uris = data.get_uris()
        if not uris:
            return
        # Как `onDrop` в макете: сброшенные файлы становятся новым списком, а не
        # дописываются в папку, с которой человек мог не иметь дела.
        images = []
        for uri in uris:
            filename, _host = GLib.filename_from_uri(uri)
            if filename:
                images.append(Path(filename))
        images = [p for p in images if p.is_file() and slicer.is_image(p)]
        if not images:
            return
        self.folder_files = images
        self.folder_index = 0
        self.folder_root = None
        self._show_photo(images[0])
        self._slice_run()

    def _current_desk(self):
        if self.desk is None and not self.desk_failed:
            try:
                self.desk = wallfit.probe(Path(self.layout_path))
                self.desk_failed = False
                self.desk_error = ""
            except (wallfit.WallfitMissing, wallfit.WallfitRefused,
                      wallfit.WallfitGeometry) as exc:
                # W-008: отказ кэшируется — redraw стадии не запускает probe заново.
                self.desk_failed = True
                self.desk_error = f"стол не измерен: {exc}"
                self._say(self.desk_error)
            else:
                # Стол известен только теперь, а поля деки считались по полосе без
                # него: без пересчёта ряд остаётся на центре полосы (+3,7 px на
                # тестовом окне 960).
                self._apply_gutters()
        if self.desk is None and self.desk_failed and self.desk_error:
            self._say(self.desk_error)
        return self.desk

    def _source_pixbuf(self):
        """Что показывать на панелях: предпросмотр, а если его нет — живой фон.

        `preview` пишет и выбор обоев в библиотеке, и листание папки: стадия always
        показывает то, до чего пользователь дотронулся последним.
        """
        path = self.preview if self.preview and self.preview.is_file() else \
            (self.selected.path if self.selected else desktop.current_path())
        if path is None or not path.is_file():
            return None
        if self.pixmap is not None and self.pixmap_path == path:
            return self.pixmap
        try:
            self.pixmap = GdkPixbuf.Pixbuf.new_from_file(str(path))
        except Exception:
            return None
        self.pixmap_path = path
        return self.pixmap

    def _is_frame_photo(self, path) -> bool:
        """Кроп относится только к фото из поля «фото»: готовые обои кроить второй раз нельзя."""
        raw = (self.slice_entry.get_text() or "").strip()
        return bool(raw) and path is not None and Path(raw).expanduser() == Path(path)

    def _frame_crop(self, desk, pixbuf):
        """Кадр по полям секции, или None, если стадия показывает не фото под нарезку.

        Поля и есть кадр: правка «масштаба» руками и тяга мышью дают один рисунок
        и один рецепт. Исключение одно, и оно видно: неразобранное поле окно
        игнорирует, как `onMpp` в макете (1748), а не пересаживает кадр на правило
        «по краям стола» молча (рецензия 29.11, §3.1).
        """
        if desk is None or pixbuf is None:
            return None
        if self.current_mode() != "wallfit":
            return None
        if not self._is_frame_photo(self.preview):
            return None
        values = self._kept_fields()
        return deskview.crop_from_fields(
            desk, pixbuf.get_width(), pixbuf.get_height(),
            mm_per_px=values.get("mm_per_px", ""), focus=values.get("focus", ""),
            shift=values.get("shift", ""))

    def _kept_fields(self) -> dict[str, str]:
        """Значения полей кадра, которыми окно считает сейчас.

        Разобранное поле запоминается; неразобранное остаётся в виджете (его печатал
        человек, и стирать его окно не вправе), помечается классом `bad` и в расчёт
        попадает в прежнем виде — иначе статус печатал масштаб, которого в поле нет.
        """
        values = {key: self._field_text(self.slice_fields[key])
                  for key in deskview.FRAME_FIELDS if key in self.slice_fields}
        bad = set(deskview.bad_frame_fields(**values))
        for key in values:
            ctx = self.slice_fields[key].get_style_context()
            ctx.remove_class("good")
            ctx.remove_class("bad")
            if key in bad:
                ctx.add_class("bad")
            else:
                self._frame_ok[key] = values[key]
        for key in bad:
            values[key] = self._frame_ok.get(key, "")
        return values

    def _paint_plan(self, area, desk, pixbuf):
        """Вся геометрия стадии за один проход: (вид, стёкла панелей, кадр, окна канвы).

        Кадр нарезки — не None — рисуется на стадии целиком: только так за зелёными
        рамками видно то, что отрежется (правка владельца 28.11.2026, п. 3). Готовые
        обои кадра не имеют, и каждая панель берёт своё окно канвы.
        """
        alloc = area.get_allocation()
        view = deskview.fit_mm(desk, alloc.width, alloc.height)
        boxes = deskview.panel_boxes(desk, view)
        crop = self._frame_crop(desk, pixbuf)
        if crop is None:
            return view, boxes, None, [(box, box.crop) for box in boxes]
        mm = crop.photo_rect(desk, pixbuf.get_width(), pixbuf.get_height())
        photo = deskview.Rect(view.x(mm.x), view.y(mm.y), mm.w * view.scale,
                              mm.h * view.scale)
        return view, boxes, (crop, photo), []

    def _apply_crop(self, crop):
        """Кадр обратно в поля: секция обещает то же, что рисует стадия.

        `--focus` и `--gravity` несовместимы (движок отдаёт rc 2), поэтому рецепт
        тяги — фокус `0,0` и абсолютный сдвиг, а якорь снимается.
        """
        fields = crop.to_fields()
        for key in ("mm_per_px", "focus", "shift"):
            self.slice_fields[key].set_text(fields[key])
        gravity = self.slice_fields["gravity"]
        if isinstance(gravity, Gtk.ComboBoxText) and gravity.get_active_id():
            gravity.set_active_id("")

    @staticmethod
    def _crop_key(crop) -> tuple:
        """Кадр как напечатанный рецепт: три поля секции, им же и сверяются метки."""
        fields = crop.to_fields()
        return tuple(fields[key] for key in ("mm_per_px", "focus", "shift"))

    def _begin_gesture(self, quiet_ms: int = 0):
        """Тяга или колесо начались: стадия переходит на быстрый кадр.

        Тяга гасится release'ом (GTK держит захват кнопки, поэтому он приходит и
        за пределами окна), колесо — тишиной в `quiet_ms`: release у него нет.
        """
        self._gesture = True
        if self._gesture_timer:
            GLib.Source.remove(self._gesture_timer)
            self._gesture_timer = 0
        if quiet_ms:
            self._gesture_timer = GLib.timeout_add(quiet_ms, self._end_gesture)

    def _end_gesture(self):
        """Жест кончился: возвращаем полный источник, GOOD-фильтр и превью.

        Возвращает False — как одноразовый источник GLib, чтобы тот же метод
        работал и из release, и из таймера тишины.
        """
        if self._gesture_timer:
            GLib.Source.remove(self._gesture_timer)
            self._gesture_timer = 0
        was, self._gesture = self._gesture, False
        if was:
            self._repaint()
        return False

    def _lod_pixbuf(self):
        """Уменьшенная копия полотна для кадра жеста, None — если копировать нечего.

        Цена блита считается мегапикселями ИСТОЧНИКА, а не стадии: конверсия
        pixbuf→surface и сэмплирование проходят по всему полотну. Копия привязана
        к объекту источника, поэтому любая перезагрузка картинки её сбрасывает,
        и пересобирается один раз на картинку, а не на кадр.
        """
        src = self.pixmap
        if src is None:
            return None
        w, h = src.get_width(), src.get_height()
        if max(w, h) <= LOD_MAX_PX:
            return None
        if self._lod is not None and self._lod_src is src:
            return self._lod
        k = LOD_MAX_PX / float(max(w, h))
        self._lod_src = src
        self._lod = src.scale_simple(max(1, int(w * k)), max(1, int(h * k)),
                                     GdkPixbuf.InterpType.NEAREST)
        return self._lod

    def _blit_filter(self):
        """Фильтр источника: FAST только пока рука ведёт, в покое — GOOD.

        Замер (6000x4000, стадия 700x500): GOOD 127,86 мс, FAST 62,64 мс, BEST
        1247,47 мс — BEST здесь не вариант ни при каком вкусе владельца.
        """
        return cairo.FILTER_FAST if self._gesture else cairo.FILTER_GOOD

    def _on_stage_press(self, area, event):
        if event.button != 1:
            return False
        desk, pixbuf = self._current_desk(), self._source_pixbuf()
        crop = self._frame_crop(desk, pixbuf)
        if crop is None:
            return False
        self._drag = (event.x, event.y, crop)
        self._begin_gesture()
        return True

    def _on_stage_motion(self, area, event):
        if self._drag is None:
            return False
        if not (event.state & Gdk.ModifierType.BUTTON1_MASK):
            self._drag = None
            self._end_gesture()
            return False
        desk, pixbuf = self._current_desk(), self._source_pixbuf()
        if desk is None or pixbuf is None:
            return False
        start_x, start_y, start = self._drag
        view = deskview.fit_mm(desk, area.get_allocation().width,
                               area.get_allocation().height)
        raw = start.pan((event.x - start_x) / view.scale, (event.y - start_y) / view.scale)
        snap = raw.snap(desk, pixbuf.get_width(), pixbuf.get_height())
        self._apply_crop(snap.view)
        self.snap_marks = snap.marks
        self._snap_key = self._crop_key(snap.view)
        self._repaint()
        return True

    def _on_stage_release(self, area, event):
        if self._drag is None:
            return False
        self._drag = None
        if self._gesture:
            self._end_gesture()      # он же и перерисует: кадр с полного источника
        else:
            self._repaint()
        return True

    def _on_stage_scroll(self, area, event):
        desk, pixbuf = self._current_desk(), self._source_pixbuf()
        crop = self._frame_crop(desk, pixbuf)
        if crop is None:
            return False
        notches = getattr(event, "delta_y", 0.0) or {
            Gdk.ScrollDirection.UP: -1.0, Gdk.ScrollDirection.DOWN: 1.0}.get(
                event.direction, 0.0)
        view = deskview.fit_mm(desk, area.get_allocation().width,
                               area.get_allocation().height)
        rel_x = (event.x - view.ox) / view.scale - desk.left_mm
        rel_y = (event.y - view.oy) / view.scale - desk.top_mm
        self._begin_gesture(GESTURE_QUIET_MS)   # до полей: их changed зовёт _repaint
        self._apply_crop(crop.zoom_at(deskview.wheel_step(notches), rel_x, rel_y))
        self._repaint()
        return True

    def _on_stage_draw(self, area, cr):
        alloc = area.get_allocation()
        cr.set_source_rgb(*_rgb("#14161a"))
        cr.rectangle(0, 0, alloc.width, alloc.height)
        cr.fill()
        cr.select_font_face("system-ui")
        desk = self._current_desk()
        if desk is None:
            return False
        pixbuf = self._source_pixbuf()
        if pixbuf is None:
            cr.set_source_rgb(*_rgb("#8b93a1"))
            cr.set_font_size(12)
            cr.move_to(24, 40)
            cr.show_text("перетащите изображение на стадию")
            return False
        view, boxes, frame, windows = self._paint_plan(area, desk, pixbuf)
        # Вердикт по панелям есть только у кадра нарезки: у готовых обоев своего
        # окна нет, и рамки остаются зелёными.
        covered = None
        if frame is not None:
            sum_ = deskview.summary(desk, frame[0], pixbuf.get_width(),
                                    pixbuf.get_height())
            covered = [p.covered for p in sum_.plan]
        filt = self._blit_filter()
        if frame is None:
            for box, src in windows:
                self._blit(cr, pixbuf, box, src, filt)
        else:
            # порядок как в макете: кадр целиком, поверх — штриховка «вне кадра»
            # и вуаль «отрежется». На жесту целиком = LOD-копия: геометрия кадра
            # считается по полному полотну, а кладётся та же картинка мельче.
            shown = pixbuf
            if self._gesture:
                lod = self._lod_pixbuf()
                if lod is not None:
                    shown = lod
            self._blit(cr, shown, frame[1],
                       (0, 0, shown.get_width(), shown.get_height()), filt)
            self._hatch_outside(cr, boxes, frame[1])
            if self.cut_toggle.get_active():
                self._cut_veil(cr, frame[1], boxes)
        for i, (panel, box) in enumerate(zip(desk.panels, boxes)):
            # рамка корпуса — снаружи стекла, как безель в оболочке
            if box.bezel > 0.5:
                cr.set_line_width(1)
                cr.set_source_rgb(*_rgb("#2b2f37"))
                cr.rectangle(box.x - box.bezel, box.y - box.bezel,
                             box.w + 2 * box.bezel, box.h + 2 * box.bezel)
                cr.stroke()
            cr.set_line_width(2)
            cr.set_source_rgb(*_rgb("#4ec27f" if not covered or covered[i]
                                    else "#ff6b57"))
            cr.rectangle(box.x, box.y, box.w, box.h)
            cr.stroke()
            if not self.labels_toggle.get_active():
                continue
            cr.set_source_rgb(*_rgb("#eef2f8"))
            cr.set_font_size(11)
            cr.move_to(box.x + 6, box.y + 14)
            cr.show_text(f"{panel.name} {panel.canvas[2]}x{panel.canvas[3]} px  "
                         f"{panel.mm_rect[2]:.0f}x{panel.mm_rect[3]:.0f} мм")
            if covered is None:
                continue
            cr.move_to(box.x + 6, box.y + 27)
            cr.show_text(deskview.cover_label(sum_.plan[i], ": ", 0) +
                         ("" if covered[i] else " мм"))
        cr.set_source_rgb(*_rgb("#8b93a1"))
        cr.set_dash([5, 4])
        cr.set_line_width(1)
        cr.rectangle(view.x(desk.left_mm), view.y(desk.top_mm),
                     desk.width_mm * view.scale, desk.height_mm * view.scale)
        cr.stroke()
        cr.set_dash([])
        if frame is not None:
            self._draw_snap_marks(cr, view, desk, frame[0])
        return False

    def _draw_snap_marks(self, cr, view, desk, crop):
        """Метки прилипания как `for (const m of S.snapMark)` в макете (752).

        Линия идёт ровно по краю панели, к которому встал кадр. Метки относятся к
        последней тяге, поэтому гасятся любым другим изменением кадра — в макете за
        это отвечают `S.snapMark = []` в `onZoom`, `onMpp` и загрузке файла, а здесь
        состояние кадра не дублируется: сверяется напечатанный рецепт.
        """
        if not self.snap_marks or self._snap_key != self._crop_key(crop):
            return
        cr.set_line_width(1)
        cr.set_source_rgb(*_rgb("#ff4fd8"))
        for mark in self.snap_marks:
            cr.new_path()
            if mark.axis == "x":
                cr.move_to(view.x(mark.mm) + 0.5, view.y(desk.top_mm))
                cr.line_to(view.x(mark.mm) + 0.5, view.y(desk.top_mm + desk.height_mm))
            else:
                cr.move_to(view.x(desk.left_mm), view.y(mark.mm) + 0.5)
                cr.line_to(view.x(desk.left_mm + desk.width_mm), view.y(mark.mm) + 0.5)
            cr.stroke()

    def _blit(self, cr, pixbuf, target, src, filt=None):
        """Окно полотна `src` — в прямоугольник стадии `target`, как blit в оболочке.

        `filt` — фильтр источника: FAST на жесту, GOOD в покое. Без фильтра cairo
        берёт GOOD всегда, и на большом полотне именно он даёт 97…99 % кадра.
        """
        x, y, w, h = src
        if w <= 0 or h <= 0 or target.w < 1 or target.h < 1:
            return
        sx, sy = target.w / w, target.h / h
        cr.save()
        cr.rectangle(target.x, target.y, target.w, target.h)
        cr.clip()
        cr.scale(sx, sy)
        Gdk.cairo_set_source_pixbuf(cr, pixbuf, target.x / sx - x, target.y / sy - y)
        if filt is not None:
            cr.get_source().set_filter(filt)
        cr.paint()
        cr.restore()

    def _mask(self, cr, paint, holes, alpha: float):
        """`mask()` макета (810): закрасить своё, затем вырезать `holes` и положить слоем.

        Черёд `FILL_RULE_EVEN_ODD` даёт не это: пересечение двух прямоугольников в
        нём снимается, а всё, что попало в список один раз, красится. Для штриховки
        это переворот — кадр, выступающий за стол, покрывается полосами там, где
        «вне кадра» нет ничего (замер 29.11: (122, 22, 21) вместо (122, 8, 10)).
        Группа с `OPERATOR_CLEAR` — тот же `destination-out`, что в макете.
        """
        cr.save()
        cr.push_group()
        paint(cr)
        if holes:
            cr.set_operator(cairo.OPERATOR_CLEAR)
            cr.set_source_rgba(0, 0, 0, 1)
            for box in holes:
                cr.rectangle(box.x, box.y, box.w, box.h)
            cr.fill()
            cr.set_operator(cairo.OPERATOR_OVER)
        cr.pop_group_to_source()
        cr.paint_with_alpha(alpha)
        cr.restore()

    def _hatch_outside(self, cr, boxes, photo):
        """Штриховка «стол вне кадра» = `mask(c => hatch(c), mmR, [photo])` при alpha .55.

        Слой рисуется всегда: с R162 у него нет кнопки — при накрытом столе область
        пуста, а нужна полоса ровно там, где отказ rc 8. Группой, а не полупрозрачным
        источником, иначе в пересечении линий альфа сложилась бы дважды.
        """
        pattern = self._hatch_pattern()

        def paint(c):
            c.set_source(pattern)
            for box in boxes:
                c.rectangle(box.x, box.y, box.w, box.h)
            c.fill()

        self._mask(cr, paint, [photo], HATCH_ALPHA)

    def _cut_veil(self, cr, photo, boxes):
        """Слой «это отрежется»: кадр вне стёкол темнеет, но остаётся видимым.

        В макете это `mask("#0d0f12", [photo], mmR)` при `globalAlpha = .55`; дырки
        в панелях делает `destination-out`, а не второй проход рисования.
        """

        def paint(c):
            c.set_source_rgb(*_rgb(CUT_VEIL))
            c.rectangle(photo.x, photo.y, photo.w, photo.h)
            c.fill()

        self._mask(cr, paint, boxes, CUT_VEIL_ALPHA)

    def _hatch_pattern(self):
        """Тайл 12×12 с двумя диагоналями — те же отрезки, что `hatch()` макета (832)."""
        tile = cairo.ImageSurface(cairo.FORMAT_ARGB32, HATCH_TILE, HATCH_TILE)
        t = cairo.Context(tile)
        t.set_source_rgb(*_rgb(HATCH_COLOR))
        t.set_line_width(HATCH_WIDTH)
        t.move_to(-4, 8)
        t.line_to(8, -4)
        t.stroke()
        t.move_to(4, 16)
        t.line_to(16, 4)
        t.stroke()
        tile.flush()
        pattern = cairo.SurfacePattern(tile)
        pattern.set_extend(cairo.EXTEND_REPEAT)
        return pattern

    def _on_thumb_draw(self, area, cr):
        """Превью кадра 160×90: весь кадр, окно стола ярче, рамка — по вердикту отказa.

        Повторяет `drawThumb` макета: затемнение вне окна стола — те же `#0000008c`,
        цвет рамки — та же дверь `rcOf`, а не отдельное мнение окна.
        """
        alloc = area.get_allocation()
        cr.set_source_rgb(*_rgb("#101318"))
        cr.rectangle(0, 0, alloc.width, alloc.height)
        cr.fill()
        desk, pixbuf = self._current_desk(), self._source_pixbuf()
        crop = self._frame_crop(desk, pixbuf)
        if desk is None or pixbuf is None or crop is None:
            return False
        img_w, img_h = pixbuf.get_width(), pixbuf.get_height()
        k = min(alloc.width / img_w, alloc.height / img_h)
        cr.save()
        cr.translate((alloc.width - img_w * k) / 2, (alloc.height - img_h * k) / 2)
        cr.scale(k, k)
        # Превью не перерисовывается на кадрах жеста (`_repaint` его не дергает),
        # но expose от чужого окна никто не отменял: замер 31.12 — 87,63 мс из
        # 93,14 мс случайного кадра приходят отсюда. Геометрия окна стола считается
        # по полному полотну, мельче кладётся только картинка.
        shown = pixbuf
        if self._gesture:
            lod = self._lod_pixbuf()
            if lod is not None:
                shown = lod
        Gdk.cairo_set_source_pixbuf(cr, shown, 0, 0)
        filt = self._blit_filter()
        if filt is not None:
            cr.get_source().set_filter(filt)
        cr.paint()
        cr.restore()
        rect = deskview.thumb_rect(desk, crop, img_w, img_h, alloc.width, alloc.height)
        cr.set_source_rgba(0.0, 0.0, 0.0, THUMB_DIM)
        cr.rectangle(0, 0, alloc.width, rect.y)
        cr.rectangle(0, rect.y, rect.x, rect.h)
        cr.rectangle(rect.x + rect.w, rect.y, alloc.width - rect.x - rect.w, rect.h)
        cr.rectangle(0, rect.y + rect.h, alloc.width, alloc.height - rect.y - rect.h)
        cr.fill()
        cr.set_line_width(2)
        cr.set_source_rgb(*_rgb("#ff6b57" if self._refuses(desk, crop, img_w, img_h)
                                else "#4ec27f"))
        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.stroke()
        return False

    def _refuses(self, desk, crop, img_w, img_h) -> bool:
        """Отказ — те же две двери, что у CLI: непокрытый стол или потолок растяжения."""
        return deskview.refuses(desk, crop, img_w, img_h, self._allow_upscale())

    def _repaint(self):
        """Стадия, превью и ковры показывают один кадр — перерисовывать их вместе.

        Сетка перерисовывается пересборкой: карточек четыре, а метка «выбран» и
        зелёная рамка сидят на виджетах, которым `queue_draw` ничего не скажет.

        На жесту превью молчит: его блит стоит те же мегапиксели источника, что и
        стадия (9,29 мс на 1280x1024, 87,63 мс на 6000x4000), а читают его тогда,
        когда рука уже лежит.
        """
        self.stage.queue_draw()
        if not self._gesture:
            self.thumb.queue_draw()
        self._sync_thumb_note()
        self._apply_verdict()
        # Стол мог измениться между аллокациями (`_current_desk`, «переснять стол»),
        # а поля деки считаются именно по нему: без пересчёта здесь ряд остаётся
        # на центре полосы до следующего размера окна.
        self._apply_gutters()
        if self.library_mode:
            self._paint_library()

    def _sync_thumb_note(self):
        """Подпись рядом с превью = `srcNote` макета: чем кадр платит за размер стола.

        `self.desk`, а не `_current_desk()`: подпись обновляется и на пустое окно,
        а стол ради строки текста снимать subprocess'ом нельзя.
        """
        pixbuf = self._source_pixbuf()
        crop = self._frame_crop(self.desk, pixbuf)
        if self.desk is None or pixbuf is None or crop is None:
            self.thumb_note.set_text("")
            return
        self.thumb_note.set_text(
            f"{pixbuf.get_width()}×{pixbuf.get_height()} px · "
            f"{crop.mm_per_px:.4f} мм/px · растяжение {deskview.upscale(self.desk, crop):.2f}×")

    # ------------------------------------------------------------------
    # Вердикт движка: строка `rc`, тумблеры слоёв, таблица «что видно»

    def _verdict_state(self):
        """`(стол, кадр, ширина, высота, имя)` кадра под нарезку или None.

        Стадия показывает и живые обои, и выбор из библиотеки: вердикт есть
        только у кадра нарезки — у готового коврика своего окна нет.
        """
        desk = self._current_desk()
        pixbuf = self._source_pixbuf()
        crop = self._frame_crop(desk, pixbuf)
        if desk is None or pixbuf is None or crop is None:
            return None
        return desk, crop, pixbuf.get_width(), pixbuf.get_height(), self.preview.name

    def _allow_upscale(self) -> float:
        """Поле `--allow-upscale` секции: окно судит тем же потолком, что и CLI."""
        text = self._kept_fields().get("allow_upscale", "")
        value = deskview.parse_num(text)
        return deskview.MAX_UPSCALE if value is None else value

    def _set_verdict_class(self, cls: str):
        ctx = self.verdict_label.get_style_context()
        for old in ("good", "bad"):
            ctx.remove_class(old)
        if cls:
            ctx.add_class(cls)

    def _apply_verdict(self):
        """`renderStatus` (1001) + `renderRead` (1053): один судья на строку, таблицу и кнопку.

        Кнопка сохраняет ровно то, что обещает статус: при rc 8 `wallfit fit`
        файла не пишет, и окно в этом случае тоже не даёт ни резать, ни ставить.
        """
        state = self._verdict_state()
        desk = self._current_desk()
        self.dsize_label.set_text(deskview.desk_size_text(desk) if desk is not None else "")
        allow = self._allow_upscale()
        canvas = f"{desk.canvas_w}×{desk.canvas_h}" if desk is not None else ""
        if state is None:
            self._set_verdict_class("")
            self.verdict_label.set_text(RC_EMPTY)
            self._sync_read([("кадр", "не загружен", "")])
            rc, name = 8, ""
        else:
            _, crop, img_w, img_h, name = state
            sum_ = deskview.summary(desk, crop, img_w, img_h)
            rc = deskview.rc_of(sum_, allow)
            self._set_verdict_class("good" if not rc else "bad")
            self.verdict_label.set_text(deskview.status_text(sum_, allow))
            self._sync_read(deskview.read_rows(sum_, img_w, img_h, name, allow))
        if self._slicing:
            self.slice_run_btn.set_tooltip_text("нарезать кадр движком wallfit")
            self.slice_run_btn.set_sensitive(False)
            return
        if state is None:
            tip = deskview.NO_FRAME
        elif rc:
            tip = deskview.NO_FILE
        else:
            tip = deskview.save_tip(canvas)
        self.slice_run_btn.set_tooltip_text(tip)
        self.slice_run_btn.set_sensitive(not rc)
        self.save_note.set_text(
            deskview.RC8_NOTE if rc else
            deskview.slice_note(canvas, name, str(self.cfg.sliced_path)))

    def read_rows(self):
        """Что напечатано в таблице «что видно» — ярлык и значение по порядку макета."""
        return [(key, label.get_text()) for key, label in self.read_cells.items()
                if label.get_text()]

    def _sync_read(self, rows):
        shown = {key: (value, cls) for key, value, cls in rows}
        for key, label in self.read_cells.items():
            value, cls = shown.get(key, ("", ""))
            label.set_text(value)
            # макет прячет обрезанное значение в `title` (1044, 1076), а не переносит
            # строку: `td { white-space:nowrap; text-overflow:ellipsis }`
            label.set_tooltip_text(value)
            ctx = label.get_style_context()
            for old in ("good", "bad"):
                ctx.remove_class(old)
            if cls:
                ctx.add_class(cls)

    def _build_layers_section(self):
        """Секция `слои` (285): тумблеры «обрезать» и «подписи», оба включены.

        Кнопки, а не чекбоксы — в макете `button.on`, и в окне включённый тумблер
        подсвечивается тем же зелёным. Флаг «обрезать» гасит вуаль, рамку панели —
        нет (правка владельца 28.11, п. 3).
        """
        box = self.sections["layers"]
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.get_style_context().add_class("row")
        self.cut_toggle = Gtk.ToggleButton(label="обрезать")
        self.labels_toggle = Gtk.ToggleButton(label="подписи")
        for btn, tip in ((self.cut_toggle, "вуаль «это отрежется» на стадии"),
                         (self.labels_toggle, "имя, размер и накрытие каждой панели")):
            btn.set_active(True)
            btn.get_style_context().add_class("on")
            btn.set_tooltip_text(tip)
            btn.connect("toggled", self._on_layer_toggled)
            row.pack_start(btn, False, False, 0)
        box.pack_start(row, False, False, 0)

    def _on_layer_toggled(self, *_):
        for btn in (self.cut_toggle, self.labels_toggle):
            ctx = btn.get_style_context()
            if btn.get_active():
                ctx.add_class("on")
            else:
                ctx.remove_class("on")
        self._repaint()

    def _build_read_section(self):
        """Таблица `#read`: семь строк, колонка ярлыков — `td.k { width:44% }` (202)."""
        box = self.sections["read"]
        grid = Gtk.Grid()
        grid.set_row_spacing(2)
        grid.set_column_spacing(8)
        self.read_cells = {}
        for row, key in enumerate(READ_KEYS):
            name = Gtk.Label(label=key)
            name.set_xalign(0)
            name.set_size_request(READ_KEY_W, -1)
            name.get_style_context().add_class("k")
            value = Gtk.Label(label="")
            value.set_xalign(0)
            value.set_hexpand(True)
            value.set_ellipsize(Pango.EllipsizeMode.END)
            value.get_style_context().add_class("mono")
            grid.attach(name, 0, row, 1, 1)
            grid.attach(value, 1, row, 1, 1)
            self.read_cells[key] = value
        box.pack_start(grid, False, False, 0)
        self._sync_read([("кадр", "не загружен", "")])

    # ------------------------------------------------------------------
    # Секция «кадр» — нарезка фото движком wallfit

    def _build_frame_section(self):
        box = self.sections["frame"]
        box.pack_start(
            self._label("поля секции = флаги `wallfit fit`; пусто — как у движка"),
            False, False, 0)

        self.slice_entry = Gtk.Entry()
        self.slice_entry.set_placeholder_text(
            deskview.display_path(str(settings.pictures_dir())) + "/")
        self.slice_entry.set_hexpand(True)
        self.slice_entry.connect("changed", self._on_photo_typed)
        # Правка владельца 28.11.2026 (вечер), п. 2: кнопки «фото», «папка», «‹ ›»,
        # счётчик и «WallSlice» ушли в деку под предпросмотром — здесь остаются только
        # поля, которые читает нарезка.
        self._field_row(box, "фото", self.slice_entry)

        self.folder_entry = Gtk.Entry()
        self.folder_entry.set_placeholder_text(
            deskview.display_path(str(settings.pictures_dir())))
        self.folder_entry.set_hexpand(True)
        self.folder_entry.connect("activate", lambda *_: self._load_folder())
        self._field_row(box, "папка", self.folder_entry)

        self.slice_fields = {}
        for field in slicer.FIELDS:
            if field.key == "config":
                # правка владельца 28.11.2026, п. 7: конфиг апстрима в окне не нужен —
                # человек задаёт стол полями, а не чужим `config.json`
                continue
            widget = self._slicer_field(field)
            self.slice_fields[field.key] = widget
            if field.help:
                widget.set_tooltip_text(field.help)
            self._watch_field(widget)
            self._field_row(box, field.label, widget, help_text=field.help)

        # Правка владельца 28.11.2026, п. 5: превью кадра сразу под полями кадрирования —
        # на нём видно и окно стола, и то, что уйдёт за рамки. Размер фиксированный.
        self.thumb = Gtk.DrawingArea()
        self.thumb.get_style_context().add_class("thumb")
        self.thumb.set_size_request(deskview.THUMB_W, deskview.THUMB_H)
        self.thumb.set_valign(Gtk.Align.START)
        self.thumb.connect("draw", self._on_thumb_draw)
        self.thumb_note = self._label("", "note")
        line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        line.get_style_context().add_class("row")
        line.pack_start(self.thumb, False, False, 0)
        line.pack_start(self.thumb_note, True, True, 0)
        box.pack_start(line, False, False, 0)

        # `#saveNote` (277): строка под превью называет то место, куда реально уйдут
        # байты, и говорит, почему кнопка выключена при rc 8.
        self.save_note = self._label("", "note")
        box.pack_start(self.save_note, False, False, 0)

        self.slice_apply = Gtk.CheckButton(label="сразу поставить на фон")
        self.slice_apply.set_active(True)
        box.pack_start(self.slice_apply, False, False, 0)

        self.slice_status = self._label("", "mono")
        box.pack_start(self.slice_status, False, False, 0)

    def _let_page_scroll(self, widget):
        """Колесо над полем-списком прокручивает страницу, а не меняет значение.

        `Gtk.ComboBoxText` обрабатывает scroll-event сам и наружу его не выпускает:
        на живом столе три щелчка вниз над «якорь» дали `golden` при неподвижном
        рельсе, а стиль сдвинулась с `01-copper` на `02-raster`. Прокрутку отдаём
        самому скроллу — свои шаги на неё заводить было бы второй источник правды.
        """
        widget.connect("scroll-event", self._scroll_rail)
        return widget

    def _scroll_rail(self, _widget, event):
        """Колесо, отобранное у поля, уходит скроллу рельса.

        Событие пересоздают: `emit` принимает `Gdk.Event` целиком, а то, что пришло
        в хендлер, как `GdkEvent` не передаёт (`could not convert type EventScroll`).
        `return True` здесь не формальность: без него класс-обработчик комбобокса
        добирает событие и меняет активный пункт.
        """
        notch = Gdk.Event.new(Gdk.EventType.SCROLL)
        notch.direction = event.direction
        notch.delta_y = event.delta_y
        notch.device = event.device
        notch.window = event.window
        notch.time = event.time
        self.rail_scroll.emit("scroll-event", notch)
        return True

    def _slicer_field(self, field):
        if field.kind == "choice":
            combo = Gtk.ComboBoxText()
            for value in field.choices:
                combo.append(value, value if value else "как у движка")
            combo.set_active_id("")
            return self._let_page_scroll(combo)
        entry = Gtk.Entry()
        entry.set_hexpand(True)
        if field.hint:
            entry.set_placeholder_text(field.hint)
        if field.kind == "file":
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            self._narrow(entry)
            row.pack_start(entry, True, True, 0)
            pick = Gtk.Button(label="…")
            pick.connect("clicked", lambda *_: self._pick_file(entry, save=False))
            row.pack_start(pick, False, False, 0)
            return row
        return entry

    def _watch_field(self, widget):
        """Поле зовёт перерисовку само — `oninput` макета, а не соседний repaint.

        Без этого вердикт отстаёт от правки «масштаб»/«фокус»: окно показывало
        «rc 0 · файл пишется» на кадр, который движок уже отверг бы, и живую
        `WallSlice` рядом.
        """
        if isinstance(widget, (Gtk.Entry, Gtk.ComboBoxText)):
            widget.connect("changed", lambda *_: self._repaint())
        elif isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                self._watch_field(child)

    def _field_text(self, widget):
        if isinstance(widget, Gtk.ComboBoxText):
            return widget.get_active_id() or ""
        if isinstance(widget, Gtk.Entry):
            return widget.get_text()
        entry = widget.get_children()[0]
        return entry.get_text() if isinstance(entry, Gtk.Entry) else ""

    def _pick_file(self, entry, save: bool):
        action = Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN
        dlg = Gtk.FileChooserDialog(title="Файл для нарезки", transient_for=self, action=action)
        dlg.add_button("Отмена", Gtk.ResponseType.CANCEL)
        dlg.add_button("Сохранить" if save else "Выбрать", Gtk.ResponseType.OK)
        start = Path(entry.get_text() or "").expanduser().parent
        if not start.is_dir():
            start = settings.pictures_dir()
        if start.is_dir():
            dlg.set_current_folder(str(start))
        if save:
            dlg.set_do_overwrite_confirmation(True)
        if dlg.run() == Gtk.ResponseType.OK and dlg.get_filename():
            entry.set_text(deskview.display_path(dlg.get_filename()))
        dlg.destroy()

    def _pick_folder(self):
        dlg = Gtk.FileChooserDialog(title="Папка с фото", transient_for=self,
                                    action=Gtk.FileChooserAction.SELECT_FOLDER)
        dlg.add_button("Отмена", Gtk.ResponseType.CANCEL)
        dlg.add_button("Выбрать", Gtk.ResponseType.OK)
        start = Path(self.folder_entry.get_text() or "").expanduser()
        if not start.is_dir():
            start = settings.pictures_dir()
        if start.is_dir():
            dlg.set_current_folder(str(start))
        if dlg.run() == Gtk.ResponseType.OK and dlg.get_filename():
            self.folder_entry.set_text(deskview.display_path(dlg.get_filename()))
            self._load_folder()
        dlg.destroy()

    def _load_folder(self):
        """Списать папку одним разом: шаг идёт по зафиксированному списку."""
        raw = (self.folder_entry.get_text() or "").strip()
        root = Path(raw).expanduser() if raw else None
        self.folder_root = root if root and root.is_dir() else None
        self.folder_files = slicer.listing(root) if root else []
        self.folder_index = 0
        if self.folder_files:
            self._show_photo(self.folder_files[0])
        else:
            self._sync_folder()
            if raw:
                self._say(f"в {raw} нет изображений")

    def _step_file(self, delta: int):
        if len(self.folder_files) < 2:
            return
        self.folder_index = slicer.step(self.folder_index, len(self.folder_files), delta)
        self._show_photo(self.folder_files[self.folder_index])

    def _show_photo(self, path: Path):
        self.slice_entry.set_text(deskview.display_path(str(path)))
        self.preview = path
        self.pixmap = None
        self._seed_frame()
        self._repaint()
        self._sync_folder()

    def _seed_frame(self):
        """Масштаб при выборе фото = кадр по краям стола (правка владельца 28.11, п. 8).

        `crop_from_fields` при пустом поле считает тот же `edges_view`, но поле
        обязано показывать число, которым окно уже воспользовалось: человек
        масштабит и кадрирует поверх дефолта, а не гадает, что там за пустошь.
        Размер берётся из `get_file_info` — всего растр ради двух чисел грузить нельзя.
        """
        path = self.preview
        if self.desk is None or path is None or not path.is_file():
            return
        try:
            _fmt, img_w, img_h = GdkPixbuf.Pixbuf.get_file_info(str(path))
        except Exception:
            return
        crop = deskview.edges_view(self.desk, img_w, img_h)
        self.slice_fields["mm_per_px"].set_text(crop.to_fields()["mm_per_px"])

    def _on_photo_typed(self, entry):
        """Путь в поле «фото» выводят не только кнопкой «файл…»: стадия обязана показывать то,
        что названо полем, иначе тяга и рецепт относятся к другой картинке.

        Полпути, набранного по буквам, игнорируют: несуществующий файл не роняет стадию.
        """
        raw = (entry.get_text() or "").strip()
        if not raw:
            return
        path = Path(raw).expanduser()
        if path == self.preview or not path.is_file():
            return
        self.preview = path
        self.pixmap = None
        self._seed_frame()
        self._repaint()

    def _sync_folder(self):
        """Кнопки живы, только когда листать есть что — как `syncFiles` в макете."""
        can = len(self.folder_files) > 1
        self.prev_btn.set_sensitive(can)
        self.next_btn.set_sensitive(can)
        self.folder_count.set_text(
            slicer.count_label(self.folder_index, len(self.folder_files), self.folder_root))

    def _on_key(self, _widget, event):
        """←/→ листают папку на странице нарезки.

        В макете клавиш не было (стрелки уходят полю ввода в браузере), здесь они
        есть, но только пока фокус не в поле: каретка в тексте важнее списка.
        """
        if self.current_mode() != "wallfit":
            return False
        if event.keyval not in (Gdk.KEY_Left, Gdk.KEY_Right):
            return False
        if isinstance(self.get_focus(), Gtk.Editable):
            return False
        self._step_file(-1 if event.keyval == Gdk.KEY_Left else 1)
        return True

    def slice_values(self) -> dict:
        """Рецепт нарезки: поля секции «кадр» + раскладка из меню «⋮» (п. 6).

        Раскладка перестала быть полем рельса, но обязана доехать до
        `fit --monitors` и попасть в хеш имени: два стола — два разных среза.
        Четыре поля кадра берутся разобранными: кнопка обязана резать тем же
        кадром, который нарисован на стадии, а не тем, что осталось в виджете.
        """
        values = {key: self._field_text(widget)
                  for key, widget in self.slice_fields.items()}
        values.update(self._kept_fields())
        values[slicer.LAYOUT_KEY] = self.layout_path
        return values

    def _slice_run(self):
        raw = (self.slice_entry.get_text() or "").strip()
        if not raw:
            self.slice_status.set_text("скажите, какое фото нарезать")
            return
        photo = Path(raw).expanduser()
        if not photo.is_file():
            self.slice_status.set_text(f"фото не найдено: {photo}")
            return
        values = self.slice_values()
        apply_after = self.slice_apply.get_active()
        self.slice_run_btn.set_sensitive(False)
        self._slicing = True
        self.slice_status.set_text("нарезка…")

        def done(text, ok):
            self._say(text)
            self.slice_status.set_text(text)
            self.slice_status.get_style_context().remove_class("bad")
            self.slice_status.get_style_context().remove_class("good")
            self.slice_status.get_style_context().add_class("bad" if not ok else "good")
            self.refresh_all()
            # доступность акцентной кнопки считается режимом: в библиотеке она ставит
            self._slicing = False
            self._apply_mode()
            return False

        def work():
            try:
                res = service.cut_photo(self.cfg, photo, values, apply_after=apply_after)
            except Exception as exc:
                GLib.idle_add(done, f"ошибка: {exc}", False)
                return
            canvas = (res.get("report") or {}).get("canvas") or {}
            text = f"нарезано: {Path(res['path']).name}"
            if canvas.get("w"):
                text += f" · {canvas['w']}×{canvas['h']}"
            text += " · фон обновлён" if res["applied"] else " · лежит в библиотеке"
            GLib.idle_add(done, text, True)

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------
    # Секция «генерация»

    def _build_generate_section(self):
        box = self.sections["generate"]

        self.mode_combo = Gtk.ComboBoxText()
        for slug, text in MODES:
            self.mode_combo.append(slug, text)
        self.mode_combo.set_active_id(self.cfg.mode)
        self.mode_combo.connect("changed", self._on_mode_changed)
        self._let_page_scroll(self.mode_combo)
        self._field_row(box, "режим", self.mode_combo)

        self.style_combo = Gtk.ComboBoxText()
        self._rebuild_style_combo()
        self._let_page_scroll(self.style_combo)
        self._field_row(box, "стиль", self.style_combo)

        self.palette_menu = Gtk.MenuButton()
        self.palette_menu.set_tooltip_text("цвета современных обоев")
        self._rebuild_palette_menu()
        self._field_row(box, "палитра", self.palette_menu)

        self.gen_spin = Gtk.SpinButton.new_with_range(1, service.MAX_BATCH, 1)
        self.gen_spin.set_value(1)
        self.gen_spin.set_numeric(True)
        self.gen_spin.set_tooltip_text("сколько картинок сгенерировать за один раз")
        self._field_row(box, "количество", self.gen_spin)

        self.seed_entry = Gtk.Entry()
        self.seed_entry.set_placeholder_text("пусто — случайный")
        self._field_row(box, "seed", self.seed_entry)

        self.scope_selected = Gtk.RadioButton.new_with_label_from_widget(None, "этот стиль")
        self.scope_all = Gtk.RadioButton.new_with_label_from_widget(
            self.scope_selected, "все стили")
        box.pack_start(self.scope_selected, False, False, 0)
        box.pack_start(self.scope_all, False, False, 0)

        self.gen_btn = Gtk.Button(label="сгенерировать")
        self.gen_btn.connect("clicked", lambda *_: self._generate(False))
        self.gen_apply_btn = Gtk.Button(label="сгенерировать и поставить")
        self.gen_apply_btn.get_style_context().add_class("suggested-action")
        self.gen_apply_btn.connect("clicked", lambda *_: self._generate(True))
        self.gen_all_btn = Gtk.Button(label="все стили")
        self.gen_all_btn.connect("clicked", lambda *_: self._generate_all())
        self._row(box, self.gen_btn)
        self._row(box, self.gen_apply_btn)
        self._row(box, self.gen_all_btn)

        self.gen_status = self._label("", "mono")
        box.pack_start(self.gen_status, False, False, 0)

    def _field_row(self, box, label_text, widget, extra=None, help_text=""):
        name = Gtk.Label(label=label_text)
        name.set_xalign(0)
        name.set_width_chars(14)
        name.get_style_context().add_class("dim")
        if help_text:
            name.set_tooltip_text(help_text)
        line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        line.get_style_context().add_class("row")
        line.pack_start(name, False, False, 0)
        widget.set_hexpand(True)
        self._narrow(widget)
        line.pack_start(widget, True, True, 0)
        if extra is not None:
            line.pack_start(extra, False, False, 0)
        box.pack_start(line, False, False, 0)

    @staticmethod
    def _narrow(widget):
        """Поле не диктует ширину рельса: `input[type=text]{width:78px}` и обрезка
        подписи в `select` из макета. Без этого строка просит 168 px, а весь рельс —
        468 px вместо обещанных 340 (замер 28.11 на живом окне).
        """
        if isinstance(widget, Gtk.Entry):
            widget.set_width_chars(8)
        elif isinstance(widget, Gtk.ComboBox):
            widget.get_cells()[0].set_property("ellipsize", Pango.EllipsizeMode.END)
        return widget

    def _rebuild_style_combo(self):
        current = self.style_combo.get_active_id()
        self.style_combo.remove_all()
        for slug, (title, note) in service.styles_for(self.cfg.mode).items():
            self.style_combo.append(slug, f"{title} — {note}")
        if current and self.style_combo.get_active_id() is None:
            self.style_combo.set_active_id(current)
        if self.style_combo.get_active_id() is None:
            self.style_combo.set_active(0)

    def _rebuild_palette_menu(self):
        """Меню палитры отдельное от переключателя режима."""
        menu = Gtk.Menu()
        group = []
        self.syncing = True
        try:
            for slug, var in palettes.VARIANTS.items():
                text = var.title
                item = Gtk.RadioMenuItem.new_with_label(group, text)
                group.append(item)
                item.set_active(slug == self.cfg.palette)
                item.connect("activate", lambda _w, s=slug: self._on_palette_picked(s))
                item.connect("toggled", lambda w, s=slug: self._on_palette_picked(s))
                menu.append(item)
        finally:
            self.syncing = False
        menu.show_all()
        self.palette_menu.set_popup(menu)
        self.palette_menu.set_label(palettes.get(self.cfg.palette).title)

    def _on_palette_picked(self, slug):
        if self.syncing or not slug:
            return
        self._set_palette(slug)

    def _set_palette(self, slug):
        """Палитра красит обои; окно от неё не зависит."""
        if not slug:
            return
        if slug != self.cfg.palette:
            self.cfg.palette = slug
            save_config(self.cfg)
            self.variant = palettes.get(slug)
            apply_palette(self.variant.tokens)
            self._say(f"палитра: {self.variant.title}")
        GLib.idle_add(self._rebuild_palette_menu)

    def _on_mode_changed(self, widget):
        if self.syncing:
            return
        mode = widget.get_active_id() or "modern"
        if mode == self.cfg.mode:
            return
        self.cfg.mode = mode
        save_config(self.cfg)
        self._rebuild_style_combo()
        self._say(f"режим: {dict(MODES).get(mode, mode)}")

    def _scope_styles(self):
        if self.scope_all.get_active():
            return list(service.styles_for(self.cfg.mode))
        slug = self.style_combo.get_active_id()
        return [slug] if slug else []

    def _generate(self, apply_after: bool):
        styles = self._scope_styles()
        if not styles:
            self._say("не выбран стиль")
            return
        raw = (self.seed_entry.get_text() or "").strip()
        seed = int(raw) if raw.isdigit() else None
        count = max(1, min(service.MAX_BATCH, self.gen_spin.get_value_as_int()))
        self._generate_async(styles, count, seed, apply_after)

    def _generate_all(self):
        styles = list(service.styles_for(self.cfg.mode))
        if not styles:
            return
        self._generate_async(styles, len(styles), None, False)

    def _generate_async(self, styles, count, seed, apply_after):
        self._set_busy(True)
        self.gen_status.set_text(f"генерация 0/{count}…")

        def work():
            try:
                layout = service.layout_for(self.cfg)

                def progress(i, n, slug):
                    GLib.idle_add(self.gen_status.set_text, f"генерация {i + 1}/{n}: {slug}…")

                results = service.generate_many(
                    self.cfg,
                    styles,
                    count,
                    seed=seed,
                    apply_after=apply_after,
                    layout=layout,
                    progress=progress,
                )
                last = results[-1]
                path = Path(last["path"])
                service.make_thumb(path, 1100)
            except Exception as exc:
                GLib.idle_add(self._gen_done, None, f"ошибка: {exc}", count)
                return
            m = last.get("metrics") or {}
            extra = f" · средняя {m['mean']:.0f}" if m else ""
            text = (
                f"готово: {count} шт. · {last['style']} · {last['elapsed']:.2f} с · "
                f"{last['size'] // 1024} KiB{extra}"
            )
            GLib.idle_add(self._gen_done, path, text, count)

        threading.Thread(target=work, daemon=True).start()

    def _set_busy(self, busy: bool):
        for btn in (self.gen_btn, self.gen_apply_btn, self.gen_all_btn, self.slice_run_btn):
            btn.set_sensitive(not busy)

    def _gen_done(self, path, text, count=1):
        if path is not None:
            self._repaint()
        self.gen_status.set_text(text)
        self._set_busy(False)
        self.refresh_library()
        self.refresh_status()
        return False

    # ------------------------------------------------------------------
    # Секция «библиотека»

    def _build_library_section(self):
        """Библиотека — в списке шапки, а не в рельсе (правка владельца 28.11, п. 1)."""
        box = self.lib_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.filter_entry = Gtk.SearchEntry()
        self.filter_entry.set_placeholder_text("поиск…")
        self.filter_entry.connect("search-changed", lambda *_: self._reload_lib())

        self.btn_apply = Gtk.Button(label="поставить")
        self.btn_apply.get_style_context().add_class("suggested-action")
        self.btn_apply.set_tooltip_text("сделать выбранный файл фоном стола")
        self.btn_apply.connect("clicked", self._apply_selected)
        self.btn_apply.set_sensitive(False)
        self.btn_delete = Gtk.Button(label="удалить")
        self.btn_delete.get_style_context().add_class("destructive")
        self.btn_delete.set_tooltip_text("удалить выбранный файл: срез, обои или исходник")
        self.btn_delete.connect("clicked", self._delete_selected)
        self.btn_delete.set_sensitive(False)

        # поиск и обе кнопки — в одной строке: `#libList` в макете держит 184 px,
        # и лишняя строка отнимает их у списка
        line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        line.get_style_context().add_class("row")
        line.pack_start(self.filter_entry, True, True, 0)
        line.pack_start(self.btn_apply, False, False, 0)
        line.pack_start(self.btn_delete, False, False, 0)
        box.pack_start(line, False, False, 0)

        self.lib_store = Gtk.ListStore(str, object)
        self.lib_view = Gtk.TreeView(model=self.lib_store)
        self.lib_view.set_headers_visible(False)
        # `td { white-space:nowrap; text-overflow:ellipsis }` из макета: длинное имя
        # файла обрезается, а не растягивает рельс за 340 px.
        renderer = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END)
        self.lib_view.append_column(Gtk.TreeViewColumn("обои", renderer, text=0))
        self.lib_view.get_selection().connect("changed", self._on_lib_select)
        self.lib_view.connect("row-activated", lambda *_: self._apply_selected())
        scroll = _bare_scroll(Gtk.ScrolledWindow())
        scroll.set_size_request(-1, LIB_LIST_H)
        scroll.add(self.lib_view)
        self.lib_scroll = scroll
        box.pack_start(scroll, False, False, 0)
        self.lib_count = self._label("", "mono")
        box.pack_start(self.lib_count, False, False, 0)

    def _reload_lib(self):
        keep = self.selected.path if self.selected else None
        query = (self.filter_entry.get_text() or "").strip().lower()
        self.lib_store.clear()
        shown = 0
        picked = None
        for item in self.items:
            hay = f"{item.path.name} {item.title} {item.style}".lower()
            if query and query not in hay:
                continue
            shown += 1
            row = self.lib_store.append(
                [f"{item.title} · {item.mode} · {item.size // 1024} KiB", item]
            )
            if keep is not None and item.path == keep:
                picked = row
        self.lib_count.set_text(f"{shown} из {len(self.items)}")
        if picked is not None:
            # возврат выделения после перечитки — не действие пользователя: стадия
            # должна оставлять то фото, до которого дотрагивались, а не прежние обои
            self._restoring_lib = True
            self.lib_view.get_selection().select_iter(picked)
            self._restoring_lib = False
        if self.library_mode:
            # фильтр меняет и сетку ковров: счётчик страниц обязан считать по тому
            # же списку, что рисуется под ним (правка 29.11, п. 2)
            self._repaint()

    def _on_lib_select(self, selection):
        model, tree_iter = selection.get_selected()
        if tree_iter is None:
            return
        self.select_item(model.get_value(tree_iter, 1))

    def select_item(self, item):
        self.selected = item
        if not self._restoring_lib:
            self.preview = item.path
        self.pixmap = None
        self.btn_apply.set_sensitive(True)
        self.btn_delete.set_sensitive(True)
        self._repaint()
        meta = service._png_meta(item.path)
        note = ""
        if meta and meta[0]:
            note = f"стиль {meta[0]}, seed {meta[1]}"
        self._say(f"выбрано: {item.path.name}" + (f" · {note}" if note else ""))

    def _apply_selected(self, *_):
        if not self.selected:
            return
        try:
            service.apply_path(self.cfg, self.selected.path, self.selected.style,
                               self.selected.seed)
            self._say("применено: " + self.selected.path.name)
            self.pixmap = None
            self._repaint()
            self.refresh_status()
        except Exception as exc:
            self._say(f"ошибка: {exc}")

    def _delete_selected(self, *_):
        """«Удалить» в WallVault уходит по всему видимому списку (правка 29.11, п. 1).

        Прежний guard пропускал только `kind="generated"`, а живой каталог на 29.11 —
        девять `sliced`: кнопка была глухой. Исходник (`source`) генератор не
        вернёт, поэтому он уходит только после одного подтверждения.
        """
        item = self.selected
        if not item:
            return
        if item.kind == "source" and not self._confirm_delete(item):
            self._say("удаление отменено")
            return
        try:
            item.path.unlink()
            self._say("удалено: " + item.path.name)
            self.selected = None
            self.refresh_all()
        except Exception as exc:
            self._say(f"ошибка: {exc}")

    def _confirm_delete(self, item) -> bool:
        """Один вопрос перед удалением исходника: движок его не восстановит."""
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text=f"Удалить исходный файл {item.path.name}?",
        )
        dialog.format_secondary_text(
            "Это не обои движка: генератор его не вернёт.\n"
            "Файл уходит с диска безвозвратно."
        )
        dialog.add_button("Отмена", Gtk.ResponseType.CANCEL)
        dialog.add_button("Удалить", Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        response = dialog.run()
        dialog.destroy()
        return response == Gtk.ResponseType.ACCEPT

    def _delete_all(self, *_):
        count = sum(1 for i in self.items if i.kind == "generated")
        if not count:
            self._say("сгенерированных обоев нет")
            return
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text="Удалить все сгенерированные обои?",
        )
        dialog.format_secondary_text(
            f"Будет удалено {count} файл(ов) из папок modern/ и classic/.\n"
            "Срезы в sliced/ останутся: их удаляют по одному.\n"
            "Если текущим фоном был сгенерированный файл, вернётся исходный."
        )
        dialog.add_button("Отмена", Gtk.ResponseType.CANCEL)
        dialog.add_button("Удалить всё", Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        response = dialog.run()
        dialog.destroy()
        if response != Gtk.ResponseType.ACCEPT:
            self._say("удаление отменено")
            return
        try:
            removed = service.delete_generated(self.cfg)
            self._say(f"удалено обоев: {len(removed)}")
        except Exception as exc:
            self._say(f"ошибка: {exc}")
        self.refresh_all()

    # ------------------------------------------------------------------
    # Оборот — внутри диалога настроек

    def _settings_rotation(self):
        """Панель «оборот + комфорт»: что крутить, сколько хранить, чем жертвовать.

        В рельсе этой секции больше нет — шесть секций подряд не влезали в полосу
        складки, и до библиотеки нельзя было доползти.
        """
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_border_width(16)
        head = Gtk.Label(label="ОБОРОТ И КОМФОРТ", xalign=0)
        head.get_style_context().add_class("section-title")
        box.pack_start(head, False, False, 0)

        self.comfort_check = Gtk.CheckButton(label="гасить яркость слишком контрастных обоев")
        self.comfort_check.set_active(self.cfg.comfort)
        box.pack_start(self.comfort_check, False, False, 0)

        self.keep_spin = Gtk.SpinButton.new_with_range(1, 200, 1)
        self.keep_spin.set_value(self.cfg.keep)
        self._field_row(box, "хранить", self.keep_spin)

        self.regen_check = Gtk.CheckButton(label="перегенерировать при каждой смене")
        self.regen_check.set_active(self.cfg.regenerate)
        box.pack_start(self.regen_check, False, False, 0)

        self.style_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        style_scroll = Gtk.ScrolledWindow()
        style_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        style_scroll.set_size_request(-1, 150)
        style_scroll.add(self.style_box)
        box.pack_start(style_scroll, False, False, 0)
        self.style_checks = {}
        self._rebuild_style_checks()
        box.pack_start(
            self._label("стили берутся из режима секции «генерация»"), False, False, 0)
        return box

    def _rebuild_style_checks(self):
        for child in self.style_box.get_children():
            self.style_box.remove(child)
        self.style_checks = {}
        available = service.styles_for(self.cfg.mode)
        selected = [s for s in self.cfg.styles if s in available] or list(available)
        for slug, (title, note) in available.items():
            check = Gtk.CheckButton(label=f"{title} — {note}")
            check.set_active(slug in selected)
            check.connect("toggled", self._sync_apply)
            self.style_checks[slug] = check
            self.style_box.add(check)
        self.style_box.show_all()

    def _tick_now(self, *_):
        self._say("выполняю цикл…")

        def work():
            try:
                res = service.tick(self.cfg)
                GLib.idle_add(self._say, f"применено: {res.get('path')}")
                GLib.idle_add(self.refresh_all)
            except Exception as exc:
                GLib.idle_add(self._say, f"ошибка: {exc}")

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------
    # Секция «стол»

    def _build_desk_section(self):
        box = self.sections["desk"]
        self.desk_summary = self._label("", "mono")
        self.desk_notes = self._label("", "note")
        box.pack_start(self.desk_summary, False, False, 0)
        box.pack_start(self.desk_notes, False, False, 0)
        self.desk_list = Gtk.TreeView()
        self.desk_list.set_headers_visible(False)
        # строка стола длиннее рельса: `td { text-overflow:ellipsis }` из макета,
        # иначе таблица просит 400 px и рельс выходит за обещанные 340
        self.desk_list.append_column(Gtk.TreeViewColumn(
            "панель", Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END), text=0
        ))
        self.desk_store = Gtk.ListStore(str)
        self.desk_list.set_model(self.desk_store)
        scroll = _bare_scroll(Gtk.ScrolledWindow())
        # п. 4: полосы нет нигде в окне, прокрутка остаётся (`* { scrollbar-width:none }`)
        scroll.set_size_request(-1, 120)
        scroll.add(self.desk_list)
        box.pack_start(scroll, False, False, 0)
        again = Gtk.Button(label="переснять стол")
        again.set_tooltip_text("wallfit probe -o: снимок положения панелей заново")
        again.connect("clicked", self._reprobe)
        box.pack_start(again, False, False, 0)

    def _reprobe(self, *_):
        self.desk = None
        self.desk_failed = False
        path = Path(self.layout_path)
        try:
            wallfit.write_layout(path)
        except Exception as exc:
            self._say(f"снимок не обновлён: {exc}")
            return
        self.desk = wallfit.probe(path)
        self.desk_failed = False
        self._apply_gutters()
        self._repaint()
        self.refresh_status()
        self._say(f"стол переснят: {self.desk.width_mm:g}×{self.desk.height_mm:g} мм")

    def _pick_layout(self, *_):
        """Пункт меню «раскладка…» (правка 28.11, вечер, п. 6): стол из другого снимка.

        Файл проверяет движок, а не окно: отстаёт хотя бы на пиксель — отказ его
        словами, и прежняя раскладка остаётся. Молча подставить чужой стол было бы
        второй источник миллиметров.
        """
        dlg = Gtk.FileChooserDialog(title="Раскладка стола (wallfit probe --json)",
                                    transient_for=self,
                                    action=Gtk.FileChooserAction.OPEN)
        dlg.add_button("Отмена", Gtk.ResponseType.CANCEL)
        dlg.add_button("Выбрать", Gtk.ResponseType.OK)
        fmt = Gtk.FileFilter()
        fmt.set_name("wallfit probe --json")
        fmt.add_pattern("*.json")
        dlg.add_filter(fmt)
        start = Path(self.layout_path).expanduser().parent
        if start.is_dir():
            dlg.set_current_folder(str(start))
        chosen = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        if not chosen:
            return
        try:
            desk = wallfit.probe(Path(chosen))
        except (wallfit.WallfitMissing, wallfit.WallfitRefused,
                wallfit.WallfitGeometry) as exc:
            self._say(f"раскладка не принята: {exc}")
            return
        self.desk = desk
        self.layout_path = chosen
        self._apply_gutters()
        self.refresh_status()
        self._repaint()
        self._say(f"раскладка: {Path(chosen).name} · "
                  f"{desk.width_mm:g}×{desk.height_mm:g} мм")

    # ------------------------------------------------------------------
    # Настройки

    def _settings_dialog(self):
        """Диалог собирается, но не запускается: `run()` блокирует до ответа, а тест
        обязан заглянуть внутрь панелей."""
        dlg = Gtk.Dialog(title=f"Настройки {APP_NAME}", transient_for=self, modal=True)
        dlg.set_default_size(660, -1)
        dlg.add_button("Отмена", Gtk.ResponseType.CANCEL)
        dlg.add_button("Применить", Gtk.ResponseType.APPLY)
        dlg.set_default_response(Gtk.ResponseType.APPLY)
        self._settings_dlg = dlg
        area = dlg.get_content_area()
        area.pack_start(self._settings_geometry(), False, False, 0)
        area.pack_start(self._settings_rotation(), False, False, 0)
        dlg.show_all()
        self._sync_apply()
        return dlg

    def _open_settings(self, *_):
        dlg = self._settings_dialog()
        response = dlg.run()
        dlg.destroy()
        if response == Gtk.ResponseType.APPLY:
            self._apply_settings()

    def _settings_geometry(self):
        grid = Gtk.Grid(column_spacing=14, row_spacing=10)
        grid.set_border_width(16)
        row = 0
        grid.attach(Gtk.Label(label="Мониторы", xalign=0), 0, row, 1, 1)
        grid.attach(Gtk.Label(label="рамка, мм", xalign=0), 1, row, 1, 1)
        grid.attach(Gtk.Label(label="верх панели, мм", xalign=0), 2, row, 1, 1)
        row += 1
        self.bezel_spins = {}
        self._tops = {}
        try:
            layout = service.layout_for(self.cfg)
        except Exception as exc:
            grid.attach(self._label(f"мониторы не прочитаны: {exc}", "hint"),
                        0, row, 3, 1)
            return grid
        for mon in sorted(layout.monitors, key=lambda m: m.x):
            label = Gtk.Label(label=f"{mon.name} · {mon.w}×{mon.h}", xalign=0)
            label.set_margin_start(12)
            grid.attach(label, 0, row, 1, 1)
            spin = Gtk.SpinButton.new_with_range(0, 40, 0.5)
            spin.set_digits(1)
            spin.set_value(engine.bezel_for(self.cfg.bezels, mon.name))
            spin.set_tooltip_text("ширина физической рамки этого монитора")
            grid.attach(spin, 1, row, 1, 1)
            self.bezel_spins[mon.name] = spin
            measured = mon.name in self.cfg.top_mm
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            check = Gtk.CheckButton()
            check.set_active(measured)
            check.set_tooltip_text(
                "верх панели измерен линейкой вниз от самой высокой кромки стола"
            )
            top_spin = Gtk.SpinButton.new_with_range(0, 4000, 1.0)
            top_spin.set_digits(2)
            top_spin.set_width_chars(8)
            top_spin.set_value(self.cfg.top_mm.get(mon.name, 0.0))
            top_spin.set_sensitive(measured)
            check.connect(
                "toggled", lambda chk, sp: sp.set_sensitive(chk.get_active()), top_spin
            )
            check.connect("toggled", self._sync_apply)
            box.pack_start(check, False, False, 0)
            box.pack_start(top_spin, False, False, 0)
            grid.attach(box, 2, row, 1, 1)
            self._tops[mon.name] = (check, top_spin)
            row += 1

        hint = Gtk.Label(
            label="Рамка не закрывает пиксели экрана — она задаёт зазор между корпусами. "
            "Картинка пишется в миллиметрах, поэтому на всех мониторах она "
            "одного масштаба, а стык не рвётся.\n"
            "Верх панели меряют линейкой вниз от самой высокой кромки стола. "
            "Без него стол считается по строкам канвы и ошибается на десятки "
            "миллиметров; задавать его надо сразу у всех мониторов.\n"
            "Палитра — в режиме «wallgen»: она красит обои, но не окно."
        )
        hint.set_xalign(0)
        hint.set_line_wrap(True)
        hint.get_style_context().add_class("hint")
        grid.attach(hint, 0, row, 3, 1)
        return grid

    def _sync_apply(self, *_):
        """«Применить» активно, только если верха заданы у всех мониторов или ни у
        одного и в ротации остался хотя бы один стиль."""
        dlg = self._settings_dlg
        if dlg is None:
            return
        given = sum(1 for check, _ in self._tops.values() if check.get_active())
        ok = given in (0, len(self._tops)) and any(
            chk.get_active() for chk in self.style_checks.values())
        dlg.set_response_sensitive(Gtk.ResponseType.APPLY, ok)

    def _apply_settings(self):
        cfg = self.cfg
        cfg.bezels = {name: spin.get_value() for name, spin in self.bezel_spins.items()}
        cfg.top_mm = {
            name: spin.get_value()
            for name, (check, spin) in self._tops.items()
            if check.get_active()
        }
        cfg.comfort = self.comfort_check.get_active()
        cfg.keep = self.keep_spin.get_value_as_int()
        cfg.regenerate = self.regen_check.get_active()
        cfg.styles = [slug for slug, chk in self.style_checks.items() if chk.get_active()]
        save_config(cfg)
        self._say("настройки сохранены")
        self.desk = None
        self.desk_failed = False
        self.refresh_status()

    # ------------------------------------------------------------------
    # Общее

    def _restore_original(self, *_):
        try:
            service.restore_original(self.cfg)
            self._say("исходный фон восстановлен")
            self.pixmap = None
            self._repaint()
            self.refresh_status()
        except Exception as exc:
            self._say(f"ошибка: {exc}")

    def _rebuild_thumbs(self, *_):
        service.THUMB_DIR.mkdir(parents=True, exist_ok=True)
        for f in service.THUMB_DIR.glob("*.png"):
            try:
                f.unlink()
            except OSError:
                pass
        self.thumbs.clear()
        self.refresh_library()
        self._say("превью пересобраны")

    def _about(self, *_):
        dialog = Gtk.AboutDialog(transient_for=self, modal=True)
        dialog.set_program_name(APP_NAME)
        dialog.set_version(__version__)
        dialog.set_comments(
            "Процедурные обои для Linux Mint / Cinnamon.\n"
            "Геометрия стола — один движок (Rust), стили — два: современный Python "
            "и 20 демосцена-техник. Без сети, GPU и моделей.\n"
        )
        dialog.run()
        dialog.destroy()

    def _say(self, text: str):
        self.status_label.set_text(text)

    def _refresh_visible(self):
        """Перечитывает то, что видно: папка и живой фон меняются из CLI или таймера."""
        self.refresh_library()
        self.refresh_status()

    def _on_focus_in(self, *_):
        self._refresh_visible()
        return False

    def _on_tick_refresh(self):
        self._refresh_visible()
        return True

    def refresh_all(self):
        self.refresh_library()
        self.refresh_status()

    def refresh_library(self):
        # «Готовые» = размером со стол: библиотека показывает коврики этому столу,
        # а не все PNG, что нашлись на диске. Папки истории — про то, что уже
        # стояло на обоях, и лежать они могут где угодно вне `wall_dir`.
        desk = self._current_desk()
        canvas = (desk.canvas_w, desk.canvas_h) if desk is not None else None
        self.items = service.library(
            self.cfg, canvas=canvas,
            extra_dirs=service.history_dirs(load_state().history))
        self.menu_delete_all.set_sensitive(any(i.kind == "generated" for i in self.items))
        self._reload_lib()

    def refresh_status(self):
        cfg = self.cfg
        cur = desktop.current_path()
        if cur:
            try:
                pix = _pixbuf(service.make_thumb(cur, 200), 96, 42)
                if pix:
                    self.status_thumb.set_from_pixbuf(pix)
            except Exception:
                pass
        state = load_state()
        parts = [
            f"сейчас: {cur.name if cur else '—'}",
            f"всего: {len(self.items)}",
            # Срезы считаем из библиотеки, а не через `service.status()`: тот же счётчик,
            # но без похода к движку — иначе при отсутствии снимка раскладки ряд падал
            # с необработанным `WallfitGeometry` на каждом focus-in (рецензия 8, §9 п. 3).
            f"срез: {sum(1 for i in service.library(cfg) if i.mode == 'sliced')}",
            f"режим: {dict(MODES).get(cfg.mode, cfg.mode)}",
            "пуск: " + (time.strftime("%Y-%m-%d %H:%M", time.localtime(state.last_tick))
                        if state.last_tick else "—"),
        ]
        self.status_label.set_text(" · ".join(parts))

        desk = self._current_desk()
        if desk is not None:
            self.desk_summary.set_text(
                f"стол {desk.width_mm:g}×{desk.height_mm:g} мм · "
                f"полотно {desk.canvas_w}×{desk.canvas_h}"
            )
            self.desk_notes.set_text(
                f"рамки: {_bezel_summary(cfg)} · верха: {_tops_summary(cfg)}"
            )
            self.desk_store.clear()
            for p in desk.panels:
                top = "—" if p.top_mm is None else f"{p.top_mm:g} мм"
                self.desk_store.append(
                    [f"{p.name} · {p.mm_rect[2]:g}×{p.mm_rect[3]:g} мм · "
                     f"{p.canvas[2]}×{p.canvas[3]} px · рамка {p.bezel_mm:g} · верх {top}"]
                )
        self._repaint()


def main() -> int:
    app = WallGenApp()
    return app.run([])
