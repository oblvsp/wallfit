# Генератор фикстуры exif_6_2x1.jpg для теста
# renderer::exif_orientation_is_applied_before_geometry.
#
# Фикстура: JPEG 2x1 с тегом EXIF Orientation=6 (Rotate90). Пиксели разные
# (слева чёрный, справа красный), чтобы поворот был виден не только по размеру.
# Pillow ставит APP1 "Exif\0\0", тег 0x0112=274 читается обратно в том же
# вызове ниже. Картинка коммитится, скрипт остаётся как описание происхождения:
# воспроизвести фикстуру можно только так, байты вручную выдумывать не надо.
# Запуск из корня репозитория: python3 tests/fixtures/gen_exif_6.py
from pathlib import Path

from PIL import Image

OUT = Path(__file__).with_name("exif_6_2x1.jpg")
ORIENTATION = 6


def exif_with_orientation(value):
    ex = Image.Exif()
    ex[0x0112] = value          # 274 = Orientation
    return ex


def build(width, height, orientation):
    im = Image.new("RGB", (width, height))
    for x in range(width):
        for y in range(height):
            im.putpixel((x, y), (255 if x else 0, 255 if y else 0, 0))
    im.save(OUT, "JPEG", exif=exif_with_orientation(orientation))


def verify():
    with Image.open(OUT) as back:
        exif = back.getexif()
        assert back.size == (2, 1), back.size
        assert exif[0x0112] == 6, exif[0x0112]
    print(f"{OUT.name}: 2x1 jpeg записан, EXIF Orientation={exif[0x0112]}")


build(2, 1, ORIENTATION)
verify()
