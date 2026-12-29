from datetime import timedelta

from django import template
from django.utils import timezone

from ..models import formatta_numero

register = template.Library()


@register.filter
def durata(delta):
    """1:05:09 oppure 12:30"""
    if delta is None:
        return ""
    secondi = max(0, int(delta.total_seconds()))
    ore, resto = divmod(secondi, 3600)
    minuti, secondi = divmod(resto, 60)
    return f"{ore}:{minuti:02}:{secondi:02}" if ore else f"{minuti}:{secondi:02}"


@register.filter
def durata_breve(delta):
    """1 h 05, 45 min oppure 40 s"""
    if timedelta() < delta < timedelta(minutes=1):
        return f"{round(delta.total_seconds())} s"
    minuti = round(delta.total_seconds() / 60)
    return f"{minuti // 60} h {minuti % 60:02}" if minuti >= 60 else f"{minuti} min"


@register.filter
def secondi_da(momento):
    return max(0, int((timezone.now() - momento).total_seconds()))


@register.filter
def numero(valore):
    return "" if valore is None else formatta_numero(valore)


@register.filter
def passo(campo):
    """Di quanto cambiano i bottoni − e +. Per il peso conta solo il verso: vedi app.js."""
    return {"durata_min": "5"}.get(campo, "1")
