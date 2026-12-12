from . import registrar
from .base import WidgetBase


@registrar
class ListaWidget(WidgetBase):
    slug = 'lista_widget'
    nombre = 'Lista'
    plantilla = 'reg_actividades/widgets/lista.html'
    CAMPO = 'entradas'
    IMPORTADO = 'importado'
    MAX_CARACTERES = 1000   # por elemento
    multilinea = False

    def _separar(self, crudos):
        # Un elemento por línea; las líneas vacías se descartan.
        return [l.strip() for c in crudos for l in (c or '').splitlines() if l.strip()]

    def validar_config(self, config):
        errores = []
        if 'max_items' in config and not (isinstance(config['max_items'], int) and config['max_items'] > 0):
            errores.append('max_items debe ser un entero positivo.')
        if 'min_items' in config and not (isinstance(config['min_items'], int) and config['min_items'] >= 0):
            errores.append('min_items debe ser un entero mayor o igual a 0.')
        if isinstance(config.get('min_items'), int) and isinstance(config.get('max_items'), int) \
                and config['min_items'] > config['max_items']:
            errores.append('min_items no puede superar a max_items.')
        if 'numerada' in config and not isinstance(config['numerada'], bool):
            errores.append('numerada debe ser verdadero o falso.')
        return errores

    def leer(self, post, files, config, ctx=None):
        campo = self.nombre_campo(self.CAMPO)
        crudos = post.getlist(campo) if hasattr(post, 'getlist') else [post.get(campo) or '']
        items = self._separar(crudos)
        tope = config.get('max_items', 200)
        if len(items) > tope:
            return {self.CAMPO: items}, [f'{config.get("label", "Lista")}: máximo {tope} elementos.']
        if any(len(i) > self.MAX_CARACTERES for i in items):
            return {self.CAMPO: items}, [f'{config.get("label", "Lista")}: un elemento supera los {self.MAX_CARACTERES} caracteres.']
        # Lista importada de la visita anterior: sigue «parcial» mientras no se cambie su contenido.
        previos = ((getattr(ctx, 'extra', None) or {}).get('previos')) or {}
        if previos.get(self.IMPORTADO) and items == previos.get(self.CAMPO):
            return {self.CAMPO: items, self.IMPORTADO: True}, []
        return {self.CAMPO: items}, []

    def nivel(self, datos, config, ctx):
        # Con `min_items`, menos elementos que el mínimo deja el elemento incompleto (amarillo).
        n = len((datos or {}).get(self.CAMPO) or [])
        if n and (datos or {}).get(self.IMPORTADO):
            return 2
        return 1 if n == 0 else (2 if n < config.get('min_items', 1) else 3)

    def conteo(self, datos, config, ctx):
        return len((datos or {}).get(self.CAMPO) or [])

    def contexto(self, datos, config, ctx):
        items = (datos or {}).get(self.CAMPO) or []
        minimo = config.get('min_items', 0)
        return {'minimo': minimo, 'filas_vacias': [''] * max(0 if items else 1, minimo - len(items)),
                'campo': self.nombre_campo(self.CAMPO), 'texto': '\n'.join(items), 'items': items,
                'etiqueta': config.get('label', self.nombre), 'numerada': config.get('numerada', True),
                'placeholder': config.get('placeholder', ''), 'aviso_opcional': (config.get('opcional_si') or {}).get('aviso', ''), 'max_items': config.get('max_items', 200),
                'ayuda': str(config.get('ayuda', '')).splitlines(), 'nota': config.get('nota', ''),
                'multilinea': self.multilinea, 'max_caracteres': self.MAX_CARACTERES}


@registrar
class ListaTextoWidget(ListaWidget):
    """La misma lista, pero cada elemento es un texto de varias líneas (instrucciones, acuerdos…): Enter hace un salto
    de línea y los elementos se agregan con «Agregar»."""
    slug = 'lista_texto_widget'
    nombre = 'Lista de textos'
    icono = 'chat'
    MAX_CARACTERES = 2000
    multilinea = True

    def _separar(self, crudos):
        # Un elemento por campo, conservando sus saltos de línea; los campos vacíos se descartan.
        return [t for c in crudos if (t := (c or '').replace('\r\n', '\n').strip())]

    def html_pdf(self, pw, datos, ctx, archivo):
        from html import escape
        items = (datos or {}).get(self.CAMPO) or []
        if not items:
            return ''
        marca = 'ol' if pw.config.get('numerada', True) else 'ul'
        cuerpo = ''.join('<li>' + escape(i).replace('\n', '<br>') + '</li>' for i in items)
        return f'<h3>{escape(pw.config.get("label") or self.nombre)}</h3><{marca}>{cuerpo}</{marca}>'
