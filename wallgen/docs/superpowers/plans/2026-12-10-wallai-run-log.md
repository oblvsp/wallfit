# Журнал живого пакета live3 — WallAI через giga.chat

Стенд: worktree `.worktrees/wallai`, ветка `feat/wallai-giga-chat`, HEAD `cfff400`.

Правка 10.12 23:58: первая версия журнала вставляла вывод команд с домашним путём
дословно, и страж приватности (`HistoryHygiene`) поймал утечку по достижимым блобам. Файл
заменён на плейсхолдер `~/<папка>/`, коммит журнала переписан (`223c451` → `6a7fff6`),
следом переставлен коммит плана (`2f472bb` → `a06a871`); ветка не пушилась, старые хеши —
в reflog. Числа в журнале не менялись, менялись только пути.
Пакет: `~/<папка>/WallGen/ai/live3/` (личная папка скрыта плейсхолдером — страж
`tests/test_public_hygiene.py`). Хронология съёмки: 10.12.2026 22:31 → 23:31 (+05),
первая и последняя строка `manifest.jsonl`.

## Шаг 1–2. План и свип

```
$ ./wallgenctl ai plan --from "$(./wallgenctl ai path sliced oboi-tri-flat2-30-2026-12-01)/prompts.jsonl" --batch live3 --limit 3
план: 18 вызовов чата → ~/<папка>/WallGen/ai/live3/jobs.jsonl
$ ./wallgenctl ai status --batch live3
пакет live3: 18 job'ов — готово 17, отказ содержимого 0, аварии 1, не запускалось 0
```

Свип — `node scripts/giga_sweep.mjs --dir "$(./wallgenctl ai path ai live3)"`, пять запусков (первый — до правок свипа, дальше resume брал неготовые). Итог по всем строкам манифеста:

```
Counter({'ok': 20, 'failed': 6, 'refused': 2})  # 28 строк, job'ов: 18
медиана ms у ok-строк: 78835.5 (min 50192, max 146587)
```

Отказ содержимого — 2 строки, обе «Генерация изображения отменена» (`f03L-base`, `f03R-base`); обе взялись со второй попытки. Аварии по причинам: `no-attach` ×1, `not-sent` ×2, `timeout` ×3 — первые четыре починены коммитами `808eac2` (детектор отказов) и `b86535b` (тишина композера), `no-attach` — референсный кадр кончился, панель снята без него.

Лог последнего полного прогона `/tmp/live3-sweep3.log` — 20 строк, из них ok-строки:

```
{"job":"f02L-ref","status":"ok","ms":78856,"w":1632,"h":2048,"bytes":190415}
{"job":"f02C-base","status":"ok","ms":66219,"w":2720,"h":1536,"bytes":266899}
{"job":"f02C-ref","status":"ok","ms":78815,"w":2048,"h":1152,"bytes":116929}
{"job":"f02R-base","status":"ok","ms":66367,"w":1536,"h":2720,"bytes":269620}
{"job":"f02R-ref","status":"ok","ms":79091,"w":1152,"h":2048,"bytes":122144}
{"job":"f03L-base","status":"ok","ms":146587,"w":1824,"h":2272,"bytes":196934}
{"job":"f03L-ref","status":"ok","ms":84133,"w":1632,"h":2048,"bytes":174832}
{"job":"f03C-base","status":"ok","ms":66389,"w":2720,"h":1536,"bytes":272682}
{"job":"f03C-ref","status":"ok","ms":79107,"w":2048,"h":1152,"bytes":108147}
{"job":"f03R-base","status":"ok","ms":76411,"w":1536,"h":2720,"bytes":407150}
{"job":"f03R-ref","status":"ok","ms":79585,"w":1152,"h":2048,"bytes":151105}
```

`f02L-ref` доснимался отдельно: попытка №3 — `{"job":"f02L-ref","status":"failed","reason":"timeout","ms":254356}`.

## Шаг 3. Метрики кадров (`tools/ai_stats.py … --diff`)

```
{"file": "f01C-base.jpg", "size": [2048, 1152], "grain": 2.39, "std": 27.2, "spread": 105.0}
{"file": "f01C-ref.jpg", "size": [2048, 1152], "grain": 2.45, "std": 34.1, "spread": 133.0, "diff_mean": 5.31, "diff_frac_gt8_pct": 21.3}
{"file": "f01L-base.jpg", "size": [1632, 2048], "grain": 2.02, "std": 19.1, "spread": 69.0}
{"file": "f01L-ref.jpg", "size": [1632, 2048], "grain": 3.56, "std": 28.4, "spread": 99.0, "diff_mean": 9.83, "diff_frac_gt8_pct": 39.8}
{"file": "f01R-base.jpg", "size": [1536, 2720], "grain": 0.84, "std": 3.5, "spread": 11.0}
{"file": "f01R-ref.jpg", "size": [1152, 2048], "grain": 0.97, "std": 3.5, "spread": 11.0, "diff_mean": 8.41, "diff_frac_gt8_pct": 37.9}
{"file": "f02C-base.jpg", "size": [2720, 1536], "grain": 0.72, "std": 4.3, "spread": 14.0}
{"file": "f02C-ref.jpg", "size": [2048, 1152], "grain": 0.67, "std": 11.5, "spread": 18.0, "diff_mean": 6.53, "diff_frac_gt8_pct": 10.4}
{"file": "f02L-base.jpg", "size": [1632, 2048], "grain": 0.55, "std": 3.3, "spread": 5.0}
{"file": "f02L-ref.jpg", "size": [1632, 2048], "grain": 0.74, "std": 3.9, "spread": 4.0, "diff_mean": 8.61, "diff_frac_gt8_pct": 58.6}
{"file": "f02R-base.jpg", "size": [1536, 2720], "grain": 0.75, "std": 2.1, "spread": 7.0}
{"file": "f02R-ref.jpg", "size": [1152, 2048], "grain": 0.57, "std": 3.3, "spread": 8.0, "diff_mean": 4.95, "diff_frac_gt8_pct": 6.7}
{"file": "f03C-base.jpg", "size": [2720, 1536], "grain": 1.03, "std": 39.6, "spread": 90.0}
{"file": "f03C-ref.jpg", "size": [2048, 1152], "grain": 0.73, "std": 37.1, "spread": 81.0, "diff_mean": 4.93, "diff_frac_gt8_pct": 4.5}
{"file": "f03L-base.jpg", "size": [1824, 2272], "grain": 0.47, "std": 6.6, "spread": 24.0}
{"file": "f03L-ref.jpg", "size": [1632, 2048], "grain": 0.51, "std": 8.4, "spread": 25.0, "diff_mean": 4.76, "diff_frac_gt8_pct": 6.2}
{"file": "f03R-base.jpg", "size": [1536, 2720], "grain": 1.74, "std": 14.5, "spread": 33.0}
{"file": "f03R-ref.jpg", "size": [1152, 2048], "grain": 1.13, "std": 19.9, "spread": 58.0, "diff_mean": 5.93, "diff_frac_gt8_pct": 8.8}
```

Гейт по `diff` (архивный p90: `diff_mean ≤ 16.79`, `diff_frac_gt8_pct ≤ 83.3`) пройден у всех 9 `-ref`. Гейт по зерну: относительный `ref ≥ 0.9·base` (слово владельца 10.12) — `std` 9/9, `spread` 8/9; у `f02L` 5.0 → 4.0. Кадр `f02L-ref` по этой панели переписывает сюжет при каждом повторе, кроме одного:

```
# f02L-ref, попытки №2 и №4 (№1 — строка из прогона выше, std 3.9 spread 4.0 diff 8.61 58.6%)
{"file": "f02L-ref.jpg", "size": [1632, 2048], "grain": 0.87, "std": 4.2, "spread": 4.0, "diff_mean": 14.53, "diff_frac_gt8_pct": 99.9}
{"file": "f02L-ref.jpg", "size": [1632, 2048], "grain": 0.56, "std": 13.9, "spread": 38.0, "diff_mean": 148.44, "diff_frac_gt8_pct": 100.0}
```

Решение владельца: при упаковке `f02` панель L берётся из base-кадра с тем же `UnsharpMask` (`_place`); кадр №4 убран из `raw/` в `/tmp/live3-reshoot/`, `manifest.jsonl` не правился.

```
$ ./wallgenctl ai status --batch live3
пакет live3: 18 job'ов — готово 17, отказ содержимого 0, аварии 1, не запускалось 0
$ ls -1 "$(./wallgenctl ai path ai live3)/raw" | wc -l
17
```

## Шаг 4. Упаковка

```
$ ./wallgenctl ai pack --batch live3
f01 sun-disc-dawn          кроп: L 0.4% C 0.0% R 0.0% → ~/<папка>/WallGen/sliced/ai-live3-f01-sun-disc-dawn-7df20140.png
f02 moon-row-night         кроп: L 0.4% C 0.0% R 0.0% → ~/<папка>/WallGen/sliced/ai-live3-f02-moon-row-night-7df20140.png
f03 layered-dunes          кроп: L 0.4% C 0.0% R 0.0% → ~/<папка>/WallGen/sliced/ai-live3-f03-layered-dunes-7df20140.png
собрано 3, отказов 0
$ md5sum "$(./wallgenctl ai path sliced)"/ai-live3-*.png
68d61d045f2f266f416eae31d416fd03  ~/<папка>/WallGen/sliced/ai-live3-f01-sun-disc-dawn-7df20140.png
3ce3dc6404e1fe577559475bf189618d  ~/<папка>/WallGen/sliced/ai-live3-f02-moon-row-night-7df20140.png
ee35e6fa675a2a338665f0e910f7311b  ~/<папка>/WallGen/sliced/ai-live3-f03-layered-dunes-7df20140.png
```

f01 побайтно совпал с упаковкой до пересъёмки (`68d61d045f2f266f416eae31d416fd03`) — сборка детерминирована; f02 изменился из-за base-панели L.

## Шаг 5. Библиотека и prune

```
$ ./wallgenctl list | grep -c 'ai-live3'
3
$ ./wallgenctl prune --keep 1
удалено: ничего
$ ./wallgenctl list | grep -c 'ai-live3'
3
$ ls -1 "$(./wallgenctl ai path sliced)" | wc -l   # до и после: 65 и 65
65
```

## Шаг 7. Полный набор тестов

```
$ xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest discover -s tests -t .
Ran 479 tests in 461.114s
FAILED (errors=1, skipped=4)
```

Единственная ошибка — известное Xvfb-отклонение `test_owner_edits_2811c.WindowDeck.test_the_status_row_survives_a_missing_layout` (`WallfitGeometry rc 4`). Проверено, что оно предсуществующее, а не из этой ветки, — тот же тест в основной копии на `main` (`fec2c6d`):

```
$ timeout 180 xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest \
    tests.test_owner_edits_2811c.WindowDeck.test_the_status_row_survives_a_missing_layout
Ran 1 test in 1.868s
FAILED (errors=1)
```

Причина измерена: под `xvfb-run` `xrandr` отдаёт виртуальный экран 1280×800, а файл раскладки содержит DP-5/DP-2/HDMI-0 — отсюда «в файле раскладки есть, живьём не подключён» по трём коннекторам и «screen: живой стол знает этот монитор, файл раскладки — нет». Тест обращается к состоянию стола намеренно (`wallfit.probe(wallfit.monitors_file())`), поэтому красен на Xvfb независимо от кода ветки.

Промер 11.12 00:08:19 → 00:15:34 (+05) уложился в 434.860 с; прежний запуск был снят внешним таймаутом до итоговой строки — зависания теста нет.

## Шаг 6. Стол — выполнен 11.12 00:5x (окно снято словом владельца)

Отложено решением владельца на 10.12 00:3x до окна 08:00–17:30; исполнено в 00:5x после слов владельца
«Я ухожу от компьютера. Делай, что нужно, не дожидаясь окна». Снимки — `Gdk.pixbuf_get_from_window(root,
0, 0, 4024, 1920)` (полотно = геометрия `xdpyinfo`: 4024×1920, `picture-options: 'spanned'`).

До: `current_path()` и `gsettings picture-uri` указывают на прежний фон, живой `config.json` не тронут
(mtime 18:34 — раньше начала работы):

```
$ python3 -c "from wallgen_app import desktop; print(desktop.current_path())"
~/<папка>/WallGen/sliced/f27-koi-ripples-desk.png
$ python3 /tmp/desk_metrics.py step6-before.png
{"file": "step6-before.png", "size": [4024, 1920], "grain": 26.97, "std": 23.1, "spread": 33.0}
```

Применение холста `f01` из основной копии (уже со слитым `main`):

```
$ ./wallgenctl apply "$(./wallgenctl ai path sliced)/ai-live3-f01-sun-disc-dawn-7df20140.png"
применено: file://…/WallGen/sliced/ai-live3-f01-sun-disc-dawn-7df20140.png   # rc 0
$ python3 /tmp/desk_metrics.py step6-after.png
{"file": "step6-after.png", "size": [4024, 1920], "grain": 3.13, "std": 89.0, "spread": 230.0}
$ python3 /tmp/desk_metrics.py step6-after.png "$(./wallgenctl ai path sliced)/ai-live3-f01-sun-disc-dawn-7df20140.png"
{"size": [4024, 1920], "shape": [1920, 4024], "diff_mean": 1.58, "diff_frac_gt8_pct": 1.1}
$ python3 /tmp/desk_metrics.py step6-after.png step6-before.png
{"shape": [1920, 4024], "diff_mean": 107.98, "diff_frac_gt8_pct": 68.8}
```

То есть на столе лежит собранный холст 1:1: `diff_mean` против файла холста 1,58 при 1,1 % пикселей
выше 8 (остаток — панель и курсор поверх обоев), против снимка «до» — 107,98 и 68,8 %. Холст 4024×1920
совпадает с полотном, поэтому сравнение идёт без ресемплинга.

Возврат прежнего фона:

```
$ ./wallgenctl apply ~/<папка>/WallGen/sliced/f27-koi-ripples-desk.png
$ python3 -c "from wallgen_app import desktop; print(desktop.current_path())"
~/<папка>/WallGen/sliced/f27-koi-ripples-desk.png
$ python3 /tmp/desk_metrics.py step6-restored2.png ~/<папка>/WallGen/sliced/f27-koi-ripples-desk.png
{"shape": [1920, 4024], "diff_mean": 0.3, "diff_frac_gt8_pct": 1.1}
```

Стол вернулся к `f27` с точностью 0,30 средней разницы. Отдельная запись про дефект процедуры: первая
попытка возврата передала путь, собранный как `…/sliced/../sliced/f27-…`, и `current_path()` вернул его
дословно — путь разрешается в тот же файл, но вид неуточнённый; повторил `apply` каноническим путём.
Сравнение «after vs before» (68,8 %) не равно нулю не из-за обоев: на снимке «до» поверх обоев было окно
(`grain` 26,97 против 5,92 на чистом фоне), поэтому оно меряет и изменения интерфейса.

Доказательства (4 снимка полотна, 10 МБ) — `~/.cache/wallgen-evidence/2026-12-11-step6/`, вне репозитория.

## Финализация ветки

Интеграция выбрана по варианту владельца «push + PR»: ветка `feat/wallai-giga-chat` запушена в `github.com/oblvsp/wallfit`, открыт https://github.com/oblvsp/wallfit/pull/1 (`OPEN`, `main ← feat/wallai-giga-chat`, head `a21f00a`, 26 файлов, +4616/−34, `mergeable=MERGEABLE`). Worktree сохранён.

```
$ timeout 180 git push -u origin feat/wallai-giga-chat
 * [new branch]      feat/wallai-giga-chat -> feat/wallai-giga-chat
```

В PR вместе с 23 коммитами ветки ушли 3 файла из коммита `4ad2468` (`.preflight`, `migrate-legacy`, `schedule`), которого не было в `origin/main` — отсюда 26 файлов против 23 в локальном диффе относительно `main`. `origin/main` остаётся на `b32d1dc`: коммит `fec2c6d` локального `main` не пушился, при его слиянии единственный конфликт — файл спеки.

### PR слит и локальный `main` синхронизирован (11.12)

```
$ gh api repos/oblvsp/wallfit/pulls/1 -q '.state, .merged, .merge_commit_sha'
closed  true  196f1af…                      # merged_at 2026-12-10T19:37:41Z (+05 = 00:37)
$ git diff --stat bce8c52 196f1af           # что добавил merge на GitHub
                                             # (пусто: дерево = дерево ветки)
$ git merge --no-ff origin/main            # в основной копии репозитория, ветка main
КОНФЛИКТ (содержимое): …/specs/2026-12-10-wallai-giga-chat-design.md
$ git checkout origin/main -- <спека> && git commit --no-edit
$ git diff --stat 196f1af HEAD             # (пусто)
$ git push origin main
   196f1af..0f8ad77  main -> main
```

Единственный конфликт — файл спеки, разрешён версией слитой ветки; потерянных строк нет:
`git diff fec2c6d 196f1af -- <спека>` = +21/−6, и все 6 «−» — это ровно переписанные формулировки
(абсолютный гейт зерна, «вне окна», две фразы отказа), а `--only`, `ai path` и плейсхолдеры
`~/<папка>/` в слитой версии присутствуют. Итог: `origin/main` = локальный `main` = `0f8ad77`,
расхождение `0 / 0`, `git ls-remote origin refs/heads/main` = `0f8ad77`.

Проверка из основной копии (`Python 3.12.3`), откуда работает `~/.local/bin/wallgenctl`:

```
$ ls -l wallgen_app/ai.py                     # 19249 байт — кода раньше в main-копии не было
$ python3 -m unittest tests.test_public_hygiene tests.test_ai_manifest tests.test_ai_plan \
    tests.test_ai_pack tests.test_ai_batch tests.test_ai_cli
Ran 64 tests in 9.462s
OK
$ ./wallgenctl ai status --batch live3
пакет live3: 18 job'ов — готово 17, отказ содержимого 0, аварии 1, не запускалось 0
```

Полный набор на `0f8ad77` не перезапускался: `git diff --stat 196f1af 0f8ad77` пуст, то есть дерево
совпадает с `bce8c52`, где мерялось `Ran 479 tests in 434.860s`, `FAILED (errors=1, skipped=4)`.


