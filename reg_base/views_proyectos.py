"""Reportes → Proyectos: habilitar un proyecto en Reportes, con sus servicios (cada uno con el nombre de su contrato)
y qué supervisión se hace de cada uno. Supervisión Campo y Supervisión Gabinete solo ofrecen lo habilitado aquí."""
from django.contrib import messages
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from cuentas.capacidades import tiene_capacidad
from empresas.acceso import acceso_modulo
from proyectos.forms import ServicioForm
from proyectos.models import Proyecto, ServicioProyecto

from . import habilitacion, tipos
from .models import ServicioReportes

CAPACIDAD = 'reg.proyectos.habilitar'


def _acceso(vista):
    return acceso_modulo('reg', CAPACIDAD)(vista)


def _tipos_activos(empresa):
    """[(tipo, nombre)] de las supervisiones activas en la empresa ('campo', 'gabinete')."""
    return [(t, nombre) for t, (clave, nombre) in habilitacion.TIPOS.items() if tipos.esta_habilitado(empresa, clave)]


def _exigir_tipos(empresa):
    activos = _tipos_activos(empresa)
    if not activos:
        raise Http404
    return activos


def _gabinete_de(servicio):
    try:
        return servicio.gabinete
    except ServicioProyecto.gabinete.RelatedObjectDoesNotExist:
        return None


def _estado_base(servicio, hab):
    """(texto, clase, url) del estado de la línea base de Gabinete de un servicio habilitado para Gabinete."""
    if not hab.gabinete:
        return None
    pg = _gabinete_de(servicio)
    if pg is None:
        url = reverse('reg_gabinete_base:habilitar') + f'?proyecto={servicio.proyecto_id}&servicio={servicio.pk}'
        return 'Sin línea base', 'badge-error', url
    if not pg.habilitado:
        return 'En preparación', 'badge-warning', reverse('reg_gabinete_base:items', args=[pg.pk])
    return 'Vigente', 'badge-success', reverse('reg_gabinete_base:linea_base', args=[pg.pk])


def _fila(s, hab, activos):
    """Datos de un servicio en las tablas: sus interruptores de supervisión y el estado de su línea base."""
    equipo = list(hab.equipo.all()) if hab else []
    nombres = lambda papel: [habilitacion.nombre_persona(e.membresia) for e in equipo if e.papel == papel]  # noqa: E731
    return {'s': s, 'hab': hab, 'sup': [(t, nombre, bool(hab and getattr(hab, t))) for t, nombre in activos],
            'n_sup': sum(1 for e in equipo if e.papel == 'supervisor'),
            'n_esp': sum(1 for e in equipo if e.papel == 'especialista'),
            'nombres_sup': nombres('supervisor'), 'nombres_esp': nombres('especialista'),
            'nombre_pmo': habilitacion.nombre_persona(hab.pmo) if hab and hab.pmo_id else '',
            'base': _estado_base(s, hab) if hab and any(t == 'gabinete' for t, _ in activos) else None}


@_acceso
def proyectos(request):
    empresa = request.empresa
    activos = _exigir_tipos(empresa)
    servicios = (ServicioProyecto.objects.filter(reportes__isnull=False).select_related('contratista', 'reportes')
                 .prefetch_related('reportes__equipo__membresia__user').order_by('orden', 'pk'))
    lista = (habilitacion.proyectos_en_reportes(empresa).select_related('tipo').order_by('codigo', 'nombre')
             .prefetch_related(Prefetch('servicios', queryset=servicios, to_attr='habilitados')))
    filas = [{'p': p, 'servicios': [_fila(s, s.reportes, activos) for s in p.habilitados]} for p in lista]
    pendientes = (Proyecto.objects.de_empresa(empresa).activos()
                  .exclude(pk__in=[p.pk for p in lista]).exists())
    todos = [x for f in filas for x in f['servicios'] if x['s'].activo]
    resumen = {
        'proyectos': len(filas), 'servicios': len(todos),
        'sin_equipo': sum(1 for x in todos if not x['n_sup']),
        'sin_base': sum(1 for x in todos if x['base'] and x['base'][0] == 'Sin línea base'),
    }
    return render(request, 'reg_base/proyectos.html', {
        'filas': filas, 'tipos_activos': activos, 'hay_pendientes': pendientes, 'resumen': resumen,
        'con_gabinete': any(t == 'gabinete' for t, _ in activos),
    })


# ── Habilitar ────────────────────────────────────────────────────────────────

def _contratistas(empresa):
    return empresa.contratistas.filter(is_deleted=False, activo=True).order_by('nombre')


def _sin_habilitar(empresa):
    habilitados = habilitacion.proyectos_en_reportes(empresa).values('pk')
    return Proyecto.objects.de_empresa(empresa).activos().exclude(pk__in=habilitados).order_by('codigo', 'nombre')


def _equipo_elegido(request, clave, supervisores, especialistas):
    """(ids de supervisores, ids de especialistas) marcados en el formulario, solo entre los candidatos."""
    sup_validos = {str(m.pk) for m in supervisores}
    esp_validos = {str(m.pk) for m in especialistas}
    return ([i for i in request.POST.getlist(f'sup_{clave}') if i in sup_validos],
            [i for i in request.POST.getlist(f'esp_{clave}') if i in esp_validos])


def _pmo_elegido(request, clave, pmos):
    """Id del PMO elegido en el formulario (solo entre los candidatos), o '' si no hay."""
    valido = request.POST.get(f'pmo_{clave}', '')
    return valido if valido in {str(m.pk) for m in pmos} else ''


def _leer_filas(request, proyecto, activos, contratistas, candidatos=([], []), pmos=()):
    """(filas, errores, crudas) del formulario de habilitar. Con «Más de un servicio» apagado se toma solo la
    primera fila."""
    claves = request.POST.getlist('fila')
    if request.POST.get('varios') != 'on':
        claves = claves[:1]
    existentes = {str(s.pk): s for s in proyecto.servicios.all()} if proyecto else {}
    por_pk = {str(c.pk): c for c in contratistas}
    filas, errores, crudas, nombres = [], [], [], set()
    for k in claves:
        v = lambda c, k=k: request.POST.get(f'{c}_{k}', '').strip()   # noqa: E731
        nombre = ' '.join(v('nombre').split())
        sup, esp = _equipo_elegido(request, k, *candidatos)
        cruda = {'id': v('id'), 'nombre': nombre, 'contratista': v('contratista'), 'sup': sup, 'esp': esp,
                 'pmo': _pmo_elegido(request, k, pmos),
                 **{t: request.POST.get(f'{t}_{k}') == 'on' for t, _ in activos}}
        crudas.append(cruda)
        servicio = existentes.get(cruda['id']) if cruda['id'] else None
        if cruda['id'] and servicio is None:
            errores.append('Un servicio del formulario ya no existe: vuelve a cargar la página.')
            continue
        if not nombre:
            errores.append('Escribe el nombre de cada servicio, como figura en su contrato.')
            continue
        if len(nombre) > 120:
            errores.append(f'«{nombre[:40]}…»: el nombre es demasiado largo (máximo 120 caracteres).')
            continue
        if nombre.lower() in nombres:
            errores.append(f'«{nombre}» está repetido: cada servicio necesita su propio nombre.')
            continue
        nombres.add(nombre.lower())
        if cruda['contratista'] and cruda['contratista'] not in por_pk:
            errores.append(f'«{nombre}»: el contratista elegido ya no está disponible.')
            continue
        if not any(cruda[t] for t, _ in activos):
            errores.append(f'«{nombre}»: elige qué supervisión se hace de este servicio.')
            continue
        filas.append({'servicio': servicio, 'nombre': nombre, 'contratista': por_pk.get(cruda['contratista']),
                      'campo': cruda.get('campo', False), 'gabinete': cruda.get('gabinete', False),
                      'supervisores': sup, 'especialistas': esp, 'pmo': cruda['pmo']})
    if not claves:
        errores.append('Agrega al menos un servicio.')
    if proyecto and not errores:
        enviados = {f['servicio'].pk for f in filas if f['servicio']}
        otros = {s.nombre.lower(): s for s in proyecto.servicios.exclude(pk__in=enviados)}
        for f in filas:
            if f['nombre'].lower() in otros:
                errores.append(f'{proyecto.nombre} ya tiene otro servicio llamado «{f["nombre"]}»: elígelo de la '
                               'lista o usa otro nombre.')
    return filas, errores, crudas


@_acceso
def habilitar(request):
    empresa = request.empresa
    activos = _exigir_tipos(empresa)
    candidatos = _sin_habilitar(empresa)
    contratistas = list(_contratistas(empresa))
    supervisores, especialistas = habilitacion.candidatos(empresa)
    pmos = habilitacion.candidatos_pmo(empresa)
    errores, crudas, proyecto = [], [], None
    pid = request.POST.get('proyecto') or request.GET.get('proyecto') or ''
    if pid.isdigit():
        proyecto = candidatos.filter(pk=pid).first()
    if request.method == 'POST':
        if proyecto is None:
            errores.append(f'Elige el {empresa.termino_proyecto_singular.lower()} que vas a habilitar.')
        filas, mas, crudas = _leer_filas(request, proyecto, activos, contratistas, (supervisores, especialistas), pmos)
        errores += mas
        if not errores:
            hechos = habilitacion.habilitar(proyecto, filas, request.user)
            texto = f'{proyecto.nombre} habilitado en Reportes'
            if len(hechos) > 1:
                texto += f' con {len(hechos)} servicios'
            if any(f['gabinete'] for f in filas):
                texto += '. Para Supervisión Gabinete prepara ahora su línea base: valores del contrato, ítems y cronograma'
            messages.success(request, texto + '.')
            return redirect('reg_base:proyectos')
    # Servicios ya creados de cada proyecto (en Proyectos o antes de habilitar): salen precargados.
    existentes = {}
    for s in ServicioProyecto.objects.filter(proyecto__in=candidatos, activo=True).order_by('orden', 'pk'):
        sup, esp = habilitacion.equipo(s)
        pmo = habilitacion.pmo(s)
        existentes.setdefault(str(s.proyecto_id), []).append(
            {'id': str(s.pk), 'nombre': s.nombre, 'contratista': str(s.contratista_id or ''),
             'sup': [str(m.pk) for m in sup], 'esp': [str(m.pk) for m in esp],
             'pmo': str(pmo.pk) if pmo else ''})
    return render(request, 'reg_base/proyecto_habilitar.html', {
        'titulo': f'Habilitar {empresa.termino_proyecto_singular.lower()} para supervisión',
        'puede_contratistas': tiene_capacidad(request.user, 'empresas.contratistas.manage', empresa),
        'url_nuevo_proyecto': (f"{reverse('proyectos:nuevo')}?next={reverse('reg_base:proyecto_habilitar')}"
                               if tiene_capacidad(request.user, 'proyectos.manage', empresa) else ''),
        'candidatos': candidatos, 'proyecto_sel': proyecto,
        'supervisores': supervisores, 'especialistas': especialistas, 'pmos': pmos, 'contratistas': contratistas, 'tipos_activos': activos,
        'errores': errores, 'datos_js': {
            'existentes': existentes, 'previas': crudas, 'varios': request.POST.get('varios') == 'on',
            'tipos': [t for t, _ in activos]},
    })


# ── Un proyecto habilitado: sus servicios ────────────────────────────────────

def _proyecto(request, pk):
    p = get_object_or_404(Proyecto.objects.de_empresa(request.empresa).activos(), pk=pk)
    if not habilitacion.esta_habilitado(p):
        raise Http404
    return p


def _destino(request):
    """`?next=` seguro (p. ej. el formulario de reporte desde el que se vino a agregar un servicio), o ''."""
    destino = request.POST.get('next') or request.GET.get('next') or ''
    if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()},
                                                   require_https=request.is_secure()):
        return destino
    return ''


def _volver(request, proyecto):
    """Tras una acción: de vuelta al listado o al formulario de origen (`next`) o al proyecto."""
    return redirect(_destino(request) or reverse('reg_base:proyecto', args=[proyecto.pk]))


@_acceso
def proyecto(request, pk):
    empresa = request.empresa
    activos = _exigir_tipos(empresa)
    p = get_object_or_404(Proyecto.objects.de_empresa(empresa).activos(), pk=pk)
    if not habilitacion.esta_habilitado(p):
        # Desde un formulario de reportes («Agregar o renombrar servicios») con un proyecto aún sin habilitar.
        return redirect(reverse('reg_base:proyecto_habilitar') + f'?proyecto={p.pk}')
    volver = _destino(request)
    form = ServicioForm(request.POST or None, proyecto=p, prefix='nuevo')
    candidatos = habilitacion.candidatos(empresa)
    pmos = habilitacion.candidatos_pmo(empresa)
    if request.method == 'POST':
        elegidos = {t: request.POST.get(f'nuevo-{t}') == 'on' for t, _ in activos}
        if not any(elegidos.values()):
            form.add_error(None, 'Elige qué supervisión se hace de este servicio.')
        if form.is_valid():
            sup, esp = _equipo_elegido(request, 'nuevo', *candidatos)
            pmo = _pmo_elegido(request, 'nuevo', pmos)
            s = habilitacion.habilitar(p, [{'servicio': None, 'nombre': form.cleaned_data['nombre'],
                                            'contratista': form.cleaned_data['contratista'],
                                            'campo': elegidos.get('campo', False),
                                            'gabinete': elegidos.get('gabinete', False),
                                            'supervisores': sup, 'especialistas': esp, 'pmo': pmo}], request.user)[0]
            messages.success(request, f'Servicio «{s.nombre}» agregado.')
            return redirect(reverse('reg_base:proyecto', args=[p.pk]) + (f'?next={volver}' if volver else ''))
    if not form.is_bound:
        form.initial['nombre'] = ''
    form.fields['nombre'].label = 'Nombre del servicio'
    form.fields['nombre'].help_text = 'Como en el contrato'
    form.fields['nombre'].widget.attrs['placeholder'] = 'Construcción'
    form.fields['contratista'].widget.attrs['data-contratistas'] = ''
    form.fields['contratista'].label_from_instance = str   # «Nombre (CÓDIGO)»
    filas = []
    for s in p.servicios.select_related('contratista', 'reportes').order_by('orden', 'pk'):
        sup, esp = habilitacion.equipo(s)
        filas.append({**_fila(s, s.reportes if _tiene_reportes(s) else None, activos), 'en_uso': s.en_uso,
                      'eq_sup': sup, 'eq_esp': esp, 'sup_ids': [m.pk for m in sup], 'esp_ids': [m.pk for m in esp],
                      'eq_pmo': habilitacion.pmo(s), 'pmo_id': getattr(habilitacion.pmo(s), 'pk', None)})
    return render(request, 'reg_base/proyecto.html', {
        'p': p, 'filas': filas, 'form': form, 'tipos_activos': activos, 'contratistas': list(_contratistas(empresa)),
        'puede_quitar': not any(f['en_uso'] for f in filas), 'volver': volver,
        'con_gabinete': any(t == 'gabinete' for t, _ in activos),
        'supervisores': candidatos[0], 'especialistas': candidatos[1], 'pmos': pmos,
        'puede_contratistas': tiene_capacidad(request.user, 'empresas.contratistas.manage', empresa),
        'aqui': request.get_full_path(),
    })


def _tiene_reportes(servicio):
    try:
        servicio.reportes
    except ServicioProyecto.reportes.RelatedObjectDoesNotExist:
        return False
    return True


def _servicio(request, pk, sid):
    p = _proyecto(request, pk)
    return p, get_object_or_404(ServicioProyecto, pk=sid, proyecto=p)


@_acceso
@require_POST
def servicio_editar(request, pk, sid):
    p, s = _servicio(request, pk, sid)
    form = ServicioForm(request.POST, instance=s, proyecto=p, prefix=f's{s.pk}')
    if form.is_valid():
        form.save()
        if 'equipo' in request.POST:   # la ventana «Editar servicio» trae el equipo
            hab, _ = ServicioReportes.objects.get_or_create(servicio=s, defaults={'empresa': request.empresa,
                                                                                  'habilitado_por': request.user})
            habilitacion.fijar_equipo(hab, *_equipo_elegido(request, s.pk, *habilitacion.candidatos(request.empresa)))
            habilitacion.fijar_pmo(hab, _pmo_elegido(request, s.pk, habilitacion.candidatos_pmo(request.empresa)))
        messages.success(request, f'Servicio «{s.nombre}» guardado.')
    else:
        messages.error(request, ' '.join(e for errores in form.errors.values() for e in errores))
    return _volver(request, p)


@_acceso
@require_POST
def servicio_supervision(request, pk, sid, tipo):
    """Enciende o apaga Supervisión Campo o Gabinete de un servicio. Apagar no borra nada: solo deja de ofrecerlo
    para reportes nuevos (y la línea base ya preparada se conserva)."""
    activos = dict(_exigir_tipos(request.empresa))
    if tipo not in activos:
        raise Http404
    p, s = _servicio(request, pk, sid)
    hab, _ = ServicioReportes.objects.get_or_create(servicio=s, defaults={'empresa': request.empresa,
                                                                          'habilitado_por': request.user})
    valor = not getattr(hab, tipo)
    setattr(hab, tipo, valor)
    hab.save(update_fields=[tipo])
    if valor:
        messages.success(request, f'«{s.nombre}» ya se puede elegir en {activos[tipo]}.')
    else:
        messages.success(request, f'«{s.nombre}» ya no se ofrece en {activos[tipo]}; sus reportes se conservan.')
    return _volver(request, p)


@_acceso
@require_POST
def servicio_alternar(request, pk, sid):
    p, s = _servicio(request, pk, sid)
    s.activo = not s.activo
    s.save(update_fields=['activo'])
    if s.activo and not _tiene_reportes(s):
        ServicioReportes.objects.create(servicio=s, empresa=request.empresa, habilitado_por=request.user)
    messages.success(request, f'Servicio «{s.nombre}» {"activado" if s.activo else "desactivado"}.')
    return _volver(request, p)


@_acceso
@require_POST
def servicio_eliminar(request, pk, sid):
    p, s = _servicio(request, pk, sid)
    if s.en_uso:
        messages.error(request, f'«{s.nombre}» tiene línea base o reportes: desactívalo en lugar de eliminarlo.')
        return _volver(request, p)
    nombre = s.nombre
    s.delete()
    messages.success(request, f'Servicio «{nombre}» eliminado.')
    if not habilitacion.esta_habilitado(p):
        return redirect('reg_base:proyectos')
    return _volver(request, p)


@_acceso
@require_POST
def quitar(request, pk):
    """Deja de supervisar el proyecto en Reportes (solo si ningún servicio tiene línea base ni reportes). Los
    servicios se conservan en el proyecto."""
    p = _proyecto(request, pk)
    if any(s.en_uso for s in p.servicios.all()):
        messages.error(request, f'{p.nombre} ya tiene reportes o línea base: apaga sus supervisiones en lugar de quitarlo.')
        return redirect('reg_base:proyecto', pk=p.pk)
    ServicioReportes.objects.filter(servicio__proyecto=p).delete()
    messages.success(request, f'{p.nombre} ya no está habilitado en Reportes.')
    return redirect('reg_base:proyectos')
