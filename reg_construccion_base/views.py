from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from cuentas.capacidades import tiene_capacidad
from proyectos import estados
from proyectos.models import Proyecto, ServicioProyecto
from reg_actividades.servicios import contexto_pasos
from reg_base import acciones, edicion_servicios, habilitacion, resumen as datos_resumen, revisiones
from reg_base.acceso import acceso_tipo
from reg_base.alcance import puede_escribir, registros_visibles
from reg_base.estado import color_estado
from reg_actividades.terminos import terminos
from reg_base.lista_sitios import PLANTILLA, ListaSitios, completar_sitios, ordenar_columnas, recordar_filtros, url_lista
from reg_base.models import EquipoServicio, ServicioReportes

from . import servicios
from .forms import DatosVisitaForm, HallazgoForm, NuevaVisitaForm
from .models import CLAVE, Hallazgo, RegConstruccionBase

POR_PAGINA = 25
ESTADOS = {'rojo': 3, 'amarillo': 1, 'verde': 2}
FILTROS_LISTA = ('q', 'proyecto', 'servicio', 'estado', 'desde', 'hasta', 'page')
LISTA = 'reg_construccion_base:lista'
CFG_LISTA = ListaSitios(titulo='Supervisión Campo', param='servicio', app='reg_construccion_base', ruta_activar='reg_construccion_base:nueva',
                        # El proyecto se habilita antes, en Reportes → Proyectos, y sale arriba: el reporte se crea
                        # desde su sección («Nuevo reporte»), sin botón arriba.
                        texto_activar='Nuevo reporte', boton_arriba=False, texto_nuevo='Nuevo reporte',
                        texto_ok='Emitido', persona='Supervisor',
                        texto_editar='Completar la visita', dias_desde='la orden de proceder', hallazgos=True, revision=True, fechas=True, pdf_movil=True)


def _acceso(*caps):
    return acceso_tipo(CLAVE, 'reg.construccion_base.ver', *caps)


def _visibles(request):
    return registros_visibles(request.user, request.empresa, RegConstruccionBase.objects.all())


@_acceso()
def lista(request):
    """Arriba, los servicios habilitados para Supervisión Campo (Reportes → Proyectos), tengan o no reportes, y los que
    ya tienen visitas: una fila por servicio, como en Supervisión Gabinete; abajo, las visitas del servicio elegido."""
    empresa, user = request.empresa, request.user
    recordar_filtros(request, LISTA, FILTROS_LISTA)
    base = _visibles(request).vigentes()
    q = request.GET.get('q', '').strip()
    sitios, cab = ordenar_columnas(request, _filas_servicios(request, base, q), {
        'proyecto': lambda f: f['proyecto__codigo'] or f['proyecto__nombre'], 'fase': lambda f: f['fase_obra_info']['nombre'] if f['fase_obra_info'] else None,
        'estado': lambda f: f['estado_obra_info']['nombre'], 'reportes': lambda f: f['visitas'], 'dias': lambda f: f['dias'],
        'avance': lambda f: f.get('avance'), 'obs': lambda f: f['n_obs']})
    try:     # el filtro es por servicio; `?proyecto=` (enlaces de antes) elige el primero del proyecto
        sel = int(request.GET.get('servicio', ''))
    except ValueError:
        sel = next((s['servicio_id'] for s in sitios if str(s['proyecto_id']) == request.GET.get('proyecto')), None)
    if sel not in {s['servicio_id'] for s in sitios}:
        sel = None
    if sel is None and len(sitios) == 1:
        sel = sitios[0]['servicio_id']
    sitio_sel = next((s for s in sitios if s['servicio_id'] == sel), None)
    estado = request.GET.get('estado', '')
    desde, hasta = _fecha(request.GET.get('desde')), _fecha(request.GET.get('hasta'))
    pagina = None
    if sel is not None:
        # Una visita sin servicio (anterior a los servicios) cuenta en el primero de su proyecto.
        del_servicio = Q(servicio_id=sel)
        if sitio_sel['primero']:
            del_servicio |= Q(servicio__isnull=True, proyecto_id=sitio_sel['proyecto_id'])
        qs = base.with_estado().filter(del_servicio).select_related('proyecto', 'user', 'contratista')
        if estado in ESTADOS:
            qs = qs.filter(orden_estado=ESTADOS[estado])
        if desde:
            qs = qs.filter(fecha__gte=desde)
        if hasta:
            qs = qs.filter(fecha__lte=hasta)
        revs = (RegConstruccionBase.objects.filter(serie=OuterRef('serie'), is_deleted=False).order_by()
                .values('serie').annotate(c=Count('pk')).values('c'))
        qs = qs.annotate(
            n_revisiones=Subquery(revs),
            n_abiertos=Count('hallazgos', filter=Q(hallazgos__is_deleted=False) & ~Q(hallazgos__estado='cerrado'),
                             distinct=True),
        )
        pagina = Paginator(qs.order_by('-fecha', '-id'), POR_PAGINA).get_page(request.GET.get('page'))
        for r in pagina:
            r.color = color_estado(r)
            r.n_visita = r.numero
            r.puede_borrar = _puede_borrar(user, empresa, r)
    proyecto_sel = sitio_sel['proyecto_id'] if sitio_sel else None
    inicios = [sv for sv in _inicios(user, empresa, proyecto_sel) if sv.pk == sel] if sel else []
    for sv in inicios:
        sv.varios = False      # el servicio ya está elegido arriba: no hace falta nombrarlo
    return render(request, PLANTILLA, {
        'cfg': CFG_LISTA, 'nuevo_pk': request.session.pop('cb_nuevo', None),   # el reporte recién creado parpadea
        'pagina': pagina, 'q': q, 'estado': estado, 'desde': request.GET.get('desde', ''),
        'hasta': request.GET.get('hasta', ''), 'sitios': sitios, 'cab': cab, 'sel': sel, 'sitio_sel': sitio_sel,
        'servicios_nuevo': [sv for sv in _servicios_nuevo(user, empresa, proyecto_sel) if sv.pk == sel and sv.fecha_inicio] if sel else [],
        'puede_activar': tiene_capacidad(user, 'reg.activar', empresa),
        # El supervisor del equipo crea reportes de sus proyectos aunque su Rol no tenga `reg.activar`.
        'supervisa': set(habilitacion.servicios_supervisados(user, empresa, 'campo').values_list('proyecto_id', flat=True)),
        'puede_nueva': tiene_capacidad(user, 'reg.cargar_datos', empresa),
        'puede_editar_sitio': tiene_capacidad(user, 'proyectos.manage', empresa),
        'varios_servicios': _con_varios_campo(empresa),
        'puede_estado': _servicios_estado(user, empresa),
        'opciones_estado': estados.opciones(empresa),
        'inicios': inicios, 'inicios_editables': any(s.editable for s in inicios),
        **edicion_servicios.contexto(request, [s['servicio_id'] for s in sitios]),   # «Editar servicio» sin cambiar de ruta
    })


def _filas_servicios(request, base, q):
    """Filas de la tabla de arriba, una por servicio: los habilitados para Campo que la persona ve (todos si ve la
    empresa entera; si no, los de su equipo) y los que ya tienen visitas aunque Campo se haya apagado. Cada fila lleva
    los datos del proyecto (`CAMPOS_SITIO`), su conteo de visitas y observaciones, y `primero` (es el primer servicio de
    su proyecto, donde cuentan las visitas sin servicio)."""
    empresa, user = request.empresa, request.user
    habilitados = habilitacion.servicios_habilitados(empresa, 'campo')
    if not (user.is_superuser or tiene_capacidad(user, 'reg.alcance.todo', empresa)):
        habilitados = habilitados.filter(pk__in=habilitacion.servicios_del_usuario(user, empresa))
    con_visitas = ServicioProyecto.objects.filter(
        pk__in=base.exclude(servicio__isnull=True).order_by().values('servicio_id'))
    # Un servicio con visitas se lista aunque se haya desactivado (no se elimina: sus reportes deben seguir a la vista).
    servicios_qs = (ServicioProyecto.objects.filter(Q(pk__in=habilitados.values('pk')) | Q(pk__in=con_visitas.values('pk')),
                                                    empresa=empresa)
                    .select_related('proyecto', 'proyecto__estado_por', 'estado_por')
                    .order_by('proyecto__codigo', 'proyecto__nombre', 'orden', 'pk'))
    if q:
        servicios_qs = servicios_qs.filter(Q(proyecto__nombre__icontains=q) | Q(proyecto__codigo__icontains=q)
                                           | Q(nombre__icontains=q))
    servicios_lista = list(servicios_qs)
    primero = {}
    for sv in servicios_lista:
        primero.setdefault(sv.proyecto_id, sv.pk)
    # Visitas por servicio (las sin servicio cuentan en el primero de su proyecto): una sola pasada.
    datos = {}
    for sid, pid, vid, fecha in base.order_by('fecha', 'id').values_list('servicio_id', 'proyecto_id', 'id', 'fecha'):
        d = datos.setdefault(sid or primero.get(pid), {'visitas': 0, 'ultima': None, 'ultimo_id': None})
        d['visitas'] += 1
        d['ultima'], d['ultimo_id'] = fecha, vid
    obs = {}
    for sid, pid, total, abiertas in (Hallazgo.objects.filter(is_deleted=False, visita__in=base).order_by()
                                      .values_list('visita__servicio_id', 'proyecto_id')
                                      .annotate(t=Count('pk'), a=Count('pk', filter=~Q(estado='cerrado')))):
        o = obs.setdefault(sid or primero.get(pid), [0, 0])
        o[0] += total
        o[1] += abiertas
    nombres = _nombres_servicios_campo(user, empresa)
    activos, con_supervisor = _requisitos_campo(empresa)
    crean = {sv.pk for lista in _nuevos_por_proyecto(user, empresa).values() for sv in lista}
    filas = []
    for sv in servicios_lista:
        p, d = sv.proyecto, datos.get(sv.pk, {})
        estado_fecha, estado_por, estado_motivo = sv.estado_origen
        franja, falta = _listo_para_reportar(sv, sv.pk in activos, sv.pk in con_supervisor)
        filas.append({
            'franja': franja, 'falta': falta,
            'proyecto_id': p.pk, 'proyecto__codigo': p.codigo, 'proyecto__nombre': p.nombre,
            # El Estado es del servicio (si no tiene propio, el del proyecto); la Fase es del proyecto.
            'proyecto__estado': sv.estado_efectivo, 'proyecto__fase': p.fase,
            'proyecto__fecha_estado': estado_fecha,
            'proyecto__estado_por__first_name': estado_por.first_name if estado_por else None,
            'proyecto__estado_por__last_name': estado_por.last_name if estado_por else None,
            'proyecto__estado_motivo': estado_motivo,
            'servicio_id': sv.pk, 'primero': primero[p.pk] == sv.pk,
            'servicios_txt': sv.nombre if p.pk in nombres else '',   # el servicio va debajo del proyecto (solo si tiene varios)
            'visitas': d.get('visitas', 0), 'ultima': d.get('ultima'), 'ultimo_id': d.get('ultimo_id'),
            'inicio': sv.fecha_inicio, 'n_obs': obs.get(sv.pk, [0, 0])[0], 'n_abiertos': obs.get(sv.pk, [0, 0])[1],
            # «+» de la fila: crea el reporte de este servicio, pero antes hay que fijar su inicio (orden de proceder)
            'nuevo': [sv] if sv.pk in crean and sv.fecha_inicio else [],
            'sin_inicio': sv.fecha_inicio is None, 'inicio_editable': sv.pk in crean and sv.fecha_inicio is None})
    completar_sitios(filas, empresa, {f['servicio_id']: f['inicio'] for f in filas})
    return datos_resumen.ordenar_por_proyecto(filas, user, empresa, lambda f: f['proyecto_id'])


def _requisitos_campo(empresa):
    """(servicios activos con Campo encendido, servicios con un supervisor activo en su equipo): dos consultas para toda
    la tabla. No dependen de quien mira: el color de una fila es el mismo para todos."""
    activos = set(ServicioReportes.objects.filter(empresa=empresa, campo=True, servicio__activo=True)
                  .values_list('servicio_id', flat=True))
    con_supervisor = set(EquipoServicio.objects.filter(servicio__empresa=empresa, papel='supervisor', membresia__activa=True)
                         .values_list('servicio__servicio_id', flat=True))
    return activos, con_supervisor


def _listo_para_reportar(servicio, activo, con_supervisor):
    """(franja, lo que falta) de la fila: verde = tiene todo para reportar; rojo = Campo apagado o sin supervisor;
    ámbar = solo falta la fecha de inicio (orden de proceder). Un borrador sin emitir no cuenta, como en Gabinete."""
    if not activo:
        return 'vacio', 'Campo apagado'
    if not con_supervisor:
        return 'vacio', 'Sin supervisor'
    if servicio.fecha_inicio is None:
        return 'parcial', ''      # la fila ya lo dice con «Fijar inicio» / «Sin inicio»
    return 'ok', ''


def _coordinados(user, empresa):
    """Servicios en los que `user` actúa como Coordinador (`reg.activar`): None = todos los de la empresa; el PMO con
    Rol Ejecutor, solo los de sus proyectos."""
    if user.is_superuser:
        return None
    if not tiene_capacidad(user, 'reg.activar', empresa):
        return set()
    return habilitacion.servicios_pmo(user, empresa) if habilitacion.pmo_acotado(user, empresa) else None


def _creables(user, empresa):
    """Servicios de Campo donde `user` puede crear reportes: los que coordina y aquellos donde es supervisor."""
    habilitados = habilitacion.servicios_habilitados(empresa, 'campo')
    coordinados = _coordinados(user, empresa)
    if coordinados is None:
        return habilitados
    supervisados = habilitacion.servicios_supervisados(user, empresa, 'campo')
    return habilitados.filter(Q(pk__in=coordinados) | Q(pk__in=supervisados.values('pk')))


def _inicios(user, empresa, proyecto_id):
    """Servicios de Campo del proyecto con su fecha de inicio (orden de proceder): `editable` para el Coordinador
    y el supervisor del servicio, salvo que la línea base de Gabinete ya la haya fijado. Los que la persona no puede
    fijar salen solo si ya tienen fecha."""
    editables = {s.pk for s in _servicios_nuevo(user, empresa, proyecto_id)}
    coordinados = _coordinados(user, empresa)
    lista = list(habilitacion.servicios_habilitados(empresa, 'campo').filter(proyecto_id=proyecto_id)
                 .order_by('orden', 'pk'))
    for s in lista:
        s.fija = habilitacion.inicio_fijo(s)
        # Ya fijada (aquí o en Gabinete), solo la cambia el Coordinador; el supervisor solo la fija si falta.
        s.editable = s.pk in editables and not s.fija and (coordinados is None or s.pk in coordinados or not s.fecha_inicio)
        s.varios = len(lista) > 1          # con un solo servicio no se nombra
    # «Sin fecha» solo en lo que la persona puede fijar: un supervisor no ve como pendiente el servicio de otro.
    return [s for s in lista if s.fecha_inicio or s.pk in editables]


@require_POST
@_acceso()
def fijar_inicio(request, proyecto_pk):
    """Fecha de inicio (orden de proceder) de los servicios de Campo del proyecto que la persona puede editar."""
    empresa, user = request.empresa, request.user
    servicio_sel = request.POST.get('servicio', '')
    volver = f"{reverse('reg_construccion_base:lista')}?" + (f'servicio={servicio_sel}' if servicio_sel.isdigit() else f'proyecto={proyecto_pk}')
    editables = [s for s in _inicios(user, empresa, proyecto_pk) if s.editable]
    if not editables:
        raise PermissionDenied
    cambios, errores = [], []
    for s in editables:
        clave = f'inicio_{s.pk}'
        if clave not in request.POST:
            continue
        texto = request.POST[clave].strip()
        try:
            fecha = date.fromisoformat(texto) if texto else None
        except ValueError:
            errores.append(f'«{s.nombre}»: la fecha no es válida.')
            continue
        if fecha != s.fecha_inicio:
            habilitacion.fijar_inicio(s, fecha)
            cambios.append(s)
    if errores:
        messages.error(request, ' '.join(errores))
    elif cambios:
        messages.success(request, 'Fecha de inicio (orden de proceder) guardada.')
    return redirect(volver)


def _servicios_estado(user, empresa):
    """Ids de los servicios de Campo cuyo Estado puede cambiar `user`: todos los habilitados si coordina (Reportes o
    Proyectos) y, si no, los de cuyo equipo es supervisor. Cada servicio lleva su propio Estado; la Fase y el resto del
    proyecto los edita quien tiene `proyectos.manage`."""
    if tiene_capacidad(user, 'proyectos.manage', empresa):
        qs = habilitacion.servicios_habilitados(empresa, 'campo')
    else:
        qs = _creables(user, empresa)
    return set(qs.values_list('pk', flat=True))


@require_POST
@_acceso()
def cambiar_estado(request, proyecto_pk):
    """Cambia el Estado de un servicio (`servicio`); el supervisor del equipo y quien coordina lo hacen con motivo. Sin
    `servicio` (enlaces de antes) cambia el del proyecto, que heredan los servicios sin estado propio."""
    empresa, user = request.empresa, request.user
    proyecto = get_object_or_404(Proyecto.objects.de_empresa(empresa).activos(), pk=proyecto_pk)
    servicio_sel = request.POST.get('servicio', '')
    servicio = None
    if servicio_sel.isdigit():
        servicio = get_object_or_404(ServicioProyecto.objects.select_related('proyecto'), pk=servicio_sel,
                                     empresa=empresa, proyecto=proyecto)
        if servicio.pk not in _servicios_estado(user, empresa):
            raise PermissionDenied
    elif not tiene_capacidad(user, 'proyectos.manage', empresa):
        raise PermissionDenied
    objeto = servicio or proyecto
    actual = servicio.estado_efectivo if servicio else proyecto.estado
    nombre = f'{proyecto.nombre} · {servicio.nombre}' if servicio and proyecto.servicios.count() > 1 else proyecto.nombre
    nuevo = request.POST.get('estado', '')
    motivo = ' '.join(request.POST.get('motivo', '').split())[:1000]
    nombres = dict(estados.opciones(empresa))
    if nuevo not in nombres:
        messages.error(request, 'Ese estado no está en la lista de la empresa.')
    elif nuevo != actual and not motivo:
        messages.error(request, f'No se cambió el estado de «{nombre}»: escribe el motivo del cambio.')
    elif nuevo != actual:
        if servicio:
            servicio.cambiar_estado(nuevo, user, motivo)
        else:
            proyecto.estado, proyecto.estado_por, proyecto.estado_motivo = nuevo, user, motivo
            proyecto.save(update_fields=['estado', 'estado_por', 'estado_motivo'])
        messages.success(request, f'Estado de «{nombre}»: {nombres[nuevo]}.')
    return redirect(f"{reverse('reg_construccion_base:lista')}?" + (f'servicio={servicio_sel}' if servicio_sel.isdigit() else f'proyecto={proyecto.pk}'))


def _nuevos_por_proyecto(user, empresa):
    """{proyecto: [servicios]} donde `user` puede crear un reporte de Campo (una sola consulta; ver `_servicios_nuevo`)."""
    por = {}
    for sv in _creables(user, empresa).order_by('orden', 'pk'):
        por.setdefault(sv.proyecto_id, []).append(sv)
    return por


def _servicios_nuevo(user, empresa, proyecto_id):
    """Servicios del proyecto en los que `user` puede crear un reporte de Campo (ver `_creables`)."""
    return list(_creables(user, empresa).filter(proyecto_id=proyecto_id).order_by('orden', 'pk'))


def _volver(request, volver, ajax):
    """Respuesta de un aviso sin crear: con AJAX, los mensajes de Django pasan al JSON (toast) y no se quedan para otra página."""
    if not ajax:
        return redirect(volver)
    msgs = [{'texto': str(m), 'tipo': 'error' if m.level >= 40 else 'warning' if m.level >= 30 else 'info'}
            for m in messages.get_messages(request)]
    return JsonResponse({'ok': False, 'message': ' '.join(m['texto'] for m in msgs), 'mensajes': msgs}, status=400)


@require_POST
@_acceso()
def crear_reporte(request, proyecto_pk):
    """«Nuevo reporte» de la lista: crea el de hoy y abre su página, sin formulario. Contratista y supervisor salen
    del servicio (Reportes → Proyectos); parte con lo del reporte anterior del mismo servicio. Con varios servicios
    llega `servicio` (el botón ofrece uno por servicio)."""
    empresa, user = request.empresa, request.user
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    posibles = _servicios_nuevo(user, empresa, proyecto_pk)
    volver = f"{reverse('reg_construccion_base:lista')}?proyecto={proyecto_pk}"
    if not posibles:
        raise PermissionDenied
    elegido = request.POST.get('servicio', '')
    servicio = next((s for s in posibles if str(s.pk) == elegido), None) if elegido else (
        posibles[0] if len(posibles) == 1 else None)
    if servicio is None:
        messages.error(request, 'No se creó el reporte: elige el servicio.')
        return _volver(request, volver, ajax)
    volver = f"{reverse('reg_construccion_base:lista')}?servicio={servicio.pk}"
    if _avisar_sin_inicio(request, servicio):
        return _volver(request, volver, ajax)
    if _avisar_pendiente(request, proyecto_pk, servicio):
        return _volver(request, volver, ajax)
    try:
        with transaction.atomic():
            r = RegConstruccionBase.objects.create(
                empresa=empresa, proyecto_id=proyecto_pk, servicio=servicio, fecha=timezone.localdate(),
                contratista=servicio.contratista, user=habilitacion.responsable_para(servicio, user))
    except ValidationError as exc:
        messages.error(request, f'No se creó el reporte: {exc.messages[0]}')
        return _volver(request, volver, ajax)
    servicios.importar_de_anterior(r)
    texto = f'Reporte de la visita {r.numero} creado con fecha de hoy.'
    if ajax:   # se queda en la lista: la fila nueva parpadea y se desplaza hasta ella
        request.session['cb_nuevo'] = r.pk
        return JsonResponse({'ok': True, 'message': texto, 'mensajes': [{'texto': texto, 'tipo': 'success'}], 'url': volver})
    messages.success(request, texto)
    return redirect('reg_construccion_base:detalle', pk=r.pk)


def _avisar_sin_inicio(request, servicio):
    """Antes del primer reporte hay que fijar la fecha de inicio (orden de proceder) del servicio. Si falta, avisa
    (toast) y devuelve True."""
    if servicio is None or servicio.fecha_inicio:
        return False
    messages.warning(request, 'No se puede crear el reporte: el servicio aún no tiene fecha de inicio (orden de proceder). '
                              'Fíjala en la lista con «Fijar inicio» y vuelve a intentarlo.')
    return True


def _avisar_pendiente(request, proyecto_id, servicio):
    """Un reporte nuevo exige que el anterior del mismo servicio esté emitido. Si hay uno sin emitir, avisa cuál
    (toast) y devuelve True."""
    pendientes = (RegConstruccionBase.objects.filter(empresa=request.empresa, proyecto_id=proyecto_id, servicio=servicio,
                                                     is_deleted=False, rev_vigente=True, concluido=False)
                  .order_by('fecha', 'numero'))
    p = pendientes.first()
    if p is None:
        return False
    n = pendientes.count()
    cuales = f'la visita {p.numero} del {p.fecha:%d/%m/%Y}' if n == 1 else f'{n} reportes, el primero la visita {p.numero} del {p.fecha:%d/%m/%Y}'
    messages.warning(request, f'No se puede agregar un reporte mientras haya reportes pendientes: falta emitir {cuales}. '
                              f'{"Emítelo o elimínalo" if n == 1 else "Emítelos o elimínalos"} y vuelve a intentarlo.')
    return True


def _con_varios_campo(empresa):
    """Proyectos con más de un servicio habilitado para Campo: «Nuevo reporte» abre el formulario para elegir cuál."""
    from collections import Counter
    cuenta = Counter(habilitacion.servicios_habilitados(empresa, 'campo').values_list('proyecto_id', flat=True))
    return {pid for pid, n in cuenta.items() if n > 1}


def _nombres_servicios_campo(user, empresa):
    """{proyecto: «Obras civiles · Estructura metálica»} de los proyectos con más de un servicio habilitado para Campo,
    con solo los servicios que `user` ve: todos si ve la empresa entera; si no, los de su equipo."""
    todos = habilitacion.servicios_habilitados(empresa, 'campo').order_by('orden', 'pk')
    visibles = todos
    if not (user.is_superuser or tiene_capacidad(user, 'reg.alcance.todo', empresa)
            or _coordinados(user, empresa) is None):
        visibles = todos.filter(pk__in=habilitacion.servicios_del_usuario(user, empresa))
    cuenta = {}
    for pid in todos.values_list('proyecto_id', flat=True):
        cuenta[pid] = cuenta.get(pid, 0) + 1
    nombres = {}
    for pid, nombre in visibles.values_list('proyecto_id', 'nombre'):
        if cuenta.get(pid, 0) > 1:
            nombres.setdefault(pid, []).append(nombre)
    return {pid: ' · '.join(n) for pid, n in nombres.items()}


def _fecha(valor):
    try:
        return date.fromisoformat(valor) if valor else None
    except ValueError:
        return None


@_acceso()
def nueva(request):
    """Nuevo reporte: el Coordinador en cualquier proyecto habilitado (el PMO con Rol Ejecutor, en los suyos); el
    supervisor del equipo, en los servicios donde lo es."""
    empresa, user = request.empresa, request.user
    libres = _creables(user, empresa)
    if _coordinados(user, empresa) is not None and not libres.exists():
        raise PermissionDenied
    inicial = {k: request.GET[k] for k in ('proyecto', 'servicio') if request.GET.get(k, '').isdigit()}
    form = NuevaVisitaForm(request.POST or None, initial=inicial, empresa=empresa, usuario=user, libres=libres,
                           puede_gestionar_servicios=tiene_capacidad(user, 'reg.proyectos.habilitar', empresa))
    if request.method == 'POST' and form.is_valid() and _avisar_sin_inicio(request, form.cleaned_data['servicio']):
        return redirect(f"{reverse('reg_construccion_base:lista')}?servicio={form.cleaned_data['servicio'].pk}")
    if request.method == 'POST' and form.is_valid() and _avisar_pendiente(request, form.cleaned_data['proyecto'].pk,
                                                                          form.cleaned_data['servicio']):
        return redirect(f"{reverse('reg_construccion_base:lista')}?servicio={form.cleaned_data['servicio'].pk}")
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        try:
            with transaction.atomic():
                servicio = d['servicio']
                r = RegConstruccionBase.objects.create(
                    empresa=empresa, proyecto=d['proyecto'], servicio=servicio, fecha=d['fecha'],
                    contratista=servicio.contratista,
                    user=habilitacion.responsable_para(servicio, user))
        except ValidationError as exc:
            form.add_error(None, exc.messages[0])
        else:
            servicios.importar_de_anterior(r)
            messages.success(request, f'Reporte de la visita {r.numero} de {r.proyecto.nombre} creado.')
            return redirect('reg_construccion_base:detalle', pk=r.pk)
    return render(request, 'reg_construccion_base/nueva.html', {
        'form': form, 'sin_proyectos': not form.fields['proyecto'].queryset.exists(),
        'puede_habilitar': tiene_capacidad(user, 'reg.proyectos.habilitar', empresa)})


def _obtener(request, pk, *select):
    return acciones.obtener_registro(request, RegConstruccionBase, pk, 'contratista', *select)


@_acceso()
def detalle(request, pk):
    r = _obtener(request, pk, 'proyecto__tipo')
    user, empresa = request.user, request.empresa
    r.color = color_estado(RegConstruccionBase.objects.filter(pk=r.pk).with_estado().get())
    escribe = puede_escribir(user, r)
    puede_emitir = tiene_capacidad(user, 'reg.concluir', empresa) and not r.concluido
    faltan = servicios.faltan_para_emitir(r) if puede_emitir else []
    from reg_base.tipos import tipo
    return render(request, 'reg_construccion_base/detalle.html', {
        'r': r, **contexto_pasos(request, r, CLAVE, escribe), 'puede_escribir': escribe,
        'puede_borrar': _puede_borrar(request.user, request.empresa, r),
        'url_lista': url_lista(request, LISTA, r.servicio_id, 'servicio') if r.servicio_id else url_lista(request, LISTA),
        'form': DatosVisitaForm(instance=r, usuario=user,
                                puede_cambiar_responsable=tiene_capacidad(user, 'reg.cambiar_responsable', empresa))
        if escribe else None,
        'puede_emitir': puede_emitir,
        'aviso_faltan': f'Faltan datos en: {", ".join(faltan)}.' if faltan else '',
        'confirmar_incompleta': (f'Faltan datos en: {", ".join(faltan)}. Si emites ahora quedará incompleta y de solo '
                                 'lectura; para completarla tendrás que crear una revisión.') if faltan else '',
        'puede_reabrir': r.concluido and (user.is_superuser or tiene_capacidad(user, 'reg.reabrir', empresa)),
        'hallazgos': r.hallazgos.filter(is_deleted=False).order_by('numero'),
        'pendientes': servicios.pendientes_de_seguimiento(r).count(),
        **acciones.contexto_imagenes(r, 8),
        'visitas': _visibles(request).vigentes().filter(proyecto_id=r.proyecto_id).order_by('numero'),
        **revisiones.contexto(user, r, tipo(CLAVE)),
    })


@require_POST
@_acceso('reg.cargar_datos')
def datos(request, pk):
    r = _obtener(request, pk)
    acciones.exigir_escritura(request.user, r)
    form = DatosVisitaForm(request.POST, instance=r, usuario=request.user,
                           puede_cambiar_responsable=tiene_capacidad(request.user, 'reg.cambiar_responsable', request.empresa))
    if form.is_valid():
        try:
            form.save()
            messages.success(request, 'Datos de la visita actualizados.')
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
    else:
        messages.error(request, '; '.join(e for errs in form.errors.values() for e in errs))
    return redirect('reg_construccion_base:detalle', pk=pk)


@require_POST
@_acceso('reg.concluir')
def emitir(request, pk):
    """Emite la visita (queda de solo lectura). Se puede emitir aunque falten datos obligatorios: la pantalla lo advierte
    antes de confirmar y aquí queda el aviso con lo que faltó. Para corregir una visita emitida se crea una REVISIÓN."""
    r = _obtener(request, pk)
    if r.concluido:
        raise Http404
    if not puede_escribir(request.user, r):
        raise PermissionDenied
    faltan = servicios.faltan_para_emitir(r)
    r.concluido, r.emitido_en, r.emitido_por = True, timezone.now(), request.user
    r.save(update_fields=['concluido', 'emitido_en', 'emitido_por', 'updated_at'])
    t = terminos(r, 'construccion-base')
    if faltan:
        messages.warning(request, f'{t.Doc} {t.hecho} con datos incompletos y de solo lectura. Faltan datos en: '
                                  f'{", ".join(faltan)}. Para completarlos, crea una revisión.')
    else:
        messages.success(request, f'{t.Doc} {t.hecho}: quedó de solo lectura.')
    return redirect('reg_construccion_base:detalle', pk=pk)


@require_POST
@_acceso()
def reabrir(request, pk):
    """Reabre una visita emitida para seguir editándola. Solo con `reg.reabrir` (Administrador/Coordinador) o superusuario."""
    r = _obtener(request, pk)
    if not r.concluido:
        raise Http404
    if not (request.user.is_superuser or tiene_capacidad(request.user, 'reg.reabrir', request.empresa)):
        raise PermissionDenied
    r.concluido, r.emitido_en, r.emitido_por = False, None, None
    r.save(update_fields=['concluido', 'emitido_en', 'emitido_por', 'updated_at'])
    t = terminos(r, 'construccion-base')
    messages.success(request, f'{t.Doc} {t.reabierto}: ya se puede editar.')
    return redirect('reg_construccion_base:detalle', pk=pk)


def _puede_borrar(user, empresa, r):
    """Un reporte sin emitir lo borra su supervisor (responsable), el Coordinador (`reg.activar`) y el superusuario.
    Emitido ya no se borra: se corrige con una revisión."""
    if r.concluido:
        return False
    return user.is_superuser or r.user_id == user.pk or tiene_capacidad(user, 'reg.activar', empresa)


@require_POST
@_acceso()
def eliminar(request, pk):
    r = _obtener(request, pk)
    if not r.concluido and not _puede_borrar(request.user, request.empresa, r):
        raise PermissionDenied
    if r.concluido:
        t = terminos(r, 'construccion-base')
        messages.error(request, f'{t.Un} {t.doc} {t.hecho} no se puede eliminar: crea una revisión.')
        return redirect('reg_construccion_base:detalle', pk=pk)
    t = terminos(r, 'construccion-base')
    r.soft_delete()
    if r.rev_vigente:   # si era la vigente, la más reciente de las que quedan toma su lugar
        resto = r.revisiones().order_by('-rev_numero').first()
        if resto is not None:
            revisiones.elegir_vigente(resto)
    messages.success(request, f'{t.Doc} {t.eliminado}.')
    return redirect(url_lista(request, LISTA))


@require_POST
@_acceso('reg.cargar_datos')
def nueva_visita(request, pk):
    """Otra visita del mismo proyecto (hoy, o la fecha indicada) con el contratista de la última."""
    base = _obtener(request, pk)
    try:
        fecha = date.fromisoformat(request.POST.get('fecha') or date.today().isoformat())
    except ValueError:
        messages.error(request, 'Fecha inválida.')
        return redirect('reg_construccion_base:detalle', pk=pk)
    if _avisar_pendiente(request, base.proyecto_id, base.servicio):
        return redirect(f"{reverse('reg_construccion_base:lista')}?" + (f'servicio={base.servicio_id}' if base.servicio_id else f'proyecto={base.proyecto_id}'))
    m_es_ito = not tiene_capacidad(request.user, 'reg.alcance.todo', request.empresa) and not request.user.is_superuser
    heredado = base.user if not base.user or base.puede_ser_responsable(base.user, base.empresa_id) else request.user
    if base.servicio_id and habilitacion.equipo(base.servicio)[0]:
        heredado = habilitacion.responsable_para(base.servicio, request.user)   # el equipo del servicio manda
    try:
        nueva_ = RegConstruccionBase.objects.create(
            empresa=base.empresa, proyecto=base.proyecto, servicio=base.servicio, fecha=fecha, contratista=base.servicio.contratista if base.servicio_id else base.contratista,
            user=request.user if m_es_ito else heredado)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect('reg_construccion_base:detalle', pk=pk)
    servicios.importar_de_anterior(nueva_)
    messages.success(request, f'Reporte de la visita {nueva_.numero} del {fecha:%d/%m/%Y} creado.')
    return redirect('reg_construccion_base:detalle', pk=nueva_.pk)


@_acceso()
def pdf(request, pk):
    """Reporte de visita en PDF. `?cols_actividades|hallazgos|seguimiento|libro=1|2` fija las fotos por fila."""
    from .pdf import reporte
    r = _obtener(request, pk, 'proyecto__tipo')
    columnas = {k: int(request.GET[f'cols_{k}']) for k, _ in reporte.SECCIONES_FOTOS
                if request.GET.get(f'cols_{k}') in ('1', '2')}
    resp = HttpResponse(reporte.generar(r, columnas), content_type='application/pdf')
    resp['Content-Disposition'] = f'inline; filename="{reporte.nombre_archivo(r)}"'
    return resp


# ── Hallazgos ───────────────────────────────────────────────────────────────────

def _hallazgos_visibles(request):
    return (Hallazgo.objects.filter(empresa=request.empresa, is_deleted=False, visita__in=_visibles(request))
            .select_related('visita', 'proyecto'))


def _hallazgo(request, pk):
    return get_object_or_404(_hallazgos_visibles(request), pk=pk)


@_acceso()
def hallazgos(request):
    qs = _hallazgos_visibles(request).filter(visita__rev_vigente=True)
    estado, severidad = request.GET.get('estado', ''), request.GET.get('severidad', '')
    vencidos = request.GET.get('vencidos') == '1'
    try:
        proyecto = int(request.GET.get('proyecto', ''))
    except ValueError:
        proyecto = None
    if severidad in dict(Hallazgo.Severidad.choices):
        qs = qs.filter(severidad=severidad)
    if proyecto:
        qs = qs.filter(proyecto_id=proyecto)
    cerrados = qs.filter(estado=Hallazgo.Estado.CERRADO).count()   # para avisar si la vista por defecto queda vacía
    if estado in dict(Hallazgo.Estado.choices):
        qs = qs.filter(estado=estado)
    elif estado != 'todos':
        estado = ''
        qs = qs.exclude(estado=Hallazgo.Estado.CERRADO)   # por defecto, lo que sigue pendiente
    if vencidos:
        qs = qs.filter(plazo__lt=date.today()).exclude(estado=Hallazgo.Estado.CERRADO)
    pagina = Paginator(qs.order_by('proyecto__codigo', 'numero'), POR_PAGINA).get_page(request.GET.get('page'))
    return render(request, 'reg_construccion_base/hallazgos.html', {
        'pagina': pagina, 'estado': estado, 'severidad': severidad, 'vencidos': vencidos, 'proyecto': proyecto,
        'cerrados': cerrados,
        'proyecto_txt': str(proyecto or ''),
        'estados': Hallazgo.Estado.choices, 'severidades': Hallazgo.Severidad.choices,
        'proyectos': Proyecto.objects.de_empresa(request.empresa).order_by('codigo', 'nombre'),
    })


@_acceso('reg.cargar_datos')
def hallazgo_nuevo(request, pk):
    visita = _obtener(request, pk)
    acciones.exigir_escritura(request.user, visita)
    form = HallazgoForm(request.POST or None, empresa=request.empresa)
    if request.method == 'POST' and form.is_valid():
        h = form.save(commit=False)
        h.empresa, h.proyecto, h.visita, h.creado_por = request.empresa, visita.proyecto, visita, request.user
        h.save()
        messages.success(request, f'{h.codigo} registrada. Puedes agregarle fotos.')
        return redirect('reg_construccion_base:hallazgo_detalle', pk=h.pk)
    return render(request, 'reg_construccion_base/hallazgo_form.html', {'form': form, 'visita': visita, 'h': None})


@_acceso()
def hallazgo_detalle(request, pk):
    from reg_base.tipos import tipo
    from reg_fotos.models import Foto
    from django.contrib.contenttypes.models import ContentType
    h = _hallazgo(request, pk)
    ct = ContentType.objects.get_for_model(RegConstruccionBase)
    fotos = Foto.objects.filter(content_type=ct, object_id=h.visita_id, etapa=h.etapa_fotos).order_by('orden', 'id')
    return render(request, 'reg_construccion_base/hallazgo_detalle.html', {
        'h': h, 'tipo': tipo(CLAVE), 'fotos': fotos,
        'seguimientos': h.seguimientos.select_related('visita').order_by('creado', 'id'),
        'puede_editar': puede_escribir(request.user, h.visita),
    })


@_acceso('reg.cargar_datos')
def hallazgo_editar(request, pk):
    h = _hallazgo(request, pk)
    acciones.exigir_escritura(request.user, h.visita)
    form = HallazgoForm(request.POST or None, instance=h, empresa=request.empresa)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'{h.codigo} actualizada.')
        return redirect('reg_construccion_base:hallazgo_detalle', pk=h.pk)
    return render(request, 'reg_construccion_base/hallazgo_form.html', {'form': form, 'visita': h.visita, 'h': h})


@require_POST
@_acceso('reg.cargar_datos')
def hallazgo_eliminar(request, pk):
    h = _hallazgo(request, pk)
    acciones.exigir_escritura(request.user, h.visita)
    if h.seguimientos.exists():
        messages.error(request, 'Esta observación ya tiene seguimientos en otras visitas: no se puede eliminar.')
        return redirect('reg_construccion_base:hallazgo_detalle', pk=pk)
    h.is_deleted = True
    h.save(update_fields=['is_deleted', 'actualizado'])
    messages.success(request, f'{h.codigo} eliminada.')
    return redirect('reg_construccion_base:detalle', pk=h.visita_id)
