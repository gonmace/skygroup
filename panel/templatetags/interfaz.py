"""Componentes de interfaz compartidos por todos los módulos (ver docs/estandar-interfaz.html).

    {% load interfaz %}
    {% encabezado titulo="Sedes" descripcion="Oficinas, bases o ciudades de la empresa." %}
      <a class="btn btn-primary btn-sm" href="…">Nueva sede</a>      {# acciones: una sola principal #}
    {% endencabezado %}

Pinta migas (módulo › sección › pantalla), enlace de vuelta opcional (`volver_url`, `volver_texto`), título de 24 px,
descripción corta y, a la derecha, lo que lleve dentro la etiqueta. Las migas salen del menú lateral activo
(`app_activa`, `menu_lateral`), así que valen para cualquier módulo y empresa sin configuración propia.
"""
import unicodedata

from django import template
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

register = template.Library()


def _norm(texto):
    base = unicodedata.normalize('NFD', str(texto or '').strip().lower())
    return ''.join(c for c in base if not unicodedata.combining(c))


def _migas(context, titulo):
    migas = []
    app = context.get('app_activa')
    if app:
        migas.append({'nombre': app['nombre'], 'url': app['url'] if app.get('disponible', True) and app['url'] != '#' else ''})
    activo = next((i for i in (context.get('menu_lateral') or []) if i.get('activo')), None)
    if activo:
        if activo.get('seccion') and _norm(activo['seccion']) != _norm(activo['nombre']):
            migas.append({'nombre': activo['seccion'], 'url': ''})
        migas.append({'nombre': activo['nombre'], 'url': activo['url']})
    if not migas:
        migas.append({'nombre': titulo, 'url': ''})
    elif _norm(migas[-1]['nombre']) == _norm(titulo):
        pass                                                  # la pantalla es la propia entrada del menú
    elif activo and _norm(migas[-1]['nombre']) in _norm(titulo):
        migas[-1] = {'nombre': titulo, 'url': ''}             # «Ayuda de Tareas» sustituye a «Ayuda», no la repite
    else:
        migas.append({'nombre': titulo, 'url': ''})
    return migas


@register.simple_block_tag(takes_context=True)
def encabezado(context, content, titulo, descripcion='', volver_url='', volver_texto='', migas=True, pestanas=None):
    acciones = content.strip()
    return render_to_string('components/encabezado.html', {
        'titulo': titulo, 'descripcion': descripcion, 'volver_url': volver_url, 'volver_texto': volver_texto,
        'migas': _migas(context, titulo) if migas else [],
        'acciones': mark_safe(acciones) if acciones else '',
        'pestanas': pestanas or [],
    })


@register.simple_tag(takes_context=True)
def migas(context, titulo):
    """Solo las migas, para pantallas que ya traen su propio encabezado (título, descripción y acciones a su manera):
    `{% migas titulo="Insumos" %}` justo antes de él. El título propio de la pantalla debe ser un <h2>."""
    html = render_to_string('components/migas.html', {'migas': _migas(context, titulo)}).strip()
    return mark_safe(f'<div class="mb-3">{html}</div>') if html else ''


@register.simple_tag
def pestanas(lista):
    """Solo las pestañas, para pantallas que ya traen su encabezado: `{% pestanas pestanas %}`. Una pantalla que fusiona
    varias entradas del menú pasa la lista `[{nombre, url, activa}]` y deja la entrada del menú apuntando a la primera
    (`registrar_item(..., activo_en=(…))` la mantiene marcada en las demás)."""
    return mark_safe(render_to_string('components/pestanas.html', {'pestanas': lista or [], 'margen': True}).strip())
