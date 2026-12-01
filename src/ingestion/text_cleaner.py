import re
import unicodedata

from src.core.config import RTL_CHAR_RATIO

INVISIBLE = re.compile(r"[​-‏‪-‮⁠-⁯﻿]")

RTL_RANGES = (
    (0x0590, 0x05FF),
    (0x0600, 0x06FF),
    (0x0700, 0x074F),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB1D, 0xFDFF),
    (0xFE70, 0xFEFF),
)

ARABIC_DIGIT_RUN = re.compile(r"[٠-٩۰-۹]{2,}")


def normalize_text(raw: str) -> str:
    if not raw:
        return ""
    return INVISIBLE.sub("", unicodedata.normalize("NFKC", raw)).strip()


def is_rtl(text: str, threshold: float = RTL_CHAR_RATIO) -> bool:
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return False
    rtl_count = sum(
        1 for ch in letters if any(lo <= ord(ch) <= hi for lo, hi in RTL_RANGES)
    )
    return (rtl_count / len(letters)) >= threshold


def fix_arabic_digit_runs(text: str) -> str:
    return ARABIC_DIGIT_RUN.sub(lambda m: m.group(0)[::-1], text)