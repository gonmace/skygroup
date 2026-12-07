"""Filtros de las pantallas del evaluador."""
from django import template

register = template.Library()


@register.filter
def partir(texto, frase):
    """(antes, después) de la primera aparición de frase en texto, o None si no está. Sirve para intercalar un
    componente (p. ej. la etiqueta «Lo que registró») dentro de un texto guardado, sin marcar HTML como seguro."""
    i = (texto or '').find(frase)
    return None if i < 0 else (texto[:i], texto[i + len(frase):])
