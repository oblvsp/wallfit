# Генератор двух фикстур: exif_6_2x1.jpg и plain_2x1.jpg.
# Первая нужна тесту renderer::exif_orientation_is_applied_before_geometry,
# вторая — renderer::jpeg_without_exif_keeps_the_stored_dims_and_order.
#
# Пиксели у обеих одинаковые (2x1: слева тёмный, справа красный), отличается
# только тег: первая получает APP1 Orientation=6 (Rotate90), вторая пишется
# вовсе без EXIF. Асимметричные пиксели нужны, чтобы поворот был виден не
# только по размеру, — и это утверждение теперь правда: тесты сравнивают
# каналы (в EXIF-версии красный обязан расти сверху вниз, в без EXIF — слева
# направо). Pillow ставит APP1 "Exif\0\0", тег 0x0112=274 читается обратно в
# verify() ниже. Картинки коммитятся, скрипт остаётся как описание
# происхождения: воспроизвести фикстуры можно только этим запуском, байты
# вручную выдумывать не надо.
# Запуск из корня репозитория, без аргументов: python3 tests/fixtures/gen_exif_6.py
from pathlib import Path

from PIL import Image

EXIF_OUT = Path(__file__).with_name("exif_6_2x1.jpg")
PLAIN_OUT = Path(__file__).with_name("plain_2x1.jpg")
ORIENTATION = 6


def exif_with_orientation(value):
    ex = Image.Exif()
    ex[0x0112] = value          # 274 = Orientation
    return ex


def picture():
    """2x1: слева тёмный пиксель, справа красный."""
    im = Image.new("RGB", (2, 1))
    for x in range(2):
        for y in range(1):
            im.putpixel((x, y), (255 if x else 0, 255 if y else 0, 0))
    return im


def build():
    im = picture()
    im.save(EXIF_OUT, "JPEG", exif=exif_with_orientation(ORIENTATION))
    im.save(PLAIN_OUT, "JPEG")            # exif не передаётся вовсе


def verify():
    with Image.open(EXIF_OUT) as exif_back, Image.open(PLAIN_OUT) as plain_back:
        assert exif_back.size == (2, 1), exif_back.size
        assert plain_back.size == (2, 1), plain_back.size
        assert exif_back.getexif()[0x0112] == ORIENTATION, exif_back.getexif()[0x0112]
        assert not plain_back.getexif(), dict(plain_back.getexif())
        assert [exif_back.getpixel(xy) for xy in ((0, 0), (1, 0))] == \
            [plain_back.getpixel(xy) for xy in ((0, 0), (1, 0))]
    print(f"{EXIF_OUT.name}: 2x1 jpeg записан, EXIF Orientation={ORIENTATION}")
    print(f"{PLAIN_OUT.name}: 2x1 jpeg записан, EXIF отсутствует")


build()
verify()
