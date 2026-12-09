"""Minimal JSON-based translator. pt_PT is the default language; en is fallback."""

from __future__ import annotations

import json
import logging
from importlib import resources

log = logging.getLogger(__name__)

LANGUAGES = {"pt_PT": "Português (Portugal)", "en": "English"}
DEFAULT_LANGUAGE = "pt_PT"


def load_catalog(lang: str) -> dict[str, str]:
    text = resources.files(__package__).joinpath(f"{lang}.json").read_text(encoding="utf-8")
    return json.loads(text)


class Translator:
    def __init__(self, lang: str = DEFAULT_LANGUAGE):
        self._fallback = load_catalog("en")
        self.lang = DEFAULT_LANGUAGE
        self._cat: dict[str, str] = {}
        self.set_language(lang)

    def set_language(self, lang: str) -> None:
        if lang not in LANGUAGES:
            lang = DEFAULT_LANGUAGE
        self.lang = lang
        self._cat = load_catalog(lang)

    def __call__(self, key: str, **kw) -> str:
        text = self._cat.get(key) or self._fallback.get(key)
        if text is None:
            log.warning("Missing translation key %r", key)
            text = key
        try:
            return text.format(**kw) if kw else text
        except (KeyError, IndexError, ValueError):
            return text


tr = Translator()
