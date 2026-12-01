from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def plano(valor):
    """Número para el `value` de un <input>: punto decimal, sin miles ni ceros sobrantes. Otros textos pasan igual."""
    if valor is None or valor == '':
        return ''
    if not isinstance(valor, (Decimal, int, float)):
        return valor
    try:
        return format(Decimal(str(valor)).normalize(), 'f')
    except InvalidOperation:
        return valor


@register.filter
def dinero(valor):
    """15.000,00 (formato en español, siempre con dos decimales)."""
    if valor in (None, ''):
        return '—'
    texto = f'{Decimal(str(valor)):,.2f}'
    return texto.replace(',', '·').replace('.', ',').replace('·', '.')


@register.filter
def cifra(valor):
    """Cantidad con miles y hasta 4 decimales, sin ceros sobrantes."""
    if valor in (None, ''):
        return '—'
    texto = f'{Decimal(str(valor)):,.4f}'.rstrip('0').rstrip('.')
    return texto.replace(',', '·').replace('.', ',').replace('·', '.')
