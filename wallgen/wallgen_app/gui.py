"""Графический интерфейс WallGen (GTK3).

Раскладка повторяет `tools/wallfit-desk.html`: слева рельс шириной 340 px, справа
стадия (стол в миллиметрах) и под ней полоса статуса. В рельсе — страница одного из
трёх режимов («wallfit» — нарезка, «wallgen» — генерация, «wallai» — заготовка под
генерацию AI). Режим и библиотека обоев лежат в списке кнопки «WallStudio» в шапке,
полос прокрутки не видно нигде (правки владельца 28.11.2026, п. 1–2 и 4): рельс при
своей ширине держит все панели инструментов, а список обоев отнимал у них треть
высоты. Оборот живёт в диалоге настроек, действия — в его меню. Математика стадии — в
`deskview` (без GTK, тестируется без дисплея); здесь только виджеты и отрисовка.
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

from . import __version__, desktop, deskview, engine, palettes, service, slicer, wallfit  # noqa: E402
from .engine import apply_palette  # noqa: E402
from .settings import load_config, load_state, save_config  # noqa: E402

MODES = [
    ("modern", "Modern — спокойные градиенты"),
    ("classic", "Classic — демосцена"),
]

# страницы рельса: (имя режима, ((ключ секции, заголовок), ...)). Порядок = порядок на экране.
PAGES = (
    ("wallfit", (("frame", "кадр"), ("desk", "стол"))),
    ("wallgen", (("generate", "генерация"),)),
    ("wallai", (("ai", "генерация через AI"),)),
)

# подписи в списке «WallStudio» — те же три строки, что `name=mode` в макете
MODE_TITLES = {
    "wallfit": "нарезка (wallfit)",
    "wallgen": "генерация (wallgen)",
    "wallai": "AI (wallai)",
}

# библиотека — вне страниц и вне рельса: список обоев живёт в списке шапки (п. 1)
LIBRARY_TITLE = "библиотека"
POP_W = 296           # `#studioPop { width:296px }`
LIB_LIST_H = 184      # `#libList { max-height:184px }`
DEFAULT_MODE = "wallfit"

# Вуаль «это отрежется» (п. 3) и затемнение вне окна стола на превью (п. 5) —
# те же два слоя, что `mask("#0d0f12", …)` при `globalAlpha = .55` и `#0000008c`.
CUT_VEIL = "#0d0f12"
CUT_VEIL_ALPHA = 0.55
THUMB_DIM = 0x8C / 255.0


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


# Токены — из :root и правил `tools/wallfit-desk.html`; палитра обоев на них не
# влияет (окно оболочки не перекрашивается от выбора цвета картинки).
# `font:` со слэшем GTK3 не понимает, поэтому размер и семейство отдельными
# свойствами — иначе провайдер падает на первой строке и окно остаётся светлым.
CSS = """
window, .background { background-color: #14161a; color: #d8dce3;
  font-family: system-ui, sans-serif; font-size: 13px; }

/* рельс */
.rail { background-color: #14161a; padding: 14px; }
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
.statusbar .k { color: #8b93a1; }
.bad { color: #ff6b57; }
.good { color: #4ec27f; }
entry.bad, spinbutton.bad { border: 1px solid #ff6b57; }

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
        win = MainWindow(self)
        self.add_window(win)
        win.show_all()
        win.refresh_all()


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
        super().__init__(application=app, title="WallGen")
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
        self.folder_index = 0
        self.folder_root = None   # None, когда список пришёл одиночным файлом
        self._restoring_lib = False
        self.thumbs = {}
        self.css_provider = None
        self.syncing = True
        self.desk = None          # измеренный стол (wallfit probe)
        self.pixmap = None        # полотно обоев: сбрасывается при смене источника
        self.pixmap_path = None
        self._folded = None
        self._drag = None         # (x, y, кадр) на время тяги стадии
        self.snap_marks = ()      # края, к которым встал кадр, — `S.snapMark` макета
        self._snap_key = None     # напечатанный рецепт, для которого сняты метки
        self._settings_dlg = None

        self.variant = palettes.get(self.cfg.palette)
        apply_palette(self.variant.tokens)
        self._apply_theme()

        self.root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.rail.get_style_context().add_class("rail")
        self.rail.set_size_request(deskview.RAIL_W, -1)
        self.rail_scroll = _bare_scroll(Gtk.ScrolledWindow())
        # Полоса скрыта, прокрутка осталась — как `scrollbar-width:none` в макете (п. 4).
        self.rail_scroll.set_vexpand(True)
        self.stage_column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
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
        self.stage_column.pack_start(self.stage, True, True, 0)
        self.stage_column.pack_start(self.status_strip, False, False, 0)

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
        self._build_generate_section()
        self._build_ai_section()
        self._build_library_section()

        self.set_titlebar(self._build_header())
        self.root.pack_start(self.rail, False, False, 0)
        self.root.pack_start(self.stage_column, True, True, 0)
        self.add(self.root)

        self._apply_layout(*self.START_SIZE)
        self.connect("size-allocate", self._on_size_allocate)
        self.connect("focus-in-event", self._on_focus_in)
        self.connect("key-press-event", self._on_key)
        GLib.timeout_add_seconds(30, self._on_tick_refresh)
        self.syncing = False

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
        hb.props.title = "WallGen"
        hb.props.subtitle = "стол измерен линейкой · нарезка и генерация в левом рельсе"

        self.mode_btn = self._build_mode_button()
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
        """«WallStudio» вместо глифа «w»: в её списке — режимы и библиотека обоев.

        Правка владельца 28.11.2026, п. 1–2: кнопка в accent-стиле главных действий
        (в макете `#studioBtn` и `#wfSave` делят `#18251d`/`#2f5c43`/`--ok`), потому
        что «w» не говорила, что внутри. Список несёт библиотеку: в рельсе под
        складкой на 299 px от неё оставалось две строки полей.
        """
        btn = Gtk.MenuButton()
        btn.set_label("WallStudio")
        btn.get_style_context().add_class("suggested-action")
        btn.set_tooltip_text("Режим и библиотека обоев")

        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_size_request(POP_W, -1)
        box.pack_start(self._label("РЕЖИМ", "section-title"), False, False, 0)
        self.mode_radios = {}
        first = None
        for name, _sections in PAGES:
            radio = Gtk.RadioButton.new_with_label_from_widget(first, MODE_TITLES[name])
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
        self.pages.set_visible_child_name(name)
        self._say(f"режим: {name}")
        self._repaint()
        return False

    def _build_status(self):
        """Полоса под стадией: что нарисовано, чем ответила нарезка, по одному числу в строке."""
        strip = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        strip.get_style_context().add_class("statusbar")

        line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.status_thumb = Gtk.Image()
        self.status_thumb.set_size_request(96, 42)
        line.pack_start(self.status_thumb, False, False, 0)
        self.status_label = Gtk.Label(label="загрузка…")
        self.status_label.set_xalign(0)
        self.status_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.status_label.set_hexpand(True)
        line.pack_start(self.status_label, True, True, 0)
        strip.pack_start(line, False, False, 0)
        return strip

    def _section(self, title: str, parent: Gtk.Widget = None) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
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
        self.stage.queue_draw()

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
        images = [Path(GLib.filename_from_uri(uri)[0]) for uri in uris]
        images = [p for p in images if p.is_file() and slicer.is_image(p)]
        if images:
            self.folder_files = images
            self.folder_index = 0
            self.folder_root = None
            self._show_photo(images[0])
        self._slice_run()

    def _current_desk(self):
        if self.desk is None:
            try:
                self.desk = wallfit.probe()
            except (wallfit.WallfitMissing, wallfit.WallfitRefused,
                      wallfit.WallfitGeometry) as exc:
                self._say(f"стол не измерен: {exc}")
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
        """Кадр по трём полям секции, или None, если стадия показывает не фото под нарезку.

        Отдельного состояния кадра нет намеренно: поля и есть кадр, поэтому правка
        «масштаба» руками и тяга мышью дают один и тот же рисунок и один рецепт.
        """
        if desk is None or pixbuf is None:
            return None
        if self.pages.get_visible_child_name() != "wallfit":
            return None
        if not self._is_frame_photo(self.preview):
            return None
        values = {key: self._field_text(widget) for key, widget in self.slice_fields.items()}
        return deskview.crop_from_fields(
            desk, pixbuf.get_width(), pixbuf.get_height(),
            mm_per_px=values.get("mm_per_px", ""), focus=values.get("focus", ""),
            shift=values.get("shift", ""))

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

    def _on_stage_press(self, area, event):
        if event.button != 1:
            return False
        desk, pixbuf = self._current_desk(), self._source_pixbuf()
        crop = self._frame_crop(desk, pixbuf)
        if crop is None:
            return False
        self._drag = (event.x, event.y, crop)
        return True

    def _on_stage_motion(self, area, event):
        if self._drag is None:
            return False
        if not (event.state & Gdk.ModifierType.BUTTON1_MASK):
            self._drag = None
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
        if frame is None:
            for box, src in windows:
                self._blit(cr, pixbuf, box, src)
        else:
            # порядок как в макете: кадр целиком, поверх — вуаль «отрежется»
            self._blit(cr, pixbuf, frame[1],
                       (0, 0, pixbuf.get_width(), pixbuf.get_height()))
            self._cut_veil(cr, frame[1], boxes)
        for panel, box in zip(desk.panels, boxes):
            # рамка корпуса — снаружи стекла, как безель в оболочке
            if box.bezel > 0.5:
                cr.set_line_width(1)
                cr.set_source_rgb(*_rgb("#2b2f37"))
                cr.rectangle(box.x - box.bezel, box.y - box.bezel,
                             box.w + 2 * box.bezel, box.h + 2 * box.bezel)
                cr.stroke()
            cr.set_line_width(2)
            cr.set_source_rgb(*_rgb("#4ec27f"))
            cr.rectangle(box.x, box.y, box.w, box.h)
            cr.stroke()
            cr.set_source_rgb(*_rgb("#d8dce3"))
            cr.set_font_size(11)
            cr.move_to(box.x + 6, box.y + 18)
            cr.show_text(f"{panel.name} · {panel.mm_rect[2]:g}×{panel.mm_rect[3]:g} мм")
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

    def _blit(self, cr, pixbuf, target, src):
        """Окно полотна `src` — в прямоугольник стадии `target`, как blit в оболочке."""
        x, y, w, h = src
        if w <= 0 or h <= 0 or target.w < 1 or target.h < 1:
            return
        sx, sy = target.w / w, target.h / h
        cr.save()
        cr.rectangle(target.x, target.y, target.w, target.h)
        cr.clip()
        cr.scale(sx, sy)
        Gdk.cairo_set_source_pixbuf(cr, pixbuf, target.x / sx - x, target.y / sy - y)
        cr.paint()
        cr.restore()

    def _cut_veil(self, cr, photo, boxes):
        """Слой «это отрежется»: кадр вне стёкол темнеет, но остаётся видимым.

        В макете это `mask("#0d0f12", [photo], mmR)` при `globalAlpha = .55`; дырки
        в панелях делает чередование заполнения, а не второй проход рисования.
        """
        cr.save()
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.set_source_rgba(*_rgb(CUT_VEIL), CUT_VEIL_ALPHA)
        cr.rectangle(photo.x, photo.y, photo.w, photo.h)
        for box in boxes:
            cr.rectangle(box.x, box.y, box.w, box.h)
        cr.fill()
        cr.restore()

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
        Gdk.cairo_set_source_pixbuf(cr, pixbuf, 0, 0)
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
        allow = deskview.MAX_UPSCALE
        try:
            allow = float((self._field_text(self.slice_fields["allow_upscale"]) or "").strip())
        except ValueError:
            pass
        return deskview.refuses(desk, crop, img_w, img_h, allow)

    def _repaint(self):
        """Стадия и превью показывают один кадр — перерисовывать и подписывать их вместе."""
        self.stage.queue_draw()
        self.thumb.queue_draw()
        self._sync_thumb_note()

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
    # Секция «кадр» — нарезка фото движком wallfit

    def _build_frame_section(self):
        box = self.sections["frame"]
        box.pack_start(
            self._label("поля секции = флаги `wallfit fit`; пусто — как у движка"),
            False, False, 0)

        self.slice_entry = Gtk.Entry()
        self.slice_entry.set_placeholder_text(str(Path.home() / "Изображения") + "/")
        self.slice_entry.set_hexpand(True)
        self.slice_entry.connect("changed", self._on_photo_typed)
        pick = Gtk.Button(label="файл…")
        pick.set_valign(Gtk.Align.CENTER)
        pick.connect("clicked", lambda *_: self._pick_file(self.slice_entry, save=False))
        self._field_row(box, "фото", self.slice_entry, extra=pick)

        # Папка + ‹ › + счётчик: листать надо в окне, а не в файловом менеджере
        # (просьба владельца 28.11.2026). В макете это pick()/stepFile()/srcLabel().
        self.folder_entry = Gtk.Entry()
        self.folder_entry.set_placeholder_text(str(Path.home() / "Изображения"))
        self.folder_entry.set_hexpand(True)
        self.folder_entry.connect("activate", lambda *_: self._load_folder())
        pick_dir = Gtk.Button(label="папка…")
        pick_dir.set_valign(Gtk.Align.CENTER)
        pick_dir.connect("clicked", lambda *_: self._pick_folder())
        self._field_row(box, "папка", self.folder_entry, extra=pick_dir)

        self.prev_btn = Gtk.Button(label="‹")
        self.next_btn = Gtk.Button(label="›")
        self.prev_btn.connect("clicked", lambda *_: self._step_file(-1))
        self.next_btn.connect("clicked", lambda *_: self._step_file(1))
        self.prev_btn.set_sensitive(False)
        self.next_btn.set_sensitive(False)
        self.folder_count = self._label(slicer.count_label(0, 0, None), "mono")
        paging = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        paging.get_style_context().add_class("row")
        paging.pack_start(self.prev_btn, False, False, 0)
        paging.pack_start(self.next_btn, False, False, 0)
        paging.pack_start(self.folder_count, True, True, 0)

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

        box.pack_start(paging, False, False, 0)

        self.slice_apply = Gtk.CheckButton(label="сразу поставить на фон")
        self.slice_apply.set_active(True)
        box.pack_start(self.slice_apply, False, False, 0)

        # правка владельца 28.11.2026, п. 6: нарезка живёт в блоке «кадр», а не в
        # отдельной секции — имя кнопки то же, что `#wfSave` в макете
        run = Gtk.Button(label="WallFit")
        run.get_style_context().add_class("suggested-action")
        run.connect("clicked", lambda *_: self._slice_run())
        self.slice_run_btn = run
        box.pack_start(run, False, False, 0)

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
        if field.key == "monitors":
            entry.set_text(str(wallfit.monitors_file()))
        if field.hint:
            entry.set_placeholder_text(field.hint)
        if field.kind == "file":
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            self._narrow(entry)
            row.pack_start(entry, True, True, 0)
            pick = Gtk.Button(label="…")
            pick.connect("clicked",
                         lambda *_: self._pick_file(entry, save=field.key == "preview"))
            row.pack_start(pick, False, False, 0)
            return row
        return entry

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
            start = Path.home() / "Изображения"
        if start.is_dir():
            dlg.set_current_folder(str(start))
        if save:
            dlg.set_do_overwrite_confirmation(True)
        if dlg.run() == Gtk.ResponseType.OK and dlg.get_filename():
            entry.set_text(dlg.get_filename())
        dlg.destroy()

    def _pick_folder(self):
        dlg = Gtk.FileChooserDialog(title="Папка с фото", transient_for=self,
                                    action=Gtk.FileChooserAction.SELECT_FOLDER)
        dlg.add_button("Отмена", Gtk.ResponseType.CANCEL)
        dlg.add_button("Выбрать", Gtk.ResponseType.OK)
        start = Path(self.folder_entry.get_text() or "").expanduser()
        if not start.is_dir():
            start = Path.home() / "Изображения"
        if start.is_dir():
            dlg.set_current_folder(str(start))
        if dlg.run() == Gtk.ResponseType.OK and dlg.get_filename():
            self.folder_entry.set_text(dlg.get_filename())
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
        self.slice_entry.set_text(str(path))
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
        if self.pages.get_visible_child_name() != "wallfit":
            return False
        if event.keyval not in (Gdk.KEY_Left, Gdk.KEY_Right):
            return False
        if isinstance(self.get_focus(), Gtk.Editable):
            return False
        self._step_file(-1 if event.keyval == Gdk.KEY_Left else 1)
        return True

    def _slice_run(self):
        raw = (self.slice_entry.get_text() or "").strip()
        if not raw:
            self.slice_status.set_text("скажите, какое фото нарезать")
            return
        photo = Path(raw).expanduser()
        if not photo.is_file():
            self.slice_status.set_text(f"фото не найдено: {photo}")
            return
        values = {key: self._field_text(widget) for key, widget in self.slice_fields.items()}
        apply_after = self.slice_apply.get_active()
        self.slice_run_btn.set_sensitive(False)
        self.slice_status.set_text("нарезка…")

        def done(text, ok):
            self._say(text)
            self.slice_status.set_text(text)
            self.slice_status.get_style_context().remove_class("bad")
            self.slice_status.get_style_context().remove_class("good")
            self.slice_status.get_style_context().add_class("bad" if not ok else "good")
            self.slice_run_btn.set_sensitive(True)
            self.refresh_all()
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

    # ------------------------------------------------------------------
    # Секция «wallai» — заготовка под генерацию обоев через AI

    def _build_ai_section(self):
        box = self.sections["ai"]
        box.pack_start(
            self._label("AI-бэкенд не подключён: генерировать нечем, здесь нет ни сети, ни "
                        "моделей. Поля сохраняются в конфиг и переживут перезапуск окна."),
            False, False, 0)
        self.ai_provider_entry = self._ai_field(box, "провайдер", "например, ollama", "ai_provider")
        self.ai_model_entry = self._ai_field(box, "модель", "например, sd-turbo", "ai_model")
        self.ai_prompt_entry = self._ai_field(box, "промпт", "что рисовать", "ai_prompt")
        self.ai_size_entry = self._ai_field(box, "размер", "например, 4024x1920", "ai_size")
        run = Gtk.Button(label="сгенерировать через AI")
        run.set_sensitive(False)
        run.set_tooltip_text("кнопка станет активна, когда появится бэкенд")
        self.ai_run_btn = run
        box.pack_start(run, False, False, 0)

    def _ai_field(self, box, label_text, placeholder, key):
        """Поле wallai: значение принадлежит конфигу, а не виджету.

        На диск уходит только по «enter» и уходу фокуса — набор по буквам не должен
        перезаписывать файл конфига на каждый символ.
        """
        entry = Gtk.Entry()
        entry.set_placeholder_text(placeholder)
        entry.set_text(getattr(self.cfg, key))
        entry.connect("changed", lambda widget: setattr(self.cfg, key, widget.get_text()))
        for signal in ("activate", "focus-out-event"):
            entry.connect(signal, lambda *_: save_config(self.cfg))
        self._field_row(box, label_text, entry)
        return entry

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
                text = f"{var.title} · {var.tag}"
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
        self.btn_delete.set_tooltip_text("удалить выбранный сгенерированный файл")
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
        self.btn_delete.set_sensitive(item.kind == "generated")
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
        if not self.selected or self.selected.kind != "generated":
            return
        try:
            self.selected.path.unlink()
            self._say("удалено: " + self.selected.path.name)
            self.selected = None
            self.refresh_all()
        except Exception as exc:
            self._say(f"ошибка: {exc}")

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
        try:
            wallfit.write_layout()
        except Exception as exc:
            self._say(f"снимок не обновлён: {exc}")
            return
        self.desk = wallfit.probe()
        self._repaint()
        self.refresh_status()
        self._say(f"стол переснят: {self.desk.width_mm:g}×{self.desk.height_mm:g} мм")

    # ------------------------------------------------------------------
    # Настройки

    def _settings_dialog(self):
        """Диалог собирается, но не запускается: `run()` блокирует до ответа, а тест
        обязан заглянуть внутрь панелей."""
        dlg = Gtk.Dialog(title="Настройки WallGen", transient_for=self, modal=True)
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
        dialog.set_program_name("WallGen")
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
        self.items = service.library(self.cfg)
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
            f"срез: {service.status(cfg).get('sliced', 0)}",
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
