"""Language packs. To add a language, create ``<code>.py`` with a ``PACK`` and register it here."""

from __future__ import annotations

from cloakix.languages import ar, en, hi, latin, ur
from cloakix.packs import LanguagePack

LANGUAGES: dict[str, LanguagePack] = {
    pack.code.lower(): pack
    for pack in (ar.PACK, en.PACK, ur.PACK, ur.ROMAN, hi.PACK, latin.FR, latin.DE, latin.ES)
}

__all__ = ["LANGUAGES"]
