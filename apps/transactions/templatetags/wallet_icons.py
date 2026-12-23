"""Template tags for rendering Thai bank logos or Lucide wallet icons."""

from __future__ import annotations

from django import template

from apps.transactions.icons import resolve_wallet_icon

register = template.Library()

_SIZE_CLASSES = {
    "sm": ("w-7 h-7 rounded-md", "w-4 h-4", "w-3.5 h-3.5"),
    "md": ("w-9 h-9 rounded-lg", "w-5 h-5", "w-4 h-4"),
    "lg": ("w-11 h-11 rounded-xl", "w-6 h-6", "w-5 h-5"),
}


@register.inclusion_tag("components/_wallet_icon.html")
def wallet_icon(icon_value: str | None, size: str = "md") -> dict:
    """Render a wallet badge using a Thai bank SVG logo or Lucide icon."""
    box_cls, img_cls, lucide_cls = _SIZE_CLASSES.get(size, _SIZE_CLASSES["md"])
    info = resolve_wallet_icon(icon_value)
    return {
        "info": info,
        "box_cls": box_cls,
        "img_cls": img_cls,
        "lucide_cls": lucide_cls,
    }
