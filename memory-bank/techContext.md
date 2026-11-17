# Технический контекст

- Стек: Python 3.12 + Pillow 13 (движок), PyGObject / GTK 3 (интерфейс), `systemd --user`
  (ротация), `gsettings` + `xrandr` (применение фона и геометрия). numpy, сети, GPU и ML-моделей
  нет намеренно.
- Сборка: не нужна — репозиторий запускается launcher-скриптами `./wallgenctl` и `./wallgen-gui`.
- Тесты: `python3 -m unittest discover -s tests -t .` — 32 теста на stdlib `unittest`. pytest и
  ruff на машине нет, и ставить их не входило в задачу: тесты пишутся на `unittest`.
  Гейт целиком — `scripts/preflight.sh .`, он же хук `.preflight`.
- Ограничения: только X11; полотно из `xrandr --listmonitors`; `DESK_PIXEL_BUDGET = 1.4` — растёр
  стола больше канвы; comfort-guard может перерисовать стиль с `k < 1`, тогда времени больше.
- Внешние зависимости, которые нельзя менять без согласования:
  `~/.config/wallgen-app/config.json` (его читает и `wallfit`, и правка его — только по слову
  пользователя), ключ gsettings `org.cinnamon.desktop.background picture-uri`, юниты
  `wallgen-app-rotate.{service,timer}`, эталон classic-движка в `~/.cache/wallgen/upstream-curly-tribble`.
