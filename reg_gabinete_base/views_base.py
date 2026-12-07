"""Habilitar un proyecto y mantener su línea base: valores del contrato → ítems → cronograma → hitos → confirmar."""
from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from cuentas.capacidades import tiene_capacidad
from proyectos.eleccion_servicio import con_varios_servicios, nombre_con_servicio
from reg_base.acceso import acceso_tipo

from . import calculo, grafico, planilla, project, servicios
from .forms import DIAS, ValoresForm
from .views import pestanas
from .models import CLAVE, Hito, ItemContrato, ProyectoGabinete

PASOS_BASE = (('valores', 'Valores del contrato'), ('items', 'Ítems'), ('cronograma', 'Cronograma'),
              ('hitos', 'Hitos'), ('base', 'Resumen'))


def _ver(vista):
    return acceso_tipo(CLAVE, 'reg.gabinete_base.ver')(vista)


def _gestionar(vista):
    return acceso_tipo(CLAVE, 'reg.gabinete_base.ver', 'reg.gabinete_base.linea_base')(vista)


def _proyecto(request, pk):
    return get_object_or_404(ProyectoGabinete.objects.select_related('proyecto', 'servicio', 'contratista'),
                             pk=pk, empresa=request.empresa)


def _exigir_editable(pg):
    if not servicios.base_editable(pg):
        raise PermissionDenied


def _contexto(request, pg, paso):
    puede = tiene_capacidad(request.user, 'reg.gabinete_base.linea_base', request.empresa)
    editable = puede and servicios.base_editable(pg)
    return {'pg': pg, 'paso': paso, 'pasos_base': PASOS_BASE, 'editable': editable, 'puede_gestionar': puede,
            'revision': pg.habilitado, 'total_items': servicios.total_items(pg), 'n_items': pg.items.count()}


@_ver
def proyectos(request):
    empresa = request.empresa
    puede = tiene_capacidad(request.user, 'reg.gabinete_base.linea_base', empresa)
    lista = list(ProyectoGabinete.objects.filter(empresa=empresa).select_related('proyecto', 'servicio', 'contratista')
                 .prefetch_related('versiones', 'cambios'))
    for pg in lista:
        pg.n_versiones = len(pg.versiones.all())
        pg.por_aplicar = sum(1 for c in pg.cambios.all() if c.estado == 'aprobada' and c.linea_base_id is None)
    return render(request, 'reg_gabinete_base/base/proyectos.html', {
        'varios': con_varios_servicios(empresa),
        'pestanas': pestanas('linea_base', puede), 'lista': lista, 'puede_gestionar': puede, 'dias': DIAS, 'dia_corte': empresa.dia_corte_gabinete})


@require_POST
@_gestionar
def dia_corte(request):
    try:
        dia = int(request.POST.get('dia', ''))
    except ValueError:
        dia = -1
    if dia not in dict(DIAS):
        messages.error(request, 'Elige un día de la semana.')
    else:
        request.empresa.dia_corte_gabinete = dia
        request.empresa.save(update_fields=['dia_corte_gabinete', 'actualizada'])
        messages.success(request, f'Los informes nuevos se sugerirán con corte los {dict(DIAS)[dia].lower()}.')
    return redirect('reg_gabinete_base:proyectos')


@_gestionar
def habilitar(request):
    empresa = request.empresa
    inicial = {k: request.GET[k] for k in ('proyecto', 'servicio') if request.GET.get(k, '').isdigit()}
    form = ValoresForm(request.POST or None, initial=inicial, empresa=empresa,
                       puede_gestionar_servicios=tiene_capacidad(request.user, 'proyectos.manage', empresa))
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            pg = form.save()
        messages.success(request, f'Valores guardados. Carga ahora los ítems de {nombre_con_servicio(pg.proyecto, pg.servicio)}.')
        return redirect('reg_gabinete_base:items', pk=pg.pk)
    return render(request, 'reg_gabinete_base/base/valores.html', {'form': form, 'pg': None, 'paso': 'valores',
                                                                  'pasos_base': PASOS_BASE, 'editable': True})


@_ver
def valores(request, pk):
    pg = _proyecto(request, pk)
    ctx = _contexto(request, pg, 'valores')
    if request.method == 'POST':
        if not ctx['puede_gestionar']:
            raise PermissionDenied
        _exigir_editable(pg)
    form = ValoresForm(request.POST or None, instance=_proyecto(request, pk), empresa=request.empresa)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Valores del contrato guardados.')
        return redirect('reg_gabinete_base:items', pk=pk)
    return render(request, 'reg_gabinete_base/base/valores.html', {**ctx, 'form': form})


def _leer_items(request, pg):
    """(filas, errores) de la tabla editable. Cada fila: (id o None, campos)."""
    existentes = {str(i.pk): i for i in pg.items.all()}
    filas, errores, crudos = [], [], []
    for k in request.POST.getlist('fila'):
        v = lambda c, k=k: request.POST.get(f'{c}_{k}', '').strip()   # noqa: E731
        pk, descripcion, unidad = v('id'), v('descripcion'), v('unidad')
        if not (pk or descripcion or unidad or v('cantidad') or v('precio_unitario')):
            continue
        if pk and pk not in existentes:
            errores.append('Un ítem del formulario ya no existe: vuelve a cargar la página.')
            continue
        cantidad = planilla.numero(v('cantidad') or '0')
        precio = planilla.numero(v('precio_unitario') or '0')
        nombre = v('codigo') or descripcion[:30] or f'Fila {len(filas) + 1}'
        if not descripcion or not unidad:
            errores.append(f'{nombre}: faltan la descripción o la unidad.')
        if cantidad is None or precio is None:
            errores.append(f'{nombre}: cantidad o precio unitario no válidos.')
        crudos.append({'pk': pk, 'agrupador': v('agrupador'), 'codigo': v('codigo'), 'descripcion': descripcion,
                       'unidad': unidad, 'cantidad': v('cantidad'), 'precio_unitario': v('precio_unitario'),
                       'monto': None})
        filas.append((existentes.get(pk), {
            'agrupador': v('agrupador')[:120], 'codigo': v('codigo')[:30], 'descripcion': descripcion[:300],
            'unidad': unidad[:20], 'cantidad': cantidad, 'precio_unitario': precio}))
    return filas, errores, crudos


@_ver
def items(request, pk):
    pg = _proyecto(request, pk)
    ctx = _contexto(request, pg, 'items')
    escritos = None
    if request.method == 'POST':
        if not ctx['puede_gestionar']:
            raise PermissionDenied
        _exigir_editable(pg)
        filas, errores, crudos = _leer_items(request, pg)
        eliminar = {int(x) for x in request.POST.getlist('eliminar') if x.isdigit()}
        if eliminar & servicios.ids_congelados(pg):
            errores.append('Un ítem que ya está en la línea base no se elimina: deja su cantidad en 0.')
        if not errores:
            with transaction.atomic():
                pg.items.filter(pk__in=eliminar).delete()
                pg.hitos.filter(items__isnull=True).delete()   # un hito sin ítems no mide nada
                orden = pg.items.order_by('-orden').values_list('orden', flat=True).first() or 0
                for item, campos in filas:
                    if item is None:
                        orden += 1
                        ItemContrato.objects.create(base=pg, orden=orden, **campos)
                    elif item.pk not in eliminar and any(getattr(item, c) != x for c, x in campos.items()):
                        for c, x in campos.items():
                            setattr(item, c, x)
                        item.save()
            messages.success(request, 'Ítems guardados.')
            return redirect('reg_gabinete_base:items', pk=pk)
        messages.error(request, ' '.join(errores[:4]) + ' No se guardó nada.')
        escritos = crudos
    congelados = servicios.ids_congelados(pg)
    if escritos is None:
        lista = list(pg.items.all())
        for i in lista:
            i.congelado = i.pk in congelados
    else:
        lista = [{**f, 'congelado': f['pk'].isdigit() and int(f['pk']) in congelados} for f in escritos]
    return render(request, 'reg_gabinete_base/base/items.html', {
        **ctx, 'items': lista, 'diferencia': ctx['total_items'] - pg.presupuesto,
        'hay_apu': request.empresa.tiene_modulo('apu')})


@require_POST
@_gestionar
def importar(request, pk):
    """Importa la planilla desde Excel. Antes de habilitar puede reemplazar la planilla; después solo agrega."""
    pg = _proyecto(request, pk)
    _exigir_editable(pg)
    archivo = request.FILES.get('archivo')
    if archivo is None:
        messages.error(request, 'Elige el archivo Excel.')
        return redirect('reg_gabinete_base:items', pk=pk)
    try:
        nuevos = planilla.leer_excel(archivo)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
        return redirect('reg_gabinete_base:items', pk=pk)
    reemplazar = bool(request.POST.get('reemplazar')) and not pg.habilitado
    with transaction.atomic():
        if reemplazar:
            pg.hitos.all().delete()
            pg.items.all().delete()
        n = planilla.agregar(pg, nuevos)
    messages.success(request, f'{n} ítem(s) importados{" (planilla reemplazada)" if reemplazar else ""}.')
    return redirect('reg_gabinete_base:items', pk=pk)


@require_POST
@_gestionar
def importar_apu(request, pk):
    pg = _proyecto(request, pk)
    _exigir_editable(pg)
    if not request.empresa.tiene_modulo('apu'):
        raise Http404
    ya = {c for c in pg.items.values_list('codigo', flat=True) if c}
    nuevos = [i for i in planilla.desde_apu(pg.proyecto) if i['codigo'] not in ya]
    if not nuevos:
        messages.warning(request, 'No hay APU nuevos de este proyecto para copiar.')
    else:
        planilla.agregar(pg, nuevos)
        sin = sum(1 for i in nuevos if not i['cantidad'] or not i['precio_unitario'])
        if sin:
            messages.warning(request, f'{len(nuevos)} ítem(s) copiados de APU; {sin} sin cantidad o precio: complétalos '
                                      'con los valores del contrato.')
        else:
            messages.success(request, f'{len(nuevos)} ítem(s) copiados de APU. Revisa que cantidades y precios sean los del contrato.')
    return redirect('reg_gabinete_base:items', pk=pk)


@_gestionar
def plantilla_excel(request):
    resp = HttpResponse(planilla.plantilla_excel(),
                        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = 'attachment; filename="planilla-de-items.xlsx"'
    return resp


@_ver
def cronograma(request, pk):
    pg = _proyecto(request, pk)
    ctx = _contexto(request, pg, 'cronograma')
    lista = list(pg.items.all())
    if request.method == 'POST':
        if not ctx['puede_gestionar']:
            raise PermissionDenied
        _exigir_editable(pg)
        errores, cambios = [], []
        for i in lista:
            try:
                inicio, fin = (date.fromisoformat(t) if (t := request.POST.get(f'{c}_{i.pk}', '')) else None
                               for c in ('inicio', 'fin'))
            except ValueError:
                errores.append(f'{i.codigo or i.descripcion[:30]}: fecha no válida.')
                continue
            if inicio and fin and fin < inicio:
                errores.append(f'{i.codigo or i.descripcion[:30]}: el fin es anterior al inicio.')
            if (inicio, fin) != (i.inicio, i.fin):
                i.inicio, i.fin = inicio, fin
                cambios.append(i)
        if not errores:
            ItemContrato.objects.bulk_update(cambios, ['inicio', 'fin'])
            fuera = [i for i in lista if i.inicio and i.fin and (i.inicio < pg.fecha_inicio or i.fin > pg.fecha_fin)]
            if fuera:
                messages.warning(request, f'Cronograma guardado, pero {len(fuera)} ítem(s) quedan fuera del plazo.')
            else:
                messages.success(request, 'Cronograma guardado.')
            return redirect('reg_gabinete_base:cronograma', pk=pk)
        messages.error(request, ' '.join(errores[:4]) + ' No se guardó nada.')
    return render(request, 'reg_gabinete_base/base/cronograma.html',
                  {**ctx, 'items': lista, 'con_fechas': any(i.inicio or i.fin for i in lista)})


def _nombres(items, n=4):
    texto = ', '.join(i.codigo or i.descripcion[:40] for i in items[:n])
    return texto + (f' y otros {len(items) - n}' if len(items) > n else '')


@require_POST
@_gestionar
def importar_project(request, pk):
    """Inicio y fin de los ítems desde el XML de MS Project. Solo cambia las fechas de los ítems que coinciden."""
    pg = _proyecto(request, pk)
    _exigir_editable(pg)
    volver = redirect('reg_gabinete_base:cronograma', pk=pk)
    lista = list(pg.items.all())
    archivo = request.FILES.get('archivo')
    if not lista:
        messages.error(request, 'Primero carga los ítems de la planilla: el cronograma de Project solo les pone fechas.')
        return volver
    if archivo is None:
        messages.error(request, 'Elige el archivo XML exportado de MS Project.')
        return volver
    try:
        tareas = project.leer_xml(archivo)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
        return volver
    pares = project.emparejar([(i.pk, i.codigo, i.descripcion) for i in lista], tareas)
    cambios, sin_fechas = [], []
    for i in lista:
        tarea = pares.get(i.pk)
        if tarea is None:
            continue
        if not (tarea.inicio and tarea.fin):
            sin_fechas.append(i)
            continue
        if (i.inicio, i.fin) != (tarea.inicio, tarea.fin):
            i.inicio, i.fin = tarea.inicio, tarea.fin
            cambios.append(i)
    ItemContrato.objects.bulk_update(cambios, ['inicio', 'fin'])
    sin_tarea = [i for i in lista if i.pk not in pares]
    if not pares:
        messages.error(request, f'Ninguna tarea de Project coincide con los ítems ({len(tareas)} tareas leídas). Las '
                                'tareas deben llevar el código del ítem (en la EDT o al comienzo del nombre) o su misma '
                                'descripción.')
        return volver
    messages.success(request, f'Cronograma de Project aplicado: {len(pares) - len(sin_fechas)} de {len(lista)} ítem(s) '
                              f'con fechas ({len(cambios)} cambiaron).')
    if sin_tarea:
        messages.warning(request, f'{len(sin_tarea)} ítem(s) sin tarea en Project, conservan sus fechas: '
                                  f'{_nombres(sin_tarea)}.')
    if sin_fechas:
        messages.warning(request, f'{len(sin_fechas)} ítem(s) tienen tarea en Project pero sin fechas: '
                                  f'{_nombres(sin_fechas)}.')
    fuera = [i for i in lista if i.inicio and i.fin and (i.inicio < pg.fecha_inicio or i.fin > pg.fecha_fin)]
    if fuera:
        messages.warning(request, f'{len(fuera)} ítem(s) quedan fuera del plazo del contrato '
                                  f'({pg.fecha_inicio:%d/%m/%Y} – {pg.fecha_fin:%d/%m/%Y}): {_nombres(fuera)}.')
    return volver


@_ver
def hitos(request, pk):
    pg = _proyecto(request, pk)
    ctx = _contexto(request, pg, 'hitos')
    lista = list(pg.items.all())
    if request.method == 'POST':
        if not ctx['puede_gestionar']:
            raise PermissionDenied
        _exigir_editable(pg)
        nombre = request.POST.get('nombre', '').strip()[:150]
        elegidos = {int(x) for x in request.POST.getlist('item') if x.isdigit()} & {i.pk for i in lista}
        if not elegidos:
            messages.error(request, 'Marca al menos un ítem o un capítulo completo.')
        else:
            if not nombre:   # sin nombre: el del único ítem o el del capítulo común
                marcados = [i for i in lista if i.pk in elegidos]
                grupos = {i.agrupador for i in marcados}
                if len(marcados) == 1:
                    nombre = marcados[0].descripcion[:150]
                elif len(grupos) == 1 and '' not in grupos:
                    nombre = grupos.pop()
            if not nombre:
                messages.error(request, 'Escribe el nombre del hito.')
            else:
                with transaction.atomic():
                    orden = pg.hitos.order_by('-orden').values_list('orden', flat=True).first() or 0
                    Hito.objects.create(base=pg, nombre=nombre, orden=orden + 1).items.set(elegidos)
                messages.success(request, f'Hito «{nombre}» agregado.')
                return redirect('reg_gabinete_base:hitos', pk=pk)
    grupos = {}
    for i in lista:
        grupos.setdefault(i.agrupador, []).append(i)
    marcados = []
    for h in pg.hitos.prefetch_related('items'):
        suyos = list(h.items.all())
        fechas = [i.fin for i in suyos if i.fin]
        marcados.append({'h': h, 'items': suyos, 'fecha': max(fechas) if fechas else None,
                         'monto': sum((i.monto for i in suyos), calculo.CERO)})
    return render(request, 'reg_gabinete_base/base/hitos.html', {**ctx, 'grupos': grupos.items(), 'hitos': marcados})


@require_POST
@_gestionar
def hito_eliminar(request, pk, hito_id):
    pg = _proyecto(request, pk)
    _exigir_editable(pg)
    hito = get_object_or_404(Hito, pk=hito_id, base=pg)
    hito.delete()
    messages.success(request, f'Hito «{hito.nombre}» eliminado.')
    return redirect('reg_gabinete_base:hitos', pk=pk)


@_ver
def linea_base(request, pk):
    pg = _proyecto(request, pk)
    ctx = _contexto(request, pg, 'base')
    foto = servicios.foto_base(pg)
    completos = [i for i in foto['items'] if i['inicio'] and i['fin']]
    curva_svg = ''
    if completos:
        curva_svg = grafico.svg_curva(calculo.curva_s({**foto, 'items': completos}, []))
    return render(request, 'reg_gabinete_base/base/resumen.html', {
        **ctx, 'errores': servicios.errores_para_confirmar(pg, pg.habilitado) if ctx['editable'] else [],
        'diferencia': ctx['total_items'] - pg.presupuesto, 'curva_svg': curva_svg,
        'versiones': pg.versiones.select_related('creado_por').prefetch_related('cambios').order_by('-version'),
        'por_aplicar': servicios.cambios_por_aplicar(pg), 'n_hitos': pg.hitos.count(),
        'hoy': date.today()})


@require_POST
@_gestionar
def confirmar(request, pk):
    pg = _proyecto(request, pk)
    _exigir_editable(pg)
    if servicios.total_items(pg) != pg.presupuesto and not request.POST.get('aceptar_diferencia'):
        messages.error(request, 'La suma de los ítems no cuadra con el presupuesto del contrato: revísala y confirma.')
        return redirect('reg_gabinete_base:linea_base', pk=pk)
    try:
        desde = date.fromisoformat(request.POST.get('vigente_desde', '')) if pg.habilitado else None
    except ValueError:
        desde = None
    try:
        version = servicios.confirmar_base(pg, request.user, request.POST.get('motivo', ''), desde)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
        return redirect('reg_gabinete_base:linea_base', pk=pk)
    if version.version:
        messages.success(request, f'Versión {version.version} de la línea base confirmada.')
    else:
        messages.success(request, f'{nombre_con_servicio(pg.proyecto, pg.servicio)} quedó habilitado: ya puedes crear su '
                                  'primer informe semanal.')
    return redirect('reg_gabinete_base:linea_base', pk=pk)


@require_POST
@_gestionar
def deshabilitar(request, pk):
    """Descarta una habilitación a medias (sin confirmar)."""
    pg = _proyecto(request, pk)
    if pg.habilitado:
        raise PermissionDenied
    with transaction.atomic():
        pg.hitos.all().delete()
        pg.delete()
    messages.success(request, 'Habilitación descartada.')
    return redirect('reg_gabinete_base:proyectos')
