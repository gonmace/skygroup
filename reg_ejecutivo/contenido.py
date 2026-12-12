"""Contenido del reporte ejecutivo **del proyecto** (suma todos sus servicios con Supervisión Gabinete). Se arma en dos capas:

1. **Automático** (`automatico`): lo que sale del reporte de Supervisión Gabinete de cada servicio (por defecto el último emitido;
   `ReporteEjecutivo.fuentes`): avance real y plan, curva S, hitos, riesgos, recomendaciones, fotos… Reutiliza
   `reg_gabinete_base.pdf.reporte.contexto`, que ya junta mediciones y capítulos. Los importes y el avance del proyecto se
   calculan ponderando por el monto de contrato de cada servicio (suma de lo ganado entre suma de los presupuestos).
2. **Ajustes** (`ReporteEjecutivo.datos`): lo que el Coordinador cambió o completó. Solo se guarda lo que difiere del automático.

`contenido(reporte, datos)` devuelve las dos capas fundidas: es lo único que leen el PDF y el PowerPoint. Con un solo servicio no se
nombra ninguno (como en el resto de Reportes); con dos o más, cada punto lleva el servicio al que pertenece.
"""
import base64
import functools
import re
from pathlib import Path
from datetime import date
from decimal import Decimal

from reg_gabinete_base import calculo, grafico
from reg_gabinete_base.pdf import reporte as gb
from reg_gabinete_base.templatetags.gabinete import dinero

SEMAFORO = {'En plazo': 'verde', 'Con atraso': 'amarillo', 'Crítico': 'rojo'}
SEMAFORO_TEXTO = {'verde': 'En plazo', 'amarillo': 'Con atraso', 'rojo': 'Crítico'}
GRAVEDAD = {'verde': 0, 'amarillo': 1, 'rojo': 2}

# (clave, etiqueta, tipo, ayuda). Tipos: linea (un texto corto), texto (párrafo), lista (un punto por línea), check (sí / no).
# El estado de salud (semáforo) no se ajusta: sale del peor estado entre los servicios (el calculado o, si el supervisor
# lo empeoró en su reporte de Gabinete, el suyo).
# Es el formulario de «Completar» y define qué se puede ajustar.
CAMPOS = [
    ('objetivo', 'Objetivo general', 'texto', 'Por defecto, la descripción del proyecto.'),
    ('patrocinador', 'Patrocinador (sponsor)', 'linea', 'Suele ser un especialista: elige uno o escribe el nombre. Se recuerda para los próximos reportes del proyecto.'),
    ('propietario', 'Propietario del producto', 'linea', 'Se recuerda para los próximos reportes del proyecto.'),
    ('supervisor', 'Supervisor', 'linea', 'Por defecto, los responsables de los reportes de Gabinete de los servicios.'),
    ('pmo', 'PMO responsable', 'linea', 'Sale del PMO del proyecto (Reportes → Proyectos); aquí puedes cambiarlo solo para este reporte.'),
    ('hitos_periodo', 'Hitos del período', 'lista', 'Por defecto, los hitos cumplidos en el período de cada servicio.'),
    ('bloqueo', 'Bloqueos', 'lista', 'Lo que impide avanzar hoy. Un punto por línea.'),
    ('riesgos', 'Riesgos', 'lista', 'Por defecto, «Problemas y riesgos identificados» de los reportes de Gabinete.'),
    ('mitigacion', 'Acciones de mitigación', 'lista', 'Por defecto, las recomendaciones de los reportes de Gabinete.'),
    ('lookahead', 'Próximas actividades (lookahead)', 'lista', 'Por defecto, los próximos hitos pendientes de los servicios.'),
    ('decisiones', 'Puntos que requieren decisión o confirmación', 'lista', 'Por defecto, las «Acciones pendientes» de los reportes de Gabinete.'),
    ('incluir_cambios', 'Detalle de solicitudes de cambio', 'check', 'Agrega una lámina con las solicitudes de cambio de los servicios. Por defecto se incluye si aún no se mostraron en un reporte ejecutivo anterior.'),
    ('incluir_base', 'Nueva línea base', 'check', 'Agrega una lámina que explica la versión nueva de la línea base de un servicio (documento de respaldo, motivo y qué cambió). Por defecto se incluye si aún no se explicó en un reporte ejecutivo anterior.'),
]
POR_HOJA_FOTOS = 6
LOOKAHEAD_POR_SERVICIO = 6
FOTOS_POR_SERVICIO, FOTOS_MAXIMO = 12, 30


def lineas(texto):
    """Un punto por línea (sin viñetas ni líneas vacías) de un texto libre."""
    salida = []
    for linea in str(texto or '').splitlines():
        linea = re.sub(r'^\s*(?:[-•*·–]+|\d+[.)])\s*', '', linea).strip()
        if linea:
            salida.append(linea)
    return salida


def _dd_mm(f):
    return f'{f:%d/%m/%Y}' if f else '—'


def _dec(v):
    return Decimal(str(v)) if v is not None else Decimal(0)


ETAPA_FOTOS = 'ej_fotos'   # `reg_fotos.Foto` propias del reporte ejecutivo (generic FK a ReporteEjecutivo)
MAXIMO_PROPIAS = 20
ICONOS = ('economico', 'cronograma', 'contratos', 'hitos')   # pdf/iconos/<nombre>.png: los de la lámina «Desempeño» del modelo
TONO_HEX = {'verde': '22C55E', 'amarillo': 'F59E0B', 'rojo': 'EF4444', 'gris': '9CA3AF'}
ANCHO_LINEA = 1120   # px de la línea de tiempo de hitos (igual en el PDF y el PowerPoint)
POR_HOJA_HITOS = 9   # filas de la tabla de hitos por lámina
POR_HOJA_CAMBIOS = 5   # cambios y reclamos por lámina
POR_HOJA_BASES = 2   # versiones de línea base por lámina
RECORDADOS = ('patrocinador', 'propietario')


def recordados(reporte):
    """Patrocinador y propietario no cambian de un reporte a otro: parten de lo último que se puso en un reporte ejecutivo
    **anterior** del mismo proyecto (el más reciente que lo tenga)."""
    from .models import ReporteEjecutivo
    valores = {}
    previos = (ReporteEjecutivo.objects.filter(proyecto_id=reporte.proyecto_id, numero__lt=reporte.numero)
               .order_by('-numero').values_list('datos', flat=True))
    for datos in previos:
        for clave in RECORDADOS:
            if clave not in valores and (datos or {}).get(clave):
                valores[clave] = datos[clave]
        if len(valores) == len(RECORDADOS):
            break
    return valores


def informes_de(reporte):
    """Los reportes de Gabinete que respaldan este reporte ejecutivo, en el orden de los servicios del proyecto."""
    from reg_gabinete_base.models import RegGabineteBase
    ids = [int(i) for i in (reporte.fuentes or {}).values() if str(i).isdigit()]
    return list(RegGabineteBase.objects.filter(pk__in=ids, proyecto_id=reporte.proyecto_id, is_deleted=False)
                .select_related('servicio', 'proyecto').order_by('servicio__orden', 'servicio_id'))


def _valor_en(puntos, fecha):
    """Valor lineal de una serie ((fecha, %), …) en `fecha`: 0 antes de su inicio, el último valor después de su final."""
    if not puntos:
        return Decimal(0)
    if fecha < puntos[0][0]:
        return Decimal(0)
    if fecha >= puntos[-1][0]:
        return _dec(puntos[-1][1])
    for (f0, v0), (f1, v1) in zip(puntos, puntos[1:]):
        if f0 <= fecha <= f1:
            dias = (f1 - f0).days
            return _dec(v0) if not dias else _dec(v0) + (_dec(v1) - _dec(v0)) * (fecha - f0).days / dias
    return _dec(puntos[-1][1])


def _curva_del_proyecto(servicios):
    """Curva S del proyecto: promedio de las de cada servicio ponderado por su presupuesto. Con un servicio, la suya tal cual."""
    if len(servicios) == 1:
        return servicios[0]['curva']
    pesos = [s['bac'] for s in servicios]
    total = sum(pesos)
    if not total:
        return {'programado': [], 'real': []}
    series_p = [sorted(s['curva']['programado']) for s in servicios]
    series_r = [sorted(s['curva']['real']) for s in servicios]
    fechas_p = sorted({f for serie in series_p for f, _ in serie})
    fechas_r = sorted({f for serie in series_r for f, _ in serie})

    def promedio(series, f):
        return sum(p * _valor_en(s, f) for p, s in zip(pesos, series)) / total
    return {'programado': [(f, promedio(series_p, f)) for f in fechas_p], 'real': [(f, promedio(series_r, f)) for f in fechas_r]}


def _pmo(proyecto):
    """El PMO del proyecto (Reportes → Proyectos; uno para todos sus servicios), o ''. Una consulta por reporte, no una por servicio."""
    from reg_base import habilitacion
    m = habilitacion.pmo_proyecto(proyecto)
    return habilitacion.nombre_persona(m) if m else ''


def _oc(servicio):
    """«OC 4500…» del servicio (sin repetir «OC» si ya se escribió así) o «Sin OC»."""
    numero = (servicio.numero_oc or '').strip() if servicio else ''
    if not numero:
        return 'Sin OC'
    return numero if numero.upper().startswith('OC') else f'OC {numero}'


def _servicio(informe, ctx, varios):
    """Lo que aporta un servicio (su reporte de Gabinete `informe`) al reporte ejecutivo."""
    med, ind, periodo, cierre = ctx['med'], ctx['ind'], ctx['periodo'], ctx['conclusiones']
    # El cálculo (SPI, atraso, plazo) es el piso: el supervisor solo puede empeorarlo, y eso aquí también se ve con su motivo.
    calculado = med['estado_sugerido'][1]
    confirmado = periodo.get('estado_general')
    estado = calculo.estado_efectivo(confirmado, calculado)
    motivo = periodo.get('estado_justificacion', '') if confirmado in (None, '', estado) else ''
    if estado != calculado:
        motivo = f'{motivo.strip().rstrip(".")}. (El análisis del avance indicaba «{calculado}».)' if motivo.strip() else \
            f'El análisis del avance indicaba «{calculado}».'
    hitos = med['hitos']
    cumplidos = [h['nombre'] for h in hitos if h['cumplido_el'] and informe.periodo_desde <= h['cumplido_el'] <= informe.fecha]
    pendientes = sorted((h for h in hitos if not h['cumplido_el']), key=lambda h: (h['fecha'] is None, h['fecha'] or date.max))
    pg = med['pg']
    return {
        'nombre': (ctx['servicio'].nombre if ctx['servicio'] else '') if varios else '',
        'contratista': pg.contratista.nombre if pg.contratista_id else '',
        'oc': _oc(informe.servicio),
        'moneda': med['moneda'], 'bac': _dec(ind['bac']), 'ev': _dec(ind['ev']), 'pv': _dec(ind['pv']),
        'real': ind['pct_real'], 'plan': ind['pct_programado'], 'brecha': ind['desviacion'], 'spi': ind['spi'],
        'fecha_fin': ind['fecha_fin'], 'fin_proyectado': ind['fin_proyectado'], 'atraso_dias': ind['atraso_dias'],
        'dias_restantes': ind['dias_restantes'],
        'saldo': _dec(med['saldo_ejecutar']), 'desembolsado': _dec(med['desembolsado']),
        'estado': estado, 'semaforo': SEMAFORO.get(estado, 'amarillo'), 'justificacion': motivo, 'agravado': estado != calculado,
        'numero': informe.numero, 'corte': informe.fecha, 'desde': informe.periodo_desde, 'borrador': not informe.concluido,
        'hitos_total': len(hitos), 'hitos_cumplidos': sum(1 for h in hitos if h['cumplido_el']),
        'hitos_atrasados': sum(1 for h in hitos if h['estado'] == 'atrasado'), 'hitos_periodo': cumplidos,
        'hitos_lista': [{'nombre': h['nombre'], 'fecha': h['fecha'], 'cumplido_el': h['cumplido_el'], 'estado': h['estado'],
                         'texto': h['estado_texto']} for h in sorted(hitos, key=lambda h: (h['fecha'] is None, h['fecha'] or date.max))],
        'lookahead': [(h['fecha'], f"{h['nombre']} · {_dd_mm(h['fecha'])}"
                       + (f" ({h['estado_texto']})" if h['estado'] in ('atrasado', 'riesgo') else '')) for h in pendientes[:6]],
        'supervisor': ctx['supervisor'] or '',
        'resumen': lineas(periodo.get('resumen')), 'riesgos': lineas(periodo.get('preocupaciones')),
        'mitigacion': lineas(cierre.get('recomendaciones')), 'decisiones': lineas(periodo.get('requerimientos')),
        'curva': med['curva'],
        'cambios': [_cambio(x, informe, ctx, varios, med['moneda']) for x in ctx['cambios']],
        'bases': _bases_nuevas(pg, informe, ctx, varios)
    }


def _cambio(x, informe, ctx, varios, moneda):
    """Un cambio o reclamo del servicio, a la fecha de corte de su reporte de Gabinete."""
    o = x['o']
    resuelto = x['estado'] != o.Estado.SOLICITADA.label
    comentarios = [h.get('comentario') for h in x.get('historial') or [] if h.get('comentario')]
    return {'id': o.pk, 'codigo': o.codigo, 'servicio': (ctx['servicio'].nombre if ctx['servicio'] else '') if varios else '',
            'necesidad': o.descripcion.strip(), 'que_cambia': ' · '.join(o.que_cambia),
            'monto': o.monto if 'presupuesto' in (o.tipos or []) and o.con_precios else None, 'dias': o.dias if 'plazo' in (o.tipos or []) else None,
            'moneda': moneda, 'estado': x['estado'], 'resuelto': resuelto, 'fecha': o.fecha_solicitud,
            'cierre': o.fecha_resolucion if resuelto else None, 'comentario': comentarios[-1] if resuelto and comentarios else ''}


def _bases_nuevas(pg, informe, ctx, varios):
    """Las versiones de línea base (de la 1 en adelante, o sea, las que salieron de una actualización aprobada), con lo que cambiaron
    respecto a la versión anterior. Incluye las que todavía no rigen al corte (`futura`): ya están aprobadas y se pueden anunciar."""
    from reg_gabinete_base import servicios as gs
    from reg_gabinete_base.models import ActualizacionBase
    versiones = {v.version: v for v in pg.versiones.all()}
    salida = []
    for v in sorted(versiones.values(), key=lambda v: v.version):
        anterior = versiones.get(v.version - 1)
        if v.version < 1 or anterior is None:
            continue
        act = ActualizacionBase.objects.filter(version=v).prefetch_related('cambios').first()
        dif = gs.diferencias_entre(anterior.datos, v.datos)
        salida.append({
            'id': v.pk, 'servicio': (ctx['servicio'].nombre if ctx['servicio'] else '') if varios else '', 'version': v.version,
            'desde': v.vigente_desde, 'futura': v.vigente_desde > informe.fecha, 'motivo': (act.motivo if act else v.motivo) or '', 'documento': act.documento if act else '',
            'aprobada': act.revisada_en.date() if act and act.revisada_en else None,
            'atiende': [o.codigo for o in act.cambios.all()] if act else [], 'moneda': pg.moneda,
            'valores': dif['valores'], 'items_nuevos': [x['nombre'] for x in dif['items_nuevos']],
            'items_cambiados': [x['nombre'] for x in dif['items_cambiados']],
            'hitos_nuevos': dif['hitos_nuevos'], 'hitos_cambiados': dif['hitos_cambiados']})
    return salida


def bases_mostradas_antes(reporte):
    """Ids de las versiones de línea base que ya explicó algún reporte ejecutivo **anterior y guardado** del mismo proyecto."""
    from .models import ReporteEjecutivo
    ids = set()
    for lista in (ReporteEjecutivo.objects.filter(proyecto_id=reporte.proyecto_id, numero__lt=reporte.numero, guardado_en__isnull=False)
                  .values_list('bases_mostradas', flat=True)):
        ids.update(lista or [])
    return ids


def cambios_mostrados_antes(reporte):
    """Ids de los cambios y reclamos que ya mostró algún reporte ejecutivo **anterior y guardado** del mismo proyecto."""
    from .models import ReporteEjecutivo
    ids = set()
    for lista in (ReporteEjecutivo.objects.filter(proyecto_id=reporte.proyecto_id, numero__lt=reporte.numero, guardado_en__isnull=False)
                  .values_list('cambios_mostrados', flat=True)):
        ids.update(lista or [])
    return ids


def _unicos(valores):
    salida = []
    for v in valores:
        if v and v not in salida:
            salida.append(v)
    return salida


def automatico(reporte, informes=None):
    """Todo lo que sale de los reportes de Gabinete. Devuelve un dict con las claves ajustables (`CAMPOS`) y las fijas."""
    informes = informes_de(reporte) if informes is None else informes
    ctxs = [(i, gb.contexto(i)) for i in informes]
    varios = len(ctxs) > 1
    servicios = [_servicio(i, ctx, varios) for i, ctx in ctxs]
    proyecto = reporte.proyecto

    def marca(s, texto):
        return f"{s['nombre']}: {texto}" if s['nombre'] else texto

    cero = Decimal(0)
    bac, ev, pv = (sum((s[k] for s in servicios), cero) for k in ('bac', 'ev', 'pv'))
    saldo, desembolsado = (sum((s[k] for s in servicios), cero) for k in ('saldo', 'desembolsado'))
    monedas = _unicos(s['moneda'] for s in servicios)
    real = ev / bac * 100 if bac else None
    plan = pv / bac * 100 if bac else None
    peor = max(servicios, key=lambda s: GRAVEDAD[s['semaforo']], default=None)
    fines = [s['fecha_fin'] for s in servicios if s['fecha_fin']]
    proyectados = [s['fin_proyectado'] for s in servicios if s['fin_proyectado']]
    # Hasta LOOKAHEAD_POR_SERVICIO próximas actividades de cada servicio, juntas y por fecha (el cuadrante «Lookahead» de
    # Desempeño toma las primeras; la lámina «Próximas actividades» las separa por servicio).
    lookahead = sorted((x for s in servicios for x in ((f, marca(s, t)) for f, t in sorted(
        s['lookahead'], key=lambda y: (y[0] is None, y[0] or date.max))[:LOOKAHEAD_POR_SERVICIO])),
                       key=lambda x: (x[0] is None, x[0] or date.max))

    fotos = []
    for (informe, ctx), s in zip(ctxs, servicios):
        for f in ctx['fotos'][:FOTOS_POR_SERVICIO]:
            if len(fotos) >= FOTOS_MAXIMO:
                break
            leyenda = re.sub(r'^Imagen \d+:?\s*', '', f['descripcion']).strip()
            fotos.append({**f, 'servicio': s['nombre'], 'leyenda': leyenda,
                          'titulo': f"Imagen {len(fotos) + 1}" + (f" · {s['nombre']}" if s['nombre'] else ''),
                          'descripcion': f"Imagen {len(fotos) + 1}" + (f" · {s['nombre']}" if s['nombre'] else '')
                          + (f': {leyenda}' if leyenda else '')})

    cambios = [x for sv in servicios for x in sv['cambios']]
    mostrados = cambios_mostrados_antes(reporte)
    for x in cambios:
        x['nuevo'] = x['id'] not in mostrados   # aún no salió en ningún reporte ejecutivo anterior
    bases = [x for sv in servicios for x in sv['bases']]
    explicadas = bases_mostradas_antes(reporte)
    for x in bases:
        x['nueva'] = x['id'] not in explicadas   # aún no se explicó en ningún reporte ejecutivo anterior
    unica = len(monedas) == 1
    return {
        # —— ajustables
        'objetivo': (proyecto.descripcion or '').strip(),
        'patrocinador': '', 'propietario': '', 'supervisor': ', '.join(_unicos(s['supervisor'] for s in servicios)),
        'pmo': _pmo(proyecto), **recordados(reporte),
        'semaforo': peor['semaforo'] if peor else 'verde',
        'hitos_periodo': [marca(s, h) for s in servicios for h in s['hitos_periodo']],
        'bloqueo': [],
        'riesgos': [marca(s, x) for s in servicios for x in s['riesgos']],
        'mitigacion': [marca(s, x) for s in servicios for x in s['mitigacion']],
        'lookahead': [t for _, t in lookahead],
        'decisiones': [marca(s, x) for s in servicios for x in s['decisiones']],
        'incluir_base': any(x['nueva'] for x in bases),
        'incluir_cambios': any(x['nuevo'] for x in cambios),   # el primer reporte los muestra; los siguientes, solo si hay nuevos
        # —— fijas (salen siempre de los reportes de Gabinete)
        'fijos': {
            'numero': reporte.numero, 'corte': reporte.fecha,
            'periodo_desde': min((s['desde'] for s in servicios), default=reporte.fecha),
            'borrador': any(s['borrador'] for s in servicios), 'codigo': proyecto.codigo or '', 'proyecto': proyecto.nombre,
            'servicio': '', 'varios': varios, 'moneda': monedas[0] if unica else '', 'moneda_mixta': len(monedas) > 1,
            'estado_texto': peor['estado'] if peor else '',
            # Con varios servicios se nombran los que el supervisor empeoró.
            'estado_justificacion': ('\n'.join(f"{s['nombre']}: {s['justificacion']}" for s in servicios if s['agravado']) if varios
                                     else peor['justificacion'] if peor else ''),
            'total': bac if unica else None, 'ejecutado': ev if unica else None,
            'saldo': saldo if unica else None, 'desembolsado': desembolsado if unica else None,
            'pct_desembolsado': desembolsado / bac * 100 if bac else None,
            'real': real, 'plan': plan, 'brecha': real - plan if bac else None, 'spi': ev / pv if pv else None,
            'fecha_fin': max(fines) if fines else None, 'fin_proyectado': max(proyectados) if proyectados else None,
            'atraso_dias': max((s['atraso_dias'] or 0 for s in servicios), default=0),
            'dias_restantes': min((s['dias_restantes'] for s in servicios if s['dias_restantes'] is not None), default=None),
            'hitos_total': sum(s['hitos_total'] for s in servicios), 'hitos_cumplidos': sum(s['hitos_cumplidos'] for s in servicios),
            'hitos_atrasados': sum(s['hitos_atrasados'] for s in servicios),
            'hitos_lista': sorted(({**h, 'servicio': s['nombre']} for s in servicios for h in s['hitos_lista']),
                                  key=lambda h: (h['fecha'] is None, h['fecha'] or date.max)),
            'contratos': [{'servicio': s['nombre'], 'contratista': s['contratista'], 'oc': s['oc'], 'bac': s['bac'], 'moneda': s['moneda'],
                           'real': s['real']} for s in servicios if s['contratista']],
            'resumen': [marca(s, x) for s in servicios for x in s['resumen']],
            'servicios': servicios, 'cambios': cambios, 'bases': bases,
        },
        'curva': _curva_del_proyecto(servicios) if servicios else {'programado': [], 'real': []},
        'fotos': fotos, 'logo': ctxs[0][1]['logo_empresa'] if ctxs else None, 'colores': ctxs[0][1]['colores'] if ctxs else {},
        'empresa': ctxs[0][1]['empresa'] if ctxs else None, 'informes': informes,
    }


MESES = ['', 'ENE', 'FEB', 'MAR', 'ABR', 'MAY', 'JUN', 'JUL', 'AGO', 'SEP', 'OCT', 'NOV', 'DIC']
MESES_LARGOS = ['', 'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre',
                'diciembre']


def pct(valor, con_signo=False):
    """96,5 % (coma decimal). Con `con_signo`, +1,2 % / −3,1 %."""
    if valor is None:
        return '—'
    texto = f'{float(valor):+.1f}' if con_signo else f'{float(valor):.1f}'
    return texto.replace('.', ',').replace('-', '−') + ' %'


def corto(f):
    """13 NOV."""
    return f'{f.day} {MESES[f.month]}' if f else '—'


def _spi(v):
    return f'{float(v):.2f}'.replace('.', ',') if v is not None else '—'


def _dinero(v, moneda):
    return f'{dinero(v)} {moneda}'.strip() if v is not None else '—'


def _tono_brecha(v):
    """verde si va adelantado o a la par, ámbar si atrasa poco, rojo si atrasa mucho."""
    if v is None:
        return 'gris'
    v = float(v)
    return 'verde' if v >= -1 else 'amarillo' if v >= -5 else 'rojo'


def _tono_hito(h):
    return (('amarillo' if 'atraso' in h['texto'].lower() else 'verde') if h['estado'] == 'cumplido'
            else 'rojo' if h['estado'] == 'atrasado' else 'amarillo' if h['estado'] == 'riesgo' else 'gris')


def linea_hitos(fijos):
    """Línea de tiempo de los hitos: cada uno es un círculo numerado (el N.º de la tabla) en su fecha prevista y una línea vertical marca
    el corte; lo transcurrido va relleno. Posiciones en px dentro de `ANCHO_LINEA` (separadas al menos 30 px para que no se pisen)."""
    corte = fijos['corte']
    hitos = [(i, h) for i, h in enumerate(fijos['hitos_lista'], start=1) if h['fecha']]
    fechas = [h['fecha'] for _, h in hitos] + [corte]
    d0, d1 = min(fechas), max(fechas)
    pad = max((d1 - d0).days * 0.03, 3)
    from datetime import timedelta
    d0, d1 = d0 - timedelta(days=pad), d1 + timedelta(days=pad)
    total = max((d1 - d0).days, 1)

    def x(f):
        return (f - d0).days / total * ANCHO_LINEA
    pos = [x(h['fecha']) for _, h in hitos]
    for k in range(1, len(pos)):
        pos[k] = max(pos[k], pos[k - 1] + 30)
    exceso = (pos[-1] - ANCHO_LINEA) if pos else 0
    if exceso > 0:
        pos = [max(v - exceso * (k + 1) / len(pos), 0) for k, v in enumerate(pos)]
        for k in range(1, len(pos)):
            pos[k] = max(pos[k], pos[k - 1] + 30)
    meses, ticks = [], []
    f = date(d0.year, d0.month, 1)
    while f <= d1:
        if f >= d0:
            meses.append(f)
        f = date(f.year + (f.month == 12), f.month % 12 + 1, 1)
    salto = 1 if len(meses) <= 10 else 2 if len(meses) <= 20 else 3
    for f in meses[::salto]:
        ticks.append({'x': round(x(f), 1), 'texto': f"{MESES[f.month].capitalize()} {f:%y}"})
    return {
        'hitos': [{'n': i, 'x': round(px, 1), 'tono': _tono_hito(h), 'hex': TONO_HEX[_tono_hito(h)]} for (i, h), px in zip(hitos, pos)],
        'corte_x': round(x(corte), 1), 'corte': _dd_mm(corte), 'ancho': ANCHO_LINEA, 'ticks': ticks,
    }


def _lista_corta(nombres, n=4):
    return '; '.join(recortar(x, 70) for x in nombres[:n]) + (f' y {len(nombres) - n} más' if len(nombres) > n else '')


def _base_formateada(b):
    """Una versión de línea base lista para la lámina «Nueva línea base»."""
    def valor(v, x):
        return _dinero(x, b['moneda']) if v['dinero'] else (f'{x} días' if 'Plazo' in v['etiqueta'] else str(x))
    detalle = [(etiqueta, len(lista), _lista_corta(lista)) for etiqueta, lista in (
        ('Ítems nuevos', b['items_nuevos']), ('Ítems modificados', b['items_cambiados']),
        ('Hitos nuevos', b['hitos_nuevos']), ('Hitos modificados', b['hitos_cambiados'])) if lista]
    return {'servicio': b['servicio'], 'version': b['version'], 'desde': _dd_mm(b['desde']), 'nueva': b['nueva'], 'futura': b['futura'],
            'documento': b['documento'] or '—', 'motivo': b['motivo'] or '—',
            'aprobada': _dd_mm(b['aprobada']) if b['aprobada'] else '', 'atiende': ', '.join(b['atiende']),
            'valores': [{'etiqueta': v['etiqueta'], 'antes': valor(v, v['antes']), 'ahora': valor(v, v['ahora'])} for v in b['valores']],
            'detalle': [{'etiqueta': e, 'n': n, 'texto': t} for e, n, t in detalle]}


def formatos(fijos):
    """Los textos ya listos para poner en una lámina (el PDF y el PowerPoint muestran exactamente lo mismo)."""
    m = fijos['moneda']
    corte = fijos['corte']
    return {
        'total': _dinero(fijos['total'], m), 'saldo': _dinero(fijos['saldo'], m), 'ejecutado': _dinero(fijos['ejecutado'], m),
        'desembolsado_monto': _dinero(fijos['desembolsado'], m), 'desembolsado': pct(fijos['pct_desembolsado']),
        'real': pct(fijos['real']), 'plan': pct(fijos['plan']), 'brecha': pct(fijos['brecha'], True),
        'tono_brecha': _tono_brecha(fijos['brecha']), 'spi': _spi(fijos['spi']),
        'corte': _dd_mm(corte), 'corte_corto': corto(corte),
        'periodo': f"{_dd_mm(fijos['periodo_desde'])} – {_dd_mm(corte)}",
        'fecha_fin': _dd_mm(fijos['fecha_fin']), 'fin_corto': corto(fijos['fecha_fin']), 'fin_proyectado': _dd_mm(fijos['fin_proyectado']),
        'actualizado': f"{corte:%d} / {MESES_LARGOS[corte.month]} / {corte:%Y}",
        'hitos': f"{fijos['hitos_cumplidos']} de {fijos['hitos_total']}",
        'dias_restantes': f"{fijos['dias_restantes']} días" if fijos['dias_restantes'] is not None else '—',
        'servicios': [{
            'nombre': s['nombre'], 'contratista': s['contratista'] or '—', 'monto': _dinero(s['bac'], s['moneda']),
            'real': pct(s['real']), 'plan': pct(s['plan']), 'brecha': pct(s['brecha'], True), 'tono_brecha': _tono_brecha(s['brecha']),
            'spi': _spi(s['spi']), 'fin': _dd_mm(s['fecha_fin']), 'fin_proyectado': _dd_mm(s['fin_proyectado']),
            'estado': s['estado'], 'semaforo': s['semaforo'], 'reporte': f"#{s['numero']} · {_dd_mm(s['corte'])}",
            'borrador': s['borrador'], 'hitos': f"{s['hitos_cumplidos']}/{s['hitos_total']}",
            'real_n': float(s['real'] or 0), 'plan_n': float(s['plan'] or 0)} for s in fijos['servicios']],
        'linea_hitos': linea_hitos(fijos),
        'bases': [_base_formateada(b) for b in fijos['bases']],
        'cambios': [{'codigo': x['codigo'], 'servicio': x['servicio'], 'necesidad': recortar(x['necesidad'], 280),
                     'que_cambia': x['que_cambia'] or '—', 'nuevo': x['nuevo'], 'fecha': _dd_mm(x['fecha']),
                     'precio': (('+' if x['monto'] > 0 else '') + _dinero(x['monto'], x['moneda'])) if x['monto'] is not None else '—',
                     'plazo': (f"{x['dias']:+d} d" if x['dias'] else '0 d') if x['dias'] is not None else '—',
                     'estado': x['estado'], 'cierre': _dd_mm(x['cierre']) if x['cierre'] else '', 'comentario': recortar(x['comentario'], 160),
                     'tono': 'verde' if x['estado'] == 'Resuelta' else 'gris' if x['resuelto'] else 'amarillo'}
                    for x in fijos['cambios']],
        'hitos_filas': [{'n': i, 'nombre': (f"{h['servicio']} · " if h['servicio'] else '') + h['nombre'], 'fecha': _dd_mm(h['fecha']),
                         'cumplido': _dd_mm(h['cumplido_el']) if h['cumplido_el'] else '—', 'texto': h['texto'],
                         'tono': _tono_hito(h)}
                        for i, h in enumerate(fijos['hitos_lista'], start=1)],
        'contratos': [{'texto': (f"{c['servicio']} · " if c['servicio'] else '') + c['contratista'],
                       # En la tarjeta «Contratos / OCs»: el servicio (con uno solo, el contratista) y aparte su OC, que no se corta.
                       'etiqueta': c['servicio'] or c['contratista'], 'oc': c['oc'],
                       'monto': _dinero(c['bac'], c['moneda']), 'real': pct(c['real'])} for c in fijos['contratos']],
        # Para las barras de las tarjetas (0–100)
        'barras': {'real': float(fijos['real'] or 0), 'plan': float(fijos['plan'] or 0),
                   'desembolsado': float(fijos['pct_desembolsado'] or 0),
                   'hitos': (fijos['hitos_cumplidos'] / fijos['hitos_total'] * 100) if fijos['hitos_total'] else 0.0},
    }


CUADROS = ('bloqueo', 'riesgos', 'mitigacion', 'lookahead')


def cuadros(c):
    """Los cuatro cuadrantes de «Desempeño»: hasta 4 textos cada uno; con pocos se ven enteros y con mucho texto baja la letra."""
    salida = {}
    for clave in CUADROS:
        items = list(c.get(clave) or [])[:4]
        # El cuadrante admite unos 500 caracteres: lo que no usa un texto corto queda para los largos.
        libre, topes = 500, {}
        for n, i in enumerate(sorted(range(len(items)), key=lambda i: len(str(items[i])))):
            topes[i] = min(len(str(items[i])), libre // (len(items) - n))
            libre -= topes[i]
        items = [recortar(x, max(topes[i], 100)) for i, x in enumerate(items)]
        salida[clave] = {'items': items, 'chico': sum(len(x) for x in items) > 400}
    return salida


def recortar(texto, n):
    texto = ' '.join(str(texto).split())
    return texto if len(texto) <= n else texto[:n - 1].rstrip() + '…'


def agrupar_por_servicio(items, nombres):
    """[(servicio, [texto, …]), …] a partir de una lista cuyos textos empiezan con «Servicio: » (los de un servicio sin
    actividades salen con la lista vacía). Lo que no lleva el nombre de ningún servicio (p. ej. lo escrito a mano en
    «Completar») va al final, con nombre vacío."""
    grupos, otros = {n: [] for n in nombres}, []
    for item in items:
        for n in nombres:
            if item.startswith(f'{n}: '):
                grupos[n].append(item[len(n) + 2:])
                break
        else:
            otros.append(item)
    return list(grupos.items()) + ([('', otros)] if otros else [])


def propias(reporte):
    """Imágenes que se subieron directamente al reporte ejecutivo (en su orden), con la imagen ya incrustada."""
    from django.contrib.contenttypes.models import ContentType
    from reg_fotos.models import Foto
    ct = ContentType.objects.get_for_model(type(reporte))
    salida = []
    for p in Foto.objects.filter(content_type=ct, object_id=reporte.pk, etapa=ETAPA_FOTOS, empresa_id=reporte.empresa_id).order_by('orden', 'id'):
        uri, orientacion = gb._data_uri(p.imagen)
        if uri:
            salida.append({'id': p.pk, 'url': uri, 'orientation': orientacion, 'leyenda': p.descripcion, 'servicio': '', 'propia': True,
                           'exif_datetime': None, 'exif_lat': None, 'exif_lon': None})
    return salida


def ordenar(fotos, orden):
    """Pone las fotos en el orden guardado (`fotos_orden`: ids); las que no figuran (nuevas) van al final, en su orden de siempre."""
    posicion = {i: n for n, i in enumerate(orden or [])}
    return sorted(fotos, key=lambda f: posicion.get(f.get('id'), len(posicion)))   # sorted es estable


def numerar(fotos):
    """«Imagen n · Servicio» y su leyenda, en el orden en que quedan."""
    salida = []
    for n, f in enumerate(fotos, start=1):
        titulo = f"Imagen {n}" + (f" · {f['servicio']}" if f.get('servicio') else '')
        leyenda = f.get('leyenda', '')
        salida.append({**f, 'titulo': titulo, 'descripcion': titulo + (f': {leyenda}' if leyenda else '')})
    return salida


@functools.lru_cache(maxsize=1)
def _iconos():
    """Los iconos de la lámina Desempeño como data URI (archivos fijos: se leen una sola vez por proceso)."""
    carpeta = Path(__file__).with_name('pdf') / 'iconos'
    return {n: 'data:image/png;base64,' + base64.b64encode((carpeta / f'{n}.png').read_bytes()).decode() for n in ICONOS}


def contenido(reporte, datos=None, informes=None):
    """El automático con los ajustes encima. `datos` = `ReporteEjecutivo.datos` ({} si todavía no hay ajustes)."""
    auto = automatico(reporte, informes)
    c = {**auto, **{k: v for k, v in (datos or {}).items() if k in {c[0] for c in CAMPOS}}}
    c['auto'] = {clave: auto[clave] for clave, *_ in CAMPOS}
    # Fotos: todas las de Gabinete vienen elegidas salvo las que se quitaron aquí (`fotos_excluidas`), más las imágenes propias subidas.
    quitadas = {int(x) for x in (datos or {}).get('fotos_excluidas', []) if str(x).isdigit()}
    c['fotos'] = numerar(ordenar([f for f in auto['fotos'] + propias(reporte) if f.get('id') not in quitadas],
                                 (datos or {}).get('fotos_orden'))[:FOTOS_MAXIMO])
    c['paginas_fotos'] = [c['fotos'][i:i + POR_HOJA_FOTOS] for i in range(0, len(c['fotos']), POR_HOJA_FOTOS)]
    c['f'] = formatos(c['fijos'])
    c['cuadros'] = cuadros(c)
    c['iconos'] = _iconos()
    c['paginas_hitos'] = [c['f']['hitos_filas'][i:i + POR_HOJA_HITOS] for i in range(0, len(c['f']['hitos_filas']), POR_HOJA_HITOS)]
    c['cambios_incluidos'] = c['f']['cambios'] if c['incluir_cambios'] else []
    c['paginas_cambios'] = [c['cambios_incluidos'][i:i + POR_HOJA_CAMBIOS] for i in range(0, len(c['cambios_incluidos']), POR_HOJA_CAMBIOS)]
    c['bases_incluidas'] = c['f']['bases'] if c['incluir_base'] else []
    c['paginas_bases'] = [c['bases_incluidas'][i:i + POR_HOJA_BASES] for i in range(0, len(c['bases_incluidas']), POR_HOJA_BASES)]
    # Láminas: portada, desempeño, estado, [servicios], avance, hitos…, [cambios…], [línea base…], próximas, fotos… (para foliar «Pág. n de m»)
    c['total_paginas'] = (5 + (1 if c['fijos']['varios'] else 0) + len(c['paginas_hitos']) + len(c['paginas_cambios'])
                          + len(c['paginas_bases']) + len(c['paginas_fotos']))
    c['semaforo_texto'] = SEMAFORO_TEXTO[c['semaforo']]
    c['lookahead_grupos'] = (agrupar_por_servicio(c['lookahead'], [x['nombre'] for x in c['fijos']['servicios']])
                             if c['fijos']['varios'] else [])
    c['titulo'] = f"Reporte ejecutivo #{c['fijos']['numero']}"
    c['subtitulo'] = c['fijos']['proyecto']
    f = c['fijos']
    c['curva_svg'] = ''
    if len(c['curva']['programado']) >= 2:
        valores = {'programado': f['plan'], 'real': f['real']} if f['plan'] is not None else None
        # Los mismos colores que las tarjetas y barras «Avance real» (azul) y «Avance plan» (naranja), igual que en el PowerPoint.
        svg = grafico.svg_curva(c['curva'], f['corte'], {'real': '#2563eb', 'programado': '#f97316'}, valores,
                                fechar_corte=True)
        if svg:
            c['curva_svg'] = 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode()
    from .pdf import portada, semaforo
    c['portada'] = portada.datos(c)
    c['logo_pie'] = portada.logo_pie(c.get('logo'))   # el del pie de cada lámina del PDF, a su tamaño real
    c['semaforo_uri'] = semaforo.data_uri(c['semaforo'])
    return c


def ajustes_desde_post(post, auto):
    """Lee el formulario de «Completar» y devuelve solo lo que difiere del automático (lo igual no se guarda)."""
    ajustes = {}
    for clave, _, tipo, _ in CAMPOS:
        if clave not in post:
            continue   # lo que el formulario no envía no se toca
        if tipo == 'lista':
            valor = lineas(post.get(clave, ''))
        elif tipo == 'check':
            valor = post.get(clave) == '1'
        elif tipo == 'texto':
            valor = str(post.get(clave, '')).strip()
        else:
            valor = ' '.join(str(post.get(clave, '')).split())
        if valor != auto[clave]:
            ajustes[clave] = valor
    return ajustes
