#!/usr/bin/env bash
# preflight.sh — единая проверка проекта перед словом "готово".
# Использование: scripts/preflight.sh [путь к проекту]
# Код возврата: 0 — всё зелёное (или проверок нет), 1 — есть падения.
set -uo pipefail

DIR="${1:-$PWD}"
cd "$DIR" 2>/dev/null || { echo "нет такого каталога: $DIR"; exit 2; }

# Хук корня слитого дерева: python-тесты, nextest, clippy. Когда он есть,
# ветки стеков только распознают их — исполняющие команды уходит в хук,
# чтобы не мерить одно и то же дважды (спека слияния §8).
HOOK=""
[ -f .preflight ] && [ -x .preflight ] && HOOK=.preflight

fail=0
skipped=0

run() {
  echo
  echo "==> $*"
  if "$@"; then
    echo "    ok"
  else
    echo "    FAILED"
    fail=1
  fi
}

have() { command -v "$1" >/dev/null 2>&1; }

has_npm_script() {
  [ -f package.json ] && node -e "
    const s=require('./package.json').scripts||{};
    process.exit(s['$1']?0:1);
  " >/dev/null 2>&1
}

detected=0

# ---------- Node / TypeScript ----------
if [ -f package.json ]; then
  detected=1
  echo "Стек: Node/JS"
  if have node && ! node -e "require('./package.json')" >/dev/null 2>&1; then
    echo "    package.json не парсится как JSON — проверки Node запустить нельзя"
    fail=1
  fi
  for task in lint typecheck test build; do
    if has_npm_script "$task"; then run npm run --silent "$task"; else
      echo "==> $task: скрипта нет в package.json — пропуск"; skipped=$((skipped+1))
    fi
  done
fi

# ---------- Python ----------
if [ -f pyproject.toml ] || [ -f requirements.txt ] || [ -f setup.py ] \
   || compgen -G "*.py" >/dev/null || compgen -G "tests/*.py" >/dev/null \
   || compgen -G "wallgen/tests/*.py" >/dev/null; then
  detected=1
  echo "Стек: Python"
  if [ -n "$HOOK" ]; then
    echo "==> python-тесты: уходит в корневой .preflight"
  fi
  PY=""
  if [ -z "$HOOK" ]; then
  for c in .venv/bin/python venv/bin/python python3; do
    if [ -x "$c" ] || have "$c"; then PY="$c"; break; fi
  done
  if have ruff; then
    run ruff check .
  elif $PY -c "import ruff" >/dev/null 2>&1; then
    run "$PY" -m ruff check .
  else
    echo "==> ruff не установлен — пропуск"; skipped=$((skipped+1))
  fi
  if $PY -c "import pytest" >/dev/null 2>&1; then
    run "$PY" -m pytest -q
  else
    # Проекты без pytest часто держат скриптовые смоук-тесты на assert:
    # они печатают отчёт и возвращают ненулевой код при падении.
    found=0
    for t in tests/test_*.py test_*.py; do
      [ -f "$t" ] || continue
      found=1
      run "$PY" "$t"
    done
    if [ "$found" -eq 0 ]; then
      echo "==> тестов не найдено (ни pytest, ни tests/test_*.py) — пропуск"
      skipped=$((skipped+1))
    fi
  fi
  fi
fi

# ---------- Rust ----------
if [ -f Cargo.toml ]; then
  detected=1
  echo "Стек: Rust"
  if [ -n "$HOOK" ]; then
    echo "==> rust-тесты и lint: уходят в корневой .preflight"
  else
    run cargo clippy --quiet -- -D warnings
  fi
fi

# ---------- Go ----------
if [ -f go.mod ]; then
  detected=1
  echo "Стек: Go"
  run go vet ./...
  run go test ./...
fi

# ---------- Android / Gradle ----------
if [ -f gradlew ]; then
  detected=1
  echo "Стек: Gradle"
  run ./gradlew --quiet test
fi

# ---------- Хук проекта ----------
# Если в проекте есть .preflight (исполняемый файл или bash-скрипт), запускаем его —
# это место для проверок, которые не выводятся из стека (adb, device-тесты, smoke.sh).
if [ -f .preflight ]; then
  detected=1
  run bash .preflight
fi

echo
if [ "$detected" -eq 0 ]; then
  echo "Стек не распознан в $DIR — проверять нечего."
fi
echo "Пропущено проверок: $skipped"
if [ "$fail" -ne 0 ]; then
  echo "ИТОГ: есть падения."
  exit 1
fi
echo "ИТОГ: зелёно."
