"""Репозиторий публичный: в отслеживаемых git-ом файлах не бывает домашнего пути
автора, адресов внутренней сети, форматных ключей, личной почты и имени личной папки.
Правило держится этим тестом, а не памятью: конвенция — `/home/<user>/` и TEST-NET `192.0.2.x`.
"""

import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[2]

# Порядок: (что ищем, регулярка по байтам). Правая колонка — чем это опасно.
FORBIDDEN = (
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
    ("имя личной папки в пути", ("Изображения" + "/Marks").encode()),
)

COMPILED = [(what, re.compile(rx)) for what, rx in FORBIDDEN]


def scan_bytes(name: str, data: bytes) -> list:
    """Имена того, что в этом блоке бита, в виде `файл:смещение: что`."""
    hits = []
    for what, rx in COMPILED:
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


class PublicHygiene(unittest.TestCase):
    def test_tracked_files_carry_no_personal_traces(self):
        hits = []
        for name, data in tracked_text_files():
            hits += scan_bytes(name, data)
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
                  b"mail me at someone@" + b"gmail.com or someone@" + b"mail.ru\n")
        hits = scan_bytes("canary", canary)
        found = {h.split(": ", 1)[1].split(" — ")[0] for h in hits}
        self.assertEqual(found, {"домашний путь автора", "адрес внутренней сети",
                                 "ключ в форматном виде", "личная почта"}, hits)

    def test_the_sanitized_forms_pass(self):
        ok = ("cd /home/<user>/Документы/wallfit\n"
              "host 192.0.2.19 and 127.0.0.1\n"
              "task-by-task and hover:sk-xs\n"
              "oblvsp@users.noreply.github.com, example@example.com\n").encode()
        self.assertEqual(scan_bytes("ok", ok), [])


if __name__ == "__main__":
    unittest.main()
