# Linux-профиль (выжимка канона)

Полный текст: `/home/<user>/Документы/Cline/contracts/linux.md`. Ниже — то, что нарушается чаще всего.

## Стек
- Новый код — **Rust** (`clap` derive для CLI, `thiserror`/`anyhow` с обоснованием, `tokio` только для реального I/O-параллелизма).
- C/C++ — только FFI с системными библиотеками, kernel-интерфейсы или легаси, с обоснованием в комментарии.
- Python — только tooling/скрипты/CI, **не** продакшн-демоны и **не** GUI. Bash — только тонкие обёртки (≤20 строк).
- GUI: GTK4 + libadwaita (`gtk4-rs`) для GNOME-ориентированных, Qt6 (`cxx-qt`) для KDE. **Не смешивать GTK и Qt** в одном приложении. Electron — только с явным подтверждением.

## Архитектура
- Домен (чистая логика) → адаптеры (I/O, UI, БД, сеть); домен не знает про GUI/CLI/БД.
- Один бинарь = одна ответственность; общая логика — отдельный крейт.
- Никаких глобалов и `static mut`; конфигурация — явные структуры.
- `unwrap()`/`expect()` в продакшн-путях запрещены; ошибки типизированные.

## Системное
- XDG Base Directory вместо `~/.appname`; уважать `NO_COLOR`, `isatty`, POSIX-коды возврата.
- Долгоживущие процессы — systemd-юнит в репозитории (`DynamicUser`, capabilities вместо root), не `nohup` из сессии агента.
- Все сервисы слушают только `127.0.0.1`; новые порты — тоже.
- root — только `pkexec` и только после подтверждения; `sudo` не вызывать.

## Проверка
- `scripts/preflight.sh` (cargo clippy/test, pytest или `tests/test_*.py`, `npm run lint/test/build`, `go vet/test`).
- Сборка и тесты — в изоляции (`podman`/`toolbox`/`distrobox`), GUI — headless (`xvfb-run`, `weston --headless`).
- Проверки, которые не выводятся из стека (health-эндпоинт, D-Bus, systemd-analyze verify), — в `.preflight`.
