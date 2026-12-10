"""Habilitar un proyecto y mantener su línea base: valores del contrato → ítems → cronograma → hitos → confirmar."""
from datetime import date
from functools import wraps

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from cuentas.capacidades import tiene_capacidad
from proyectos.eleccion_servicio import con_varios_servicios, nombre_con_servicio
from reg_base import habilitacion
from reg_base.acceso import acceso_tipo

from . import calculo, grafico, planilla, project, servicios
from .forms import DIAS, ActualizacionForm, ValoresForm
from .views import pestanas
from .models import CLAVE, ActualizacionBase, Hito, ItemContrato, ProyectoGabinete
from .templatetags.gabinete import dinero

PASOS_BASE = (('valores', 'Valores del contrato'), ('items', 'Ítems'), ('cronograma', 'Cronograma'),
              ('hitos', 'Hitos'), ('base', 'Resumen'))


def _ver(vista):
    return acceso_tipo(CLAVE, 'reg.gabinete_base.ver')(vista)


def _gestionar(vista):
    return acceso_tipo(CLAVE, 'reg.gabinete_base.ver', 'reg.gabinete_base.linea_base')(vista)


def coordina(request):
    """La capacidad de Coordinador: todas las líneas base y el día de corte."""
    return tiene_capacidad(request.user, 'reg.gabinete_base.linea_base', request.empresa)


def libres_para(request):
    """Servicios habilitados para Gabinete sin línea base que la persona puede preparar: todos para el Coordinador;
    los de su equipo para el supervisor del servicio."""
    qs = habilitacion.servicios_habilitados(request.empresa, 'gabinete').filter(gabinete__isnull=True)
    if coordina(request):
        return qs
    return qs.filter(pk__in=habilitacion.servicios_supervisados(request.user, request.empresa, 'gabinete').values('pk'))


def puede_base(request, servicio_id):
    """Llena la línea base del servicio: el Coordinador y el supervisor del equipo del servicio."""
    return coordina(request) or habilitacion.servicios_supervisados(
        request.user, request.empresa, 'gabinete').filter(pk=servicio_id).exists()


def _gestionar_pg(vista):
    """Acciones sobre la línea base de un servicio (`pk` = ProyectoGabinete): Coordinador o supervisor del equipo."""
    @wraps(vista)
    def envuelta(request, pk, *args, **kwargs):
        if not puede_base(request, _proyecto(request, pk).servicio_id):
            raise PermissionDenied
        return vista(request, pk, *args, **kwargs)
    return _ver(envuelta)


def _proyecto(request, pk):
    return get_object_or_404(ProyectoGabinete.objects.select_related('proyecto', 'servicio', 'contratista'),
                             pk=pk, empresa=request.empresa)


def _exigir_editable(pg):
    if not servicios.base_editable(pg):
        raise PermissionDenied


def _pasos_estado(pg):
    """[(clave, nombre, estado, detalle)] de los pasos de la línea base, para la cabecera."""
    estados = servicios.estado_pasos(pg)
    return [(clave, nombre, *estados[clave]) for clave, nombre in PASOS_BASE]


def _contexto(request, pg, paso):
    puede = puede_base(request, pg.servicio_id)
    editable = puede and servicios.base_editable(pg)
    return {'pg': pg, 'paso': paso, 'pasos_base': PASOS_BASE, 'editable': editable, 'puede_gestionar': puede,
            'revision': pg.habilitado, 'actualizacion': servicios.actualizacion_abierta(pg) if pg.habilitado else None,
            'puede_aprobar': coordina(request), 'total_items': servicios.total_items(pg), 'n_items': pg.items.count(),
            'pasos_estado': _pasos_estado(pg),
            'version_texto': servicios.texto_version(servicios.version_vigente(pg)) if pg.habilitado else ''}


@_ver
def proyectos(request):
    empresa = request.empresa
    puede = tiene_capacidad(request.user, 'reg.gabinete_base.linea_base', empresa)
    lista = list(ProyectoGabinete.objects.filter(empresa=empresa).select_related('proyecto', 'servicio', 'contratista')
                 .prefetch_related('versiones'))
    for pg in lista:
        pg.n_versiones = len(pg.versiones.all())
    # Servicios habilitados para Gabinete en Reportes → Proyectos que aún no tienen línea base.
    pendientes = list(habilitacion.servicios_habilitados(empresa, 'gabinete').filter(gabinete__isnull=True)
                      .select_related('proyecto', 'contratista').order_by('proyecto__nombre', 'orden', 'pk'))
    return render(request, 'reg_gabinete_base/base/proyectos.html', {
        'pendientes': pendientes, 'puede_habilitar': tiene_capacidad(request.user, 'reg.proyectos.habilitar', empresa),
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
        messages.success(request, f'Los reportes nuevos se sugerirán con corte los {dict(DIAS)[dia].lower()}.')
    return redirect('reg_gabinete_base:proyectos')


def _servicio_de_entrada(libres, inicial):
    """El servicio desde el que se entró (`?servicio=`, o `?proyecto=` con un solo servicio libre), o None."""
    qs = libres.select_related('proyecto', 'contratista')
    if inicial.get('proyecto'):
        qs = qs.filter(proyecto_id=inicial['proyecto'])
    if inicial.get('servicio'):
        return qs.filter(pk=inicial['servicio']).first()
    if inicial.get('proyecto'):
        unicos = list(qs[:2])
        return unicos[0] if len(unicos) == 1 else None
    return None


@_ver
def habilitar(request):
    """Preparar la línea base de un servicio (sus valores del contrato): Coordinador o supervisor del servicio."""
    empresa = request.empresa
    libres = libres_para(request)
    if not coordina(request) and not libres.exists():
        raise PermissionDenied
    inicial = {k: request.GET[k] for k in ('proyecto', 'servicio') if request.GET.get(k, '').isdigit()}
    servicio = _servicio_de_entrada(libres, inicial)
    form = ValoresForm(request.POST or None, initial=inicial, empresa=empresa, libres=libres, servicio=servicio,
                       puede_gestionar_servicios=tiene_capacidad(request.user, 'reg.proyectos.habilitar', empresa))
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            pg = form.save()
        messages.success(request, f'Valores guardados. Carga ahora los ítems de {nombre_con_servicio(pg.proyecto, pg.servicio)}.')
        return redirect('reg_gabinete_base:items', pk=pg.pk)
    return render(request, 'reg_gabinete_base/base/valores.html', {
        'form': form, 'pg': None, 'paso': 'valores', 'pasos_base': PASOS_BASE, 'editable': True, 'destino': servicio,
        'pasos_estado': _pasos_estado(None),
        'destino_varios': servicio is not None and servicio.proyecto.servicios.count() > 1,
        'sin_servicios': servicio is None and not form.fields['proyecto'].queryset.exists(),
        'puede_habilitar': tiene_capacidad(request.user, 'reg.proyectos.habilitar', empresa)})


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
        return redirect('reg_gabinete_base:items' if request.POST.get('continuar') else 'reg_gabinete_base:valores', pk=pk)
    return render(request, 'reg_gabinete_base/base/valores.html', {
        **ctx, 'form': form})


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
        congelados = servicios.ids_congelados(pg)
        if eliminar & congelados:
            errores.append('Un ítem que ya está en la línea base no se elimina: deja su cantidad en 0.')
        cambiados = [servicios.etiqueta_item(i) for i, campos in filas
                     if i is not None and i.pk in congelados and campos['precio_unitario'] not in (None, i.precio_unitario)]
        if cambiados:
            errores.append('El precio unitario de un ítem que ya está en la línea base no se cambia aquí ('
                           + ', '.join(cambiados[:4]) + '). Si cambió, deja ese ítem en cantidad 0 y agrega uno nuevo.')
        repetidos = planilla.codigos_repetidos([campos for i, campos in filas if i is None or i.pk not in eliminar])
        if repetidos:
            errores.append('Un código no puede estar en dos ítems: ' + ', '.join(repetidos[:6]) + '.')
        if not errores:
            with transaction.atomic():
                pg.items.filter(pk__in=eliminar).delete()
                pg.hitos.filter(items__isnull=True, fecha__isnull=True).delete()   # sin ítems ni fecha propia no mide nada
                for item, campos in filas:
                    if item is None:
                        servicios.insertar_item(pg, campos)   # va tras el último ítem de su grupo
                    elif item.pk not in eliminar and any(getattr(item, c) != x for c, x in campos.items()):
                        for c, x in campos.items():
                            setattr(item, c, x)
                        item.save()
            messages.success(request, 'Ítems guardados.')
            return redirect('reg_gabinete_base:cronograma' if request.POST.get('continuar') else 'reg_gabinete_base:items', pk=pk)
        messages.error(request, ' '.join(errores[:4]) + ' No se guardó nada.')
        escritos = crudos
    congelados = servicios.ids_congelados(pg)
    if escritos is None:
        lista = list(pg.items.all())
        for i in lista:
            i.congelado = i.pk in congelados
    else:
        lista = [{**f, 'congelado': f['pk'].isdigit() and int(f['pk']) in congelados} for f in escritos]
    marcas = servicios.marcas_de_actualizacion(pg, ('codigo', 'descripcion', 'unidad', 'agrupador', 'cantidad'))
    for i in lista:   # filas del formulario (objetos) o reescritas tras un error (dicts)
        pk = i['pk'] if isinstance(i, dict) else i.pk
        marca = marcas.get(int(pk), ('', '')) if str(pk).isdigit() else ('', '')
        if isinstance(i, dict):
            i['marca'], i['marca_detalle'] = marca
        else:
            i.marca, i.marca_detalle = marca
    grupos = list(dict.fromkeys(g for g in ((i['agrupador'] if isinstance(i, dict) else i.agrupador) for i in lista) if g))
    return render(request, 'reg_gabinete_base/base/items.html', {
        **ctx, 'items': lista, 'grupos': grupos, 'diferencia': ctx['total_items'] - pg.presupuesto,
        'hay_apu': request.empresa.tiene_modulo('apu')})


@require_POST
@_gestionar_pg
def importar(request, pk):
    """Importa la planilla desde Excel (`servicios.importar_planilla`): agrega los ítems que no existen y, en los que ya
    existen (mismo código), actualiza solo la cantidad. El Excel no tiene que traer todos los ítems. Lo que traiga distinto
    (descripción, unidad, precio unitario) no se cambia: se avisa."""
    pg = _proyecto(request, pk)
    _exigir_editable(pg)
    archivo = request.FILES.get('archivo')
    if archivo is None:
        messages.error(request, 'Elige el archivo Excel.')
        return redirect('reg_gabinete_base:items', pk=pk)
    avisos = []
    try:
        nuevos = planilla.leer_excel(archivo, avisos)
        servicios.validar_codigos_de_planilla(nuevos)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
        return redirect('reg_gabinete_base:items', pk=pk)
    resumen = servicios.importar_planilla(pg, nuevos)
    partes = [f'{len(resumen["nuevos"])} ítem(s) nuevos', f'{resumen["actualizados"]} con la cantidad actualizada']
    if resumen['sin_cambios']:
        partes.append(f'{resumen["sin_cambios"]} sin cambios')
    messages.success(request, 'Planilla importada: ' + ', '.join(partes) + '. Los ítems que el Excel no menciona se dejaron como estaban.')
    d = resumen['distintos']

    def lista(filas, formato):
        return '; '.join(formato(f) for f in filas[:5]) + ('…' if len(filas) > 5 else '')
    if d['descripcion']:
        messages.warning(request, f'El Excel trae otra descripción en {len(d["descripcion"])} ítem(s) que ya existen; no se cambió '
                                  f'(la importación solo actualiza cantidades): '
                                  + lista(d['descripcion'], lambda f: f'{f[0]} → «{f[1][:40]}»') + '.')
    if d['unidad']:
        messages.warning(request, f'El Excel trae otra unidad en {len(d["unidad"])} ítem(s); no se cambió, y la cantidad se importó '
                                  f'tal cual: ' + lista(d['unidad'], lambda f: f'{f[0]} → «{f[1]}»') + '. Revisa que sean comparables.')
    if d['precio']:
        messages.warning(request, f'El Excel trae otro precio unitario en {len(d["precio"])} ítem(s); no se cambió '
                                  f'(la importación solo actualiza cantidades): '
                                  + lista(d['precio'], lambda f: f'{f[0]}: {dinero(f[1])} → {dinero(f[2])}')
                         + '. Si el precio de un ítem de la línea base cambió, deja ese ítem en cantidad 0 y agrega uno nuevo.')
    for aviso in avisos:
        messages.warning(request, aviso)
    return redirect('reg_gabinete_base:items', pk=pk)


@require_POST
@_gestionar_pg
def importar_apu(request, pk):
    pg = _proyecto(request, pk)
    _exigir_editable(pg)
    if not request.empresa.tiene_modulo('apu'):
        raise Http404
    ya = {planilla.clave_codigo(c) for c in pg.items.values_list('codigo', flat=True) if c}
    nuevos = [i for i in planilla.desde_apu(pg.proyecto) if planilla.clave_codigo(i['codigo']) not in ya]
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


@_ver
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
            return redirect('reg_gabinete_base:hitos' if request.POST.get('continuar') else 'reg_gabinete_base:cronograma', pk=pk)
        messages.error(request, ' '.join(errores[:4]) + ' No se guardó nada.')
    completos = [i for i in lista if i.inicio and i.fin]
    fin_cronograma = max((i.fin for i in completos), default=None)
    marcas = servicios.marcas_de_actualizacion(pg, ('inicio', 'fin'))   # solo cuentan las fechas
    for i in lista:
        i.marca, i.marca_detalle = marcas.get(i.pk, ('', ''))
    return render(request, 'reg_gabinete_base/base/cronograma.html', {
        **ctx, 'items': lista, 'con_fechas': any(i.inicio or i.fin for i in lista),
        'n_con_fechas': len(completos), 'n_sin_fechas': len(lista) - len(completos), 'fin_cronograma': fin_cronograma,
        'fuera_de_plazo': bool(fin_cronograma and fin_cronograma > pg.fecha_fin)})


def _nombres(items, n=4):
    texto = ', '.join(i.codigo or i.descripcion[:40] for i in items[:n])
    return texto + (f' y otros {len(items) - n}' if len(items) > n else '')


@require_POST
@_gestionar_pg
def importar_project(request, pk):
    """Inicio y fin de los ítems desde el XML de MS Project. Solo cambia las fechas de los ítems que coinciden."""
    return _importar_fechas(request, pk, 'Project', project.leer_xml, 'Elige el archivo XML exportado de MS Project.')


@require_POST
@_gestionar_pg
def importar_cronograma_excel(request, pk):
    """Inicio y fin de los ítems desde un Excel (Código o Descripción, Inicio, Fin). Igual que con Project."""
    return _importar_fechas(request, pk, 'Excel', planilla.leer_cronograma_excel,
                            'Elige el archivo Excel con las columnas Inicio y Fin.')


@_ver
def plantilla_cronograma(request, pk):
    """Excel con los ítems de la línea base para llenar Inicio y Fin (y volver a subirlo)."""
    pg = _proyecto(request, pk)
    resp = HttpResponse(planilla.plantilla_cronograma(pg),
                        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = 'attachment; filename="cronograma.xlsx"'
    return resp


def _importar_fechas(request, pk, origen, leer, falta_archivo):
    """Aplica inicio y fin de las tareas leídas (`leer(archivo)` → [project.Tarea]) a los ítems que les corresponden
    (`project.emparejar`). Igual que al importar ítems: el archivo no tiene que traerlos todos; solo cambian las fechas de lo
    que identifica, lo que no menciona se queda como está y se avisa de lo que no coincide con ningún ítem."""
    pg = _proyecto(request, pk)
    _exigir_editable(pg)
    volver = redirect('reg_gabinete_base:cronograma', pk=pk)
    lista = list(pg.items.all())
    archivo = request.FILES.get('archivo')
    if not lista:
        messages.error(request, f'Primero carga los ítems de la planilla: el cronograma de {origen} solo les pone fechas.')
        return volver
    if archivo is None:
        messages.error(request, falta_archivo)
        return volver
    try:
        tareas = leer(archivo)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
        return volver
    pares = project.emparejar([(i.pk, i.codigo, i.descripcion) for i in lista], tareas)
    fila = 'tarea de Project' if origen == 'Project' else 'fila del Excel'
    if not pares:
        messages.error(request, f'Ninguna {fila} coincide con los ítems ({len(tareas)} leídas). Deben llevar el '
                                'código del ítem o su misma descripción.')
        return volver
    por_tarea = {}
    for i in lista:
        if i.pk in pares:
            por_tarea.setdefault(id(pares[i.pk]), []).append(i)
    compartidas = [its for its in por_tarea.values() if len(its) > 1]
    if compartidas:   # una fila del archivo debe identificar un solo ítem (como un código, que es de un solo ítem)
        messages.error(request, f'Una misma {fila} coincide con dos ítems ({"; ".join(_nombres(its, 3) for its in compartidas[:3])}): '
                                'corrige los códigos o las descripciones. No se importó nada.')
        return volver
    cambios, sin_fechas, sin_cambios = [], [], 0
    for i in lista:
        tarea = pares.get(i.pk)
        if tarea is None:
            continue
        if not (tarea.inicio and tarea.fin):
            sin_fechas.append(i)
        elif (i.inicio, i.fin) != (tarea.inicio, tarea.fin):
            i.inicio, i.fin = tarea.inicio, tarea.fin
            cambios.append(i)
        else:
            sin_cambios += 1
    ItemContrato.objects.bulk_update(cambios, ['inicio', 'fin'])
    usadas = {id(t) for t in pares.values()}
    sin_item = [t for t in tareas if not t.resumen and id(t) not in usadas]
    partes = [f'{len(cambios)} ítem(s) con fechas nuevas']
    if sin_cambios:
        partes.append(f'{sin_cambios} sin cambios')
    messages.success(request, f'Cronograma de {origen} aplicado: ' + ', '.join(partes)
                              + '. Los ítems que el archivo no menciona se dejaron como estaban.')
    if sin_item:
        messages.warning(request, f'{len(sin_item)} {fila.split(" ")[0]}(s) del archivo no coinciden con ningún ítem y se '
                                  'ignoraron (el cronograma no crea ítems): '
                                  + '; '.join(t.nombre[:40] for t in sin_item[:5]) + ('…' if len(sin_item) > 5 else '') + '.')
    if sin_fechas:
        messages.warning(request, f'{len(sin_fechas)} ítem(s) tienen {fila} pero sin fechas: {_nombres(sin_fechas)}.')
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
        if request.POST.get('accion') == 'por_grupo':
            return _hitos_por_grupo(request, pg, lista)
        editando = get_object_or_404(Hito, pk=request.POST['editar'], base=pg) if request.POST.get('editar', '').isdigit() else None
        if request.POST.get('tipo') == 'contrato':
            return _hito_de_contrato(request, pg, editando)
        nombre = request.POST.get('nombre', '').strip()[:150]
        elegidos = {int(x) for x in request.POST.getlist('item') if x.isdigit()} & {i.pk for i in lista}
        if not elegidos:
            messages.error(request, 'Marca al menos un ítem o un grupo completo.')
        else:
            if not nombre:   # sin nombre: el del único ítem o el del grupo común
                marcados = [i for i in lista if i.pk in elegidos]
                grupos = {i.agrupador for i in marcados}
                if len(marcados) == 1:
                    nombre = marcados[0].descripcion[:150]
                elif len(grupos) == 1 and '' not in grupos:
                    nombre = grupos.pop()
            if not nombre:
                messages.error(request, 'Escribe el nombre del hito: los ítems marcados son de varios grupos.')
            elif editando is not None:
                if not editando.items.exists():   # uno con fecha propia no pasa a ser de ítems
                    messages.error(request, 'Un hito con fecha propia se edita con su nombre y su fecha.')
                    return redirect(reverse('reg_gabinete_base:hitos', args=[pk]) + f'?editar={editando.pk}')
                with transaction.atomic():
                    editando.nombre = nombre
                    editando.save(update_fields=['nombre'])
                    editando.items.set(elegidos)
                messages.success(request, f'Hito «{nombre}» actualizado.')
                return redirect('reg_gabinete_base:hitos', pk=pk)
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
    congelados = servicios.ids_hitos_congelados(pg)
    cambios_hitos = servicios.marcas_hitos(pg)
    editar = request.POST.get('editar') or request.GET.get('editar') or ''
    editando = pg.hitos.filter(pk=editar).first() if editar.isdigit() and ctx['editable'] else None
    for h in pg.hitos.prefetch_related('items'):
        suyos = list(h.items.all())
        if not suyos:   # de contrato: fecha propia, sin monto
            marcados.append({'h': h, 'items': [], 'contrato': True, 'fecha': h.fecha, 'monto': None, 'pct': None,
                             'congelado': h.pk in congelados, 'marca': cambios_hitos.get(h.pk, ('', '')),
                             'fuera': bool(h.fecha and h.fecha > pg.fecha_fin), 'sin_fechas': not h.fecha})
            continue
        fechas = [i.fin for i in suyos if i.fin]
        monto = sum((i.monto for i in suyos), calculo.CERO)
        fecha = max(fechas) if fechas else None
        marcados.append({'h': h, 'items': suyos, 'contrato': False, 'fecha': fecha, 'monto': monto,
                         'congelado': h.pk in congelados, 'marca': cambios_hitos.get(h.pk, ('', '')),
                         'pct': calculo.porcentaje(monto, pg.presupuesto),
                         'fuera': bool(fecha and fecha > pg.fecha_fin), 'sin_fechas': len(fechas) < len(suyos)})
    marcados.sort(key=lambda m: (m['fecha'] is None, m['fecha'] or pg.fecha_fin, m['h'].orden))
    en_hitos = {i.pk for m in marcados for i in m['items']}
    cubierto = sum((i.monto for i in lista if i.pk in en_hitos), calculo.CERO)
    ya = {frozenset(i.pk for i in m['items']) for m in marcados if m['items']}
    return render(request, 'reg_gabinete_base/base/hitos.html', {
        **ctx, 'grupos': grupos.items(), 'hitos': marcados,
        'cubierto': cubierto, 'pct_cubierto': calculo.porcentaje(cubierto, ctx['total_items']),
        'ultimo': next((m for m in reversed(marcados) if m['fecha']), None),
        'grupos_sin_hito': sum(1 for g, its in grupos.items() if g and frozenset(i.pk for i in its) not in ya),
        'editando': editando, 'editando_items': set(editando.items.values_list('pk', flat=True)) if editando else set(),
        'editando_contrato': bool(editando and not editando.items.exists()),
        'tipo': 'contrato' if (editando and not editando.items.exists()) or (
            not editando and (request.POST.get('tipo') or request.GET.get('tipo')) == 'contrato') else 'items'})


def _hito_de_contrato(request, pg, editando=None):
    """Hito con fecha propia, sin ítems (aprobación de planos, entrega de otro contratista…): nombre y fecha. Con
    `editando` cambia ese hito (su cumplimiento ya marcado se conserva)."""
    nombre = ' '.join(request.POST.get('nombre', '').split())[:150]
    try:
        fecha = date.fromisoformat(request.POST.get('fecha', ''))
    except ValueError:
        fecha = None
    if not nombre or fecha is None:
        messages.error(request, 'Un hito con fecha propia necesita nombre y fecha programada.')
        return redirect(reverse('reg_gabinete_base:hitos', args=[pg.pk]) + (f'?editar={editando.pk}' if editando else '?tipo=contrato'))
    if editando is not None:
        if editando.items.exists():
            messages.error(request, 'Un hito con ítems se edita marcando sus ítems.')
            return redirect(reverse('reg_gabinete_base:hitos', args=[pg.pk]) + f'?editar={editando.pk}')
        editando.nombre, editando.fecha = nombre, fecha
        editando.save(update_fields=['nombre', 'fecha'])
        texto = f'Hito «{nombre}» actualizado: {fecha:%d/%m/%Y}.'
    else:
        with transaction.atomic():
            orden = pg.hitos.order_by('-orden').values_list('orden', flat=True).first() or 0
            Hito.objects.create(base=pg, nombre=nombre, fecha=fecha, orden=orden + 1)
        texto = f'Hito «{nombre}» agregado para el {fecha:%d/%m/%Y}.'
    if not pg.fecha_inicio <= fecha <= pg.fecha_fin:
        messages.warning(request, texto + f' Queda fuera del plazo del contrato ({pg.fecha_inicio:%d/%m/%Y} – '
                                          f'{pg.fecha_fin:%d/%m/%Y}).')
    else:
        messages.success(request, texto)
    return redirect('reg_gabinete_base:hitos', pk=pg.pk)


def _hitos_por_grupo(request, pg, lista):
    """Un hito por grupo de la planilla, con todos sus ítems. Salta los grupos que ya tienen un hito igual."""
    grupos = {}
    for i in lista:
        if i.agrupador:
            grupos.setdefault(i.agrupador, []).append(i.pk)
    ya = {frozenset(h.items.values_list('pk', flat=True)) for h in pg.hitos.all()}
    nuevos = [(g, ids) for g, ids in grupos.items() if frozenset(ids) not in ya]
    if not nuevos:
        messages.info(request, 'Cada grupo ya tiene su hito.' if grupos else 'Los ítems no tienen grupo.')
        return redirect('reg_gabinete_base:hitos', pk=pg.pk)
    with transaction.atomic():
        orden = pg.hitos.order_by('-orden').values_list('orden', flat=True).first() or 0
        for n, (grupo, ids) in enumerate(nuevos, start=1):
            Hito.objects.create(base=pg, nombre=grupo[:150], orden=orden + n).items.set(ids)
    messages.success(request, f'{len(nuevos)} hito(s) agregados, uno por grupo.')
    return redirect('reg_gabinete_base:hitos', pk=pg.pk)


@require_POST
@_gestionar_pg
def hito_eliminar(request, pk, hito_id):
    pg = _proyecto(request, pk)
    _exigir_editable(pg)
    hito = get_object_or_404(Hito, pk=hito_id, base=pg)
    if hito.pk in servicios.ids_hitos_congelados(pg):
        texto = 'Un hito que ya está en la línea base no se elimina: los reportes guardan su cumplimiento.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': False, 'message': texto}, status=409)
        messages.error(request, texto)
        return redirect('reg_gabinete_base:hitos', pk=pk)
    hito.delete()
    texto = f'Hito «{hito.nombre}» eliminado. Sus ítems no cambian.'
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':   # la página quita la fila sin recargar
        return JsonResponse({'ok': True, 'message': texto})
    messages.success(request, texto)
    return redirect('reg_gabinete_base:hitos', pk=pk)


@_ver
def continuar(request, pk):
    """Volver a una línea base en preparación: abre el primer paso que no está completo (el Resumen si todos lo están)."""
    pg = _proyecto(request, pk)
    if puede_base(request, pg.servicio_id) and servicios.base_editable(pg):
        estados = servicios.estado_pasos(pg)
        for clave, _nombre in PASOS_BASE:
            if clave != 'base' and estados[clave][0] != 'ok':
                return redirect(f'reg_gabinete_base:{clave}', pk=pk)
    return redirect('reg_gabinete_base:linea_base', pk=pk)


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
        'avisos': servicios.avisos_de_base(pg) if ctx['editable'] else [],
        'diferencia': ctx['total_items'] - pg.presupuesto, 'curva_svg': curva_svg,
        'versiones': pg.versiones.select_related('creado_por', 'actualizacion').order_by('-version'),
        'n_hitos': pg.hitos.count(),
        'desde_minimo': servicios.fecha_minima_version(pg) if pg.habilitado else None,
        'diferencias': servicios.diferencias(pg.versiones.order_by('-version').first(), pg) if ctx['actualizacion'] else None,
        'cambios_atendidos': ctx['actualizacion'].cambios.all() if ctx['actualizacion'] else [],
        'hoy': date.today()})


@require_POST
@_gestionar_pg
def confirmar(request, pk):
    """Confirma la línea base INICIAL. Una versión nueva solo sale de una actualización aprobada por el Coordinador."""
    pg = _proyecto(request, pk)
    if pg.habilitado:
        raise PermissionDenied
    _exigir_editable(pg)
    if servicios.total_items(pg) != pg.presupuesto and not request.POST.get('aceptar_diferencia'):
        messages.error(request, 'La suma de los ítems no cuadra con el presupuesto del contrato: revísala y confirma.')
        return redirect('reg_gabinete_base:linea_base', pk=pk)
    try:
        servicios.confirmar_base(pg, request.user)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
        return redirect('reg_gabinete_base:linea_base', pk=pk)
    messages.success(request, f'{nombre_con_servicio(pg.proyecto, pg.servicio)} quedó habilitado: ya puedes crear su '
                              'primer reporte.')
    return redirect('reg_gabinete_base:linea_base', pk=pk)


@require_POST
@_gestionar_pg
def deshabilitar(request, pk):
    """Descarta una habilitación a medias (sin confirmar): borra la línea base inicial en preparación del servicio."""
    pg = _proyecto(request, pk)
    if pg.habilitado:
        raise PermissionDenied
    with transaction.atomic():
        pg.hitos.all().delete()
        pg.delete()
    messages.success(request, 'Habilitación descartada.')
    return redirect('reg_gabinete_base:proyectos')

# ── Actualizar la línea base (control de cambios): la prepara el supervisor y la aprueba el Coordinador ──────────

def _actualizacion(request, pk):
    """(pg, actualización abierta); 404 si el servicio no tiene una."""
    pg = _proyecto(request, pk)
    act = servicios.actualizacion_abierta(pg)
    if act is None:
        raise Http404
    return pg, act


def _volver_al_resumen(pk):
    return redirect('reg_gabinete_base:linea_base', pk=pk)


@_gestionar_pg
def actualizar(request, pk):
    """Abrir la actualización: documento de respaldo, motivo, desde cuándo rige y los cambios y reclamos que atiende."""
    pg = _proyecto(request, pk)
    if not pg.habilitado:
        return redirect('reg_gabinete_base:continuar', pk=pk)
    if servicios.actualizacion_abierta(pg):   # ya hay una: seguir con ella
        return redirect('reg_gabinete_base:continuar', pk=pk)
    form = ActualizacionForm(request.POST or None, pg=pg)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        try:
            servicios.abrir_actualizacion(
                pg, request.user, {k: d[k] for k in ('documento_tipo', 'documento_otro', 'documento_numero', 'documento_fecha', 'motivo', 'vigente_desde')},
                d['cambios'])
        except ValidationError as exc:
            form.add_error(None, ' '.join(exc.messages))
        else:
            messages.success(request, 'Actualización abierta. Haz los cambios en los valores, los ítems, el cronograma y '
                                      'los hitos; luego envíala al Coordinador desde «Resumen».')
            return redirect('reg_gabinete_base:valores', pk=pk)
    return render(request, 'reg_gabinete_base/base/actualizar.html', {
        'pg': pg, 'form': form, 'varios': con_varios_servicios(request.empresa),
        'volver': reverse('reg_gabinete_base:lista') + f'?servicio={pg.servicio_id}',
        'sin_cambios': not servicios.cambios_disponibles(pg).exists()})


@require_POST
@_gestionar_pg
def actualizar_enviar(request, pk):
    pg, act = _actualizacion(request, pk)
    try:
        servicios.enviar_actualizacion(act, request.user)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
    else:
        messages.success(request, 'Actualización enviada: el Coordinador la revisa y la aprueba o te la devuelve.')
    return _volver_al_resumen(pk)


def _solo_coordinador(request):
    if not coordina(request):
        raise PermissionDenied


@require_POST
@_gestionar_pg
def actualizar_aprobar(request, pk):
    _solo_coordinador(request)
    pg, act = _actualizacion(request, pk)
    try:
        desde = date.fromisoformat(request.POST['vigente_desde']) if request.POST.get('vigente_desde') else None
    except ValueError:
        desde = None
    try:
        act = servicios.aprobar_actualizacion(act, request.user, desde)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
    else:
        n = act.cambios.filter(estado='aprobada', fecha_resolucion__isnull=False).count()
        messages.success(request, f'Versión {act.version.version} de la línea base vigente desde el '
                                  f'{act.vigente_desde:%d/%m/%Y}.' + (f' {n} cambio(s) o reclamo(s) quedaron resueltos.' if n else ''))
    return _volver_al_resumen(pk)


@require_POST
@_gestionar_pg
def actualizar_devolver(request, pk):
    _solo_coordinador(request)
    pg, act = _actualizacion(request, pk)
    try:
        servicios.devolver_actualizacion(act, request.user, request.POST.get('comentario', ''))
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
    else:
        messages.success(request, 'Actualización devuelta al supervisor con tu comentario.')
    return _volver_al_resumen(pk)


@require_POST
@_gestionar_pg
def actualizar_descartar(request, pk):
    """El supervisor descarta la suya mientras la prepara; una ya enviada solo la descarta el Coordinador."""
    pg, act = _actualizacion(request, pk)
    if act.estado == ActualizacionBase.Estado.ENVIADA:
        _solo_coordinador(request)
    try:
        servicios.descartar_actualizacion(act, request.user)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
    else:
        messages.success(request, 'Actualización descartada: los valores, ítems e hitos volvieron a la versión vigente.')
    return _volver_al_resumen(pk)
