"""Варианты палитры из upstream curly-tribble (palette.json).

Токены читаются один раз и кэшируются: переключение варианта меняет и тему
интерфейса, и акцентные цвета обоев.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

PALETTE_PATH = Path(__file__).with_name("palette.json")
DEFAULT_VARIANT = "v1"


@dataclass(frozen=True)
class Variant:
    slug: str
    title: str
    tag: str
    source: str
    tokens: dict[str, str]

    def rgb(self, name: str) -> tuple[int, int, int]:
        return hex_to_rgb(self.tokens.get(name, "#000000"))


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _load() -> dict[str, Variant]:
    try:
        data = json.loads(PALETTE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for slug, raw in (data.get("variants") or {}).items():
        out[slug] = Variant(
            slug=slug,
            title=raw.get("title", slug),
            tag=raw.get("tag", ""),
            source=raw.get("source", ""),
            tokens=dict(raw.get("tokens") or {}),
        )
    return out


VARIANTS: dict[str, Variant] = _load()
SLUGS: tuple[str, ...] = tuple(VARIANTS)


def get(slug: str | None) -> Variant:
    if slug and slug in VARIANTS:
        return VARIANTS[slug]
    return VARIANTS.get(DEFAULT_VARIANT) or next(iter(VARIANTS.values()))
