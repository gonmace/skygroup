"""Widgets de la marca de la empresa: logos con miniatura y colores con muestra + selector."""
from django import forms


class ImagenWidget(forms.ClearableFileInput):
    """Archivo de imagen con su miniatura actual. `oscuro=True` la pinta sobre fondo oscuro (logo del tema oscuro)."""
    template_name = 'panel/widgets/imagen.html'

    def __init__(self, *args, oscuro=False, pequena=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.oscuro, self.pequena = oscuro, pequena

    def get_context(self, name, value, attrs):
        ctx = super().get_context(name, value, attrs)
        ctx['widget'].update({'oscuro': self.oscuro, 'pequena': self.pequena})
        return ctx


class ColorWidget(forms.TextInput):
    """Texto #RRGGBB junto a un selector de color nativo. static/js/campo-color.js los mantiene sincronizados."""
    template_name = 'panel/widgets/color.html'

    def __init__(self, attrs=None):
        super().__init__({'placeholder': '#RRGGBB', 'maxlength': '7', 'autocomplete': 'off', **(attrs or {})})


def _monto_texto(valor):
    """1234567.5 → «1.234.567,50»; sin decimales si son cero («1.500»)."""
    from decimal import Decimal
    numero = Decimal(str(valor))
    texto = f'{numero:,.2f}'
    if texto.endswith('.00'):
        texto = texto[:-3]
    return texto.replace(',', '·').replace('.', ',').replace('·', '.')


class MontoWidget(forms.TextInput):
    """Monto con separador de miles («1.234.567,89»). static/js/campo-miles.js lo formatea al escribir."""

    def __init__(self, attrs=None):
        super().__init__({'inputmode': 'decimal', 'autocomplete': 'off', 'data-miles': '', **(attrs or {})})

    def format_value(self, value):
        if value in (None, ''):
            return None
        try:
            return _monto_texto(value)
        except Exception:      # texto que no es número (p. ej. un dato inválido al reenviar el formulario)
            return str(value)


class MontoField(forms.DecimalField):
    """DecimalField que acepta el monto con miles en español: punto de miles y coma decimal."""
    widget = MontoWidget

    def to_python(self, value):
        if isinstance(value, str):
            texto = value.strip().replace(' ', '')
            if ',' in texto:                     # «1.234,5»: los puntos son de miles
                texto = texto.replace('.', '').replace(',', '.')
            elif texto.count('.') == 1 and len(texto.split('.')[1]) != 3:   # «1500.5» escrito a mano
                pass
            else:                                # «1.234.567»
                texto = texto.replace('.', '')
            value = texto
        return super().to_python(value)
