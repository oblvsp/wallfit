"""Нарезка: движку уходят только заполненные поля, отказ не трогает фон, срезы не чистятся.

Бинарь подменяется заглушкой, которая печатает свой argv как JSON, — тест видит ровно
ту команду, которую `wallfit fit` действительно получил.
"""

import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, PngImagePlugin

from wallgen_app import service, settings, slicer, wallfit
from wallgen_app.settings import Config

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"

ECHO = """#!/usr/bin/env python3
import json, sys
args = sys.argv[1:]
if args[:1] == ["probe"]:
    print(open({fixture!r}, encoding="utf-8").read())
else:
    print(json.dumps({{"args": args}}))
"""

REFUSE = """#!/usr/bin/env python3
import sys
args = sys.argv[1:]
if args[:1] == ["probe"]:
    print(open({fixture!r}, encoding="utf-8").read())
    sys.exit(0)
sys.stderr.write("wallfit: окно не влезает в источник, растяжение выше потолка\\n")
sys.exit(8)
"""


def stub(tmp: Path, name: str, script: str) -> Path:
    path = tmp / name
    path.write_text(script.format(fixture=str(FIXTURE)), encoding="utf-8")
    path.chmod(0o755)
    return path


class EnvCase(unittest.TestCase):
    """Общий стенд: временная папка обоев и заглушка вместо живого бинаря.

    Живой стол недоступен стенду по построению: состояние и превью пишутся в tmp,
    а dconf подменён — иначе мутационный прогон (сломанный `apply_after`) меняет
    обои настоящего стола.
    """

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)
        self.addCleanup(self._dir.cleanup)
        self.cfg = Config(wall_dir=str(self.tmp / "WallGen"))
        self.photo = self.tmp / "Отпуск 2026.jpg"
        self.photo.write_bytes(b"\xff\xd8fake jpeg")
        self.echo = stub(self.tmp, "wallfit-echo", ECHO)
        self.refuse = stub(self.tmp, "wallfit-refuse", REFUSE)
        for name, value in (
            ("STATE_DIR", self.tmp / "state"),
            ("STATE_PATH", self.tmp / "state" / "state.json"),
            ("LOCK_PATH", self.tmp / "state" / "lock"),
            ("THUMB_DIR", self.tmp / "thumbs"),
        ):
            self.isolate(settings, name, value)
        for name, value in (
            ("apply_picture", lambda path: "file://" + str(path)),
            ("restore_uri", lambda uri: uri),
            ("current_uri", lambda: "file:///dev/null"),
            ("current_path", lambda: None),
            ("legacy_original_uri", lambda: None),
        ):
            self.isolate(service.desktop, name, value)

    def isolate(self, module, name, value):
        patcher = unittest.mock.patch.object(module, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def env(self, binary: Path):
        return unittest.mock.patch.dict(
            os.environ,
            {"WALLFIT_BIN": str(binary), "WALLFIT_MONITORS": str(FIXTURE)},
        )


class Fields(EnvCase):
    def test_field_keys_are_real_engine_flags(self):
        """Ни одного выдуманного флага: что есть в секции, то движок понимает.

        Равенства с `_FLAG` больше нет: п. 5 снял с экрана лист предпросмотра, а
        п. 6 увёл раскладку в меню, поэтому секция — подмножество флагов движка.
        """
        self.assertTrue(set(slicer.keys()) <= set(wallfit._FLAG),
                        f"секция просит флагов, которых у движка нет: "
                        f"{set(slicer.keys()) - set(wallfit._FLAG)}")
        self.assertTrue(slicer.LAYOUT_KEY in wallfit._FLAG or
                        slicer.LAYOUT_KEY == "monitors",
                        "раскладка из меню не имеет права уехать под другим именем")

    def test_every_field_is_named_in_russian(self):
        for field in slicer.FIELDS:
            self.assertTrue(field.label, f"у {field.key} пустая метка")
            self.assertTrue(field.help, f"у {field.key} нет пояснения")


class Options(EnvCase):
    def test_blank_fields_never_reach_the_engine(self):
        """Пустое поле без `default` движку не отправляется вовсе."""
        opts = slicer.options({"bezels": "  ", "gravity": " golden "})
        self.assertEqual(opts, {"gravity": "golden", "band_mm": "0"})

    def test_blank_band_means_no_band_not_the_engines_forty(self):
        """П. 4: молчание про полосу = `--band-mm 0`; движковские 40 мм сами не включаются."""
        self.assertEqual(slicer.options({})["band_mm"], "0")

    def test_option_order_follows_the_dialog(self):
        opts = slicer.options({"band_mm": "30", "gravity": "golden", "focus": "0.5,0.4"})
        self.assertEqual(list(opts), ["gravity", "focus", "band_mm"])


class Argv(EnvCase):
    def test_cut_passes_monitors_input_out_and_only_filled_flags(self):
        with self.env(self.echo), self.subTest():
            res = service.cut_photo(
                self.cfg, self.photo, {"gravity": "golden", "band_mm": "30"},
            )
        out = Path(res["path"])
        self.assertEqual(
            res["report"]["args"],
            ["fit", "--json",
             "--monitors", str(FIXTURE),
             "--input", str(self.photo),
             "--out", str(out),
             "--gravity", "golden",
             "--band-mm", "30"],
        )

    def test_explicit_layout_file_overrides_the_default(self):
        other = self.tmp / "other-layout.json"
        other.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
        with self.env(self.echo):
            res = service.cut_photo(self.cfg, self.photo, {"monitors": str(other)})
        args = res["report"]["args"]
        self.assertEqual(args[args.index("--monitors") + 1], str(other))

    def test_cut_lands_in_the_sliced_folder(self):
        with self.env(self.echo):
            res = service.cut_photo(self.cfg, self.photo, {})
        self.assertEqual(Path(res["path"]).parent, self.cfg.sliced_path)
        self.assertTrue(self.cfg.sliced_path.is_dir())


class OutName(EnvCase):
    def test_same_options_reuse_the_same_file(self):
        first = slicer.out_name(self.photo, {})
        self.assertEqual(first, slicer.out_name(self.photo, {}))
        self.assertNotEqual(first, slicer.out_name(self.photo, {"band_mm": "30"}))

    def test_name_is_stem_plus_short_digest(self):
        name = slicer.out_name(Path("/x/Отпуск 2026.jpg"), {})
        stem, digest = name[:-4].rsplit("-", 1)
        self.assertEqual(stem, "Отпуск-2026")
        self.assertEqual(len(digest), 8)
        int(digest, 16)

    def test_slashes_and_junk_cannot_escape_the_folder(self):
        name = slicer.out_name(Path("/x/../../etc:passwd.png"), {})
        self.assertNotIn("/", name)
        self.assertFalse(name.startswith("."))

    def test_an_empty_stem_still_names_a_file(self):
        self.assertTrue(slicer.out_name(Path("/x/!!.png"), {}).startswith("срез-"))

    def test_a_long_stem_is_capped(self):
        name = slicer.out_name(Path("/x/" + "д" * 200 + ".png"), {})
        self.assertEqual(len(name[:-4].rsplit("-", 1)[0]), 40)


class Title(EnvCase):
    def test_title_of_our_own_cut_is_the_source_stem(self):
        self.assertEqual(slicer.title_for(Path("Отпуск-2026-1a2b3c4d.png")), "Отпуск-2026")

    def test_a_foreign_name_survives_untouched(self):
        self.assertEqual(slicer.title_for(Path("постер-ночь.png")), "постер-ночь")


class Library(EnvCase):
    def png(self, path: Path, **pnginfo_keys):
        path.parent.mkdir(parents=True, exist_ok=True)
        with Image.new("RGB", (8, 5)) as im:
            im.save(path, "PNG", pnginfo=self._info(pnginfo_keys))

    @staticmethod
    def _info(keys):
        if not keys:
            return None
        info = PngImagePlugin.PngInfo()
        for key, value in keys.items():
            info.add_text(key, value)
        return info

    def test_sliced_folder_shows_up_in_the_library(self):
        self.png(self.cfg.sliced_path / "Отпуск-2026-1a2b3c4d.png")
        items = service.library(self.cfg)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].kind, "sliced")
        self.assertEqual(items[0].mode, "sliced")
        self.assertEqual(items[0].title, "Отпуск-2026")

    def test_prune_ignores_the_sliced_folder(self):
        """Даже с чанком wallgen.style срез остаётся: mode_paths его папку не сканирует."""
        cut = self.cfg.sliced_path / "Отпуск-2026-1a2b3c4d.png"
        self.png(cut, **{"wallgen.style": "aurora"})
        self.png(self.cfg.modern_path / "aurora-00000001.png", **{"wallgen.style": "aurora"})
        removed = service.prune(self.cfg, keep=0)
        self.assertEqual(removed, ["aurora-00000001.png"])
        self.assertTrue(cut.exists())

    def test_prune_rejects_negative_keep(self):
        """Отрицательный --keep не должен удалять свежие обои из-за среза files[-N:]."""
        p = self.cfg.modern_path / "aurora-00000001.png"
        self.png(p, **{"wallgen.style": "aurora"})
        with self.assertRaises(ValueError):
            service.prune(self.cfg, keep=-5)
        self.assertTrue(p.exists())

    def test_delete_generated_ignores_the_sliced_folder(self):
        cut = self.cfg.sliced_path / "Отпуск-2026-1a2b3c4d.png"
        self.png(cut, **{"wallgen.style": "aurora"})
        with unittest.mock.patch.object(service.desktop, "current_path", return_value=None):
            removed = service.delete_generated(self.cfg)
        self.assertEqual(removed, [])
        self.assertTrue(cut.exists())


class Apply(EnvCase):
    def test_apply_after_cut_goes_through_the_usual_path(self):
        with self.env(self.echo), \
             unittest.mock.patch.object(service, "apply_path", return_value="file://x") as applied:
            res = service.cut_photo(self.cfg, self.photo, {}, apply_after=True)
        applied.assert_called_once()
        self.assertEqual(Path(applied.call_args[0][1]), Path(res["path"]))
        self.assertEqual(res["applied"], "file://x")

    def test_no_checkbox_means_the_wallpaper_is_untouched(self):
        with self.env(self.echo), \
             unittest.mock.patch.object(service, "apply_path") as applied:
            service.cut_photo(self.cfg, self.photo, {})
        applied.assert_not_called()

    def test_refusal_surfaces_the_engine_words(self):
        with self.env(self.refuse), \
             unittest.mock.patch.object(service, "apply_path") as applied:
            with self.assertRaises(wallfit.WallfitRefused) as ctx:
                service.cut_photo(self.cfg, self.photo, {"band_mm": "30"}, apply_after=True)
        applied.assert_not_called()
        self.assertEqual(ctx.exception.rc, 8)
        self.assertIn("окно не влезает", str(ctx.exception))


class Freshness(EnvCase):
    def test_a_missing_layout_still_refuses_before_any_cut(self):
        missing = self.tmp / "нет-такого-файла.json"
        with unittest.mock.patch.dict(
            os.environ, {"WALLFIT_BIN": str(self.echo), "WALLFIT_MONITORS": str(missing)}
        ):
            with self.assertRaises(wallfit.WallfitGeometry) as ctx:
                service.cut_photo(self.cfg, self.photo, {})
        self.assertEqual(ctx.exception.rc, 4)
        self.assertIn("wallfit probe -o", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
