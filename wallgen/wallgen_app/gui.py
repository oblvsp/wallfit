"""Графический интерфейс WallGen (GTK3)."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from . import __version__, desktop, engine, palettes, service, slicer, wallfit  # noqa: E402
from .engine import apply_palette  # noqa: E402
from .settings import Config, load_config, load_state, save_config  # noqa: E402

MODES = [
    ("modern", "Modern — спокойные градиенты"),
    ("classic", "Classic — демосцена"),
]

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


CSS_TEMPLATE = """
window, .background {{ background-color: {bg}; color: {text}; }}
headerbar {{ background-color: {surface}; border-bottom: 1px solid {line}; }}
headerbar title {{ color: {text}; }}
headerbar subtitle {{ color: {muted}; }}
headerbar button {{ background-color: transparent; color: {text}; border: 1px solid transparent; }}
headerbar button:hover {{ background-color: {line}; }}

.card {{
  background-color: {surface};
  border: 1px solid {line};
  border-radius: 10px;
  padding: 12px;
}}
.card-title {{ color: {muted}; font-size: 11px; letter-spacing: 1px; }}
.dim {{ color: {muted}; }}
.accent {{ color: {accent}; }}
.mono {{ font-family: monospace; font-size: 11px; }}
.hint {{ color: {muted}; font-size: 11px; }}

button {{ background-image: none; background-color: {line}; color: {text}; border: 1px solid {line}; }}
button:hover {{ background-color: {accent}; color: {bg}; }}
button.flat {{ background-color: transparent; border-color: transparent; color: {text}; }}
button.suggested-action {{ background-color: {accent}; color: {bg}; border-color: {accent}; }}
button.suggested-action:hover {{ background-color: {accent2}; color: {bg}; }}
button.destructive {{ background-color: {bad}; color: {text}; border-color: {bad}; }}
button.destructive:hover {{ background-color: {bad}; color: {bg}; }}
button:disabled {{ background-color: {surface}; color: {muted}; border-color: {line}; }}

/* Активная вкладка StackSwitcher рисуется темой как «проверенная» кнопка:
   светлый текст на тёмной подложке — нужно вернуть свой цвет. */
stackswitcher button {{ background-color: transparent; color: {text}; border-color: transparent; }}
stackswitcher button:hover {{ background-color: {line}; color: {text}; }}
stackswitcher button:checked {{ background-color: {surface}; color: {accent}; border-color: {accent}; }}

entry, spinbutton, combobox {{ background-color: {bg}; color: {text}; }}
entry:focus, spinbutton:focus {{ border-color: {accent}; }}
combobox button {{ background-color: {line}; color: {text}; border: 1px solid {line}; }}

flowboxchild {{ background-color: transparent; border: 1px solid transparent; border-radius: 10px; }}
flowboxchild:selected {{ background-color: {surface}; border: 1px solid {accent}; }}
frame {{ border-color: {line}; }}

statusbar {{ background-color: {surface}; color: {muted}; }}

/* Всплывающие окна — отдельные окна, они не наследуют цвет от window.
   Без этих правил текст в меню и в списке выбора стиля невидим. */
menu, .menu, popover.background, .popup-menu {{
  background-color: {surface};
  color: {text};
  border: 1px solid {line};
}}
menuitem, .menuitem {{ color: {text}; background-color: {surface}; padding: 5px 12px; }}
menuitem:hover, .menuitem:hover {{ background-color: {accent}; color: {bg}; }}
menuitem:disabled {{ color: {muted}; }}
menuseparator {{ color: {line}; }}
treeview.view {{ background-color: {surface}; color: {text}; }}
treeview.view:hover {{ background-color: {line}; }}
treeview.view:selected {{ background-color: {accent}; color: {bg}; }}
treeview.view:selected:focus {{ background-color: {accent}; color: {bg}; }}

dialog.messagedialog, aboutdialog {{ background-color: {surface}; color: {text}; }}
dialog.messagedialog label {{ color: {text}; }}
dialog.messagedialog label.secondary {{ color: {muted}; }}
dialog.messagedialog button {{ background-color: {line}; color: {text}; border: 1px solid {line}; }}
dialog.messagedialog button:hover {{ background-color: {accent}; color: {bg}; }}
"""


def build_css(variant) -> bytes:
    """CSS под текущий вариант палитры."""
    t = variant.tokens

    def token(name: str, fallback: str) -> str:
        value = t.get(name)
        return value if value else fallback

    return CSS_TEMPLATE.format(
        bg=token("bg", "#0F1115"),
        surface=token("surface", "#171A21"),
        line=token("line", "#232833"),
        text=token("text", "#E6E8EB"),
        muted=token("muted", "#9AA4B2"),
        accent=token("accent", "#4CC38A"),
        accent2=token("accent2", "#6FD7A1"),
        warn=token("warn", "#E0B341"),
        bad=token("bad", "#E5484D"),
    ).encode("utf-8")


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


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="WallGen")
        # 960x800 — чтобы стартовый размер влезал и в узкую панель 1024 px, и в
        # низкую 1080 px вместе с тенью CSD (+52 по каждой оси). 1280x820 не
        # влезал ни в одну портретную панель, и окно «нормально» открывалось
        # только на центральной.
        self.set_default_size(960, 800)
        # Минимум через geometry hints, а не set_size_request: последний задаёт и
        # желаемый размер тоже, поэтому снятие maximize сбрасывало окно к минимуму.
        hints = Gdk.Geometry()
        hints.min_width = 880
        hints.min_height = 620
        self.set_geometry_hints(None, hints, Gdk.WindowHints.MIN_SIZE)
        self.cfg = load_config()
        self.items = []
        self.selected = None
        self.thumbs = {}
        self.css_provider = None
        self.syncing = True

        self.variant = palettes.get(self.cfg.palette)
        apply_palette(self.variant.tokens)
        self._apply_palette(self.variant)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        # Стек по умолчанию homogeneous: скрытая страница добавляет свой минимум
        # к размеру окна, и окно становилось выше любого монитора стола.
        self.stack.set_vhomogeneous(False)
        self.stack.set_hhomogeneous(False)
        self.stack.add_titled(self._build_library(), "library", "Библиотека")
        self.stack.add_titled(self._build_generate(), "generate", "Генерация")
        # Заголовок окна — сам HeaderBar: иначе Cinnamon рисует вторую полосу поверх.
        self.set_titlebar(self._build_header())
        root.pack_start(self.stack, True, True, 0)
        root.pack_end(self._build_statusbar(), False, False, 0)
        self.add(root)

        self.stack.connect("notify::visible-child", self._on_page_changed)
        self.connect("focus-in-event", self._on_focus_in)
        GLib.timeout_add_seconds(30, self._on_tick_refresh)
        self.syncing = False

    # ------------------------------------------------------------------
    # Каркас

    def _apply_palette(self, variant):
        provider = Gtk.CssProvider()
        provider.load_from_data(build_css(variant))
        screen = Gdk.Screen.get_default()
        if self.css_provider is not None:
            Gtk.StyleContext.remove_provider_for_screen(screen, self.css_provider)
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.css_provider = provider

    def _build_header(self):
        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        hb.props.title = "WallGen"
        hb.props.subtitle = "процедурные обои · Rust-геометрия + демосцена"

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        # «Нарезать» левее переключателя страниц: это действие над обеими страницами,
        # а не третья страница — окно нарезки открывают и с «Библиотеки».
        self.slice_btn = Gtk.Button(label="Нарезать")
        self.slice_btn.set_tooltip_text("Нарезать фото под измеренный стол (движок wallfit)")
        self.slice_btn.connect("clicked", self._open_slicer)
        box.pack_start(self.slice_btn, False, False, 0)
        switcher = Gtk.StackSwitcher()
        switcher.set_stack(self.stack)
        box.pack_start(switcher, False, False, 0)
        self.header_box = box
        hb.set_custom_title(box)

        menu = Gtk.MenuButton()
        menu.set_tooltip_text("Действия")
        image = Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON)
        menu.add(image)
        menu_menu = Gtk.Menu()

        for label, handler in (
            ("Сгенерировать по всем стилям", self._generate_all),
            ("Настройки…", self._open_settings),
            ("Обновить", lambda *_: self.refresh_all()),
            ("Открыть папку обоев", lambda *_: desktop.open_folder(self.cfg.wall_path)),
            ("Вернуть исходный фон", self._restore_original),
            ("Пересобрать превью", self._rebuild_thumbs),
            ("О программе", self._about),
        ):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", handler)
            menu_menu.append(item)
        menu_menu.show_all()
        menu.set_popup(menu_menu)
        hb.pack_end(menu)
        return hb

    def _build_statusbar(self):
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar.get_style_context().add_class("statusbar")
        bar.set_border_width(6)
        self.status_thumb = Gtk.Image()
        self.status_thumb.set_size_request(96, 42)
        bar.pack_start(self.status_thumb, False, False, 0)
        self.status_label = Gtk.Label(label="загрузка…")
        self.status_label.set_xalign(0)
        self.status_label.set_ellipsize(Pango.EllipsizeMode.END)
        bar.pack_start(self.status_label, True, True, 0)
        return bar

    # ------------------------------------------------------------------
    # Библиотека

    def _build_library(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        outer.set_border_width(12)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.filter_entry = Gtk.SearchEntry()
        self.filter_entry.set_placeholder_text("Поиск по имени…")
        self.filter_entry.connect("search-changed", lambda *_: self._reload_flow())
        left.pack_start(self.filter_entry, False, False, 0)

        self.flow = Gtk.FlowBox()
        self.flow.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.flow.set_min_children_per_line(2)
        self.flow.set_max_children_per_line(3)
        self.flow.set_homogeneous(True)
        self.flow.set_column_spacing(10)
        self.flow.set_row_spacing(10)
        self.flow.connect("selected-children-changed", self._on_selection)
        self.flow.connect("button-press-event", self._on_flow_press)
        # без нулевой минимальной высоты список тянет окно до 1148 px и шапка
        # уезжает в щель между мониторами (верх правого экрана — y=200)
        self.flow.set_size_request(-1, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.flow)
        left.pack_start(scroll, True, True, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right.set_size_request(430, -1)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("card")
        title = Gtk.Label(label="ПРЕДПРОСМОТР")
        title.get_style_context().add_class("card-title")
        title.set_xalign(0)
        card.pack_start(title, False, False, 0)
        self.preview = Gtk.Image()
        self.preview.set_size_request(400, 174)
        card.pack_start(self.preview, False, False, 0)
        self.preview_label = Gtk.Label(label="Ничего не выбрано")
        self.preview_label.set_xalign(0)
        self.preview_label.set_line_wrap(True)
        self.preview_label.get_style_context().add_class("dim")
        card.pack_start(self.preview_label, False, False, 0)
        right.pack_start(card, False, False, 0)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.btn_apply = Gtk.Button(label="Поставить")
        self.btn_apply.get_style_context().add_class("suggested-action")
        self.btn_apply.connect("clicked", self._apply_selected)
        self.btn_apply.set_sensitive(False)
        buttons.pack_start(self.btn_apply, True, True, 0)
        self.btn_delete = Gtk.Button(label="Удалить")
        self.btn_delete.connect("clicked", self._delete_selected)
        self.btn_delete.set_sensitive(False)
        buttons.pack_start(self.btn_delete, True, True, 0)
        right.pack_start(buttons, False, False, 0)

        self.btn_delete_all = Gtk.Button(label="Удалить все сгенерированные")
        self.btn_delete_all.get_style_context().add_class("destructive")
        self.btn_delete_all.connect("clicked", self._delete_all)
        right.pack_start(self.btn_delete_all, False, False, 0)

        restore = Gtk.Button(label="Вернуть исходный фон")
        restore.connect("clicked", self._restore_original)
        right.pack_start(restore, False, False, 0)

        pane = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        # 520 + 430 (минимум правой колонки) = 950 — стартовая ширина окна 960 px,
        # при прежних 700 правая колонка обрезалась бы по край экрана.
        pane.set_position(520)
        pane.add1(left)
        pane.add2(right)
        outer.pack_start(pane, True, True, 0)
        return outer

    def _reload_flow(self):
        for child in self.flow.get_children():
            self.flow.remove(child)
        query = (self.filter_entry.get_text() or "").strip().lower()
        for item in self.items:
            hay = f"{item.path.name} {item.title} {item.style}".lower()
            if query and query not in hay:
                continue
            self.flow.add(self._make_child(item))
        self.flow.show_all()

    def _make_child(self, item):
        child = Gtk.FlowBoxChild()
        child.item = item
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_border_width(6)
        img = Gtk.Image()
        img.set_size_request(240, 105)
        box.pack_start(img, False, False, 0)
        label = Gtk.Label(label=item.title)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        box.pack_start(label, False, False, 0)
        sub = Gtk.Label(label=f"{item.mode} · {item.size // 1024} KiB")
        sub.get_style_context().add_class("dim")
        sub.get_style_context().add_class("mono")
        box.pack_start(sub, False, False, 0)
        child.add(box)
        child.get_style_context().add_class("thumb")

        thumb = self.thumbs.get(item.path)
        if thumb:
            img.set_from_pixbuf(thumb)
        else:
            self._load_thumb_async(item, img)
        return child

    def _load_thumb_async(self, item, img):
        def work():
            try:
                path = service.make_thumb(item.path, 440)
                pix = _pixbuf(path, 240, 105)
            except Exception:
                pix = None
            if pix is not None:
                GLib.idle_add(self._set_thumb, item.path, img, pix)

        threading.Thread(target=work, daemon=True).start()

    def _set_thumb(self, path, img, pix):
        try:
            img.set_from_pixbuf(pix)
        except Exception:
            pass
        return False

    def _on_selection(self, _flow):
        children = self.flow.get_selected_children()
        if not children:
            return
        item = getattr(children[0], "item", None)
        if item is not None:
            self.select_item(item)

    def _on_flow_press(self, _widget, event):
        if event.type == Gdk.EventType._2BUTTON_PRESS and self.selected:
            self._apply_selected()
        return False

    def select_item(self, item):
        self.selected = item
        self.btn_apply.set_sensitive(True)
        self.btn_delete.set_sensitive(item.kind == "generated")
        try:
            big = service.make_thumb(item.path, 800)
            pix = _pixbuf(big, 400, 174)
            if pix:
                self.preview.set_from_pixbuf(pix)
        except Exception:
            pass
        meta = service._png_meta(item.path)
        metrics = ""
        if meta and meta[0]:
            style, seed = meta
            metrics = f"стиль {style}, seed {seed}"
        self.preview_label.set_text(
            f"{item.title}\n{item.path.name}\n{item.mode} · {item.size // 1024} KiB"
            + (f"\n{metrics}" if metrics else "")
        )

    def _apply_selected(self, *_):
        if not self.selected:
            return
        try:
            service.apply_path(self.cfg, self.selected.path, self.selected.style, self.selected.seed)
            self._say("применено: " + self.selected.path.name)
            self.refresh_status()
        except Exception as exc:
            self._say(f"ошибка: {exc}")

    def _delete_selected(self, *_):
        if not self.selected or self.selected.kind != "generated":
            return
        try:
            self.selected.path.unlink()
            self._say("удалено: " + self.selected.path.name)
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
    # Генерация

    def _build_generate(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.set_border_width(16)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.get_style_context().add_class("card")
        title = Gtk.Label(label="НОВЫЕ ОБОИ")
        title.get_style_context().add_class("card-title")
        title.set_xalign(0)
        card.pack_start(title, False, False, 0)

        grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        grid.set_column_homogeneous(False)

        grid.attach(Gtk.Label(label="Режим", xalign=0), 0, 0, 1, 1)
        self.mode_combo = Gtk.ComboBoxText()
        for slug, text in MODES:
            self.mode_combo.append(slug, text)
        self.mode_combo.set_active_id(self.cfg.mode)
        self.mode_combo.connect("changed", self._on_mode_changed)
        grid.attach(self.mode_combo, 1, 0, 1, 1)

        self.palette_label = Gtk.Label(label="Палитра", xalign=0)
        self.palette_label.set_no_show_all(True)
        grid.attach(self.palette_label, 0, 1, 1, 1)
        self.palette_menu = Gtk.MenuButton()
        self.palette_menu.set_no_show_all(True)
        self.palette_menu.set_tooltip_text("цвета современных обоев и тема окна")
        grid.attach(self.palette_menu, 1, 1, 1, 1)

        grid.attach(Gtk.Label(label="Стиль", xalign=0), 0, 2, 1, 1)
        self.style_combo = Gtk.ComboBoxText()
        grid.attach(self.style_combo, 1, 2, 1, 1)

        grid.attach(Gtk.Label(label="Количество", xalign=0), 0, 3, 1, 1)
        self.gen_spin = Gtk.SpinButton.new_with_range(1, service.MAX_BATCH, 1)
        self.gen_spin.set_value(1)
        self.gen_spin.set_numeric(True)
        self.gen_spin.set_tooltip_text("сколько картинок сгенерировать за один раз")
        grid.attach(self.gen_spin, 1, 3, 1, 1)

        grid.attach(Gtk.Label(label="Seed", xalign=0), 0, 4, 1, 1)
        self.seed_entry = Gtk.Entry()
        self.seed_entry.set_placeholder_text("пусто — случайный")
        grid.attach(self.seed_entry, 1, 4, 1, 1)
        card.pack_start(grid, False, False, 0)

        scope = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self.scope_selected = Gtk.RadioButton.new_with_label_from_widget(
            None, "Выбранный стиль"
        )
        self.scope_all = Gtk.RadioButton.new_with_label_from_widget(
            self.scope_selected, "Все стили"
        )
        scope.pack_start(self.scope_selected, False, False, 0)
        scope.pack_start(self.scope_all, False, False, 0)
        card.pack_start(scope, False, False, 0)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.gen_btn = Gtk.Button(label="Сгенерировать")
        self.gen_btn.connect("clicked", lambda *_: self._generate(False))
        row.pack_start(self.gen_btn, True, True, 0)
        self.gen_apply_btn = Gtk.Button(label="Сгенерировать и поставить")
        self.gen_apply_btn.get_style_context().add_class("suggested-action")
        self.gen_apply_btn.connect("clicked", lambda *_: self._generate(True))
        row.pack_start(self.gen_apply_btn, True, True, 0)
        self.gen_all_btn = Gtk.Button(label="Все стили")
        self.gen_all_btn.connect("clicked", lambda *_: self._generate_all())
        row.pack_start(self.gen_all_btn, True, True, 0)
        card.pack_start(row, False, False, 0)

        self.gen_status = Gtk.Label(label="")
        self.gen_status.set_xalign(0)
        self.gen_status.get_style_context().add_class("dim")
        card.pack_start(self.gen_status, False, False, 0)

        self.gen_preview = Gtk.Image()
        # Ширину не просим: 900 px не влезали в портретную панель 1024 px, а
        # высота 392 — это естественный размер превью 16:9, он и есть минимум.
        self.gen_preview.set_size_request(-1, 392)
        # Превью — сразу под карточкой генерации: страница теперь прокручивается,
        # и результат должен оставаться в первом экране, а не под «Оборотом».
        outer.pack_start(card, False, False, 0)
        outer.pack_start(self.gen_preview, True, True, 0)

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

        self._rebuild_style_combo()
        self._rebuild_palette_menu()
        self._update_palette_row()
        # Страница несжимаема по содержимому (две карточки + превью), поэтому её
        # минимум переносился на окно: 1146 px против 1080 px у DP-2. Скролл
        # снимает минимум, а Viewport всё равно отдаёт детям всю высоту, когда
        # она есть.
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(outer)
        return scroller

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

    def _update_palette_row(self):
        """Палитра — только для современных стилей, у классических своя."""
        show = self.cfg.mode != "classic"
        self.palette_label.set_visible(show)
        self.palette_menu.set_visible(show)

    def _set_palette(self, slug):
        if not slug:
            return
        if slug != self.cfg.palette:
            self.cfg.palette = slug
            save_config(self.cfg)
            self.variant = palettes.get(slug)
            apply_palette(self.variant.tokens)
            self._apply_palette(self.variant)
            self._say(f"палитра: {self.variant.title}")
        # меню пересобираем после обработки сигнала, иначе оно само себя убивает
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
        self._rebuild_style_checks()
        self._update_palette_row()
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
                pix = _pixbuf(service.make_thumb(path, 1100), 900, 392)
            except Exception as exc:
                GLib.idle_add(self._gen_done, None, f"ошибка: {exc}", count)
                return
            m = last.get("metrics") or {}
            extra = f" · средняя {m['mean']:.0f}" if m else ""
            text = (
                f"готово: {count} шт. · {last['style']} · {last['elapsed']:.2f} с · "
                f"{last['size'] // 1024} KiB{extra}"
            )
            GLib.idle_add(self._gen_done, pix, text, count)

        threading.Thread(target=work, daemon=True).start()

    def _set_busy(self, busy: bool):
        for btn in (self.gen_btn, self.gen_apply_btn, self.gen_all_btn):
            btn.set_sensitive(not busy)

    def _gen_done(self, pix, text, count=1):
        if pix is not None:
            self.gen_preview.set_from_pixbuf(pix)
        self.gen_status.set_text(text)
        self._set_busy(False)
        self.refresh_library()
        self.refresh_status()
        return False

    def _rebuild_style_checks(self):
        for child in self.style_box.get_children():
            self.style_box.remove(child)
        self.style_checks = {}
        available = service.styles_for(self.cfg.mode)
        selected = [s for s in self.cfg.styles if s in available] or list(available)
        for slug, (title, note) in available.items():
            check = Gtk.CheckButton(label=f"{title} — {note}")
            check.set_active(slug in selected)
            self.style_checks[slug] = check
            self.style_box.add(check)
        self.style_box.show_all()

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
    # Нарезка фото движком wallfit

    SLICER_W = 620
    SLICER_H = 720

    def _open_slicer(self, *_):
        dlg = self._slicer_dialog()
        dlg.show_all()
        dlg.run()
        dlg.destroy()

    def _slicer_dialog(self):
        """Поля диалога — ровно флаги `wallfit fit`; пустое поле значит «как у движка».

        Строк больше, чем выдерживает низкая панель, поэтому они под ScrolledWindow,
        а запуск и ответ — вне прокрутки: тот же урок, что и со страницей «Генерация».
        """
        dlg = Gtk.Dialog(title="Нарезать фото под стол", transient_for=self, modal=True)
        dlg.set_default_size(self.SLICER_W, self.SLICER_H)
        dlg.add_button("Закрыть", Gtk.ResponseType.CLOSE)
        content = dlg.get_content_area()

        grid = Gtk.Grid(row_spacing=6, column_spacing=10)
        grid.set_border_width(4)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(grid)
        content.pack_start(scroller, True, True, 0)

        self.slice_fields = {}
        row = 0

        photo = Gtk.Entry()
        photo.set_placeholder_text(str(Path.home() / "Изображения") + "/")
        photo.set_hexpand(True)
        photo_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        photo_row.pack_start(photo, True, True, 0)
        pick = Gtk.Button(label="Файл…")
        pick.connect("clicked", lambda *_: self._pick_file(photo, save=False))
        photo_row.pack_start(pick, False, False, 0)
        self._grid_row(grid, row, "фото", "любимый снимок; холст соберёт движок", photo_row)
        self.slice_photo = photo
        row += 1

        for field in slicer.FIELDS:
            widget = self._slicer_field(field)
            self.slice_fields[field.key] = widget
            self._grid_row(grid, row, field.label, field.help, widget)
            row += 1

        self.slice_apply = Gtk.CheckButton(label="сразу поставить на фон")
        self.slice_apply.set_active(True)
        self._grid_row(grid, row, "", "", self.slice_apply)
        row += 1

        self.slice_status = Gtk.Label(label="")
        self.slice_status.set_xalign(0)
        self.slice_status.set_line_wrap(True)
        self.slice_status.get_style_context().add_class("dim")
        content.pack_start(self.slice_status, False, False, 0)

        run = Gtk.Button(label="Нарезать")
        run.set_halign(Gtk.Align.END)
        run.get_style_context().add_class("suggested-action")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        box.pack_end(run, False, False, 0)
        content.pack_start(box, False, False, 0)
        run.connect("clicked", lambda *_: self._slice_start(dlg, run))
        return dlg

    def _slicer_field(self, field):
        if field.kind == "choice":
            combo = Gtk.ComboBoxText()
            for value in field.choices:
                combo.append(value, value if value else "как у движка")
            combo.set_active_id("")
            return combo
        entry = Gtk.Entry()
        entry.set_hexpand(True)
        if field.key == "monitors":
            entry.set_text(str(wallfit.monitors_file()))
        if field.hint:
            entry.set_placeholder_text(field.hint)
        if field.kind == "file":
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.pack_start(entry, True, True, 0)
            pick = Gtk.Button(label="…")
            pick.connect("clicked",
                         lambda *_: self._pick_file(entry, save=field.key == "preview"))
            row.pack_start(pick, False, False, 0)
            return row
        return entry

    @staticmethod
    def _grid_row(grid, row, label, help_text, widget):
        name = Gtk.Label(label=label)
        name.set_xalign(0)
        name.set_width_chars(18)
        name.set_valign(Gtk.Align.CENTER)
        if help_text:
            widget.set_tooltip_text(help_text)
            name.set_tooltip_text(help_text)
        grid.attach(name, 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)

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

    def _slice_start(self, dlg, run):
        raw = (self.slice_photo.get_text() or "").strip()
        if not raw:
            self.slice_status.set_text("скажите, какое фото нарезать")
            return
        photo = Path(raw).expanduser()
        if not photo.is_file():
            self.slice_status.set_text(f"фото не найдено: {photo}")
            return
        values = {key: self._field_text(widget) for key, widget in self.slice_fields.items()}
        apply_after = self.slice_apply.get_active()
        state = {"alive": True}
        dlg.connect("response", lambda *_: state.update(alive=False))
        run.set_sensitive(False)
        self.slice_status.set_text("нарезка…")

        def done(text):
            self._say(text)
            if state["alive"]:
                self.slice_status.set_text(text)
                run.set_sensitive(True)
            self.refresh_all()
            return False

        def work():
            try:
                res = service.cut_photo(self.cfg, photo, values, apply_after=apply_after)
            except Exception as exc:
                GLib.idle_add(done, f"ошибка: {exc}")
                return
            canvas = (res.get("report") or {}).get("canvas") or {}
            text = f"нарезано: {Path(res['path']).name}"
            if canvas.get("w"):
                text += f" · {canvas['w']}×{canvas['h']}"
            text += " · фон обновлён" if res["applied"] else " · лежит в библиотеке"
            GLib.idle_add(done, text)

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------
    # Настройки

    def _open_settings(self, *_):
        try:
            layout = service.layout_for(self.cfg)
        except Exception as exc:
            self._say(f"настройки не открыты: {exc}")
            return
        dlg = Gtk.Dialog(title="Настройки WallGen", transient_for=self, modal=True)
        dlg.set_default_size(660, -1)
        dlg.add_button("Отмена", Gtk.ResponseType.CANCEL)
        dlg.add_button("Применить", Gtk.ResponseType.APPLY)
        dlg.set_default_response(Gtk.ResponseType.APPLY)

        grid = Gtk.Grid(column_spacing=14, row_spacing=10)
        grid.set_border_width(16)

        grid.attach(Gtk.Label(label="Палитра", xalign=0), 0, 0, 1, 1)
        pal_combo = Gtk.ComboBoxText()
        for slug, var in palettes.VARIANTS.items():
            pal_combo.append(slug, f"{var.title} — {var.tag}")
        pal_combo.set_active_id(self.cfg.palette)
        grid.attach(pal_combo, 1, 0, 1, 1)

        row = 1
        grid.attach(Gtk.Label(label="Мониторы", xalign=0), 0, row, 1, 1)
        grid.attach(Gtk.Label(label="рамка, мм", xalign=0), 1, row, 1, 1)
        grid.attach(Gtk.Label(label="верх панели, мм", xalign=0), 2, row, 1, 1)
        row += 1
        self.bezel_spins = {}
        tops = {}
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
            box.pack_start(check, False, False, 0)
            box.pack_start(top_spin, False, False, 0)
            grid.attach(box, 2, row, 1, 1)
            tops[mon.name] = (check, top_spin)
            row += 1

        grid.attach(Gtk.Label(label="Комфорт", xalign=0), 0, row, 1, 1)
        self.comfort_check = Gtk.CheckButton(label="Гасить яркость слишком контрастных обоев")
        self.comfort_check.set_active(self.cfg.comfort)
        grid.attach(self.comfort_check, 1, row, 1, 1)
        row += 1

        hint = Gtk.Label(
            label="Палитра меняет тему окна и акцент современных стилей. "
            "Классические пресеты сохраняют свои ретро-палитры.\n"
            "Рамка не закрывает пиксели экрана — она задаёт зазор между корпусами. "
            "Картинка пишется в миллиметрах, поэтому на всех мониторах она "
            "одного масштаба, а стык не рвётся.\n"
            "Верх панели меряют линейкой вниз от самой высокой кромки стола. "
            "Без него стол считается по строкам канвы и ошибается на десятки "
            "миллиметров; задавать его надо сразу у всех мониторов."
        )
        hint.set_xalign(0)
        hint.set_line_wrap(True)
        hint.get_style_context().add_class("hint")
        grid.attach(hint, 0, row, 3, 1)

        def sync_apply(*_):
            given = sum(1 for check, _ in tops.values() if check.get_active())
            dlg.set_response_sensitive(
                Gtk.ResponseType.APPLY, given in (0, len(tops))
            )

        for check, _ in tops.values():
            check.connect("toggled", sync_apply)
        sync_apply()

        dlg.get_content_area().add(grid)
        dlg.show_all()
        response = dlg.run()
        if response == Gtk.ResponseType.APPLY:
            self.cfg.palette = pal_combo.get_active_id() or self.cfg.palette
            self.cfg.bezels = {name: spin.get_value() for name, spin in self.bezel_spins.items()}
            self.cfg.top_mm = {
                name: spin.get_value()
                for name, (check, spin) in tops.items()
                if check.get_active()
            }
            self.cfg.comfort = self.comfort_check.get_active()
            save_config(self.cfg)
            self.variant = palettes.get(self.cfg.palette)
            apply_palette(self.variant.tokens)
            self._apply_palette(self.variant)
            self._rebuild_palette_menu()
            self._say("настройки сохранены")
            self.refresh_status()
        dlg.destroy()

    # ------------------------------------------------------------------
    # Общее

    def _restore_original(self, *_):
        try:
            uri = service.restore_original(self.cfg)
            self._say("исходный фон восстановлен")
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
        self.status_label.get_style_context().remove_class("accent")
        self.status_label.get_style_context().add_class("accent")

    def refresh_all(self):
        self.refresh_library()
        self.refresh_status()

    def _refresh_visible(self):
        """Перечитывает то, что видно: папка меняется из CLI, таймера или вручную."""
        name = self.stack.get_visible_child_name()
        if name == "library":
            self.refresh_library()
        self.refresh_status()

    def _on_page_changed(self, *_):
        self._refresh_visible()

    def _on_focus_in(self, *_):
        self._refresh_visible()
        return False

    def _on_tick_refresh(self):
        self._refresh_visible()
        return True

    def refresh_library(self):
        self.items = service.library(self.cfg)
        self.btn_delete_all.set_sensitive(any(i.kind == "generated" for i in self.items))
        self._reload_flow()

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
            f"режим: {dict(MODES).get(cfg.mode, cfg.mode)}",
        ]
        parts.append(
            "пуск: " + (time.strftime("%Y-%m-%d %H:%M", time.localtime(state.last_tick))
                        if state.last_tick else "—")
        )
        self.status_label.set_text("   ·   ".join(parts))


def main() -> int:
    app = WallGenApp()
    return app.run([])
