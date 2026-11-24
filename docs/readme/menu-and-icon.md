## Пункт в меню Mint и иконка


```bash
python3 tools/install-menu.py
```

Скрипт кладёт `~/.local/share/applications/wallgen.desktop`, иконку в
`~/.local/share/icons/hicolor/256x256/apps/wallgen.png` и обновляет кэши — WallGen появляется
в меню в категории «Графика» и запускается как обычное приложение.

Иконка не нарисована вручную: `python3 tools/make-icon.py` рендерит её тем же движком, что и обои
(стиль Aurora в квадратном полотне), поэтому пересобирается тем же кодом.
