## Расписание


```bash
wallgenctl schedule enable --interval 360
```

Создаются `~/.config/systemd/user/wallgen-app-rotate.{service,timer}`; таймер запускает
`wallgenctl tick` (oneshot). Интервал — в минутах (минимум 5), пишется в `OnUnitActiveSec`.
В GUI то же самое на вкладке «Расписание», а пункт «Автозапуск по таймеру» в меню шапки включает
и выключает юнит (`systemctl --user enable/disable --now wallgen-app-rotate.timer`).

Логи ротации: `journalctl --user -u wallgen-app-rotate.service`.

Чтобы таймер и меню приложений не зависели от рабочего каталога, `wallgenctl` и `wallgen-gui`
кладут симлинки в `~/.local/bin` — это происходит автоматически при включении расписания.
