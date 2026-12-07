"""Reglas de la línea base, del avance acumulado y de los datos que se arrastran de un informe a otro."""
from collections import defaultdict
from datetime import date, timedelta

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from reg_actividades.models import DatoPaso

from . import calculo
from .models import LineaBase, OrdenCambio, ProyectoGabinete, RegGabineteBase

SLUG_AVANCE = 'avance_items_widget'


# ── Línea base ──────────────────────────────────────────────────────────────────

def foto_base(pg):
    """La línea base de trabajo como datos planos (lo que se congela en `LineaBase.datos`)."""
    items = [{'id': i.pk, 'agrupador': i.agrupador, 'codigo': i.codigo, 'descripcion': i.descripcion,
              'unidad': i.unidad, 'cantidad': str(i.cantidad), 'precio_unitario': str(i.precio_unitario),
              'inicio': i.inicio.isoformat() if i.inicio else None, 'fin': i.fin.isoformat() if i.fin else None}
             for i in pg.items.all()]
    hitos = [{'nombre': h.nombre, 'items': [i.pk for i in h.items.all()]}
             for h in pg.hitos.prefetch_related('items')]
    return {'presupuesto': str(pg.presupuesto), 'fecha_inicio': pg.fecha_inicio.isoformat(),
            'plazo_dias': pg.plazo_dias, 'moneda': pg.moneda, 'items': items, 'hitos': hitos}


def errores_para_confirmar(pg, revision=False):
    """Lo que impide congelar la línea base (lista vacía = se puede confirmar)."""
    items = list(pg.items.all())
    if not items:
        return ['Carga al menos un ítem del contrato.']
    errores = []
    sin_valores = [i for i in items if not revision and (i.cantidad <= 0 or i.precio_unitario <= 0)]
    sin_fechas = [i for i in items if not (i.inicio and i.fin)]
    fuera = [i for i in items if i.inicio and i.fin and (i.inicio < pg.fecha_inicio or i.fin > pg.fecha_fin)]
    for lista, texto in ((sin_valores, 'sin cantidad o precio unitario'), (sin_fechas, 'sin inicio y fin programados'),
                         (fuera, f'con fechas fuera del plazo ({pg.fecha_inicio:%d/%m/%Y} a {pg.fecha_fin:%d/%m/%Y})')):
        if lista:
            nombres = ', '.join(i.codigo or i.descripcion[:30] for i in lista[:5])
            errores.append(f'{len(lista)} ítem(s) {texto}: {nombres}{"…" if len(lista) > 5 else ""}.')
    return errores


def total_items(pg):
    return sum((i.monto for i in pg.items.all()), calculo.CERO)


@transaction.atomic
def confirmar_base(pg, user, motivo='', vigente_desde=None):
    """Congela una versión de la línea base. La primera habilita el proyecto."""
    pg = ProyectoGabinete.objects.select_for_update().get(pk=pg.pk)
    revision = pg.habilitado
    errores = errores_para_confirmar(pg, revision)
    if errores:
        raise ValidationError(errores)
    ultima = pg.versiones.order_by('-version').first()
    if revision:
        motivo = (motivo or '').strip()
        if not motivo:
            raise ValidationError('Escribe el motivo de la nueva versión.')
        if vigente_desde is None or vigente_desde <= ultima.vigente_desde:
            raise ValidationError(f'La nueva versión debe regir después del {ultima.vigente_desde:%d/%m/%Y}.')
    version = LineaBase.objects.create(
        base=pg, version=ultima.version + 1 if ultima else 0,
        vigente_desde=vigente_desde if revision else pg.fecha_inicio,
        motivo=motivo or 'Línea base inicial', datos=foto_base(pg), creado_por=user)
    if revision:
        pg.cambios.filter(estado=OrdenCambio.Estado.APROBADA, linea_base__isnull=True).update(linea_base=version)
    else:
        pg.habilitado_en, pg.habilitado_por = timezone.now(), user
        pg.save(update_fields=['habilitado_en', 'habilitado_por'])
    return version


def cambios_por_aplicar(pg):
    """Cambios aprobados que la línea base todavía no recoge."""
    return pg.cambios.filter(estado=OrdenCambio.Estado.APROBADA, linea_base__isnull=True)


def base_editable(pg):
    """La planilla se edita mientras se habilita, o para revisar la línea base por un cambio aprobado."""
    return not pg.habilitado or cambios_por_aplicar(pg).exists()


def ids_congelados(pg):
    """Ítems que ya figuran en alguna versión: no se pueden borrar (los informes guardan su avance por id)."""
    return {i['id'] for v in pg.versiones.all() for i in v.datos['items']}


def version_al(pg, corte):
    """Versión de la línea base vigente en `corte` (la inicial si el corte es anterior)."""
    versiones = list(pg.versiones.all())
    if not versiones:
        return None
    validas = [v for v in versiones if v.vigente_desde <= corte]
    return validas[-1] if validas else versiones[0]


def proyecto_habilitado(registro):
    """La línea base (servicio habilitado) que mide el informe, o None."""
    if not registro.servicio_id:
        return None
    return ProyectoGabinete.objects.filter(servicio_id=registro.servicio_id, empresa_id=registro.empresa_id,
                                           habilitado_en__isnull=False).first()


def de_campo(registro, campo='servicio_id'):
    """Filtro de lo de Supervisión Campo que respalda el informe: las visitas de su servicio y las que no indican
    servicio (anteriores a los servicios, o de un proyecto con uno solo)."""
    return Q(**{campo: registro.servicio_id}) | Q(**{campo.replace('_id', '__isnull'): True})


# ── Informes ────────────────────────────────────────────────────────────────────

def informes_anteriores(registro):
    """Revisión vigente de cada informe anterior del servicio, en orden."""
    if not registro.servicio_id:
        return []
    return list(RegGabineteBase.objects.filter(
        empresa_id=registro.empresa_id, servicio_id=registro.servicio_id, is_deleted=False, rev_vigente=True,
        numero__lt=registro.numero).order_by('numero'))


def datos_de_widget(registros, slug):
    """{id del informe: datos del widget `slug`}, esté en el paso que esté (la empresa puede reordenar los pasos)."""
    ct = ContentType.objects.get_for_model(RegGabineteBase)
    salida = {}
    for dato in DatoPaso.objects.filter(content_type=ct, object_id__in=[r.pk for r in registros]):
        bloque = (dato.datos or {}).get(slug)
        if bloque:
            salida[dato.object_id] = bloque
    return salida


def cantidades(bloque):
    """{id del ítem: cantidad} de los datos del widget de avance."""
    return {int(k): calculo.d(v) for k, v in ((bloque or {}).get('items') or {}).items()}


def historia_avance(registro):
    """(historia, anterior, semana): `historia` es [(fecha de corte, {id: acumulado})] de los informes anteriores y el
    actual; `anterior`, lo acumulado antes de este informe; `semana`, lo ejecutado en este."""
    informes = informes_anteriores(registro) + [registro]
    datos = datos_de_widget(informes, SLUG_AVANCE)
    acumulado, historia, anterior, semana = defaultdict(lambda: calculo.CERO), [], {}, {}
    for r in informes:
        if r.pk == registro.pk:
            anterior = dict(acumulado)
            semana = cantidades(datos.get(r.pk))
        for k, v in cantidades(datos.get(r.pk)).items():
            acumulado[k] += v
        historia.append((r.fecha, dict(acumulado)))
    return historia, anterior, semana


def medicion(registro):
    """Todo lo que se mide en un informe: indicadores, hitos y curva S contra la línea base vigente a su corte.
    None si el proyecto no está habilitado."""
    pg = proyecto_habilitado(registro)
    version = version_al(pg, registro.fecha) if pg else None
    if version is None:
        return None
    base = version.datos
    historia, anterior, semana = historia_avance(registro)
    acumulado = historia[-1][1]
    ind = calculo.indicadores(base, acumulado, registro.fecha)
    curva = calculo.curva_s(base, [(f, calculo.ev(base['items'], acc)) for f, acc in historia])
    planillas = [p for p in pg.planillas.all() if p.presentada <= registro.fecha]
    certificado = sum((p.monto for p in planillas if p.estado_al(registro.fecha)[0] != 'presentada'), calculo.CERO)
    pagado = sum((p.monto for p in planillas if p.estado_al(registro.fecha)[0] == 'pagada'), calculo.CERO)
    presupuesto = calculo.d(base['presupuesto'])
    return {
        'corte': registro.fecha, 'pg': pg, 'version': version, 'base': base, 'moneda': base.get('moneda', ''), 'presupuesto': presupuesto,
        'anterior': anterior, 'semana': semana, 'acumulado': acumulado, 'ind': ind,
        'estado_sugerido': calculo.estado_sugerido(ind),
        'hitos': [calculo.hito(base, h, historia, registro.fecha) for h in base['hitos']],
        'curva': curva, 'certificado': certificado, 'pagado': pagado,
        'pct_certificado': calculo.porcentaje(certificado, presupuesto), 'saldo': presupuesto - certificado,
        'ev_semana': ind['ev'] - calculo.ev(base['items'], anterior),
    }


def filas_avance(med, semana=None):
    """Una fila por ítem de la línea base con lo contratado, lo acumulado y lo programado."""
    semana = med['semana'] if semana is None else semana
    corte_items = med['base']['items']
    filas = []
    for i in corte_items:
        contratada = calculo.d(i['cantidad'])
        previa = med['anterior'].get(i['id'], calculo.CERO)
        de_semana = semana.get(i['id'])
        total = previa + (de_semana or calculo.CERO)
        filas.append({
            **i, 'cantidad': contratada, 'precio_unitario': calculo.d(i['precio_unitario']), 'monto': calculo.monto(i),
            'anterior': previa, 'semana': de_semana, 'acumulado': total, 'saldo': contratada - total,
            'pct_real': calculo.porcentaje(total, contratada),
            'excede': total > contratada,
            'pct_programado': calculo.fraccion_programada(i, med['corte']) * calculo.CIEN,
        })
        f = filas[-1]
        if f['excede']:
            f['estado'] = ('vacio', 'Excede', 'alert-triangle')
        elif contratada and total >= contratada:
            f['estado'] = ('ok', 'Completo', 'check')
        elif f['pct_real'] < f['pct_programado'] - calculo.TOLERANCIA_RIESGO:
            f['estado'] = ('parcial', 'Atrasado', 'clock')
        else:
            f['estado'] = ('', '', '')
    return filas


def fotos_de_campo(registro):
    """Visitas de Supervisión Campo del proyecto dentro del período del informe, con sus actividades, recursos y
    fotos. Es el respaldo del informe: Supervisión Campo no mide avance."""
    from reg_construccion_base.models import RegConstruccionBase
    from reg_fotos.models import Foto
    visitas = list(RegConstruccionBase.objects.filter(
        de_campo(registro), empresa_id=registro.empresa_id, proyecto_id=registro.proyecto_id, is_deleted=False,
        rev_vigente=True,
        fecha__gte=registro.periodo_desde, fecha__lte=registro.fecha).select_related('user').order_by('fecha', 'numero'))
    if not visitas:
        return []
    ct = ContentType.objects.get_for_model(RegConstruccionBase)
    ids = [v.pk for v in visitas]
    listas = defaultdict(dict)
    for dato in DatoPaso.objects.filter(content_type=ct, object_id__in=ids,
                                        paso_nombre__in=['cb_actividades', 'cb_recursos', 'cb_datos']):
        bloques = dato.datos or {}
        if dato.paso_nombre == 'cb_datos':
            listas[dato.object_id]['situacion'] = (bloques.get('form_dinamico_widget') or {}).get('situacion', '')
        else:
            listas[dato.object_id][dato.paso_nombre] = (bloques.get('lista_widget') or {}).get('entradas') or []
    fotos = defaultdict(list)
    for f in Foto.objects.filter(content_type=ct, object_id__in=ids).order_by('etapa', 'orden', 'id'):
        fotos[f.object_id].append(f)
    return [{'visita': v, 'actividades': listas[v.pk].get('cb_actividades', []),
             'recursos': listas[v.pk].get('cb_recursos', []), 'situacion': listas[v.pk].get('situacion', ''),
             'fotos': fotos[v.pk]} for v in visitas]


def hallazgos_del_periodo(registro):
    """Consolidado de los hallazgos de campo del proyecto, vistos a la fecha de corte."""
    from reg_construccion_base.models import Hallazgo
    corte, desde = registro.fecha, registro.periodo_desde
    todos = list(Hallazgo.objects.filter(
        de_campo(registro, 'visita__servicio_id'), empresa_id=registro.empresa_id, proyecto_id=registro.proyecto_id,
        is_deleted=False,
        visita__is_deleted=False, visita__rev_vigente=True, visita__fecha__lte=corte)
        .select_related('visita').order_by('numero'))
    for h in todos:
        h.cerrado_al_corte = bool(h.cerrado_fecha and h.cerrado_fecha <= corte)
        h.vencido_al_corte = bool(not h.cerrado_al_corte and h.plazo and h.plazo < corte)
    pendientes = [h for h in todos if not h.cerrado_al_corte]
    nuevos = [h for h in todos if h.visita.fecha >= desde]
    cerrados = [h for h in todos if h.cerrado_al_corte and h.cerrado_fecha >= desde]
    severidades = [{'clave': k, 'nombre': n, 'n': sum(1 for h in pendientes if h.severidad == k)}
                   for k, n in Hallazgo.Severidad.choices]
    mostrar = sorted({h.pk: h for h in pendientes + nuevos + cerrados}.values(), key=lambda h: h.numero)
    return {'nuevos': len(nuevos), 'cerrados': len(cerrados), 'pendientes': len(pendientes),
            'vencidos': sum(1 for h in pendientes if h.vencido_al_corte), 'severidades': severidades,
            'lista': mostrar}


def proximo_corte(empresa, pg, desde=None):
    """Fecha de corte sugerida: el próximo día de corte de la empresa posterior al último informe."""
    ultimo = (RegGabineteBase.objects.filter(empresa=empresa, servicio_id=pg.servicio_id, is_deleted=False)
              .order_by('-fecha').values_list('fecha', flat=True).first())
    minimo = ultimo + timedelta(days=1) if ultimo else pg.fecha_inicio
    hoy = desde or date.today()
    dia = empresa.dia_corte_gabinete
    # El día de corte más reciente (hoy incluido); si ya tiene informe, el siguiente.
    candidato = hoy - timedelta(days=(hoy.weekday() - dia) % 7)
    while candidato < minimo:
        candidato += timedelta(days=7)
    return candidato


def inicio_de_periodo(pg, corte):
    previo = (RegGabineteBase.objects.filter(empresa_id=pg.empresa_id, servicio_id=pg.servicio_id, is_deleted=False,
                                             fecha__lt=corte).order_by('-fecha').values_list('fecha', flat=True).first())
    return previo + timedelta(days=1) if previo else min(pg.fecha_inicio, corte)


def faltan_para_emitir(registro):
    """Títulos de los pasos con elementos OBLIGATORIOS incompletos."""
    from reg_actividades import servicios as pasos
    datos = pasos._datos_por_paso(registro)
    faltan = []
    for a in pasos.asignados_de(registro, 'gabinete-base'):
        bloques, _ = pasos.construir_paso(registro, 'gabinete-base', a.paso, datos.get(a.paso.nombre), None, False, datos)
        if any(not b['opcional'] and b['nivel'] < 3 for b in bloques):
            faltan.append(a.paso.titulo)
    return faltan
