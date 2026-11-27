"""Formulario cuyos campos se definen en la configuración del widget con un mini-lenguaje de una línea por campo:

    nombre | tipo | Etiqueta | placeholder o opciones | * (obligatorio) | ayuda

La 5.ª columna también admite una condición: `*si campo=Valor` hace obligatorio el campo solo cuando ese otro campo
(del mismo formulario) tiene ese valor. Varias se unen con «o si»: `*si tipo=A o si situacion=Otro`.

Los campos se separan con salto de línea o `;`. Tipos: text, textarea, toggle, number, date, time, select (las opciones
van separadas por coma en la 4.ª columna). Las líneas que empiezan con `#` son comentarios."""
import datetime
import json
import re

from . import registrar
from .base import WidgetBase, texto_numero

TIPOS = ('text', 'textarea', 'toggle', 'number', 'date', 'time', 'select')
_NOMBRE = re.compile(r'^[a-z0-9_]+$')
_CONDICION = re.compile(r'^([a-z0-9_]+)\s*=\s*(.+)$')


def condiciones(marca):
    """[(campo, valor), …] de una marca «*si a=X o si b=Y»; [] si no es una condición bien escrita. («o si» y no solo
    «o», porque un valor puede contener «o»: «Prueba o ensayo».)"""
    inicio = re.match(r'^\*\s*si\s+(.+)$', marca)
    if not inicio:
        return []
    partes = [_CONDICION.match(p.strip()) for p in re.split(r'\s+o\s+si\s+', inicio.group(1))]
    return [(m.group(1), m.group(2).strip()) for m in partes] if all(partes) else []


def condicion_cumplida(campo, datos):
    """La primera condición del campo que se cumple con estas respuestas, o None."""
    return next(((c, v) for c, v in campo['si'] if str((datos or {}).get(c, '')) == v), None)


def exigido(campo, datos):
    """¿Hay que llenar el campo con estas respuestas? (obligatorio siempre o porque se cumple su condición)."""
    return campo['obligatorio'] or condicion_cumplida(campo, datos) is not None


def _lineas(crudo):
    if not crudo:
        return []
    lineas = [l.strip() for l in str(crudo).replace(';', '\n').splitlines()]
    return [l for l in lineas if l and not l.startswith('#')]


def parsear_campos(crudo):
    """Lista de campos válidos; las líneas mal formadas se descartan (para reportarlas: `errores_dsl`)."""
    campos = []
    for linea in _lineas(crudo):
        partes = [p.strip() for p in linea.split('|')]
        nombre = partes[0]
        tipo = (partes[1].lower() if len(partes) > 1 and partes[1] else 'text')
        if not _NOMBRE.match(nombre) or tipo not in TIPOS:
            continue
        extra = partes[3] if len(partes) > 3 else ''
        marca = partes[4] if len(partes) > 4 else ''
        campos.append({
            'nombre': nombre, 'tipo': tipo,
            'si': condiciones(marca),
            'label': partes[2] if len(partes) > 2 and partes[2] else nombre.replace('_', ' ').capitalize(),
            'opciones': [o.strip() for o in extra.split(',') if o.strip()] if tipo == 'select' else [],
            'placeholder': '' if tipo == 'select' else extra,
            'obligatorio': marca == '*',
            'ayuda': partes[5] if len(partes) > 5 else '',
        })
    return campos


def errores_dsl(crudo):
    errores, vistos = [], set()
    for i, linea in enumerate(_lineas(crudo), start=1):
        partes = [p.strip() for p in linea.split('|')]
        nombre = partes[0]
        if not _NOMBRE.match(nombre):
            errores.append(f"Línea {i}: nombre de campo inválido («{nombre}»). Usa minúsculas, números y guion bajo.")
            continue
        if nombre in vistos:
            errores.append(f"Línea {i}: el campo «{nombre}» está duplicado.")
        vistos.add(nombre)
        tipo = (partes[1].lower() if len(partes) > 1 and partes[1] else 'text')
        if tipo not in TIPOS:
            errores.append(f"Línea {i}: tipo «{tipo}» inválido. Usa: {', '.join(TIPOS)}.")
        elif tipo == 'select' and not [o for o in (partes[3].split(',') if len(partes) > 3 else []) if o.strip()]:
            errores.append(f"Línea {i}: el campo select «{nombre}» necesita opciones separadas por coma.")
        marca = partes[4] if len(partes) > 4 else ''
        if marca not in ('', '*') and not condiciones(marca):
            errores.append(f"Línea {i}: la 5.ª columna admite «*», «*si campo=Valor» o varias unidas con «o si».")
    campos = {c['nombre']: c for c in parsear_campos(crudo)}
    for c in campos.values():
        for nombre_otro, valor in c['si']:
            otro = campos.get(nombre_otro)
            if otro is None or otro is c:
                errores.append(f"El campo «{c['nombre']}» depende de «{nombre_otro}», que no es otro campo del formulario.")
            elif otro['tipo'] == 'select' and valor not in otro['opciones']:
                errores.append(f"El campo «{c['nombre']}» depende de la opción «{valor}», que «{nombre_otro}» no tiene.")
    return errores


@registrar
class FormDinamicoWidget(WidgetBase):
    slug = 'form_dinamico_widget'
    nombre = 'Formulario dinámico'
    plantilla = 'reg_actividades/widgets/form_dinamico.html'

    def validar_config(self, config):
        errores = errores_dsl(config.get('campos', ''))
        if 'solo_obligatorios' in config and not isinstance(config['solo_obligatorios'], bool):
            errores.append('solo_obligatorios debe ser verdadero o falso.')
        if not errores and not parsear_campos(config.get('campos', '')):
            errores.append('Define al menos un campo en «campos».')
        return errores

    def leer(self, post, files, config, ctx=None):
        datos, errores = {}, []
        campos = parsear_campos(config.get('campos', ''))
        for c in campos:
            crudo = post.get(self.nombre_campo(c['nombre']), '')
            if c['tipo'] == 'toggle':
                datos[c['nombre']] = self.nombre_campo(c['nombre']) in post
                continue
            valor = str(crudo).strip()
            if not valor:
                if c['obligatorio']:
                    errores.append(f"{c['label']}: es obligatorio.")
                continue
            if c['tipo'] == 'number':
                try:
                    datos[c['nombre']] = float(valor.replace(',', '.'))
                except ValueError:
                    errores.append(f"{c['label']}: debe ser un número.")
            elif c['tipo'] == 'date':
                try:
                    datos[c['nombre']] = datetime.date.fromisoformat(valor).isoformat()
                except ValueError:
                    errores.append(f"{c['label']}: fecha inválida.")
            elif c['tipo'] == 'time':
                try:
                    datos[c['nombre']] = datetime.time.fromisoformat(valor).strftime('%H:%M')
                except ValueError:
                    errores.append(f"{c['label']}: hora inválida.")
            elif c['tipo'] == 'select':
                if valor in c['opciones']:
                    datos[c['nombre']] = valor
                else:
                    errores.append(f"{c['label']}: opción inválida.")
            else:
                datos[c['nombre']] = valor[:2000]
        # Obligatorios por condición: se comprueban al final, con todas las respuestas leídas.
        por_nombre = {c['nombre']: c for c in campos}
        for c in campos:
            cumplida = condicion_cumplida(c, datos)
            if cumplida and datos.get(c['nombre']) in (None, ''):
                otro = por_nombre.get(cumplida[0], {}).get('label', cumplida[0])
                errores.append(f"{c['label']}: es obligatorio cuando «{otro}» es «{cumplida[1]}».")
        return datos, errores

    def nivel(self, datos, config, ctx):
        campos = parsear_campos(config.get('campos', ''))
        if not campos:
            return 0
        datos = datos or {}

        def lleno(c):
            # Un toggle «No» cuenta como respuesta una vez guardado; los demás, si tienen valor.
            return c['nombre'] in datos if c['tipo'] == 'toggle' else datos.get(c['nombre']) not in (None, '')

        llenos = sum(lleno(c) for c in campos)
        # `solo_obligatorios`: está completo con los campos marcados «*» (los demás son opcionales).
        exigidos = [c for c in campos if c['obligatorio']] if config.get('solo_obligatorios') else []
        exigidos = exigidos or campos
        exigidos = exigidos + [c for c in campos if c['si'] and exigido(c, datos)]
        completo = all(lleno(c) for c in exigidos)
        return 1 if llenos == 0 else (3 if completo else 2)

    def contexto(self, datos, config, ctx):
        datos = datos or {}
        campos = []
        for c in parsear_campos(config.get('campos', '')):
            valor = datos.get(c['nombre'])
            if c['tipo'] == 'number':
                valor = texto_numero(valor)
            # Elegir entre 2 y 4 opciones va con botones a la vista (estándar de interfaz). Solo si es obligatorio:
            # un grupo de botones no se puede dejar otra vez en blanco.
            botones = c['tipo'] == 'select' and c['obligatorio'] and 2 <= len(c['opciones']) <= 4
            campos.append({**c, 'campo': self.nombre_campo(c['nombre']), 'botones': botones,
                           'si_json': json.dumps([[self.nombre_campo(n), v] for n, v in c['si']]) if c['si'] else '',
                           'si_activo': condicion_cumplida(c, datos) is not None,
                           'valor': '' if valor is None else valor, 'marcado': bool(valor)})
        return {'campos': campos, 'etiqueta': config.get('label', self.nombre)}
