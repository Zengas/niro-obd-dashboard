"""Locale-aware number formatting (pt-PT uses a decimal comma and a space for thousands)."""

from __future__ import annotations

from nirodash.i18n import tr

DASH = "—"


def num(value, decimals: int = 1, signed: bool = False) -> str:
    if not isinstance(value, (int, float)):
        return DASH
    s = f"{value:+,.{decimals}f}" if signed else f"{value:,.{decimals}f}"
    if tr.lang == "pt_PT":
        s = s.replace(",", " ").replace(".", ",")   # 1 234,5
    return s.replace("-", "−")                            # true minus sign


def hours(value) -> str:
    if not isinstance(value, (int, float)):
        return DASH
    return num(value, 0) + " h"
