from django import template
from django.utils import timezone

from ..utils import format_clp

register = template.Library()


@register.filter(name="clp")
def clp_filter(value):
    """{{ 5990|clp }} -> $5.990"""
    return format_clp(value)


@register.filter(name="hace")
def hace_filter(value):
    """Tiempo transcurrido en formato breve: 'hace 5 min', 'hace 1 h 20 min'."""
    if not value:
        return ""
    seconds = max(0, int((timezone.now() - value).total_seconds()))
    if seconds < 60:
        return "recién"
    minutes = seconds // 60
    if minutes < 60:
        return f"hace {minutes} min"
    hours = minutes // 60
    if hours < 24:
        rest = minutes % 60
        return f"hace {hours} h {rest} min" if rest else f"hace {hours} h"
    return f"hace {hours // 24} d"


@register.filter(name="iniciales")
def iniciales_filter(value):
    """Iniciales de un nombre para el avatar del panel: 'Ana Pérez' -> 'AP'."""
    parts = [part for part in str(value or "").split() if part]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


@register.filter(name="primer_nombre")
def primer_nombre_filter(value):
    """Primer nombre para saludos: 'Ana María Pérez' -> 'Ana'."""
    parts = [part for part in str(value or "").split() if part]
    return parts[0] if parts else ""
