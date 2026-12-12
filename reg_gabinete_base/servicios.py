"""Reglas de la línea base, del avance acumulado y de los datos que se arrastran de un informe a otro."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from reg_actividades.models import DatoPaso

from . import calculo, planilla
from .models import (ActualizacionBase, Hito, ItemContrato, LineaBase, OrdenCambio, ProyectoGabinete,
                     RegGabineteBase)

SLUG_AVANCE = 'avance_items_widget'


# ── Línea base ──────────────────────────────────────────────────────────────────

def foto_base(pg):
    """La línea base de trabajo como datos planos (lo que se congela en `LineaBase.datos`)."""
    items = [{'id': i.pk, 'agrupador': i.agrupador, 'codigo': i.codigo, 'descripcion': i.descripcion,
              'unidad': i.unidad, 'cantidad': str(i.cantidad), 'precio_unitario': str(i.precio_unitario),
              'inicio': i.inicio.isoformat() if i.inicio else None, 'fin': i.fin.isoformat() if i.fin else None}
             for i in pg.items.all()]
    # `id` une el hito congelado con su fila (de ahí sale `cumplido`); `fecha` es la propia (con o sin ítems).
    hitos = [{'id': h.pk, 'nombre': h.nombre, 'items': [i.pk for i in h.items.all()],
              'fecha': h.fecha.isoformat() if h.fecha else None}
             for h in pg.hitos.prefetch_related('items')]
    return {'presupuesto': str(pg.presupuesto), 'fecha_inicio': pg.fecha_inicio.isoformat(),
            'plazo_dias': pg.plazo_dias, 'moneda': pg.moneda, 'items': items, 'hitos': hitos,
            'umbrales': {'spi_tolerado': str(pg.spi_tolerado), 'spi_critico': str(pg.spi_critico),
                         'atraso_pct': str(pg.atraso_tolerado_pct)}}


def errores_para_confirmar(pg, revision=False):
    """Lo que impide congelar la línea base (lista vacía = se puede confirmar). Un cronograma que pasa del plazo o
    ítems sin fechas no la impiden: son avisos (`avisos_de_base`), porque así llegan los cronogramas reales."""
    items = list(pg.items.all())
    if not items:
        return ['Carga al menos un ítem del contrato.']
    errores = []
    sin_valores = [i for i in items if not revision and (i.cantidad <= 0 or i.precio_unitario <= 0)]
    fechas_incompletas = [i for i in items if bool(i.inicio) != bool(i.fin)]
    for lista, texto in ((sin_valores, 'sin cantidad o precio unitario'), (fechas_incompletas, 'con inicio sin fin o fin sin inicio')):
        if lista:
            errores.append(f'{len(lista)} ítem(s) {texto}: {_lista(lista)}.')
    if not any(i.inicio and i.fin for i in items):
        errores.append('Ningún ítem tiene inicio y fin: sin cronograma no hay valor planificado.')
    return errores


def estado_pasos(pg):
    """{paso: (estado, detalle)} de los pasos de la línea base, con los colores de estado de siempre:
    'ok' (completo, verde), 'parcial' (empezado, ámbar) y 'vacio' (sin nada, rojo). `pg` None: aún no hay valores."""
    if pg is None:
        return {'valores': ('vacio', 'Faltan los valores del contrato'), 'items': ('vacio', 'Sin ítems'),
                'cronograma': ('vacio', 'Sin cronograma'), 'hitos': ('vacio', 'Sin hitos'),
                'base': ('vacio', 'Sin confirmar')}
    items = list(pg.items.all())
    sin_valores = [i for i in items if i.cantidad <= 0 or i.precio_unitario <= 0]
    con_fechas = [i for i in items if i.inicio and i.fin]
    hitos = list(pg.hitos.prefetch_related('items'))
    estados = {'valores': ('ok', 'Valores del contrato guardados')}
    if not items:
        estados['items'] = ('vacio', 'Sin ítems')
    elif sin_valores:
        estados['items'] = ('parcial', f'{len(sin_valores)} de {len(items)} ítem(s) sin cantidad o precio')
    else:
        estados['items'] = ('ok', f'{len(items)} ítem(s) con cantidad y precio')
    if not con_fechas:
        estados['cronograma'] = ('vacio', 'Ningún ítem tiene fechas')
    elif len(con_fechas) < len(items):
        estados['cronograma'] = ('parcial', f'{len(items) - len(con_fechas)} de {len(items)} ítem(s) sin fechas')
    else:
        estados['cronograma'] = ('ok', 'Todos los ítems tienen inicio y fin')
    vacios = [h for h in hitos if not h.items.all() and not h.fecha]   # ni ítems ni fecha propia
    if not hitos:
        estados['hitos'] = ('vacio', 'Sin hitos')
    elif vacios:
        estados['hitos'] = ('parcial', f'{len(vacios)} hito(s) sin ítems ni fecha')
    else:
        estados['hitos'] = ('ok', f'{len(hitos)} hito(s)')
    if pg.habilitado and base_editable(pg):
        estados['base'] = ('parcial', 'Actualización en curso: falta enviarla para su aprobación')
    elif pg.habilitado and (abierta := actualizacion_abierta(pg)):
        estados['base'] = ('parcial', f'Actualización enviada: la aprueba el Coordinador ({abierta.documento})')
    elif pg.habilitado:
        estados['base'] = ('ok', 'Línea base confirmada')
    elif errores_para_confirmar(pg, False):
        estados['base'] = ('vacio', 'Sin confirmar: faltan datos')
    else:
        estados['base'] = ('parcial', 'Lista para confirmar')
    return estados


def avisos_de_base(pg):
    """Lo que no impide confirmar pero hay que tener a la vista: ítems fuera del valor planificado y un cronograma que
    no cabe en el plazo del contrato."""
    items = list(pg.items.all())
    avisos = []
    sin_fechas = [i for i in items if not (i.inicio or i.fin)]
    if sin_fechas:
        avisos.append(f'{len(sin_fechas)} ítem(s) sin fechas no entran en el valor planificado (su avance sí cuenta): '
                      f'{_lista(sin_fechas)}.')
    con_fechas = [i for i in items if i.inicio and i.fin]
    antes = [i for i in con_fechas if i.inicio < pg.fecha_inicio]
    if antes:
        avisos.append(f'{len(antes)} ítem(s) empiezan antes del inicio del contrato ({pg.fecha_inicio:%d/%m/%Y}): '
                      f'{_lista(antes)}.')
    fin = max((i.fin for i in con_fechas), default=None)
    if fin and fin > pg.fecha_fin:
        despues = [i for i in con_fechas if i.fin > pg.fecha_fin]
        avisos.append(f'El cronograma termina el {fin:%d/%m/%Y}, {(fin - pg.fecha_fin).days} días después del fin '
                      f'contractual ({pg.fecha_fin:%d/%m/%Y}); {len(despues)} ítem(s) pasan del plazo. Los reportes '
                      'medirán el avance contra este cronograma y el atraso contra el plazo del contrato.')
    return avisos


def _lista(items, n=5):
    return ', '.join(i.codigo or i.descripcion[:30] for i in items[:n]) + ('…' if len(items) > n else '')


def total_items(pg):
    return sum((i.monto for i in pg.items.all()), calculo.CERO)


def corte_ultimo_emitido(pg):
    """Fecha de corte del último reporte emitido del servicio (None si no hay): una versión nueva no puede regir hasta
    ese día, porque `version_al` volvería a medir un reporte ya emitido."""
    return (RegGabineteBase.objects.filter(empresa_id=pg.empresa_id, servicio_id=pg.servicio_id, is_deleted=False,
                                           rev_vigente=True, concluido=True)
            .order_by('-fecha').values_list('fecha', flat=True).first())


def fecha_minima_version(pg):
    """Primer día en que puede regir una versión nueva."""
    ultima = pg.versiones.order_by('-version').first()
    minimo = ultima.vigente_desde + timedelta(days=1) if ultima else pg.fecha_inicio
    emitido = corte_ultimo_emitido(pg)
    return max(minimo, emitido + timedelta(days=1)) if emitido else minimo


@transaction.atomic
def confirmar_base(pg, user, motivo='', vigente_desde=None):
    """Congela una versión de la línea base. La primera habilita el proyecto; una revisión (la aprueba el Coordinador
    desde una `ActualizacionBase`, ver `aprobar_actualizacion`) no puede regir sobre lo ya emitido."""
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
        emitido = corte_ultimo_emitido(pg)
        if emitido and vigente_desde <= emitido:
            raise ValidationError(f'Ya hay un reporte emitido con corte al {emitido:%d/%m/%Y}: la nueva versión debe regir '
                                  f'desde el {emitido + timedelta(days=1):%d/%m/%Y}, para no cambiar lo ya emitido.')
    version = LineaBase.objects.create(
        base=pg, version=ultima.version + 1 if ultima else 0,
        vigente_desde=vigente_desde if revision else pg.fecha_inicio,
        motivo=motivo or 'Línea base inicial', datos=foto_base(pg), creado_por=user)
    if not revision:
        pg.habilitado_en, pg.habilitado_por = timezone.now(), user
        pg.save(update_fields=['habilitado_en', 'habilitado_por'])
    return version


def base_editable(pg):
    """Las tablas de trabajo se editan mientras se habilita y mientras una actualización está en preparación; si no, la
    base vigente queda fija (los cambios y reclamos de los reportes no la tocan)."""
    if not pg.habilitado:
        return True
    abierta = actualizacion_abierta(pg)
    return bool(abierta and abierta.estado == ActualizacionBase.Estado.PREPARACION)


# ── Actualización de la línea base (control de cambios) ─────────────────────────

def texto_version(numero):
    """«inicial» para la versión 0 (la que se congela al habilitar) y «versión N» para las que salen de una actualización."""
    return 'inicial' if not numero else f'versión {numero}'


def version_vigente(pg):
    """Número de la última versión congelada de la línea base (None si aún no se habilita)."""
    return pg.versiones.order_by('-version').values_list('version', flat=True).first()


def actualizacion_abierta(pg):
    """La actualización en preparación o por aprobar del servicio (solo hay una), o None."""
    return pg.actualizaciones.filter(estado__in=ActualizacionBase.ABIERTAS).first()


def cambios_disponibles(pg):
    """Cambios y reclamos del servicio que siguen Identificados: los que una actualización puede atender."""
    return OrdenCambio.objects.filter(base=pg, estado=OrdenCambio.Estado.SOLICITADA).order_by('numero')


def _bloqueada(pg):
    return ProyectoGabinete.objects.select_for_update().get(pk=pg.pk)


def _nombre(user):
    return (user.get_full_name() or user.get_username()) if user else ''


@transaction.atomic
def abrir_actualizacion(pg, user, datos, cambios=()):
    """Abre la actualización de un servicio con línea base vigente. `datos`: documento_tipo, documento_numero,
    documento_fecha, motivo y vigente_desde. Las tablas de trabajo ya son iguales a la versión vigente."""
    pg = _bloqueada(pg)
    if not pg.habilitado:
        raise ValidationError('Primero confirma la línea base inicial.')
    if actualizacion_abierta(pg):
        raise ValidationError('Ya hay una actualización abierta para este servicio.')
    minimo = fecha_minima_version(pg)
    if datos['vigente_desde'] < minimo:
        raise ValidationError(f'La actualización debe regir desde el {minimo:%d/%m/%Y}, para no cambiar lo ya emitido.')
    act = ActualizacionBase.objects.create(base=pg, preparada_por=user, **datos)
    act.cambios.set([c for c in cambios if c.base_id == pg.pk and c.estado == OrdenCambio.Estado.SOLICITADA])
    return act


def _abierta_bloqueada(act, estado):
    act = ActualizacionBase.objects.select_for_update().select_related('base').get(pk=act.pk)
    if act.estado != estado:
        raise ValidationError(f'La actualización ya no está «{ActualizacionBase.Estado(estado).label.lower()}».')
    return act


@transaction.atomic
def enviar_actualizacion(act, user):
    """El supervisor la envía al Coordinador. Debe cambiar algo respecto a la versión vigente y poder confirmarse."""
    act = _abierta_bloqueada(act, ActualizacionBase.Estado.PREPARACION)
    errores = errores_para_confirmar(act.base, True)
    if errores:
        raise ValidationError(errores)
    if not diferencias(act.base.versiones.order_by('-version').first(), act.base)['n']:
        raise ValidationError('No hay cambios respecto a la versión vigente: modifica los valores, los ítems, el '
                              'cronograma o los hitos antes de enviarla.')
    act.estado, act.enviada_en = ActualizacionBase.Estado.ENVIADA, timezone.now()
    act.save(update_fields=['estado', 'enviada_en'])
    return act


@transaction.atomic
def devolver_actualizacion(act, user, comentario):
    """El Coordinador la devuelve al supervisor, con el porqué. Vuelve a quedar editable."""
    comentario = ' '.join((comentario or '').split())
    if len(comentario) < 10:
        raise ValidationError('Explica qué hay que corregir (al menos 10 caracteres).')
    act = _abierta_bloqueada(act, ActualizacionBase.Estado.ENVIADA)
    act.devoluciones = [*(act.devoluciones or []), {'fecha': timezone.localdate().strftime('%d/%m/%Y'),
                                                    'por': _nombre(user), 'comentario': comentario[:500]}]
    act.estado, act.enviada_en = ActualizacionBase.Estado.PREPARACION, None
    act.save(update_fields=['estado', 'enviada_en', 'devoluciones'])
    return act


@transaction.atomic
def aprobar_actualizacion(act, user, vigente_desde=None):
    """El Coordinador la aprueba: nace la versión nueva y los cambios y reclamos que atiende quedan Resueltos.
    Puede ajustar «Rige desde» si entretanto se emitió un reporte que la haría cambiar lo ya emitido."""
    act = _abierta_bloqueada(act, ActualizacionBase.Estado.ENVIADA)
    if vigente_desde:
        act.vigente_desde = vigente_desde
    version = confirmar_base(act.base, user, act.motivo, act.vigente_desde)
    hoy = timezone.localdate()
    for cambio in act.cambios.select_for_update():
        if cambio.estado != OrdenCambio.Estado.SOLICITADA:   # ya lo resolvió un reporte mientras tanto
            continue
        cambio.historial = [*(cambio.historial or []), {
            'fecha': hoy.strftime('%d/%m/%Y'), 'reporte': None, 'por': _nombre(user),
            'de': OrdenCambio.Estado.SOLICITADA.label, 'a': OrdenCambio.Estado.APROBADA.label,
            'comentario': f'Atendido en la versión {version.version} de la línea base ({act.documento}).'}]
        cambio.estado = OrdenCambio.Estado.APROBADA
        cambio.fecha_resolucion = max(hoy, cambio.fecha_solicitud)
        cambio.save(update_fields=['estado', 'fecha_resolucion', 'historial'])
    act.estado, act.version = ActualizacionBase.Estado.APROBADA, version
    act.revisada_por, act.revisada_en = user, timezone.now()
    act.save(update_fields=['estado', 'version', 'revisada_por', 'revisada_en', 'vigente_desde'])
    return act


@transaction.atomic
def descartar_actualizacion(act, user):
    """Cierra la actualización sin aprobarla y devuelve las tablas de trabajo a la versión vigente."""
    act = ActualizacionBase.objects.select_for_update().select_related('base').get(pk=act.pk)
    if not act.abierta:
        raise ValidationError('La actualización ya está cerrada.')
    restaurar_desde(act.base, act.base.versiones.order_by('-version').first())
    act.estado, act.revisada_por, act.revisada_en = ActualizacionBase.Estado.DESCARTADA, user, timezone.now()
    act.save(update_fields=['estado', 'revisada_por', 'revisada_en'])
    return act


def restaurar_desde(pg, version):
    """Deja las tablas de trabajo (valores, ítems e hitos) como estaban en `version`."""
    datos = version.datos
    pg.presupuesto, pg.plazo_dias, pg.moneda = Decimal(datos['presupuesto']), datos['plazo_dias'], datos['moneda']
    pg.save(update_fields=['presupuesto', 'plazo_dias', 'moneda'])
    ids = [i['id'] for i in datos['items']]
    pg.items.exclude(pk__in=ids).delete()
    existentes = {i.pk: i for i in pg.items.all()}
    for orden, f in enumerate(datos['items'], start=1):
        campos = {'orden': orden, 'agrupador': f['agrupador'], 'codigo': f['codigo'], 'descripcion': f['descripcion'],
                  'unidad': f['unidad'], 'cantidad': Decimal(f['cantidad']), 'precio_unitario': Decimal(f['precio_unitario']),
                  'inicio': date.fromisoformat(f['inicio']) if f['inicio'] else None,
                  'fin': date.fromisoformat(f['fin']) if f['fin'] else None}
        item = existentes.get(f['id'])
        if item is None:
            ItemContrato.objects.create(pk=f['id'], base=pg, **campos)
        else:
            for campo, valor in campos.items():
                setattr(item, campo, valor)
            item.save()
    pg.hitos.exclude(pk__in=[h['id'] for h in datos['hitos']]).delete()
    existentes = {h.pk: h for h in pg.hitos.all()}
    for orden, f in enumerate(datos['hitos'], start=1):
        hito = existentes.get(f['id']) or Hito(pk=f['id'], base=pg)
        hito.nombre, hito.orden = f['nombre'], orden
        hito.fecha = date.fromisoformat(f['fecha']) if f['fecha'] else None
        hito.save()
        hito.items.set(f['items'])


def _num(valor):
    return format(Decimal(str(valor)).normalize(), 'f')


def _dia(valor):
    return date.fromisoformat(valor).strftime('%d/%m/%Y') if valor else '—'


_CAMPOS_ITEM = (('codigo', 'Código', str), ('descripcion', 'Descripción', str), ('unidad', 'Unidad', str),
                ('agrupador', 'Grupo', str), ('cantidad', 'Cantidad', _num), ('precio_unitario', 'P.U.', _num),
                ('inicio', 'Inicio', _dia), ('fin', 'Fin', _dia))


def _cambios_item(previo, actual, campos=None):
    """[(etiqueta, antes, ahora)] de lo que cambió en un ítem entre dos fotos (`campos`: solo esos, p. ej. ('inicio', 'fin'))."""
    return [(nombre, fmt(previo[campo]), fmt(actual[campo])) for campo, nombre, fmt in _CAMPOS_ITEM
            if (campos is None or campo in campos)
            and (Decimal(previo[campo]) != Decimal(actual[campo]) if campo in ('cantidad', 'precio_unitario')
                 else (previo[campo] or '') != (actual[campo] or ''))]


def marcas_de_actualizacion(pg, campos=None):
    """{id del ítem: ('nuevo', '') | ('modificado', 'Inicio: 22/03/2027 → 25/03/2027; …')} frente a la versión vigente, para
    resaltar las filas mientras hay una actualización abierta (`campos`: solo cuenta como modificado lo que cambie en esos)."""
    if not (pg.habilitado and actualizacion_abierta(pg)):
        return {}
    previos = {i['id']: i for i in pg.versiones.order_by('-version').first().datos['items']}
    marcas = {}
    for i in foto_base(pg)['items']:
        previo = previos.get(i['id'])
        if previo is None:
            marcas[i['id']] = ('nuevo', '')
            continue
        cambios = _cambios_item(previo, i, campos)
        if cambios:
            marcas[i['id']] = ('modificado', '; '.join(f'{c}: {a or "—"} → {b or "—"}' for c, a, b in cambios))
    return marcas


def _fecha_hito(h, items):
    """Fecha de un hito en una foto: la propia o, si es de ítems, el fin del último de ellos."""
    if h['fecha']:
        return h['fecha']
    return max((items[i]['fin'] for i in h['items'] if i in items and items[i]['fin']), default=None)


def _cambios_hito(previo, actual, items_previos, items_actuales):
    """[(etiqueta, antes, ahora)] de lo que cambió en un hito entre dos fotos: nombre, ítems o fecha (propia o la que
    resulta del cronograma de sus ítems)."""
    cambios = []
    if previo['nombre'] != actual['nombre']:
        cambios.append(('Nombre', previo['nombre'], actual['nombre']))
    if sorted(previo['items']) != sorted(actual['items']):
        cambios.append(('Ítems', str(len(previo['items'])), str(len(actual['items']))))
    antes, ahora = _fecha_hito(previo, items_previos), _fecha_hito(actual, items_actuales)
    if antes != ahora:
        cambios.append(('Fecha', _dia(antes), _dia(ahora)))
    return cambios


def marcas_hitos(pg):
    """{id del hito: ('nuevo', '') | ('modificado', 'Fecha: 31/03/2027 → 03/04/2027; …')} frente a la versión vigente,
    mientras hay una actualización abierta (para resaltar la tabla de Hitos)."""
    if not (pg.habilitado and actualizacion_abierta(pg)):
        return {}
    vigente = pg.versiones.order_by('-version').first().datos
    ahora = foto_base(pg)
    previos = {h['id']: h for h in vigente['hitos']}
    items_antes, items_ahora = {i['id']: i for i in vigente['items']}, {i['id']: i for i in ahora['items']}
    marcas = {}
    for h in ahora['hitos']:
        if h['id'] not in previos:
            marcas[h['id']] = ('nuevo', '')
            continue
        cambios = _cambios_hito(previos[h['id']], h, items_antes, items_ahora)
        if cambios:
            marcas[h['id']] = ('modificado', '; '.join(f'{c}: {a} → {d}' for c, a, d in cambios))
    return marcas


def diferencias(version, pg):
    """Qué cambia en las tablas de trabajo de `pg` respecto a `version` (la vigente): para el Resumen de una
    actualización y para no enviar una vacía. `n` cuenta las diferencias."""
    return diferencias_entre(version.datos, foto_base(pg))


def diferencias_entre(antes, ahora):
    """Qué cambia de una foto de línea base (`antes`) a otra (`ahora`); sirve para dos versiones o para una versión y las tablas
    de trabajo (`foto_base`)."""

    def fin(d):
        return (date.fromisoformat(d['fecha_inicio']) + timedelta(days=d['plazo_dias'] - 1)).strftime('%d/%m/%Y')

    def total(d):
        return sum((Decimal(i['cantidad']) * Decimal(i['precio_unitario']) for i in d['items']), calculo.CERO).quantize(Decimal('0.01'))

    valores = []
    for etiqueta, a, b, dinero in (('Presupuesto del contrato', Decimal(antes['presupuesto']), Decimal(ahora['presupuesto']), True),
                                   ('Suma de ítems', total(antes), total(ahora), True),
                                   ('Plazo (días)', antes['plazo_dias'], ahora['plazo_dias'], False),
                                   ('Fin contractual', fin(antes), fin(ahora), False)):
        if a != b:
            valores.append({'etiqueta': etiqueta, 'antes': a, 'ahora': b, 'dinero': dinero})
    previos = {i['id']: i for i in antes['items']}
    nuevos, cambiados = [], []
    for i in ahora['items']:
        previo = previos.get(i['id'])
        etiqueta = ' '.join(x for x in (i['codigo'], i['descripcion'][:60]) if x)
        if previo is None:
            nuevos.append({'nombre': etiqueta, 'monto': (Decimal(i['cantidad']) * Decimal(i['precio_unitario'])).quantize(Decimal('0.01'))})
            continue
        cambios = _cambios_item(previo, i)
        if cambios:
            cambiados.append({'nombre': etiqueta, 'cambios': cambios})
    previos = {h['id']: h for h in antes['hitos']}
    hitos_nuevos = [h['nombre'] for h in ahora['hitos'] if h['id'] not in previos]
    items_antes, items_ahora = {i['id']: i for i in antes['items']}, {i['id']: i for i in ahora['items']}
    hitos_cambiados = [h['nombre'] for h in ahora['hitos'] if h['id'] in previos
                       and _cambios_hito(previos[h['id']], h, items_antes, items_ahora)]
    return {'valores': valores, 'items_nuevos': nuevos, 'items_cambiados': cambiados,
            'hitos_nuevos': hitos_nuevos, 'hitos_cambiados': hitos_cambiados,
            'n': len(valores) + len(nuevos) + len(cambiados) + len(hitos_nuevos) + len(hitos_cambiados)}


def ids_congelados(pg):
    """Ítems que ya figuran en alguna versión: no se pueden borrar (los informes guardan su avance por id)."""
    return {i['id'] for v in pg.versiones.all() for i in v.datos['items']}


def etiqueta_item(item):
    """«1.1 Excavación…» para nombrar un ítem en un mensaje."""
    texto = item.descripcion if hasattr(item, 'descripcion') else item['descripcion']
    codigo = item.codigo if hasattr(item, 'codigo') else item['codigo']
    return ' '.join(x for x in (codigo, texto[:40]) if x)


def validar_codigos_de_planilla(nuevos):
    """Un código no puede estar en dos ítems distintos: el Excel no puede repetirlo. (Un código que ya existe en la planilla
    no es un error: es el MISMO ítem y se actualiza su cantidad.)"""
    repetidos = planilla.codigos_repetidos(nuevos)
    if repetidos:
        raise ValidationError('El Excel repite códigos en ítems distintos: ' + ', '.join(repetidos[:8]) + ('…' if len(repetidos) > 8 else '')
                              + '. Cada código debe ser de un solo ítem.')


def insertar_item(pg, campos):
    """Crea un ítem nuevo: justo después del último de su grupo (si ese grupo ya existe) o, si no, al final."""
    grupo = campos.get('agrupador')
    ultimo = pg.items.filter(agrupador=grupo).order_by('-orden', '-pk').first() if grupo else None
    if ultimo is not None:
        pg.items.filter(orden__gt=ultimo.orden).update(orden=F('orden') + 1)
        return ItemContrato.objects.create(base=pg, orden=ultimo.orden + 1, **campos)
    final = pg.items.order_by('-orden').values_list('orden', flat=True).first() or 0
    return ItemContrato.objects.create(base=pg, orden=final + 1, **campos)


def _igual_texto(a, b):
    return ' '.join(str(a or '').split()).casefold() == ' '.join(str(b or '').split()).casefold()


@transaction.atomic
def importar_planilla(pg, nuevos):
    """Importa lo que trae el Excel, que no tiene por qué traer todos los ítems. Empareja por código (sin código: por
    descripción). Devuelve un resumen. Reglas:
    - El ítem que no existe se **agrega** como nuevo (tras el último de su grupo).
    - El que ya existe **solo actualiza su cantidad**: descripción, unidad, grupo, precio unitario y cronograma no cambian, y
      se anota en `distintos` lo que el Excel traía diferente para avisarlo.
    - Los ítems que el Excel no menciona se quedan como están: aquí nunca se elimina ni se pone en cero nada."""
    existentes = list(pg.items.all())
    por_codigo = {planilla.clave_codigo(i.codigo): i for i in existentes if planilla.clave_codigo(i.codigo)}
    por_texto = {' '.join(i.descripcion.split()).casefold(): i for i in existentes if not planilla.clave_codigo(i.codigo)}
    usados = set()
    r = {'nuevos': [], 'actualizados': 0, 'sin_cambios': 0, 'distintos': {'descripcion': [], 'unidad': [], 'precio': []}}
    for f in nuevos:
        clave = planilla.clave_codigo(f['codigo'])
        item = por_codigo.get(clave) if clave else por_texto.get(' '.join(f['descripcion'].split()).casefold())
        if item is None or item.pk in usados:
            r['nuevos'].append(etiqueta_item(insertar_item(pg, f)))
            continue
        usados.add(item.pk)
        if not _igual_texto(item.descripcion, f['descripcion']):
            r['distintos']['descripcion'].append((etiqueta_item(item), f['descripcion']))
        if not _igual_texto(item.unidad, f['unidad']):
            r['distintos']['unidad'].append((etiqueta_item(item), f['unidad']))
        if item.precio_unitario != f['precio_unitario']:
            r['distintos']['precio'].append((etiqueta_item(item), item.precio_unitario, f['precio_unitario']))
        if item.cantidad == f['cantidad']:
            r['sin_cambios'] += 1
            continue
        item.cantidad = f['cantidad']
        item.save(update_fields=['cantidad'])
        r['actualizados'] += 1
    return r


def agrupar_orden(pg):
    """Deja juntos los ítems de un mismo grupo (un grupo ocupa el lugar de su primer ítem; el orden dentro del grupo se
    mantiene). Los ítems sin grupo no se mueven."""
    items = list(pg.items.all())
    primera = {}
    for n, i in enumerate(items):
        if i.agrupador:
            primera.setdefault(i.agrupador, n)
    cambiados = []
    for orden, (_, i) in enumerate(sorted(enumerate(items), key=lambda t: (primera[t[1].agrupador] if t[1].agrupador else t[0], t[0])), start=1):
        if i.orden != orden:
            i.orden = orden
            cambiados.append(i)
    ItemContrato.objects.bulk_update(cambiados, ['orden'])


def ids_hitos_congelados(pg):
    """Hitos que ya figuran en alguna versión: no se eliminan (el reporte guarda su cumplimiento en la fila)."""
    return {h['id'] for v in pg.versiones.all() for h in v.datos['hitos']}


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


def umbrales(base):
    """Umbrales de control del cronograma de una línea base (`calculo.Umbrales`)."""
    return calculo.umbrales_de(base)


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
    # El anticipo es un adelanto, no avance de obra: no se certifica ni baja el saldo; aparte se informa lo otorgado (pagado).
    de_avance = [p for p in planillas if not p.es_anticipo]
    certificado = sum((p.monto for p in de_avance if p.estado_al(registro.fecha)[0] != 'presentada'), calculo.CERO)
    pagado = sum((p.monto for p in de_avance if p.estado_al(registro.fecha)[0] == 'pagada'), calculo.CERO)
    anticipo = sum((p.monto for p in planillas if p.es_anticipo and p.estado_al(registro.fecha)[0] == 'pagada'), calculo.CERO)
    presupuesto = calculo.d(base['presupuesto'])
    cumplidos = {h.pk: h.cumplido for h in pg.hitos.all() if h.cumplido}   # hitos de contrato: fecha real
    return {
        'corte': registro.fecha, 'pg': pg, 'version': version, 'base': base, 'moneda': base.get('moneda', ''), 'presupuesto': presupuesto,
        'anterior': anterior, 'semana': semana, 'acumulado': acumulado, 'ind': ind,
        'estado_sugerido': calculo.estado_sugerido(ind, umbrales(base)),
        'hitos': [calculo.hito(base, h, historia, registro.fecha, cumplidos) for h in base['hitos']],
        'curva': curva, 'certificado': certificado, 'pagado': pagado, 'anticipo': anticipo,
        'pct_certificado': calculo.porcentaje(certificado, presupuesto), 'saldo': presupuesto - certificado,
        # Caja: lo desembolsado incluye el anticipo (dinero ya pagado). Obra: el anticipo no es avance, no toca estos saldos.
        'desembolsado': pagado + anticipo, 'pct_desembolsado': calculo.porcentaje(pagado + anticipo, presupuesto),
        'saldo_desembolsar': presupuesto - pagado - anticipo, 'saldo_ejecutar': presupuesto - ind['ev'],
        'ev_semana': ind['ev'] - calculo.ev(base['items'], anterior),
        # Del período: lo ejecutado frente a lo que debía ejecutarse entre el corte anterior y este.
        'pv_semana': ind['pv'] - calculo.pv(base['items'], registro.periodo_desde - timedelta(days=1)),
        'atraso_dias': ind['atraso_dias'],
        # TSPI (PMBOK): ritmo con que hay que rendir lo que falta para terminar en plazo; > 1 = hay que acelerar.
        'tspi': (ind['bac'] - ind['ev']) / (ind['bac'] - ind['pv']) if ind['bac'] - ind['pv'] > 0 else None,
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
            'pct_programado': calculo.fraccion_programada(i, med['corte']) * calculo.CIEN
            if calculo.programado(i) else None,
        })
        f = filas[-1]
        if f['excede']:
            f['estado'] = ('vacio', 'Excede', 'alert-triangle')
        elif contratada and total >= contratada:
            f['estado'] = ('ok', 'Completo', 'check')
        elif f['pct_programado'] is not None and f['pct_real'] < f['pct_programado'] - calculo.TOLERANCIA_RIESGO:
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


def _hallazgos_al_corte(registro):
    """Observaciones de campo del servicio con visita hasta el corte, con `cerrado_al_corte` y `vencido_al_corte`."""
    from reg_construccion_base.models import Hallazgo
    corte = registro.fecha
    todos = list(Hallazgo.objects.filter(
        de_campo(registro, 'visita__servicio_id'), empresa_id=registro.empresa_id, proyecto_id=registro.proyecto_id,
        is_deleted=False,
        visita__is_deleted=False, visita__rev_vigente=True, visita__fecha__lte=corte)
        .select_related('visita').order_by('numero'))
    for h in todos:
        h.cerrado_al_corte = bool(h.cerrado_fecha and h.cerrado_fecha <= corte)
        h.vencido_al_corte = bool(not h.cerrado_al_corte and h.plazo and h.plazo < corte)
    return todos


def hallazgos_del_periodo(registro):
    """Consolidado de los hallazgos de campo del proyecto, vistos a la fecha de corte."""
    from reg_construccion_base.models import Hallazgo
    from reg_fotos.models import Foto
    from .models import CierreObservacion, ComentarioObservacion
    desde = registro.periodo_desde
    todos = _hallazgos_al_corte(registro)
    pendientes = [h for h in todos if not h.cerrado_al_corte]
    nuevos = [h for h in todos if h.visita.fecha >= desde]
    cerrados = [h for h in todos if h.cerrado_al_corte and h.cerrado_fecha >= desde]
    severidades = [{'clave': k, 'nombre': n, 'n': sum(1 for h in pendientes if h.severidad == k)}
                   for k, n in Hallazgo.Severidad.choices]
    mostrar = sorted({h.pk: h for h in pendientes + nuevos + cerrados}.values(), key=lambda h: h.numero)
    # Las cerradas desde Gabinete llevan su argumento y sus imágenes.
    cierres = {c.hallazgo_id: c for c in CierreObservacion.objects.filter(hallazgo__in=mostrar)}
    fotos = defaultdict(list)
    if cierres:
        ct = ContentType.objects.get_for_model(RegGabineteBase)
        for f in Foto.objects.filter(content_type=ct, object_id__in={c.informe_id for c in cierres.values()},
                                     etapa__startswith='gb_cierre-').order_by('orden', 'id'):
            fotos[(f.object_id, f.etapa)].append(f)
    comentarios = {c.hallazgo_id: c for c in ComentarioObservacion.objects.filter(informe=registro, hallazgo__in=mostrar)}
    for h in mostrar:
        h.comentario = comentarios.get(h.pk)
        c = cierres.get(h.pk)
        if c and h.cerrado_al_corte:
            c.fotos_lista = fotos[(c.informe_id, c.etapa_fotos)]
            h.cierre = c
        else:
            h.cierre = None
    return {'nuevos': len(nuevos), 'cerrados': len(cerrados), 'pendientes': len(pendientes),
            'vencidos': sum(1 for h in pendientes if h.vencido_al_corte), 'severidades': severidades,
            'lista': mostrar}


MIN_COMENTARIO_OBSERVACION = 10


def _observacion_abierta(registro, hallazgo_id):
    from reg_construccion_base.models import Hallazgo
    if registro.concluido:
        raise ValidationError('El reporte ya está emitido: reábrelo para comentar observaciones.')
    h = next((x for x in _hallazgos_al_corte(registro) if x.pk == hallazgo_id), None)
    if h is None:
        raise ValidationError('Esa observación no pertenece a este reporte.')
    if h.estado == Hallazgo.Estado.CERRADO:
        raise ValidationError(f'{h.codigo} ya está cerrada: no se comenta.')
    return h


@transaction.atomic
def comentar_observacion(registro, hallazgo_id, texto, user):
    """Deja (o reemplaza) el comentario del reporte sobre una observación abierta, sin cerrarla. Devuelve el comentario."""
    from .models import ComentarioObservacion
    h = _observacion_abierta(registro, hallazgo_id)
    texto = ' '.join((texto or '').split()) if '\n' not in (texto or '') else '\n'.join(' '.join(l.split()) for l in texto.strip().splitlines())
    if len(texto) < MIN_COMENTARIO_OBSERVACION:
        raise ValidationError(f'Escribe el comentario (mínimo {MIN_COMENTARIO_OBSERVACION} caracteres): cómo va {h.codigo}, qué se hizo o qué falta.')
    comentario, _ = ComentarioObservacion.objects.update_or_create(
        hallazgo=h, informe=registro, defaults={'texto': texto[:2000], 'autor': user})
    return comentario


@transaction.atomic
def quitar_comentario_observacion(registro, hallazgo_id):
    from .models import ComentarioObservacion
    if registro.concluido:
        raise ValidationError('El reporte ya está emitido: reábrelo para cambiar los comentarios.')
    borrados, _ = ComentarioObservacion.objects.filter(hallazgo_id=hallazgo_id, informe=registro).delete()
    if not borrados:
        raise ValidationError('Esa observación no tiene comentario en este reporte.')


MAX_IMAGENES_CIERRE = 6
MIN_ARGUMENTO_CIERRE = 20


@transaction.atomic
def cerrar_observacion(registro, hallazgo_id, argumento, archivos, user, sin_imagenes=False):
    """Cierra una observación de campo desde el reporte: exige el argumento y al menos una imagen, salvo que se indique
    expresamente «sin imágenes». La fecha de cierre es el corte del reporte. Devuelve el cierre."""
    archivos = [] if sin_imagenes else archivos
    from reg_fotos import servicios as fotos_servicios
    from reg_construccion_base.models import Hallazgo
    from .models import CierreObservacion
    if registro.concluido:
        raise ValidationError('El reporte ya está emitido: reábrelo para cerrar observaciones.')
    h = next((x for x in _hallazgos_al_corte(registro) if x.pk == hallazgo_id), None)
    if h is None:
        raise ValidationError('Esa observación no pertenece a este reporte.')
    if h.estado == Hallazgo.Estado.CERRADO:
        cuando = f' el {h.cerrado_fecha:%d/%m/%Y}' if h.cerrado_fecha else ''
        despues = ', después del corte de este reporte' if h.cerrado_fecha and not h.cerrado_al_corte else ''
        raise ValidationError(f'{h.codigo} ya se cerró{cuando}{despues}.')
    argumento = ' '.join((argumento or '').split())
    if len(argumento) < MIN_ARGUMENTO_CIERRE:
        raise ValidationError(f'Escribe el argumento del cierre (mínimo {MIN_ARGUMENTO_CIERRE} caracteres): qué se verificó y por qué se cierra.')
    if not archivos and not sin_imagenes:
        raise ValidationError('Adjunta al menos una imagen que respalde el cierre, o marca «Sin imágenes».')
    if len(archivos) > MAX_IMAGENES_CIERRE:
        raise ValidationError(f'Un cierre admite hasta {MAX_IMAGENES_CIERRE} imágenes.')
    for a in archivos:
        try:
            fotos_servicios.validar_imagen(a)
        except ValidationError as exc:
            raise ValidationError(f'{a.name}: {exc.messages[0]}')
        a.seek(0)
    cierre = CierreObservacion.objects.create(hallazgo=h, informe=registro, argumento=argumento[:2000],
                                              estado_previo=h.estado, cerrado_por=user)
    for a in archivos:
        fotos_servicios.guardar_foto(a, autor=user, registro=registro, etapa=cierre.etapa_fotos, exigir_metadatos=False)
    h.estado, h.cerrado_en, h.cerrado_fecha = Hallazgo.Estado.CERRADO, None, registro.fecha
    h.save(update_fields=['estado', 'cerrado_en', 'cerrado_fecha', 'actualizado'])
    return cierre


@transaction.atomic
def editar_cierre(registro, hallazgo_id, argumento, archivos, quitar, user, sin_imagenes=False):
    """Corrige un cierre hecho desde este reporte (mientras no esté emitido): argumento, imágenes que se quitan (`quitar`,
    ids de foto) y nuevas. Mismas reglas que al cerrar; con «sin imágenes» se quitan todas. Devuelve el cierre."""
    from reg_fotos import servicios as fotos_servicios
    from .models import CierreObservacion
    if registro.concluido:
        raise ValidationError('El reporte ya está emitido: reábrelo para cambiar los cierres.')
    cierre = CierreObservacion.objects.select_related('hallazgo').filter(hallazgo_id=hallazgo_id, informe=registro).first()
    if cierre is None:
        raise ValidationError('Esa observación no se cerró desde este reporte.')
    argumento = ' '.join((argumento or '').split())
    if len(argumento) < MIN_ARGUMENTO_CIERRE:
        raise ValidationError(f'Escribe el argumento del cierre (mínimo {MIN_ARGUMENTO_CIERRE} caracteres): qué se verificó y por qué se cierra.')
    archivos = [] if sin_imagenes else archivos
    actuales = list(cierre.fotos())
    fuera = actuales if sin_imagenes else [f for f in actuales if str(f.pk) in set(quitar)]
    total = len(actuales) - len(fuera) + len(archivos)
    if not total and not sin_imagenes:
        raise ValidationError('El cierre necesita al menos una imagen, o marca «Sin imágenes».')
    if total > MAX_IMAGENES_CIERRE:
        raise ValidationError(f'Un cierre admite hasta {MAX_IMAGENES_CIERRE} imágenes.')
    for a in archivos:
        try:
            fotos_servicios.validar_imagen(a)
        except ValidationError as exc:
            raise ValidationError(f'{a.name}: {exc.messages[0]}')
        a.seek(0)
    cierre.argumento, cierre.cerrado_por = argumento[:2000], user
    cierre.save(update_fields=['argumento', 'cerrado_por'])
    for a in archivos:
        fotos_servicios.guardar_foto(a, autor=user, registro=registro, etapa=cierre.etapa_fotos, exigir_metadatos=False)
    for f in fuera:
        f.delete()
    return cierre


@transaction.atomic
def reabrir_observacion(registro, hallazgo_id):
    """Deshace un cierre hecho desde este mismo reporte mientras no esté emitido: la observación vuelve a su estado."""
    from .models import CierreObservacion
    if registro.concluido:
        raise ValidationError('El reporte ya está emitido: reábrelo para cambiar los cierres.')
    cierre = CierreObservacion.objects.select_related('hallazgo').filter(hallazgo_id=hallazgo_id, informe=registro).first()
    if cierre is None:
        raise ValidationError('Esa observación no se cerró desde este reporte.')
    h = cierre.hallazgo
    h.estado, h.cerrado_en, h.cerrado_fecha = cierre.estado_previo or h.Estado.ABIERTO, None, None
    h.save(update_fields=['estado', 'cerrado_en', 'cerrado_fecha', 'actualizado'])
    for f in cierre.fotos():
        f.delete()
    cierre.delete()
    return h


def corte_de_hoy(empresa, pg, hoy=None):
    """(fecha, desde): el corte de un reporte nuevo es **hoy**, nunca una fecha futura. `fecha` es None si hoy todavía no
    se puede (el contrato no ha empezado, o el último reporte ya cubre hoy); `desde` es el primer día en que se podrá."""
    hoy = hoy or date.today()
    ultimo = (RegGabineteBase.objects.filter(empresa=empresa, servicio_id=pg.servicio_id, is_deleted=False)
              .order_by('-fecha').values_list('fecha', flat=True).first())
    desde = ultimo + timedelta(days=1) if ultimo else pg.fecha_inicio
    return (hoy if hoy >= desde else None), desde


def inicio_de_periodo(pg, corte):
    previo = (RegGabineteBase.objects.filter(empresa_id=pg.empresa_id, servicio_id=pg.servicio_id, is_deleted=False,
                                             fecha__lt=corte).order_by('-fecha').values_list('fecha', flat=True).first())
    return previo + timedelta(days=1) if previo else min(pg.fecha_inicio, corte)


def avance_cargado(registro):
    """El supervisor ya cargó (o marcó «sin avance») el capítulo de avance físico de este reporte."""
    from django.contrib.contenttypes.models import ContentType
    from reg_actividades.models import DatoPaso
    return DatoPaso.objects.filter(content_type=ContentType.objects.get_for_model(type(registro)), object_id=registro.pk,
                                   paso_nombre='gb_avance_fisico', tiene_datos=True).exists()


def ajustar_estado_general(registro):
    """Si el estado general guardado quedó mejor que el análisis (cambiaron los volúmenes después), guarda el del
    análisis. Se llama al emitir: un reporte emitido ya no se recalcula."""
    from django.contrib.contenttypes.models import ContentType
    from reg_actividades.models import DatoPaso
    med = medicion(registro) if avance_cargado(registro) else None
    if med is None:
        return
    sugerido = med['estado_sugerido'][1]
    for dato in DatoPaso.objects.filter(content_type=ContentType.objects.get_for_model(type(registro)), object_id=registro.pk,
                                        paso_nombre__in=('gb_conclusiones', 'gb_periodo')):
        estado = (dato.datos or {}).get('estado_general_widget', {}).get('estado')
        if estado and calculo.estado_efectivo(estado, sugerido) != estado:
            dato.datos = {**dato.datos, 'estado_general_widget': {'estado': sugerido, 'sugerido': sugerido, 'justificacion': ''}}
            dato.save()


# Lo que un reporte nuevo trae del anterior del mismo servicio: {capítulo: {widget: campos}}.
HEREDADOS = {'gb_periodo': {'form_dinamico_widget': ('preocupaciones',)}}


def heredar_de_anterior(nuevo, anterior):
    """Copia a `nuevo` los campos de `HEREDADOS` del reporte `anterior`, para que se revisen. Quedan con `tiene_datos`
    apagado: aún no es algo que se haya cargado en este reporte (sigue eliminable como vacío y no habilita a emitir)."""
    from django.contrib.contenttypes.models import ContentType
    from reg_actividades.models import DatoPaso
    if anterior is None:
        return
    ct = ContentType.objects.get_for_model(type(nuevo))
    for dato in DatoPaso.objects.filter(content_type=ct, object_id=anterior.pk, paso_nombre__in=HEREDADOS):
        copia = {}
        for widget, campos in HEREDADOS[dato.paso_nombre].items():
            previos = (dato.datos or {}).get(widget, {})
            valores = {c: previos[c] for c in campos if previos.get(c)}
            if valores:
                copia[widget] = valores
        if copia:
            DatoPaso.objects.create(empresa_id=nuevo.empresa_id, content_type=ct, object_id=nuevo.pk,
                                    paso_nombre=dato.paso_nombre, datos=copia, tiene_datos=False)


def vacios_para_emitir(registro):
    """Títulos de los capítulos obligatorios sin NINGÚN dato: con alguno así no se puede emitir (parcial sí)."""
    from reg_actividades import servicios as pasos
    datos = pasos._datos_por_paso(registro)
    vacios = []
    for a in pasos.asignados_de(registro, 'gabinete-base'):
        bloques, _ = pasos.construir_paso(registro, 'gabinete-base', a.paso, datos.get(a.paso.nombre), None, False, datos)
        niveles = [b['nivel'] for b in bloques if not b['opcional']]
        dato = datos.get(a.paso.nombre)
        solo_heredado = dato is not None and not dato.tiene_datos and dato.paso_nombre in HEREDADOS
        if niveles and (solo_heredado or all(n <= 1 for n in niveles)):
            vacios.append(a.paso.titulo)
    return vacios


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
