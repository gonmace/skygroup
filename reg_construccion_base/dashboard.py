"""Panel de «Supervisión Campo» en el Resumen de Reportes: visitas de la semana, hallazgos por severidad, vencidos,
días promedio de cierre, últimas visitas y mapa. Respeta el alcance de la persona y se cachea unos minutos."""
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Count, Prefetch, Q
from django.urls import reverse
from django.utils import timezone

from cuentas.capacidades import membresia_activa, tiene_capacidad
from proyectos.eleccion_servicio import con_varios_servicios
from proyectos import estados
from proyectos.models import Proyecto, ProyectoUbicacion, ServicioProyecto
from reg_base import resumen
from reg_base.alcance import registros_visibles

from .models import Hallazgo, RegConstruccionBase

CACHE_TTL = 120   # segundos
Estado = Hallazgo.Estado


def _alcance(user, empresa):
    if user.is_superuser or tiene_capacidad(user, 'reg.alcance.todo', empresa):
        return 'todo'
    if tiene_capacidad(user, 'reg.alcance.contratista', empresa):
        m = membresia_activa(user, empresa)
        if m is not None and m.contratista_id:
            return f'c{m.contratista_id}'
    return f'u{user.pk}'


def _cached(prefijo, user, empresa, calcular):
    try:
        return cache.get_or_set(f'regcb:panel:{empresa.pk}:{prefijo}:{_alcance(user, empresa)}', calcular, CACHE_TTL)
    except Exception:
        return calcular()


def _visitas(user, empresa):
    """Visitas vigentes dentro del alcance."""
    return registros_visibles(user, empresa, RegConstruccionBase.objects.all()).filter(rev_vigente=True)


def _calcular(user, empresa):
    visitas = _visitas(user, empresa)
    hoy = timezone.localdate()
    semana = hoy - timedelta(days=hoy.weekday())   # lunes
    hallazgos = Hallazgo.objects.filter(empresa=empresa, is_deleted=False, visita__in=visitas)
    abiertos = hallazgos.exclude(estado=Estado.CERRADO)
    por_sev = {r['severidad']: r['n'] for r in abiertos.values('severidad').annotate(n=Count('pk'))}
    cerrados = list(hallazgos.filter(estado=Estado.CERRADO, cerrado_fecha__isnull=False)
                    .values_list('visita__fecha', 'cerrado_fecha'))
    dias = [(c - v).days for v, c in cerrados]
    return {
        'kpis': {
            'visitas_semana': visitas.filter(fecha__gte=semana).count(),
            'visitas_total': visitas.count(),
            'proyectos': visitas.exclude(proyecto__isnull=True).values('proyecto_id').distinct().count(),
            'abiertos': abiertos.count(),
            'criticos': por_sev.get(Hallazgo.Severidad.CRITICA, 0),
            'mayores': por_sev.get(Hallazgo.Severidad.MAYOR, 0),
            'menores': por_sev.get(Hallazgo.Severidad.MENOR, 0),
            'vencidos': abiertos.filter(plazo__lt=hoy).count(),
            'dias_cierre': round(sum(dias) / len(dias), 1) if dias else None,
            'borradores': visitas.filter(concluido=False).count(),
        },
    }


def _ultimas(user, empresa, limite=6):
    varios = con_varios_servicios(empresa)
    qs = (_visitas(user, empresa).select_related('proyecto', 'user', 'servicio')
          .annotate(n_abiertos=Count('hallazgos', filter=Q(hallazgos__is_deleted=False) & ~Q(hallazgos__estado='cerrado'),
                                     distinct=True))
          .order_by('-fecha', '-id')[:limite])
    return [{'url': reverse('reg_construccion_base:detalle', args=[v.pk]), 'proyecto': v.proyecto.nombre if v.proyecto else '—',
             'codigo': v.proyecto.codigo if v.proyecto else '',
             'servicio': v.servicio.nombre if v.servicio_id and v.proyecto_id in varios else '', 'numero': v.numero, 'fecha': v.fecha,
             'usuario': v.responsable_nombre, 'emitida': v.concluido, 'abiertos': v.n_abiertos} for v in qs]


def _criticos(user, empresa, limite=6):
    qs = (Hallazgo.objects.filter(empresa=empresa, is_deleted=False, visita__in=_visitas(user, empresa),
                                  severidad=Hallazgo.Severidad.CRITICA)
          .exclude(estado=Estado.CERRADO).select_related('proyecto').order_by('plazo', 'numero')[:limite])
    return [{'url': reverse('reg_construccion_base:hallazgo_detalle', args=[h.pk]), 'codigo': h.codigo,
             'proyecto': h.proyecto.nombre if h.proyecto else '—', 'descripcion': h.descripcion, 'plazo': h.plazo,
             'vencido': h.vencido} for h in qs]


def _ubicacion(proyecto):
    """Ubicación «Construcción», luego «Ingeniería», luego la primera."""
    ubicaciones = list(proyecto.ubicaciones.all())
    por_etiqueta = {u.etiqueta.lower(): u for u in ubicaciones}
    for clave in ('construcción', 'construccion', 'ingeniería', 'ingenieria'):
        if clave in por_etiqueta:
            return por_etiqueta[clave]
    return ubicaciones[0] if ubicaciones else None


def _puntos(user, empresa):
    visitas = _visitas(user, empresa).exclude(proyecto__isnull=True)
    ultima, con_visitas = {}, {}
    for v in visitas.order_by('fecha', 'id'):
        ultima[v.proyecto_id] = v   # la última por fecha
        con_visitas.setdefault(v.proyecto_id, set()).add(v.servicio_id)
    # El Estado es de cada servicio (`estado_efectivo`): los de cada proyecto que tienen visitas a la vista.
    servicios = {s.pk: s for s in ServicioProyecto.objects.filter(
        pk__in={sid for ids in con_visitas.values() for sid in ids if sid}).select_related('proyecto').order_by('orden', 'pk')}
    # Una visita sin servicio (anterior a los servicios) cuenta en el primero de su proyecto, como en la lista.
    primero = {}
    for s in (ServicioProyecto.objects.filter(proyecto_id__in=[pid for pid, ids in con_visitas.items() if None in ids])
              .select_related('proyecto').order_by('orden', 'pk')):
        primero.setdefault(s.proyecto_id, s)
    servicios.update({s.pk: s for s in primero.values()})
    abiertos = dict(Hallazgo.objects.filter(empresa=empresa, is_deleted=False, visita__in=visitas)
                    .exclude(estado=Estado.CERRADO).values_list('proyecto_id').annotate(n=Count('pk')))
    proyectos = (Proyecto.objects.filter(pk__in=ultima).select_related('tipo')
                 .prefetch_related(Prefetch('ubicaciones', queryset=ProyectoUbicacion.objects.order_by('pk'))))
    sin_tipo = empresa.termino_proyecto_singular
    puntos = []
    for p in proyectos:
        u = _ubicacion(p)
        if u is None:
            continue
        v = ultima[p.pk]
        detalle = [f'última visita {v.fecha:%d/%m/%Y}']
        if abiertos.get(p.pk):
            detalle.append(f'{abiertos[p.pk]} observaci{"ones" if abiertos[p.pk] != 1 else "ón"} abierta{"s" if abiertos[p.pk] != 1 else ""}')
        del_proyecto = [s for s in servicios.values() if s.proyecto_id == p.pk]
        # Color: el del servicio de la última visita.
        reciente = servicios.get(v.servicio_id) or primero.get(p.pk)
        clave = reciente.estado_efectivo if reciente else p.estado
        info = estados.info(empresa, clave)
        distintos = len({s.estado_efectivo for s in del_proyecto}) > 1
        estado_txt = (' · '.join(f'{s.nombre}: {estados.info(empresa, s.estado_efectivo)["nombre"]}' for s in del_proyecto)
                      if distintos else info['nombre'])
        puntos.append({
            'id': p.pk, 'lat': float(u.lat), 'lon': float(u.lon), 'nombre': p.nombre, 'codigo': p.codigo,
            'estado_txt': estado_txt, 'color': info['hex'], 'tipo': p.tipo.nombre if p.tipo_id else sin_tipo,
            'url': reverse('reg_construccion_base:detalle', args=[v.pk]), 'detalle': ' · '.join(detalle),
        })
    return puntos


def contexto_inicio(user, empresa):
    """Contexto del panel de «Supervisión Campo» en el Resumen de Reportes (ver `reg_base.views.inicio`)."""
    ctx = dict(_cached('kpis', user, empresa, lambda: _calcular(user, empresa)))
    hoy = timezone.localdate()
    desde = hoy - timedelta(days=hoy.weekday()) - timedelta(weeks=resumen.SEMANAS - 1)
    ctx['barras_cb'] = resumen.barras_semanales(_visitas(user, empresa).filter(fecha__gte=desde).values_list('fecha', flat=True), hoy)
    k = ctx['kpis']
    total = (k['criticos'] + k['mayores'] + k['menores']) or 1
    x, tramos = 0.0, []
    for clave, texto, n in (('criticas', 'críticas', k['criticos']), ('mayores', 'mayores', k['mayores']), ('menores', 'menores', k['menores'])):
        if n:
            ancho = n / total * 100
            tramos.append({'clave': clave, 'texto': texto, 'n': n, 'x': resumen._x(x), 'ancho': resumen._x(ancho)})
            x += ancho
    ctx['sev_tramos'] = tramos
    ctx['ultimas'] = _ultimas(user, empresa)
    ctx['criticos'] = _criticos(user, empresa)
    ctx['puntos_cb'] = _cached('mapa', user, empresa, lambda: _puntos(user, empresa))
    ctx['puntos'] = ctx['puntos_cb']
    acciones = [{'url': reverse('reg_construccion_base:lista'), 'texto': 'Reportes de Campo', 'icono': 'building', 'primaria': True},
                {'url': reverse('reg_construccion_base:hallazgos'), 'texto': 'Observaciones', 'icono': 'eye'}]
    ctx['acciones'] = acciones
    return ctx
