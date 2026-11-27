## Режимы и палитры


| режим | стили | папка вывода |
|---|---|---|
| `modern` | 14 спокойных градиентов | `~/Изображения/WallGen/modern/` |
| `classic` | 20 демосцена-техник | `~/Изображения/WallGen/classic/` |

Современные стили (`wallgen_app/engine.py` → `STYLES`):

| slug | название | характер | движок |
|---|---|---|---|
| `aurora` | Aurora | мягкие полярные ленты | поле |
| `deepfield` | Deep Field | тихое звёздное поле | поле + деталь |
| `orbit` | Orbit | тонкие орбиты вокруг свечения | конвейер |
| `gridhorizon` | Grid Horizon | перспективная сетка | поле + деталь |
| `dune` | Dune | песчаные гряды | поле |
| `rain` | Rain | дождь по стеклу | конвейер |
| `marble` | Marble | тонкие жилки камня | поле |
| `mist` | Mist | слоистый туман | поле |
| `lattice` | Lattice | ромбовидная сетка | конвейер |
| `bokeh` | Bokeh | мягкие пятна света | конвейер |
| `ridge` | Ridge | слоистые хребты | конвейер |
| `ripple` | Ripple | круги по воде | поле |
| `mesh` | Mesh | плавные пятна цвета | поле |
| `strata` | Strata | осадочные слои | поле |

Классические пресеты (`wallgen_app/classic.py` → `PRESETS`, slug = имя для `--style`):

`01-copper` Copper · `02-raster` Raster Bars · `03-plasma` Plasma · `04-fire` Fire ·
`05-starfield` Starfield · `06-tunnel` Tunnel · `07-rotozoom` Rotozoom · `08-twister` Twister ·
`09-glenz` Glenz · `10-boing` Boing · `11-metaballs` Metaballs · `12-xor` XOR ·
`13-mandelbrot` Mandelbrot · `14-mode7` Mode 7 · `15-petscii` PETSCII · `16-vectors` Vectors ·
`17-vu` VU Meter · `18-palette` Palette Ramp · `19-zx-clash` ZX Clash · `20-copper-sky` Copper Sky

Палитры (`palette` в конфиге):

| slug | название | характер |
|---|---|---|
| `v0` | Native | минимум риска |
| `v1` | Lmintai | по умолчанию |
| `v2` | Orchis Green | «материал» |
| `v3` | Dracula | контраст |

Выбор палитры действует на всю современную генерацию — GUI и CLI (`apply_palette()`), а
акцентные чернила демосцены берутся из выбранной палитры.
Обои, сгенерированные до смены палитры, нужно перегенерировать: цвет в них останется прежним.
