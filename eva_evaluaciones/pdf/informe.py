"""PDF «Informe de Evaluación de Personal» de una ronda, para entregar al cliente.

weasyprint se importa de forma perezosa (tarda en cargar). Los logos viajan incrustados como data URI.
"""
import base64
import mimetypes
import unicodedata
from collections import Counter
from pathlib import Path

from django.template.loader import render_to_string
from django.utils import timezone

from .. import servicios
from ..models import ESCALA

CSS = Path(__file__).with_name('informe.css')


def _logo(campo):
    if not campo:
        return None
    try:
        with campo.open('rb') as f:
            datos = f.read()
    except Exception:
        return None
    tipo = mimetypes.guess_type(campo.name)[0] or 'image/png'
    return f'data:{tipo};base64,' + base64.b64encode(datos).decode()


def nivel_celda(prom):
    if prom is None:
        return 'n0'
    return 'n4' if prom >= 4 else 'n3' if prom >= 3 else 'n2' if prom >= 2 else 'n1'


def _clave_texto(t):
    t = unicodedata.normalize('NFKD', t)
    t = ''.join(c for c in t if not unicodedata.combining(c)).casefold()
    return ' '.join(t.strip(' .«»"\'').split())


def recurrentes(textos, minimo=2, maximo=4):
    """Comentarios que se repiten (sin importar mayúsculas, tildes ni comillas): [(texto, veces)]."""
    cuenta, ejemplo = Counter(), {}
    for t in textos:
        k = _clave_texto(t)
        if k:
            cuenta[k] += 1
            ejemplo.setdefault(k, t.strip().strip('«»"').strip())
    return [(ejemplo[k], n) for k, n in cuenta.most_common(maximo) if n >= minimo]


def _pct(n, total):
    return round(n / total * 100, 1) if total else 0


def resumen_ejecutivo(res):
    """Cifras y mensajes del resumen ejecutivo, calculados de `servicios.resultados`."""
    filas = res['filas']
    con_prom = [f for f in filas if f['prom_comun'] is not None]
    niveles = [('destacado', 'Destacado (4 o más)', 'n4'), ('cumple', 'Cumple (3 a 3,9)', 'n3'),
               ('bajo', 'Bajo lo esperado (menos de 3)', 'n2'), ('sin', 'Sin calificación', 'n0')]
    distribucion = []
    for clave, texto, clase in niveles:
        n = sum(1 for f in filas if f['nivel']['clave'] == clave)
        if n or clave != 'sin':
            distribucion.append({'clave': clave, 'texto': texto, 'clase': clase, 'n': n, 'pct': _pct(n, len(filas)),
                                 'w': f'{_pct(n, len(filas)):.1f}'})
    continuidad = Counter()
    for f in filas:
        for c in f['continuidad']:
            continuidad[c['opcion']] += c['n']
    total_cont = sum(continuidad.values())
    equipo = [x for x in res['equipo'] if x['prom'] is not None]
    fuerte = max(equipo, key=lambda x: x['prom']) if equipo else None
    debil = min(equipo, key=lambda x: x['prom']) if equipo else None
    for f in filas:
        comp = [x for x in f['competencias'] if x['prom'] is not None]
        f['mejor'] = max(comp, key=lambda x: (x['prom'] - (x['equipo'] or 0), x['prom'])) if comp else None
        f['reforzar'] = min(comp, key=lambda x: (x['prom'] - (x['equipo'] or 0), x['prom'])) if comp else None
        if f['mejor'] is f['reforzar']:
            f['reforzar'] = None
        f['w'] = f'{f["prom_comun"] / 5 * 100:.1f}' if f['prom_comun'] is not None else ''
    prom = res['prom_equipo']
    return {
        'distribucion': distribucion,
        'destacados': [f for f in con_prom if f['nivel']['clave'] == 'destacado'],
        'atencion': [f for f in filas if f['alerta']],
        'reservas': [f for f in filas if f['continuidad_reservas'] and not f['alerta']],
        'continuidad': [{'opcion': o, 'n': continuidad.get(o, 0), 'pct': _pct(continuidad.get(o, 0), total_cont)}
                        for o in ('Sí', 'Sí, con reservas', 'No')],
        'total_continuidad': total_cont,
        'fuerte': fuerte, 'debil': debil,
        'equipo_orden': sorted(equipo, key=lambda x: -x['prom']),
        'w_equipo': f'{prom / 5 * 100:.1f}' if prom is not None else '',
        'fortalezas': recurrentes([t for f in filas for t in f['fortalezas']]),
        'mejoras': recurrentes([t for f in filas for t in f['mejoras']]),
        'todos_no_representativos': bool(filas) and not any(f['representativo'] for f in filas),
    }


def _hm(minutos):
    return f'{minutos // 60}:{minutos % 60:02d}' if minutos else '0:00'


def visual_persona(stats):
    """Lo que registró la persona, listo para dibujar: anillo de categorías, comparación con su cargo, asistencia y
    una franja con cada día del período."""
    grupo = stats.get('grupo')
    total = stats.get('total') or 0
    ref = grupo['promedio'] if grupo else None
    tope = max(total, ref or 0) or 1
    asis = stats.get('asistencia') or {}
    dias = asis.get('dias') or 0
    neto = asis.get('neto_min') or 0
    franja = []
    for d in asis.get('filas', []):
        if d.get('tipos_ausencia'):
            clase = 'd-aus'
        elif d.get('neto_min') is not None or d.get('ingreso'):
            clase = 'd-trab'
        else:
            clase = 'd-fin' if d.get('fin_semana') else 'd-sin'
        franja.append({'clase': clase, 'titulo': f"{d['fecha']:%d/%m}"})
    return {
        'total': total, 'ref': ref, 'rol': grupo['rol'] if grupo else '',
        'w_total': f'{total / tope * 100:.1f}', 'w_ref': f'{(ref or 0) / tope * 100:.1f}',
        'donut': stats.get('donut') or [],
        'horas': (stats.get('horas_proyecto') or [])[:4],
        'asistencia': bool(asis) and dias > 0,
        'dias': dias, 'horas_netas': asis.get('horas') or _hm(neto),
        'por_dia': _hm(round(neto / dias)) if dias else '—',
        'no_cerro': asis.get('no_cerro') or 0, 'ausencias': asis.get('ausencias') or 0,
        'franja': franja,
    }


def contexto(ronda):
    res = servicios.resultados(ronda)
    anterior = servicios.resultados_anterior(ronda)
    for f in res['filas']:
        f['anterior'] = anterior['por_perfil'].get(f['evaluado'].perfil_id) if anterior else None
        f['stats'] = servicios.estadisticas_persona(ronda, f['evaluado'])
        f['vis'] = visual_persona(f['stats'])
        f['continuidad_con'] = [c for c in f['continuidad'] if c['n']]
        for x in f['competencias'] + f['del_cargo']:
            x['nivel_celda'] = nivel_celda(x['prom'])
        f['nivel_celda'] = nivel_celda(f['prom_comun'])
    for x in res['equipo']:
        x['nivel_celda'] = nivel_celda(x['prom'])
    empresa = ronda.empresa
    return {'ronda': ronda, 'r': res, 'ej': resumen_ejecutivo(res), 'anterior': anterior, 'empresa': empresa,
            'escala': ESCALA,
            'umbral': servicios.UMBRAL_REPRESENTATIVO, 'diferencia': servicios.DIFERENCIA_GENERAL,
            'logo': _logo(empresa.logo_claro), 'logo_proveedor': _logo(empresa.logo_proveedor),
            'emitido': timezone.localtime()}


def generar(ronda):
    from weasyprint import CSS as Css, HTML
    html = render_to_string('eva_evaluaciones/pdf/informe.html', contexto(ronda))
    return HTML(string=html).write_pdf(stylesheets=[Css(filename=str(CSS))])
