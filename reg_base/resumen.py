"""Datos del Resumen de Reportes: una fila por servicio con lo de Supervisión Campo y de Supervisión Gabinete juntos, y
«Para ti», lo que la persona tiene que atender hoy según su cargo y su Rol. Todo respeta el alcance de quien mira.

Campo y Gabinete se leen aquí solo si el tipo está activo en la empresa y la persona puede verlo; este módulo no depende
de ellos para existir (los importa al usarlos)."""
from datetime import date, timedelta

from django.db.models import Count, Q
from django.urls import reverse

from cuentas.capacidades import tiene_capacidad
from proyectos.eleccion_servicio import con_varios_servicios

from . import habilitacion
from .alcance import registros_visibles

POR_LISTA = 5          # máximo de avisos de un mismo tipo en «Para ti»
MAX_FILAS = 60


def _ve_todo(user, empresa):
    return user.is_superuser or tiene_capacidad(user, 'reg.alcance.todo', empresa)


def _servicios(user, empresa, campo, gabinete):
    """Servicios habilitados para los tipos que la persona ve (los de su equipo, si no ve la empresa entera)."""
    ids = set()
    if campo:
        ids |= set(habilitacion.servicios_habilitados(empresa, 'campo').values_list('pk', flat=True))
    if gabinete:
        ids |= set(habilitacion.servicios_habilitados(empresa, 'gabinete').values_list('pk', flat=True))
    from proyectos.models import ServicioProyecto
    qs = ServicioProyecto.objects.filter(pk__in=ids)
    if not _ve_todo(user, empresa):
        qs = qs.filter(pk__in=habilitacion.servicios_del_usuario(user, empresa))
    return list(qs.select_related('proyecto', 'proyecto__empresa')
                .order_by('proyecto__codigo', 'proyecto__nombre', 'orden', 'pk')[:MAX_FILAS])


def _campo(user, empresa, servicios, hoy):
    """Por servicio: última visita, borradores y observaciones abiertas/vencidas. Las visitas sin servicio cuentan en el
    primero de su proyecto (como en la lista de Supervisión Campo)."""
    from reg_construccion_base.models import Hallazgo, RegConstruccionBase
    visitas = registros_visibles(user, empresa, RegConstruccionBase.objects.all()).filter(rev_vigente=True)
    primero = {}
    for s in servicios:
        primero.setdefault(s.proyecto_id, s.pk)
    datos = {s.pk: {'visitas': 0, 'ultima': None, 'borradores': 0, 'abiertas': 0, 'vencidas': 0, 'criticas': 0}
             for s in servicios}
    for sid, pid, vid, fecha, concluido, numero in (visitas.order_by('fecha', 'id')
                                                    .values_list('servicio_id', 'proyecto_id', 'id', 'fecha', 'concluido', 'numero')):
        d = datos.get(sid or primero.get(pid))
        if d is None:
            continue
        d['visitas'] += 1
        d['ultima'] = {'id': vid, 'fecha': fecha, 'url': reverse('reg_construccion_base:detalle', args=[vid]),
                       'emitida': concluido, 'numero': numero, 'hace': (hoy - fecha).days}
        d['borradores'] += not concluido
    abiertas = (Hallazgo.objects.filter(empresa=empresa, is_deleted=False, visita__in=visitas).exclude(estado='cerrado')
                .order_by().values_list('visita__servicio_id', 'proyecto_id')
                .annotate(n=Count('pk'), v=Count('pk', filter=Q(plazo__lt=hoy)),
                          c=Count('pk', filter=Q(severidad='critica'))))
    for sid, pid, n, v, c in abiertas:
        d = datos.get(sid or primero.get(pid))
        if d is not None:
            d['abiertas'] += n
            d['vencidas'] += v
            d['criticas'] += c
    return datos


def _gabinete(user, empresa, servicios, hoy):
    """Por servicio: línea base (estado), último reporte con su medición y si ya toca el de la semana."""
    from reg_gabinete_base import servicios as gb
    from reg_gabinete_base.models import ProyectoGabinete, RegGabineteBase
    por_servicio = {pg.servicio_id: pg for pg in ProyectoGabinete.objects.filter(
        empresa=empresa, servicio__in=servicios).prefetch_related('actualizaciones', 'versiones')}
    visibles = registros_visibles(user, empresa, RegGabineteBase.objects.all()).filter(rev_vigente=True)
    ultimos, borradores = {}, {}
    for r in visibles.order_by('fecha', 'id'):
        if r.concluido:
            ultimos[r.servicio_id] = r
        else:
            borradores[r.servicio_id] = r
    cortes = {}
    for sid, fecha in RegGabineteBase.objects.filter(empresa=empresa, is_deleted=False, rev_vigente=True,
                                                     ).order_by('fecha').values_list('servicio_id', 'fecha'):
        cortes[sid] = fecha
    corte_semana = hoy - timedelta(days=(hoy.weekday() - empresa.dia_corte_gabinete) % 7)
    datos = {}
    for s in servicios:
        pg = por_servicio.get(s.pk)
        if pg is None:
            datos[s.pk] = {'base': 'sin', 'pg': None}
            continue
        abierta = next((a for a in pg.actualizaciones.all() if a.estado in a.ABIERTAS), None)
        vigentes = [v for v in pg.versiones.all() if v.vigente_desde <= hoy] or list(pg.versiones.all())
        version = max((v.version for v in vigentes), default=None)   # la que rige hoy (0 = la inicial)
        d = {'pg': pg, 'base': 'vigente' if pg.habilitado else 'preparacion', 'actualizacion': abierta,
             'version': version, 'version_txt': '' if version is None else ('inicial' if not version else f'versión {version}'),
             'borrador': borradores.get(s.pk), 'ultimo': None, 'med': None, 'estado': None, 'pendiente': False,
             'url_base': reverse('reg_gabinete_base:linea_base', args=[pg.pk])}
        ultimo = ultimos.get(s.pk)
        if ultimo is not None:
            med = gb.medicion(ultimo)
            d.update(ultimo=ultimo, med=med, estado=med['estado_sugerido'] if med else None,
                     url=reverse('reg_gabinete_base:detalle', args=[ultimo.pk]))
        # Fin contractual de la versión que midió el último reporte (o el de la base si aún no hay reporte) y su cercanía.
        if pg.habilitado:
            fin = d['med']['ind']['fecha_fin'] if d['med'] else pg.fecha_fin
            d['fin'], d['fin_dias'] = fin, (fin - hoy).days
        if ultimo is not None:
            d['hace'] = (hoy - ultimo.fecha).days
        d['pendiente'] = bool(pg.habilitado and pg.fecha_inicio and corte_semana >= pg.fecha_inicio
                              and (cortes.get(s.pk) is None or cortes[s.pk] < corte_semana))
        datos[s.pk] = d
    return datos


def _franja(servicio, campo, gab):
    """Color de la franja de la fila según lo que falta en el servicio: rojo = no se puede empezar (sin fecha de inicio
    o sin línea base vigente), ámbar = hay algo pendiente (reporte de la semana, borradores, actualización de la línea
    base, observaciones abiertas, atraso) y verde = todo en orden. '' si no hay nada que decir (sin Campo ni Gabinete)."""
    if not campo and not gab:
        return ''
    if servicio.fecha_inicio is None or (gab and gab['base'] != 'vigente'):
        return 'vacio'
    pendiente = bool(
        (gab and (gab.get('pendiente') or gab.get('borrador') or gab.get('actualizacion')
                  or (gab.get('estado') and gab['estado'][0] != 'ok')))
        or (campo and (campo['abiertas'] or campo['borradores'])))
    return 'parcial' if pendiente else 'ok'


def totales(tabla):
    """Cifras de arriba: servicios; de Gabinete, con atraso, sin reporte de la semana, líneas base por atender y borradores;
    de Campo, observaciones abiertas y vencidas."""
    t = {'servicios': len(tabla), 'proyectos': len({f['proyecto'].pk for f in tabla}), 'atraso': 0, 'pendientes': 0,
         'abiertas': 0, 'vencidas': 0, 'gab_servicios': 0, 'gab_vigentes': 0, 'bases_pendientes': 0, 'gab_borradores': 0}
    for f in tabla:
        g, c = f['gabinete'], f['campo']
        if g:
            t['gab_servicios'] += 1
            t['gab_vigentes'] += g['base'] == 'vigente'
            t['bases_pendientes'] += g['base'] != 'vigente' or bool(g.get('actualizacion'))
            t['gab_borradores'] += bool(g.get('borrador'))
        if g and g.get('estado') and g['estado'][0] != 'ok':
            t['atraso'] += 1
        if g and g.get('pendiente'):
            t['pendientes'] += 1
        if c:
            t['abiertas'] += c['abiertas']
            t['vencidas'] += c['vencidas']
    return t


def filas(user, empresa, campo, gabinete):
    """Una fila por servicio con `campo` y `gabinete` (None si esa supervisión no aplica al servicio)."""
    hoy = date.today()
    lista = _servicios(user, empresa, campo, gabinete)
    if not lista:
        return []
    de_campo = _campo(user, empresa, lista, hoy) if campo else {}
    de_gab = _gabinete(user, empresa, lista, hoy) if gabinete else {}
    habilitados_campo = set(habilitacion.servicios_habilitados(empresa, 'campo').values_list('pk', flat=True))
    habilitados_gab = set(habilitacion.servicios_habilitados(empresa, 'gabinete').values_list('pk', flat=True))
    varios = con_varios_servicios(empresa)
    resultado = []
    for s in lista:
        p = s.proyecto
        campo_s = de_campo.get(s.pk) if s.pk in habilitados_campo else None
        gab_s = de_gab.get(s.pk) if s.pk in habilitados_gab else None
        resultado.append({
            'franja': _franja(s, campo_s, gab_s),
            'servicio': s, 'proyecto': p, 'con_servicio': p.pk in varios,
            'estado': s.estado_efectivo_info, 'fase': p.fase_info,
            'campo': campo_s, 'gabinete': gab_s,
            'url_campo': reverse('reg_construccion_base:lista') + f'?servicio={s.pk}',
            'url_gabinete': reverse('reg_gabinete_base:lista') + f'?servicio={s.pk}' if gabinete else '',
        })
    return resultado


def _nombre(f):
    return f"{f['proyecto'].nombre} · {f['servicio'].nombre}" if f['con_servicio'] else f['proyecto'].nombre


def _plural(n, uno, varios):
    return f'{n} {uno if n == 1 else varios}'


def para_ti(user, empresa, tabla, campo, gabinete, puede_ejecutivo):
    """Lo propio de la persona: sus borradores, la línea base que prepara, lo que le toca de sus servicios y, si coordina, el
    Reporte ejecutivo. Lo de toda la cartera (atrasos, vencidos, líneas base por aprobar) va en `requieren_atencion`."""
    avisos = []

    tipo = ['gabinete']

    def agregar(tono, icono, titulo, detalle, url):
        avisos.append({'tono': tono, 'icono': icono, 'titulo': titulo, 'detalle': detalle, 'url': url, 'tipo': tipo[0]})

    if gabinete:
        coordina = tiene_capacidad(user, 'reg.gabinete_base.linea_base', empresa)
        supervisados = set(habilitacion.servicios_supervisados(user, empresa, 'gabinete').values_list('pk', flat=True))
        from reg_gabinete_base.models import ActualizacionBase
        for f in tabla:
            g = f['gabinete']
            if not g:
                continue
            propio = coordina or f['servicio'].pk in supervisados
            act = g.get('actualizacion')
            if act and propio and act.estado == ActualizacionBase.Estado.PREPARACION:
                agregar('info', 'pencil', 'Actualización de la línea base en preparación', _nombre(f), g['url_base'])
            if g['base'] == 'sin' and propio:
                agregar('warning', 'file-text', 'Falta preparar la línea base', _nombre(f), f['url_gabinete'])
            elif g['base'] == 'preparacion' and propio:
                agregar('info', 'pencil', 'Línea base en preparación', _nombre(f), g['url_base'])
            b = g.get('borrador')
            if b and (b.user_id == user.pk or coordina):
                agregar('info', 'pencil', f'Reporte {b.numero} en borrador', _nombre(f),
                        reverse('reg_gabinete_base:detalle', args=[b.pk]))
    if campo:
        tipo[0] = 'campo'
        for f in tabla:
            c = f['campo']
            if not c:
                continue
            if c['abiertas'] and not c['vencidas'] and not c['criticas']:
                agregar('info', 'eye', f"{_plural(c['abiertas'], 'observación abierta', 'observaciones abiertas')} por seguir",
                        _nombre(f), reverse('reg_construccion_base:hallazgos'))
            if c['borradores'] and c['ultima'] and not c['ultima']['emitida']:
                agregar('info', 'pencil', 'Visita en borrador', _nombre(f), c['ultima']['url'])
    por_titulo, recortados = {}, []
    for a in avisos:
        por_titulo[a['titulo']] = por_titulo.get(a['titulo'], 0) + 1
        if por_titulo[a['titulo']] <= POR_LISTA:
            recortados.append(a)
    if puede_ejecutivo and gabinete and any(f['gabinete'] and f['gabinete'].get('ultimo') for f in tabla):
        recortados.append({'tipo': 'gabinete', 'tono': 'ejecutivo', 'icono': 'file-text', 'titulo': 'Reporte ejecutivo',
                           'detalle': 'Genera el PDF o el PowerPoint del proyecto', 'url': reverse('reg_ejecutivo:lista')})
    return recortados


# ── Cartera: lo de todos los proyectos a la vez ─────────────────────────────────────────────────────────────────────

MAX_BARRAS = 10          # proyectos en cada gráfico (los peores primero)
MAX_ATENCION = 10
MAX_PROXIMOS = 8
DIAS_HITOS = 30          # hitos que vencen dentro de este plazo
DIAS_FIN = 60            # proyectos que terminan dentro de este plazo
ESCALA_SPI = 1.5         # el eje del SPI llega a 1,5; la marca del 1,0 queda a 2/3
GRAVEDAD = {'vacio': 2, 'parcial': 1, 'ok': 0}
NOMBRE_SITUACION = {'ok': 'En plazo', 'parcial': 'Con atraso', 'vacio': 'Crítico'}


def _x(valor):
    """Número para un atributo SVG (sin coma decimal: va con punto, no se localiza)."""
    return f'{float(valor):.1f}'


def _proyectos_medidos(tabla):
    """Por proyecto, lo medido en el último reporte emitido de cada uno de sus servicios (como en el Reporte ejecutivo:
    SPI = ΣEV / ΣPV, avance ponderado por presupuesto, la peor situación). Con monedas distintas, el promedio simple."""
    grupos = {}
    for f in tabla:
        g = f['gabinete']
        if g and g.get('med'):
            grupos.setdefault(f['proyecto'].pk, {'proyecto': f['proyecto'], 'meds': [], 'estados': []})
            grupos[f['proyecto'].pk]['meds'].append(g['med'])
            grupos[f['proyecto'].pk]['estados'].append(g['estado'][0])
    salida = []
    for d in grupos.values():
        inds = [m['ind'] for m in d['meds']]
        mixto = len({m['moneda'] for m in d['meds']}) > 1
        if mixto:
            spis = [i['spi'] for i in inds if i['spi'] is not None]
            spi = sum(spis) / len(spis) if spis else None
            real = sum(i['pct_real'] for i in inds) / len(inds)
            prog = sum(i['pct_programado'] for i in inds) / len(inds)
        else:
            ev, pv, bac = (sum(i[k] for i in inds) for k in ('ev', 'pv', 'bac'))
            spi = ev / pv if pv else None
            real, prog = (ev / bac * 100, pv / bac * 100) if bac else (0, 0)
        situacion = max(d['estados'], key=lambda e: GRAVEDAD[e])
        salida.append({'proyecto': d['proyecto'], 'spi': float(spi) if spi is not None else None,
                       'real': float(real), 'prog': float(prog), 'situacion': situacion, 'servicios': len(inds)})
    return salida


def cartera(tabla):
    """Gráficos de la cartera: reparto de situaciones (por servicio) y, por proyecto, SPI y avance programado contra real.
    Los gráficos son SVG con los números ya listos (la página no permite estilos en línea)."""
    gab = [f for f in tabla if f['gabinete']]
    cuenta = {'ok': 0, 'parcial': 0, 'vacio': 0, 'sin': 0}
    for f in gab:
        e = f['gabinete'].get('estado')
        cuenta[e[0] if e else 'sin'] += 1
    total = sum(cuenta.values()) or 1
    x, tramos = 0.0, []
    for clave, texto in (('ok', 'En plazo'), ('parcial', 'Con atraso'), ('vacio', 'Crítico'), ('sin', 'Sin reporte emitido')):
        if cuenta[clave]:
            ancho = cuenta[clave] / total * 100
            tramos.append({'clave': clave, 'texto': texto, 'n': cuenta[clave], 'x': _x(x), 'ancho': _x(ancho)})
            x += ancho
    medidos = _proyectos_medidos(tabla)
    # Los peores primero: situación, luego SPI más bajo (sin dato al final).
    medidos.sort(key=lambda p: (-GRAVEDAD[p['situacion']], p['spi'] if p['spi'] is not None else 99, p['proyecto'].nombre))
    barras = []
    for p in medidos[:MAX_BARRAS]:
        spi = p['spi']
        barras.append({
            'proyecto': p['proyecto'], 'situacion': p['situacion'], 'spi': spi, 'servicios': p['servicios'],
            'w_spi': _x(min(spi, ESCALA_SPI) / ESCALA_SPI * 100) if spi is not None else '0.0',
            'prog': p['prog'], 'real': p['real'], 'w_prog': _x(min(p['prog'], 100)), 'w_real': _x(min(p['real'], 100)),
            'marca': _x(100 / ESCALA_SPI)})
    return {'tramos': tramos, 'total': len(gab), 'barras': barras, 'mas': max(len(medidos) - MAX_BARRAS, 0),
            'hay': bool(gab), 'con_barras': bool(barras)}


def requieren_atencion(tabla, hoy, coordina):
    """Lo que hay que mirar primero en toda la cartera, de lo más grave a lo menos: [{tono, icono, titulo, detalle, url}].
    Gestión por excepción: un servicio en plazo y al día no aparece."""
    items, con_aviso = [], set()

    def agregar(gravedad, tono, icono, titulo, detalle, url):
        con_aviso.add(actual[0])
        items.append((gravedad, len(items), {'tono': tono, 'icono': icono, 'titulo': titulo, 'detalle': detalle, 'url': url,
                                             'tipo': tipo_actual[0]}))

    actual, tipo_actual = [None], ['gabinete']
    for f in tabla:
        actual[0] = f['servicio'].pk
        g, c, nombre = f['gabinete'], f['campo'], _nombre(f)
        tipo_actual[0] = 'gabinete'
        if g:
            estado, med = g.get('estado'), g.get('med')
            if estado and estado[0] == 'vacio':
                spi = med['ind']['spi'] if med else None
                agregar(0, 'error', 'alert-triangle', 'Situación crítica' + (f' · SPI {spi:.2f}'.replace('.', ',') if spi is not None else ''),
                        nombre, g['url'])
            if med and med['ind']['pct_real'] < 100 and med['ind']['fecha_fin'] < hoy:
                dias = (hoy - med['ind']['fecha_fin']).days
                agregar(1, 'error', 'clock', f'Plazo contractual vencido hace {_plural(dias, "día", "días")}', nombre, g['url'])
            if med:
                atrasados = [h for h in med['hitos'] if not h['cumplido_el'] and h['fecha'] and h['fecha'] < hoy]
                if atrasados:
                    agregar(2, 'error', 'flag', f'{_plural(len(atrasados), "hito atrasado", "hitos atrasados")}', nombre, g['url'])
            if estado and estado[0] == 'parcial':
                agregar(4, 'warning', 'alert-triangle', 'Con atraso', nombre, g['url'])
            if g.get('pendiente') and not g.get('borrador'):
                agregar(5, 'warning', 'clock', 'Sin reporte de esta semana', nombre, f['url_gabinete'])
            act = g.get('actualizacion')
            if act and act.estado == 'enviada' and coordina:
                agregar(6, 'warning', 'lock', 'Línea base por aprobar', nombre, g['url_base'])
        tipo_actual[0] = 'ambos' if c and g else 'campo' if c else 'gabinete'
        if (c or g) and f['servicio'].fecha_inicio is None:   # sin orden de proceder no se puede crear el primer reporte
            agregar(4, 'warning', 'calendar-off', 'Falta la fecha de inicio (orden de proceder)', nombre,
                    f['url_campo'] if c else f['url_gabinete'])
        tipo_actual[0] = 'campo'
        if c:
            if c['vencidas']:
                agregar(3, 'error', 'eye', _plural(c['vencidas'], 'observación vencida', 'observaciones vencidas'), nombre,
                        reverse('reg_construccion_base:hallazgos'))
            elif c['criticas']:
                agregar(5, 'warning', 'eye', _plural(c['criticas'], 'observación crítica abierta', 'observaciones críticas abiertas'),
                        nombre, reverse('reg_construccion_base:hallazgos'))
    items.sort(key=lambda t: (t[0], t[1]))
    lista = [t[2] for t in items]
    return {'lista': lista[:MAX_ATENCION], 'mas': max(len(lista) - MAX_ATENCION, 0), 'servicios': con_aviso, 'todos': lista}


def lo_que_viene(tabla, hoy):
    """Hitos que vencen en los próximos 30 días (y los atrasados sin cumplir) y los servicios que terminan pronto o ya se
    pasaron de su fin contractual, de todos los proyectos."""
    hitos, plazos = [], []
    limite = hoy + timedelta(days=DIAS_HITOS)
    for f in tabla:
        g = f['gabinete']
        if not g or not g.get('med'):
            continue
        med, ind = g['med'], g['med']['ind']
        for h in med['hitos']:
            fecha = h['fecha']
            if h['cumplido_el'] or not fecha or fecha > limite:
                continue
            hitos.append({'nombre': h['nombre'], 'fecha': fecha, 'dias': (fecha - hoy).days, 'atrasado': fecha < hoy,
                          'avance': h['avance'], 'donde': _nombre(f), 'url': g['url']})
        if ind['pct_real'] < 100:
            dias = (ind['fecha_fin'] - hoy).days
            proyectado = ind['atraso_proyectado'] if (ind['atraso_proyectado'] or 0) > 0 else None
            if dias <= DIAS_FIN or proyectado:
                plazos.append({'donde': _nombre(f), 'fin': ind['fecha_fin'], 'dias': dias, 'vencido': dias < 0,
                               'proyectado': proyectado, 'real': ind['pct_real'], 'url': g['url']})
    hitos.sort(key=lambda h: h['fecha'])
    plazos.sort(key=lambda p: p['dias'])
    return {'hitos': hitos[:MAX_PROXIMOS], 'mas_hitos': max(len(hitos) - MAX_PROXIMOS, 0),
            'plazos': plazos[:MAX_PROXIMOS], 'mas_plazos': max(len(plazos) - MAX_PROXIMOS, 0),
            'dias_hitos': DIAS_HITOS, 'dias_fin': DIAS_FIN}


# ── Tabla: filtros y agrupación por proyecto ────────────────────────────────────────────────────────────────────────

def filtros_de(get):
    """Filtros de la tabla leídos de la URL: {q, ver}."""
    return {k: (get.get(k) or '').strip() for k in ('q', 'ver')}


def filtrar(tabla, filtros, con_aviso):
    """Las filas que cumplen los filtros (solo cambian la tabla: los gráficos y los avisos son de toda la cartera)."""
    q = filtros['q'].lower()
    salida = []
    for f in tabla:
        p = f['proyecto']
        if q and q not in f'{p.nombre} {p.codigo or ""} {f["servicio"].nombre}'.lower():
            continue
        if filtros['ver'] == 'atencion' and f['servicio'].pk not in con_aviso:
            continue
        salida.append(f)
    return salida


def orden_guardado(user, empresa):
    from .models import OrdenResumen
    o = OrdenResumen.objects.filter(usuario=user, empresa=empresa).first()
    return list(o.proyectos) if o else []


def guardar_orden(user, empresa, ids):
    """Guarda el orden de los proyectos que la persona ve. Los que no ve (filtrados) conservan su lugar relativo."""
    from .models import OrdenResumen
    o, _ = OrdenResumen.objects.get_or_create(usuario=user, empresa=empresa)
    viejo = list(o.proyectos) + [i for i in ids if i not in o.proyectos]
    pedidos = set(ids)
    huecos = [k for k, i in enumerate(viejo) if i in pedidos]
    for k, i in zip(huecos, ids):
        viejo[k] = i
    o.proyectos = viejo
    o.save(update_fields=['proyectos'])


def ordenar_por_proyecto(lista, user, empresa, proyecto_de):
    """Pone `lista` en el orden propio de la persona, por proyecto (los servicios de un proyecto quedan juntos). Lo que no
    tiene orden guardado va después, como venía."""
    lugar = {pk: n for n, pk in enumerate(orden_guardado(user, empresa))}
    primera = {}
    for i, x in enumerate(lista):
        primera.setdefault(proyecto_de(x), i)
    return sorted(lista, key=lambda x: (lugar.get(proyecto_de(x), len(lugar)), primera[proyecto_de(x)]))


def agrupar(filas, orden=()):
    """Agrupa por proyecto conservando el orden: [{proyecto, agrupado, filas}]. Todos van agrupados (un encabezado con el
    proyecto y debajo una fila por servicio, aunque tenga uno solo) para que la tabla tenga un solo formato."""
    grupos = {}
    for f in filas:
        g = grupos.setdefault(f['proyecto'].pk, {'proyecto': f['proyecto'], 'agrupado': True, 'filas': [],
                                                 'estado': f['estado'], 'fase': f['fase']})
        g['filas'].append(f)
    lugar = {pk: n for n, pk in enumerate(orden)}
    return sorted(grupos.values(), key=lambda g: lugar.get(g['proyecto'].pk, len(lugar)))   # estable: el resto, como venía


# ── Actividad por semana (para los paneles de Campo y de Gabinete) ──────────────────────────────────────────────────

SEMANAS = 8


def barras_semanales(fechas, hoy, n=SEMANAS):
    """Cuántos hubo por semana en las últimas `n` (la actual incluida), listo para un SVG de 100 × 32: [{n, x, y, w, h,
    etiqueta}] con los números ya formateados. Devuelve también el total, el máximo y el rango."""
    lunes = hoy - timedelta(days=hoy.weekday())
    inicios = [lunes - timedelta(weeks=n - 1 - i) for i in range(n)]
    cuenta = [0] * n
    for f in fechas:
        i = (f - inicios[0]).days // 7
        if 0 <= i < n:
            cuenta[i] += 1
    mayor = max(cuenta) or 1
    ancho = 100 / n
    barras = []
    for i, c in enumerate(cuenta):
        alto = max(c / mayor * 26, 0.8) if c else 0.8
        barras.append({'n': c, 'x': _x(i * ancho + ancho * 0.15), 'w': _x(ancho * 0.7), 'h': _x(alto), 'y': _x(30 - alto),
                       'etiqueta': f'Semana del {inicios[i]:%d/%m}'})
    return {'barras': barras, 'total': sum(cuenta), 'mayor': max(cuenta), 'desde': inicios[0], 'hasta': lunes, 'semanas': n}
