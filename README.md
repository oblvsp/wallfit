# wallfit — обои мультимонитора с непрерывностью в миллиметрах

CLI-инструмент на Rust: из одного фото собирает PNG-обои для multimonitor-раскладки
с физической непрерывностью изображения через рамки мониторов. Раскладка берётся из
`xrandr --listmonitors` (X11) или JSON-файла; инструмент только рисует файл и ничего
не применяет к рабочему столу.

## Состав

- `src/` — Rust CLI: аргументы, геометрия стола, кадрирование, рендер, полоса под иконки.
- `tests/` — интеграционные тесты, proptest, JSON/PNG/JPEG-фикстуры.
- `tools/` — `wallfit-desk.html`: офлайн-редактор раскладки и кадра в браузере.
- `docs/readme/` — кадрирование, полоса, геометрия, коды возврата, редактор.
- `wallgen/` — Python GTK-генератор обоев (свой README), потребитель мм-раскладки.

## Возможности

- `wallfit probe` — раскладка и стол в мм (`--json`); `wallfit fit` — PNG на bounding box
  раскладки (под `picture-options spanned`).
- Своя плотность px/мм у каждой панели, кадрирование и масштаб в мм-пространстве стола.
- Рамки `--bezels NAME=MM`/`*=MM` и верхи `top_mm` из чужого `config.json` (только чтение).
- Кадрирование: `--focus`, `--gravity`, `--shift`, `--mm-per-px`, `--allow-upscale`.
- Полоса под иконки `--band-mm`/`--band-color`; лист предпросмотра `--preview`.

## Требования

- Linux с X11 и `xrandr` в PATH; на Wayland обязателен `--monitors FILE`.
- Rust stable ≥ 1.88 (MSRV зависимости `image`), см. `rust-toolchain.toml`.

## Сборка / запуск / тесты

```bash
cargo build --release            # бинарь: target/release/wallfit
cargo test                       # библиотека, CLI и свойства (proptest)
./.preflight                     # общий гейт: rust + компиляция; python-стадия — только на стенде
WALLGEN_GUI_RIG=1 ./.preflight   # полный гейт, включая GTK-тесты wallgen (только на стенде)
wallfit fit -i photo.jpg         # -> wallfit.png
wallfit fit -i photo.jpg --monitors layout.json --preview preview.png
```

GTK-тесты `wallgen` поднимают настоящие окна, поэтому идут только при
`WALLGEN_GUI_RIG=1`, а `.preflight` без этой переменной отказывает в python-стадии
(`fail=1`). Стенд — DeskMini (доступ и путь копии — в памяти проекта); на машине владельца
окна не поднимаются никогда.

## Конфигурация и секреты

Своих настроечных файлов нет, всё задаётся флагами (`wallfit fit --help`, `docs/readme/`).
Входные файлы недоверенные: раскладка `--monitors FILE`, чужой
`$XDG_CONFIG_HOME/wallgen-app/config.json` (рамки/`top_mm`, только чтение). Секретов нет.

## Безопасность и ограничения

- Только X11; не вызывает `gsettings`/`xrandr --output`, пишет только файлы, указанные
  флагами (`-o`, `--preview`, `probe -o`).
- Ошибки формата и аргументов дают коды возврата 3–8 вместо паник
  (`docs/readme/return-codes.md`).
- Цвета полосы, вычисленные по кадру, не гарантируют контраст подписей иконок.

## Статус

Рабочий (27.12.2026).

## Лицензия

Не выбрана (AS IS); репозиторий публичный.
