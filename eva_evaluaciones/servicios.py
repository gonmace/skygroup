"""Lógica de las evaluaciones: quién se evalúa, asignaciones, respuestas, estadísticas del evaluado y resultados."""
from collections import Counter, defaultdict
from statistics import mean

from django.db import transaction
from django.utils import timezone

from jor_empleados.models import Perfil
from jor_reportes import periodo as per

from . import cuestionario as cu
from .models import ESCALA, NA, Asignacion, Criterio, Evaluado, Evaluador, Respuesta, Ronda

UMBRAL_REPRESENTATIVO = 3        # evaluadores con calificación por persona
DIFERENCIA_GENERAL = 1           # puntos entre la calificación general y el promedio de competencias
MAX_TEXTO = 3000


def periodo_de(ronda):
    return per.Periodo('range', ronda.desde, ronda.hasta, f'{ronda.desde:%d/%m/%Y} — {ronda.hasta:%d/%m/%Y}')


# ── Quién se evalúa ──────────────────────────────────────────────────────────────────────────────
def perfiles_evaluables(empresa):
    """El personal activo de Asistencia, el mismo de Asistencia → Jornadas → Equipo (`jor_diario.views.equipo`):
    membresía y usuario activos, con Rol Ejecutor en Asistencia y que participan en el módulo. Hayan iniciado jornada o no."""
    from cuentas.participacion import ids_con_rol
    from cuentas.roles import RolBase
    ids = ids_con_rol(empresa, 'jor', [RolBase.MIEMBRO], participantes=True, activa=True)
    Perfil.asegurar_de(empresa)                       # quien nunca fichó puede no tener perfil todavía
    return Perfil.objects.filter(membresia_id__in=ids, membresia__user__is_active=True)


@transaction.atomic
def sincronizar(ronda):
    """Suma a la ronda al personal activo de Asistencia (los excluidos a mano siguen fuera) y da a cada evaluador
    «a todos» los evaluados que le falten. Devuelve cuántos evaluados nuevos hubo."""
    ya = set(ronda.evaluados.values_list('perfil_id', flat=True))
    nuevos = [Evaluado(ronda=ronda, perfil=p) for p in perfiles_evaluables(ronda.empresa) if p.pk not in ya]
    Evaluado.objects.bulk_create(nuevos)
    for evaluador in ronda.evaluadores.filter(evalua_a_todos=True):
        asignar_todos(evaluador)
    return len(nuevos)


def asignar_todos(evaluador):
    ya = set(evaluador.asignaciones.values_list('evaluado_id', flat=True))
    Asignacion.objects.bulk_create([Asignacion(evaluador=evaluador, evaluado=e)
                                    for e in evaluador.ronda.evaluados.filter(excluido=False) if e.pk not in ya])


@transaction.atomic
def fijar_asignaciones(evaluador, evaluado_ids):
    """El evaluador evalúa solo a `evaluado_ids`. Las asignaciones quitadas que ya tienen respuestas se conservan."""
    ids = set(evaluador.ronda.evaluados.filter(pk__in=evaluado_ids, excluido=False).values_list('pk', flat=True))
    todos = set(evaluador.ronda.evaluados.filter(excluido=False).values_list('pk', flat=True))
    evaluador.evalua_a_todos = ids == todos
    evaluador.save(update_fields=['evalua_a_todos'])
    (evaluador.asignaciones.exclude(evaluado_id__in=ids).filter(completada_en__isnull=True, respuestas__isnull=True)
     .delete())
    ya = set(evaluador.asignaciones.values_list('evaluado_id', flat=True))
    Asignacion.objects.bulk_create([Asignacion(evaluador=evaluador, evaluado_id=i) for i in ids - ya])


def asignaciones_visibles(evaluador):
    """Lo que el evaluador ve en su enlace: sus asignaciones de evaluados no excluidos."""
    return (evaluador.asignaciones.filter(evaluado__excluido=False)
            .select_related('evaluado__perfil__membresia__user', 'evaluado__perfil__membresia__rol'))


def criterios_para(ronda, evaluado):
    return [c for c in ronda.criterios.all() if c.aplica(evaluado.cargo)]


# ── Respuestas ───────────────────────────────────────────────────────────────────────────────────
def valores_actuales(asignacion):
    """{codigo: valor} como lo espera el formulario: «1»…«5», «na», la opción o el texto."""
    valores = {'frecuencia': asignacion.frecuencia}
    for r in asignacion.respuestas.select_related('criterio'):
        if r.criterio.tipo == Criterio.Tipo.ESCALA:
            valores[r.criterio.codigo] = str(r.valor_num) if r.valor_num is not None else 'na'
        else:
            valores[r.criterio.codigo] = r.valor_texto
    return valores


def leer_formulario(post, criterios):
    valores = {'frecuencia': (post.get('frecuencia') or '').strip()}
    for c in criterios:
        valores[c.codigo] = (post.get(f'c_{c.codigo}') or '').strip()
    return valores


def validar(valores, criterios):
    """Devuelve {campo: error}. Con «No tengo trato» no se exige nada más."""
    errores = {}
    if valores['frecuencia'] not in Asignacion.Frecuencia.values:
        errores['frecuencia'] = 'Indique con qué frecuencia trata con esta persona.'
        return errores
    if valores['frecuencia'] == Asignacion.Frecuencia.SIN_TRATO:
        return errores
    for c in criterios:
        v = valores.get(c.codigo, '')
        if not v:
            if c.requerido:
                errores[c.codigo] = 'Elija una opción.' if c.tipo != Criterio.Tipo.TEXTO else 'Este campo es obligatorio.'
            continue
        if c.tipo == Criterio.Tipo.ESCALA:
            if not (v in ('1', '2', '3', '4', '5') or (v == 'na' and c.admite_na)):
                errores[c.codigo] = 'Valor no válido.'
        elif c.tipo == Criterio.Tipo.OPCION:
            if v not in c.opciones:
                errores[c.codigo] = 'Opción no válida.'
        elif len(v) > MAX_TEXTO:
            errores[c.codigo] = f'Máximo {MAX_TEXTO} caracteres.'
    return errores


@transaction.atomic
def guardar(asignacion, valores, criterios):
    """Guarda respuestas ya validadas y marca la asignación como completada."""
    asignacion.frecuencia = valores['frecuencia']
    asignacion.completada_en = asignacion.completada_en or timezone.now()
    asignacion.save(update_fields=['frecuencia', 'completada_en', 'actualizada_en'])
    if asignacion.sin_trato:
        asignacion.respuestas.all().delete()
        return
    for c in criterios:
        v = valores.get(c.codigo, '')
        if not v:
            Respuesta.objects.filter(asignacion=asignacion, criterio=c).delete()
            continue
        if c.tipo == Criterio.Tipo.ESCALA:
            datos = {'valor_num': None, 'valor_texto': NA} if v == 'na' else {'valor_num': int(v), 'valor_texto': ''}
        else:
            datos = {'valor_num': None, 'valor_texto': v}
        Respuesta.objects.update_or_create(asignacion=asignacion, criterio=c, defaults=datos)
    # Criterios que ya no aplican (p. ej. cambió el cargo): fuera.
    asignacion.respuestas.exclude(criterio__in=criterios).delete()


def registrar_acceso(evaluador):
    Evaluador.objects.filter(pk=evaluador.pk).update(ultimo_acceso=timezone.now(), accesos=evaluador.accesos + 1)


# ── Estadísticas del evaluado (las que ve el evaluador) ──────────────────────────────────────────
def estadisticas_persona(ronda, evaluado):
    """Actividad y asistencia de la persona en el período de la ronda, con la referencia de su cargo. Reutiliza los
    cálculos y gráficos de Asistencia → Estadísticas (`jor_reportes`)."""
    from jor_reportes import servicios as jr
    from jor_reportes.views import _barras, _donut, _etiquetas_segmentadas

    periodo = periodo_de(ronda)
    mid = evaluado.perfil.membresia_id
    datos = jr.estadisticas(ronda.empresa, periodo, membresia_id=mid, granularidad='auto')
    por_codigo = {c['codigo']: c for c in datos['categorias']}
    yo = next((p for p in datos['personas'] if p['id'] == mid), None)
    grupo = next((r for r in datos['roles'] if yo and r['rol_id'] == yo['rol_id']), None)
    asis = next(iter(jr.asistencia(ronda.empresa, periodo, mid)), None)
    horas = _barras([{'label': r['nombre'], 'count': r['minutos'], 'texto': f"{r['horas_enteras']} h · {r['jornadas']} j."}
                     for r in datos['horas_proyecto'] if not r['sin_proyecto']][:8])
    return {
        'periodo': periodo,
        'total': datos['total'], 'reportes': datos['reportes'], 'promedio_por_reporte': datos['promedio_por_reporte'],
        'dias_con_datos': datos['dias_con_datos'],
        'grupo': grupo, 'dif_grupo': round(yo['total'] - grupo['promedio'], 1) if yo and grupo else None,
        'donut': _donut(datos['categorias'], datos['total'] or 1),
        'proyectos': _etiquetas_segmentadas(datos['proyectos'][:8], por_codigo),
        'horas_proyecto': horas,
        'asistencia': asis,
    }


# ── Resultados ───────────────────────────────────────────────────────────────────────────────────
def _prom(valores):
    return round(mean(valores), 2) if valores else None


def nivel(promedio):
    """Semáforo del promedio de competencias (escala: 3 = cumple lo esperado)."""
    if promedio is None:
        return {'clave': 'sin', 'texto': 'Sin datos', 'clase': 'badge-ghost'}
    if promedio >= 4:
        return {'clave': 'destacado', 'texto': 'Destacado', 'clase': 'badge-success'}
    if promedio >= 3:
        return {'clave': 'cumple', 'texto': 'Cumple', 'clase': 'badge-info'}
    return {'clave': 'bajo', 'texto': 'Bajo lo esperado', 'clase': 'badge-warning'}


def celda(prom):
    """Color de estado de una celda del mapa de competencias."""
    if prom is None:
        return ''
    if prom >= 4:
        return 'bg-success/25'
    if prom >= 3:
        return 'bg-info/15'
    if prom >= 2:
        return 'bg-warning/30'
    return 'bg-error/25'


def _ancho(prom):
    return f'{prom / 5 * 100:.1f}' if prom is not None else ''


def resultados(ronda):
    criterios = list(ronda.criterios.all())
    escala = [c for c in criterios if c.tipo == Criterio.Tipo.ESCALA and c.codigo != cu.GENERAL]
    comunes = [c for c in escala if c.bloque == Criterio.Bloque.COMUN]
    del_cargo = [c for c in escala if c.bloque == Criterio.Bloque.CARGO]
    por_codigo = {c.codigo: c for c in criterios}

    evaluados = list(ronda.evaluados.filter(excluido=False)
                     .select_related('perfil__membresia__user', 'perfil__membresia__rol'))
    asignaciones = list(Asignacion.objects.filter(evaluado__ronda=ronda, evaluado__excluido=False,
                                                  evaluador__activo=True))
    calificadas = {a.pk: a for a in asignaciones if a.calificada}
    valores = defaultdict(lambda: defaultdict(list))   # evaluado → código → [valor]
    for r in Respuesta.objects.filter(asignacion_id__in=list(calificadas)).select_related('criterio'):
        a = calificadas[r.asignacion_id]
        valores[a.evaluado_id][r.criterio.codigo].append(r.valor_num if r.criterio.tipo == Criterio.Tipo.ESCALA
                                                         else r.valor_texto)
    por_evaluado = defaultdict(list)
    for a in asignaciones:
        por_evaluado[a.evaluado_id].append(a)

    filas = []
    for e in evaluados:
        v = valores[e.pk]
        propias = por_evaluado[e.pk]
        n = sum(1 for a in propias if a.calificada)

        def prom_de(c):
            nums = [x for x in v.get(c.codigo, []) if x is not None]
            return {'codigo': c.codigo, 'texto': c.texto, 'prom': _prom(nums), 'n': len(nums),
                    'na': sum(1 for x in v.get(c.codigo, []) if x is None)}

        comp = [prom_de(c) for c in comunes]
        cargo = [prom_de(c) for c in del_cargo if c.aplica(e.cargo)]
        prom_comun = _prom([c['prom'] for c in comp if c['prom'] is not None])
        prom_cargo = _prom([c['prom'] for c in cargo if c['prom'] is not None])
        generales = [x for x in v.get(cu.GENERAL, []) if x is not None]
        general = _prom(generales)
        continuidad = Counter(v.get(cu.CONTINUIDAD_COD, []))
        coinciden = Counter(v.get(cu.COINCIDEN_COD, []))
        filas.append({
            'evaluado': e, 'id': e.pk, 'nombre': e.nombre, 'cargo': e.cargo, 'cargo_completo': e.cargo_completo,
            'asignados': len(propias), 'respondidas': sum(1 for a in propias if a.completada),
            'sin_trato': sum(1 for a in propias if a.completada and a.sin_trato), 'n': n,
            'representativo': n >= UMBRAL_REPRESENTATIVO,
            'competencias': comp, 'del_cargo': cargo, 'prom_comun': prom_comun, 'prom_cargo': prom_cargo,
            'general': general, 'n_general': len(generales),
            'difiere': general is not None and prom_comun is not None and abs(general - prom_comun) > DIFERENCIA_GENERAL,
            'continuidad': [{'opcion': o, 'n': continuidad.get(o, 0)} for o in cu.CONTINUIDAD],
            'continuidad_no': continuidad.get('No', 0), 'continuidad_reservas': continuidad.get('Sí, con reservas', 0),
            'coinciden': [{'opcion': o, 'n': coinciden.get(o, 0)} for o in cu.COINCIDEN],
            'n_coinciden': sum(coinciden.values()),
            'fortalezas': [t for t in v.get(cu.FORTALEZAS, []) if t],
            'mejoras': [t for t in v.get(cu.MEJORAS, []) if t],
            'justificaciones': [t for t in v.get(cu.JUSTIFICACION, []) if t],
            'nivel': nivel(prom_comun),
        })
    for f in filas:
        f['alerta'] = bool(f['continuidad_no']) or (f['prom_comun'] is not None and f['prom_comun'] < 3)
    filas.sort(key=lambda f: (f['prom_comun'] is None, -(f['prom_comun'] or 0), f['nombre']))

    # Promedio del equipo por competencia (promedio de los promedios por persona) y por cargo.
    equipo = []
    for c in comunes:
        proms = [x['prom'] for f in filas for x in f['competencias'] if x['codigo'] == c.codigo and x['prom'] is not None]
        equipo.append({'codigo': c.codigo, 'texto': c.texto, 'prom': _prom(proms)})
    equipo_por_codigo = {x['codigo']: x['prom'] for x in equipo}
    for f in filas:
        for x in f['competencias']:
            x['equipo'] = equipo_por_codigo.get(x['codigo'])
            x['w_equipo'] = _ancho(x['equipo'])
        for x in f['competencias'] + f['del_cargo']:
            x['w'], x['clase'] = _ancho(x['prom']), celda(x['prom'])
    cargos = defaultdict(list)
    for f in filas:
        cargos[f['cargo']].append(f)
    por_cargo = []
    for nombre, fs in sorted(cargos.items()):
        propios = []
        for c in del_cargo:
            if c.aplica(nombre):
                proms = [x['prom'] for f in fs for x in f['del_cargo'] if x['codigo'] == c.codigo and x['prom'] is not None]
                propios.append({'texto': c.texto, 'prom': _prom(proms)})
        por_cargo.append({'cargo': nombre, 'personas': len(fs),
                          'prom_comun': _prom([f['prom_comun'] for f in fs if f['prom_comun'] is not None]),
                          'propios': propios})

    evaluadores = list(ronda.evaluadores.filter(activo=True))
    con_respuesta = {a.evaluador_id for a in asignaciones if a.completada}
    return {
        'ronda': ronda, 'filas': filas, 'comunes': comunes, 'equipo': equipo, 'por_cargo': por_cargo,
        'prom_equipo': _prom([f['prom_comun'] for f in filas if f['prom_comun'] is not None]),
        'participacion': {
            'evaluadores': len(evaluadores), 'respondieron': len(con_respuesta & {e.pk for e in evaluadores}),
            'asignaciones': len(asignaciones), 'completadas': sum(1 for a in asignaciones if a.completada),
            'calificadas': len(calificadas), 'evaluados': len(filas),
            'no_representativos': sum(1 for f in filas if not f['representativo']),
        },
        'destacados': [f for f in filas if f['nivel']['clave'] == 'destacado' and f['representativo']],
        'alertas': [f for f in filas if f['alerta']],
        'escala': [{'valor': v, 'texto': t} for v, t in ESCALA],
        'criterio': por_codigo,
    }


def resultados_anterior(ronda):
    """Promedio de competencias por persona en la ronda cerrada anterior de la empresa (para comparar), o None."""
    previa = (Ronda.objects.filter(empresa=ronda.empresa, estado=Ronda.Estado.CERRADA, hasta__lt=ronda.desde)
              .order_by('-hasta').first())
    if previa is None:
        return None
    res = resultados(previa)
    return {'ronda': previa, 'por_perfil': {f['evaluado'].perfil_id: f['prom_comun'] for f in res['filas']},
            'prom_equipo': res['prom_equipo']}
