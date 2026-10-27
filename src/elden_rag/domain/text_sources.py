"""Exact FMG namespaces used by sourced descriptions and their owners."""
from __future__ import annotations

import re


def native_text_prefix(table: str) -> str | None:
    prefixes = set()
    for part in table.split('+'):
        matched = None
        for family, prefix in {'Goods': 'goods', 'Weapon': 'weapon', 'Protector': 'protector',
                               'Accessory': 'accessory', 'Gem': 'gem', 'Arts': 'skill', 'Npc': 'npc', 'Place': 'place'}.items():
            if re.fullmatch(family + r'(?:Name|Caption|Info2?|Effect|Dialog)(?:_dlc0[12])?', part.removesuffix('.fmg')):
                matched = prefix
        if matched is None:
            return None
        prefixes.add(matched)
    return next(iter(prefixes)) if len(prefixes) == 1 else None
