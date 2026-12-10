"""Cronograma desde MS Project: lee el XML de Project (MSPDI, «Archivo → Guardar como → XML») y pone inicio y fin a los
ítems de la planilla que ya existen. No crea ítems ni toca cantidades o precios.

Una tarea corresponde a un ítem por código (WBS de la tarea, o el número con que empieza su nombre, p. ej. «11. Losa…»)
o, si el ítem no tiene código o no coincide, por nombre. Un ítem que en Project es una tarea de resumen (con subtareas o
tramos) toma las fechas del resumen, que ya van de la primera subtarea a la última.
"""
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from django.core.exceptions import ValidationError

MAX_BYTES = 20 * 1024 * 1024
MAX_TAREAS = 20000


@dataclass
class Tarea:
    nombre: str
    wbs: str
    esquema: str          # OutlineNumber
    inicio: date | None
    fin: date | None
    resumen: bool


def _local(el):
    tag = el.tag
    return tag.rsplit('}', 1)[-1] if isinstance(tag, str) else ''


def _hijos(el):
    """{nombre local: texto} de los hijos directos (así no se confunde con los Start/Finish de <Baseline>)."""
    return {_local(h): (h.text or '').strip() for h in el if _local(h)}


def _fecha(texto):
    try:
        return date.fromisoformat(texto[:10]) if texto else None
    except ValueError:
        return None


def leer_xml(archivo):
    """[Tarea] del XML de Project. Lanza ValidationError si el archivo no lo es."""
    from lxml import etree
    if getattr(archivo, 'size', 0) > MAX_BYTES:
        raise ValidationError('El archivo supera los 20 MB.')
    # Sin DTD, entidades externas ni red: un XML que pida algo de eso no se resuelve.
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)
    try:
        raiz = etree.parse(archivo, parser).getroot()
    except (etree.XMLSyntaxError, ValueError) as exc:
        raise ValidationError('No se pudo leer el archivo: debe ser el XML que exporta MS Project '
                              '(Archivo → Guardar como → XML).') from exc
    contenedor = next((h for h in raiz if _local(h) == 'Tasks'), None)
    if _local(raiz) != 'Project' or contenedor is None:
        raise ValidationError('El XML no es de MS Project: no tiene la lista de tareas. Expórtalo desde Project con '
                              'Archivo → Guardar como → XML.')
    tareas = []
    for el in contenedor:
        if _local(el) != 'Task':
            continue
        d = _hijos(el)
        if d.get('IsNull') == '1' or not d.get('Name'):
            continue
        # Una tarea manual sin fechas, Project la exporta con duración 0 y fechas «estimadas» de relleno: no tiene fechas.
        sin_fechas = d.get('Manual') == '1' and d.get('Estimated') == '1' and d.get('Duration', '').startswith('PT0H')
        tareas.append(Tarea(nombre=' '.join(d['Name'].split()), wbs=d.get('WBS', ''), esquema=d.get('OutlineNumber', ''),
                            inicio=None if sin_fechas else _fecha(d.get('Start')),
                            fin=None if sin_fechas else _fecha(d.get('Finish')),
                            resumen=d.get('Summary') == '1'))
        if len(tareas) > MAX_TAREAS:
            raise ValidationError(f'El cronograma tiene más de {MAX_TAREAS} tareas.')
    if not tareas:
        raise ValidationError('El cronograma de Project no tiene tareas.')
    return tareas


# Código al comienzo de un nombre: «11. Losa», «2.1 Movilización», «11.a. Parrillas», «3) Faenas», «4 - Replanteo».
_CODIGO_EN_NOMBRE = re.compile(r'^\s*(\d+(?:\.[0-9a-z]+)*)\s*[.)\-–:]?\s+', re.IGNORECASE)


def _codigo(texto):
    return (texto or '').strip().rstrip('.').casefold()


def _codigo_del_nombre(nombre):
    m = _CODIGO_EN_NOMBRE.match(nombre)
    return _codigo(m.group(1)) if m else ''


def _texto(nombre):
    """Nombre comparable: sin el código del comienzo, sin tildes, minúsculas y espacios simples."""
    m = _CODIGO_EN_NOMBRE.match(nombre)
    nombre = nombre[m.end():] if m else nombre
    nombre = unicodedata.normalize('NFKD', nombre)
    return ' '.join(''.join(c for c in nombre if not unicodedata.combining(c)).casefold().split())


def emparejar(items, tareas):
    """{id del ítem: Tarea} para los ítems que tienen una sola tarea que les corresponde. `items` = [(id, código,
    descripción)]. Primero por código (WBS, código del nombre y, al final, número de esquema), si no se repite en la
    planilla; si no, por nombre igual o, cuando uno es el comienzo del otro (nombres recortados), por ese prefijo de
    al menos 20 letras."""
    por = {'wbs': {}, 'nombre': {}, 'esquema': {}, 'texto': {}}
    for t in tareas:
        for clave, valor in (('wbs', _codigo(t.wbs)), ('nombre', _codigo_del_nombre(t.nombre)),
                             ('esquema', _codigo(t.esquema)), ('texto', _texto(t.nombre))):
            if valor:
                por[clave].setdefault(valor, []).append(t)
    veces = {}
    for _, codigo, _ in items:
        veces[_codigo(codigo)] = veces.get(_codigo(codigo), 0) + 1
    resultado = {}
    for pk, codigo, descripcion in items:
        elegida = None
        if _codigo(codigo) and veces[_codigo(codigo)] == 1:   # un código repetido en la planilla no identifica
            for clave in ('wbs', 'nombre', 'esquema'):
                candidatas = por[clave].get(_codigo(codigo), [])
                if len(candidatas) == 1:
                    elegida = candidatas[0]
                    break
                if candidatas:   # el código se repite en Project: no se adivina
                    break
        if elegida is None:
            texto = _texto(descripcion)
            candidatas = por['texto'].get(texto, [])
            if not candidatas and len(texto) >= 20:
                candidatas = [t for clave, ts in por['texto'].items() for t in ts
                              if len(clave) >= 20 and (clave.startswith(texto) or texto.startswith(clave))]
            if len(candidatas) == 1:
                elegida = candidatas[0]
        if elegida is not None:
            resultado[pk] = elegida
    return resultado
