"""§4 + §8: seed фиксирован — чернила объявивших акцент различаются по вариантам палитры,
чернила необъявивших совпадают побайтово; метаданные называют вариант, а не имя стиля."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image

from wallgen_app import classic, palettes, wallfit

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"
SEED = 7

# Пресеты, чей полный рендер на фикстуре падает предсуществующим дефектом сцены
# (задача #134). Обход сравнивает у них низкие буферы и пинует сам дефект.
FIRE_BROKEN = ("04-fire",)


def layout():
    """Фикстура, а не живая раскладка (R-19): иначе приёмка зависит от стола пользователя."""
    return wallfit.layout(wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8"))))


def render(slug, variant):
    """(md5 чернил, tEXt, возвращённый словарь) одного рендера с фиксированным seed."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / f"{slug}.png"
        meta = classic.render_classic(slug, SEED, out, layout=layout(), scanlines=False,
                                      variant=palettes.get(variant))
        with Image.open(out) as im:
            return (hashlib.md5(im.convert("RGB").tobytes()).hexdigest(),
                    dict(im.text), meta)


class Ink(unittest.TestCase):
    def test_declaring_presets_change_their_inks(self):
        for slug in sorted(classic.ACCENT_ROLES):
            self.assertNotEqual(render(slug, "v1")[0], render(slug, "v3")[0], slug)

    def test_other_presets_have_identical_inks(self):
        for slug, _t, _tech, _pal in classic.PRESETS:
            if slug in classic.ACCENT_ROLES:
                continue
            if slug in FIRE_BROKEN:
                self._assert_broken_scene(slug)
                continue
            self.assertEqual(render(slug, "v1")[0], render(slug, "v3")[0], slug)

    def _assert_broken_scene(self, slug):
        """Сломанный сценой пресет: пин падения + побайтовое равенство низких буферов.

        Пин идёт первым и он обязателен: полный `render_classic` обязан бросать
        `ValueError: not enough image data`. Это предсуществующий дефект сцены
        (задача #134), а не этой правки, и именно пин отвечает на «обход смолчит
        после починки»: как только сцену починят, assertRaises упадёт и вернёт
        пресет в общий цикл сравнения чернил.

        Дальше — сравнение низких буферов между v1 и v3 побайтово. Формулировка
        честная: это чернила низкого буфера по панелям, а не independence всего
        кадра; полный кадр для этого пресета недоступен именно из-за пинованного
        дефекта.

        Измеренное условие дефекта: строка короче `w*3` ровно на панелях, где
        `w % sw != 0` при `sw = max(24, w // 2)` (низ 213 → 636 вместо 639).
        Ожидание намеренно не записано формулой `(w // sw) * sw * 3`: это
        повторение выражения отрисовки, оно ничего не проверяет; проверяемый
        факт — сам факт падения и равенство чернил.
        """
        lay = layout()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError) as cm:
                classic.render_classic(slug, SEED, Path(tmp) / f"{slug}.png",
                                       layout=lay, scanlines=False,
                                       variant=palettes.get("v1"))
            self.assertIn("not enough image data", str(cm.exception))

        geo = classic.Geometry.from_desk(lay.desk)
        pal = classic.CLASSIC_STYLES[slug][2]
        for i in range(len(geo.panels)):
            low = geo.low(i)
            rows = [
                b"".join(bytes(r) for r in
                         classic.t_fire(*low, SEED, i,
                                        classic.ink_palette(pal, palettes.get(v), slug),
                                        geo))
                for v in ("v1", "v3")
            ]
            self.assertEqual(rows[0], rows[1], f"{slug} панель {i}")

    def test_number_of_colors_is_never_changed(self):
        for slug, _t, _tech, pal in classic.PRESETS:
            self.assertEqual(len(classic.ink_palette(pal, palettes.get("v3"), slug)),
                             len(pal), slug)

    def test_variant_none_keeps_the_embedded_palette(self):
        for slug, _t, _tech, pal in classic.PRESETS:
            self.assertEqual(classic.ink_palette(pal, None, slug), list(pal), slug)

    def test_variant_none_render_falls_back_to_default_palette(self):
        """Ветка `variant=None` покрыта настоящим вызовом движка (M-2).

        Без варианта метаданные называют дефолт `palettes.get(None)` — литерал
        снят живым замером, а не взят из того же выражения, что и отрисовка.
        """
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "17-vu.png"
            meta = classic.render_classic("17-vu", SEED, out, layout=layout(),
                                          scanlines=False)
            with Image.open(out) as im:
                self.assertEqual(dict(im.text)["wallgen.palette"], "V1 · Lmintai")
            self.assertEqual(meta["palette"], "V1 · Lmintai")

    def test_metadata_names_the_variant_not_the_style(self):
        _md5, text, meta = render("17-vu", "v2")
        self.assertEqual(text["wallgen.palette"], "V2 · Orchis Green")   # R-21: литерал с BASE
        self.assertEqual(meta["palette"], "V2 · Orchis Green")
        self.assertEqual(text["wallgen.style"], "17-vu")


if __name__ == "__main__":
    unittest.main()
