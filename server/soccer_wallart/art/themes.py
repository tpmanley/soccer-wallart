"""Seasonal themes: which set of poster layouts a date uses."""
from __future__ import annotations

from datetime import date

from .christmas import CHRISTMAS_LAYOUTS
from .layouts import LAYOUTS

THEMES = {"regular": LAYOUTS, "christmas": CHRISTMAS_LAYOUTS}
ALL_LAYOUTS = {name: fn for layouts in THEMES.values() for name, fn in layouts.items()}


def theme_for(day: date) -> str:
    """Christmas all of December, the regular posters the rest of the year."""
    return "christmas" if day.month == 12 else "regular"


def layouts_for(day: date) -> dict:
    return THEMES[theme_for(day)]
