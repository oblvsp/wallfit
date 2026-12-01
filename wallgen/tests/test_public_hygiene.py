"""Репозиторий публичный: в отслеживаемых git-ом файлах не бывает домашнего пути
автора, адресов внутренней сети, форматных ключей, личной почты и прежнего пути
снимков. Правило держится этим тестом, а не памятью: конвенция — `/home/<user>/`
и TEST-NET `192.0.2.x`.

С решения владельца 30.11 16:20 (рецензия 10, §14.1) список дерева ловит и голое
имя личной папки снимков (русская локаль `XDG_PICTURES_DIR`): в коде его заменил
runtime `settings.pictures_dir()`, в документах — плейсхолдер `~/<папка>`. В
истории та же форма не ищется: на клоне вершины это 191 блоб из 683 (замер
рецензента), второй `filter-repo` не согласован. Списки — `FORBIDDEN_TREE` и
`FORBIDDEN_HISTORY`; почему они разные — там же, у определения.
"""

import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[2]

# Собрано из кусков: файл-страж сканируется собственным деревом без исключений
# (`GuardSeesItself`), цельный литерал здесь был бы ровно той утечкой, которую
# тест проверяет (так и вышло с `19ee5911`).
_PICTURES = "Из" + "ображения"

# Порядок: (что ищем, регулярка по байтам). Правая колонка — чем это опасно.
FORBIDDEN_HISTORY = (
    ("домашний путь автора", rb"/home/(?!<user>)[a-z0-9._-]+/"),
    ("адрес внутренней сети",
     rb"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
     rb"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
     rb"|192\.168\.\d{1,3}\.\d{1,3})\b"),
    ("ключ в форматном виде",
     rb"(?:sk|ghp|gho|ghu|ghs|ghr|github_pat|AKIA|xox[baprs])[-_][A-Za-z0-9]{16,}"
     rb"|BEGIN [A-Z ]*PRIVATE KEY"),
    ("личная почта",
     rb"[A-Za-z0-9._%+-]+@(?:gmail|googlemail|yandex|rambler|proton)\."
     rb"[a-z]{2,}|[A-Za-z0-9._%+-]+@(?:mail|inbox|list)\.ru"),
    # склеено из двух частей: иначе этот файл сам попадает под собственный скан
    ("прежний путь снимков", (_PICTURES + "/Marks").encode()),
)

# Дерево строже истории ровно на одну форму: голое имя личной папки. Границы —
# по байтам UTF-8 (`\x80-\xff`), чтобы не ловить вхождение внутри слова.
FORBIDDEN_TREE = FORBIDDEN_HISTORY + (
    ("голое имя личной папки",
     ("(?<![0-9A-Za-z_\\x80-\\xff])" + _PICTURES +
      "(?![0-9A-Za-z_\\x80-\\xff])").encode()),
)

COMPILED_HISTORY = [(what, re.compile(rx)) for what, rx in FORBIDDEN_HISTORY]
COMPILED_TREE = [(what, re.compile(rx)) for what, rx in FORBIDDEN_TREE]

# Нижние границы достижимого множества (просьба 3 рецензии 30.11, §7): числа
# пересняты 01.12 08:30:15+05 на клоне вершины (`rev-list --objects --all` +
# `--batch-check`; коммиты — `origin/main`, теги — `git tag`) — 157 / 23 / 683.
# Уменьшение — красное: переписывание истории молча снимало зелёный свет.
# Поднимается тем же прогоном, что переснимает §7 брифа.
MIN_BLOBS = 683
MIN_COMMITS = 157
MIN_TAGS = 23


def scan_bytes(name: str, data: bytes, compiled=None) -> list:
    """Имена того, что в этом блоке бита, в виде `файл:смещение: что`.

    По умолчанию — список дерева: наружу уходит именно дерево.
    """
    hits = []
    for what, rx in (compiled if compiled is not None else COMPILED_TREE):
        for m in rx.finditer(data):
            line = data[:m.start()].count(b"\n") + 1
            hits.append(f"{name}:{line}: {what} — {m.group()[:60]!r}")
    return hits


def tracked_text_files():
    """Отслеживаемые git-ом файлы нетекстового содержимого не отдают."""
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"],
                         capture_output=True, check=True).stdout
    for rel in out.split(b"\0"):
        if not rel:
            continue
        path = ROOT / rel.decode()
        if not path.is_file():
            continue                      # symlink и подмодули здесь ни при чём
        data = path.read_bytes()
        if b"\0" in data[:8000]:
            continue
        yield str(rel.decode()), data


def reachable_blobs():
    """`[(sha, байты)]` достижимого истории, `{sha: путь}` и число блобов из `--batch-check`.

    Один `git cat-file --batch`, а не цикл из 683 вызовов: на всём клоне это 0,15 с.
    Число отдаётся отдельно — сверить с парсеным потоком, иначе обрезанный вывод дал
    бы зелёный свет молча.
    """
    listing = subprocess.run(["git", "-C", str(ROOT), "rev-list", "--objects", "--all"],
                             capture_output=True, text=True, check=True).stdout
    paths, ids = {}, []
    for line in listing.splitlines():
        parts = line.split(" ", 1)
        if not parts[0]:
            continue
        ids.append(parts[0])
        if len(parts) == 2:
            paths.setdefault(parts[0], parts[1])
    check = subprocess.run(["git", "-C", str(ROOT), "cat-file", "--batch-check"],
                           input="\n".join(ids), capture_output=True,
                           text=True, check=True).stdout
    blob_ids = [ln.split()[0] for ln in check.splitlines()
                if len(ln.split()) >= 2 and ln.split()[1] == "blob"]
    stream = subprocess.run(["git", "-C", str(ROOT), "cat-file", "--batch"],
                            input="\n".join(blob_ids).encode(), capture_output=True,
                            check=True).stdout
    blobs, pos = [], 0
    while pos < len(stream):
        nl = stream.index(b"\n", pos)
        head = stream[pos:nl].split()
        pos = nl + 1
        if len(head) >= 3 and head[1] == b"blob":
            size = int(head[2])
            blobs.append((head[0].decode(), stream[pos:pos + size]))
            pos += size + 1
    return blobs, paths, len(blob_ids)


class HistoryHygiene(unittest.TestCase):
    """Рецензия 8, §7: обещание «история чиста» защищалось ручным прогоном, то есть
    могло протухнуть молча. Тот же `FORBIDDEN_HISTORY` по всем достижимым блобам клона.

    Исключение — блобы самого этого файла-стража: в прежних ревизиях канарейка была
    записана цельными литералами (шесть попаданий в `19ee5911`), и это учебная приманка,
    а не след автора. Для рабочего дерева исключения нет — `GuardSeesItself` ниже.
    """

    GUARD = "wallgen/tests/test_public_hygiene.py"

    def test_the_guard_file_is_the_only_source_of_canary_hits(self):
        blobs, paths, listed = reachable_blobs()
        self.assertEqual(len(blobs), listed,
                         f"спарсено {len(blobs)} блобов, а перечислено {listed} — поток обрезался")
        self.assertGreater(listed, 500,
                           f"блобов всего {listed}: скан не мог ничего увидеть")
        outside = [(sha, hit) for sha, body in blobs if paths.get(sha) != self.GUARD
                   for hit in scan_bytes(sha[:8], body, COMPILED_HISTORY)]
        self.assertEqual(outside, [], f"личное в истории вне стража: {outside}")


class PublicHygiene(unittest.TestCase):
    def test_tracked_files_carry_no_personal_traces(self):
        hits = []
        for name, data in tracked_text_files():
            hits += scan_bytes(name, data, COMPILED_TREE)
        self.assertEqual(hits, [], "в отслеживаемом дереве личные следы:\n" + "\n".join(hits))


class GuardSeesItself(unittest.TestCase):
    """П. 1 рецензии 5-го круга: без этого теста файл-страж выпадает из собственного скана."""

    def test_the_guard_file_is_inside_the_scanned_set(self):
        names = {name for name, _ in tracked_text_files()}
        self.assertIn("wallgen/tests/test_public_hygiene.py", names)


class GuardWorks(unittest.TestCase):
    """Без этого теста пустая регулярка давала бы зелёный свет молча."""

    def test_the_guard_itself_catches_planted_traces(self):
        # Кусочки, а не литералы, и по каждому адресу: файл-страж теперь под собственным
        # сканом (GuardSeesItself), и четыре цельных адреса здесь были бы ровно той
        # утечкой, которую тест проверяет. Синтетика обязана быть из диапазонов RFC 1918:
        # TEST-NET-1 (`192.0.2.х`) правило внутренней сети не ловит в принципе.
        canary = (b"cd /home/" + b"canary/" + b"\n"
                  b"host 192.168." + b"0.1 and 10.20.30." + b"40 and 172.16.5." + b"6\n"
                  b"key sk-" + b"abcdefghijklmnop" + b"qrstuvwxy0\n"
                  b"-----BEGIN RSA " + b"PRIVATE KEY-----\n"
                  b"mail me at someone@" + b"gmail.com or someone@" + b"mail.ru\n"
                  b"cp shot " + (_PICTURES + "/Marks").encode() + b"/a.png\n")
        hits = scan_bytes("canary", canary, COMPILED_TREE)
        found = {h.split(": ", 1)[1].split(" — ")[0] for h in hits}
        self.assertEqual(found, {"домашний путь автора", "адрес внутренней сети",
                                 "ключ в форматном виде", "личная почта",
                                 "прежний путь снимков", "голое имя личной папки"}, hits)
        hist = scan_bytes("canary", canary, COMPILED_HISTORY)
        self.assertEqual({h.split(": ", 1)[1].split(" — ")[0] for h in hist},
                         found - {"голое имя личной папки"},
                         "список истории поймал то, чего обещал не ловить")

    def test_the_sanitized_forms_pass(self):
        ok = ("cd /home/<user>/Документы/wallfit\n"
              "host 192.0.2.19 and 127.0.0.1\n"
              "task-by-task and hover:sk-xs\n"
              "oblvsp@users.noreply.github.com, example@example.com\n").encode()
        self.assertEqual(scan_bytes("ok", ok), [])


class GuardListsSplit(unittest.TestCase):
    """Решение владельца 30.11 16:20 (§14.1): guard дерева ловит голое имя личной
    папки, guard истории — прежние пять форм. Один общий список не годится: в
    истории это 191 блоб из 683 (замер рецензента), то есть второй `filter-repo`.
    Дерево же после правки 01.12 имени не содержит ни в коде, ни в документах.
    """

    BARE = "Из" + "ображения"

    def test_the_tree_list_flags_the_bare_folder_name(self):
        hits = scan_bytes("x", ("wall_dir = home / '" + self.BARE + "'").encode(), COMPILED_TREE)
        self.assertTrue(hits, "дерево пропускает голое имя личной папки")

    def test_the_history_list_still_does_not(self):
        hits = scan_bytes("x", ("wall_dir = home / '" + self.BARE + "'").encode(), COMPILED_HISTORY)
        self.assertEqual(hits, [], "в историю закралась форма, которую она не обещала ловить")

    def test_the_reachable_set_is_not_smaller_than_documented(self):
        """Просьба 3 рецензии 30.11 (§7): переписывание истории молча снимает
        зелёный свет. Числа достижимого множества зафиксированы — уменьшение
        красно. Рост (новые коммиты круга) — зелёный, нижняя граница поднимается
        тем же прогоном, что переснимает §7 брифа."""
        _, _, listed = reachable_blobs()
        self.assertGreaterEqual(listed, MIN_BLOBS,
                                f"блобов {listed} < {MIN_BLOBS}: множество достижимого "
                                "сузилось — проверка истории протухла молча")
        def _git(*args, check=False):
            return subprocess.run(["git", "-C", str(ROOT), *args],
                                  capture_output=True, text=True, check=check)
        got = _git("rev-list", "--count", "origin/main")
        if got.returncode != 0:
            got = _git("rev-list", "--count", "--all")
        self.assertGreaterEqual(int(got.stdout), MIN_COMMITS,
                                f"коммитов {got.stdout.strip()} < документированных {MIN_COMMITS}")
        tags = len(_git("tag").stdout.splitlines())
        self.assertGreaterEqual(tags, MIN_TAGS,
                                f"тегов {tags} < документированных {MIN_TAGS}")


if __name__ == "__main__":
    unittest.main()
