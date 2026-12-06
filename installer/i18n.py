"""English and Japanese strings for the Windows manager."""

import ctypes
import os
from functools import cache


@cache
def language() -> str:
    preferred = os.environ.get("ACTILO_UI_LANGUAGE")
    if preferred in {"en", "ja"}:
        return preferred
    if os.name == "nt" and ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x11:
        return "ja"
    return "en"


def tr(english: str, japanese: str, /, *values: object) -> str:
    message = japanese if language() == "ja" else english
    return message.format(*values) if values else message
