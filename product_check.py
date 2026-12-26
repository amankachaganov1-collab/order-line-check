"""Checks an AI-written product card: every attribute must point at text that really says it."""
from __future__ import annotations

import re
from dataclasses import dataclass

NUMBER = re.compile(r"\d+(?:\.\d+)?")
WORD = re.compile(r"[a-z]+")


@dataclass(frozen=True)
class Attribute:
    name: str
    value: str
    source: str = ""  # which text it came from, for example "price list" or a web page
    quote: str = ""  # the exact words there


def _tokens(text: str) -> tuple[set[str], set[str]]:
    clean = re.sub(r"(?<=\d),(?=\d{3})", "", text.lower())
    return {f"{float(n):g}" for n in NUMBER.findall(clean)}, set(WORD.findall(clean))


def check_attribute(attribute: Attribute, sources: dict[str, str], glossary: dict[str, str]) -> str | None:
    """None when the source supports the value, otherwise the reason a person should look.

    glossary maps a supplier's shorthand to words, for example {"clr": "clear", "18x1500": "in ft"}.
    """
    if not attribute.source or not attribute.quote.strip():
        return "no source given"
    if attribute.source not in sources:
        return f"the source '{attribute.source}' was not supplied"
    if attribute.quote not in sources[attribute.source]:
        return f"'{attribute.quote}' is not in the {attribute.source}"
    numbers, words = _tokens(attribute.value)
    if not numbers and not words:
        return "the value is empty"
    known_numbers, known_words = _tokens(attribute.quote)
    for shorthand, meaning in glossary.items():
        if shorthand.lower() in attribute.quote.lower().split():
            known_words |= _tokens(meaning)[1]
    if missing := numbers - known_numbers:
        return f"the number {', '.join(sorted(missing))} is not in '{attribute.quote}'"
    if missing := words - known_words:
        return f"'{', '.join(sorted(missing))}' is not in '{attribute.quote}'"
    return None


def check_card(attributes: list[Attribute], sources: dict[str, str], glossary: dict[str, str]) -> dict[str, str | None]:
    names = [a.name for a in attributes]
    if len(set(names)) != len(names):
        raise ValueError("the card has the same attribute twice")
    return {a.name: check_attribute(a, sources, glossary) for a in attributes}
