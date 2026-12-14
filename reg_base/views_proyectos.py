"""Reportes → Proyectos: habilitar un proyecto en Reportes, con sus servicios (cada uno con el nombre de su contrato)
y qué supervisión se hace de cada uno. Supervisión Campo y Supervisión Gabinete solo ofrecen lo habilitado aquí."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from cuentas.capacidades import membresia_activa, tiene_capacidad
from empresas.acceso import acceso_modulo
from proyectos import estados
from proyectos.forms import ServicioForm
from proyectos.models import Proyecto, ServicioProyecto

from . import habilitacion, resumen as orden_resumen, tipos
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
            'sup_ids': [e.membresia_id for e in equipo if e.papel == 'supervisor'],
            'esp_ids': [e.membresia_id for e in equipo if e.papel == 'especialista'],
            'n_esp': sum(1 for e in equipo if e.papel == 'especialista'),
            'nombres_sup': nombres('supervisor'), 'nombres_esp': nombres('especialista'),
            'base': _estado_base(s, hab) if hab and any(t == 'gabinete' for t, _ in activos) else None}


def _siguiente_paso(x):
    """Lo que falta para que el servicio quede listo para reportar: {texto, icono, estado, url} (estado = clase
    `fila-estado-*`: 'parcial' falta algo, 'ok' listo). Primero el equipo; luego la línea base de Gabinete."""
    s = x['s']
    if not s.activo:
        return {'texto': 'Inactivo', 'icono': 'ban', 'estado': '', 'url': ''}
    if not x['n_sup']:
        # Se asigna en la ventana «Editar servicio» de la misma lista (sin cambiar de pantalla).
        return {'texto': 'Asignar supervisor', 'icono': 'users', 'estado': 'nuevo', 'clase': 'info', 'url': '',
                'modal': f'editar-servicio-{s.pk}'}
    if x['base'] and x['base'][0] == 'Sin línea base':
        return {'texto': 'Preparar línea base', 'icono': 'arrow-right', 'estado': 'vacio', 'clase': 'error', 'url': x['base'][2]}
    if x['base'] and x['base'][0] == 'En preparación':
        return {'texto': 'Continuar línea base', 'icono': 'arrow-right', 'estado': 'parcial', 'clase': 'warning', 'url': x['base'][2]}
    return {'texto': 'Listo para reportar', 'icono': 'check-circle', 'estado': 'ok', 'url': ''}


@_acceso
def proyectos(request):
    empresa = request.empresa
    activos = _exigir_tipos(empresa)
    servicios = (ServicioProyecto.objects.filter(reportes__isnull=False)
                 .select_related('contratista', 'reportes', 'reportes__pmo__user')
                 .prefetch_related('reportes__equipo__membresia__user').order_by('orden', 'pk'))
    propios = habilitacion.proyectos_en_reportes(empresa)
    if habilitacion.pmo_acotado(request.user, empresa):   # solo los proyectos donde es PMO
        propios = propios.filter(servicios__pk__in=habilitacion.servicios_pmo(request.user, empresa)).distinct()
    lista = (propios.select_related('tipo').order_by('codigo', 'nombre')
             .prefetch_related(Prefetch('servicios', queryset=servicios, to_attr='habilitados')))
    filas = []
    for p in lista:
        servicios = [_fila(s, s.reportes, activos) for s in p.habilitados]
        for x in servicios:
            x['paso'] = _siguiente_paso(x)
        filas.append({'p': p, 'servicios': servicios,
                      'pendientes': sum(1 for x in servicios if x['paso']['estado'] not in ('', 'ok')),
                      'pmo': next((habilitacion.nombre_persona(s.reportes.pmo) for s in p.habilitados
                                   if s.reportes.pmo_id), '')})
    lugar = {pk: n for n, pk in enumerate(orden_resumen.orden_guardado(request.user, empresa))}
    filas.sort(key=lambda f: lugar.get(f['p'].pk, len(lugar)))    # el orden propio de la persona (el mismo del Resumen)
    resumen = {'atencion': sum(1 for f in filas if f['pendientes'])}   # contador del filtro «Requieren atención»
    # «Requieren atención»: solo los proyectos con algún servicio al que le falta algo.
    ver = 'atencion' if request.GET.get('ver') == 'atencion' else ''
    visibles = [f for f in filas if f['pendientes']] if ver else filas
    supervisores, especialistas = habilitacion.candidatos(empresa)
    return render(request, 'reg_base/proyectos.html', {
        'supervisores': supervisores, 'especialistas': especialistas, 'contratistas': list(_contratistas(empresa)),
        'aqui': request.get_full_path(), 'puede_contratistas': True,
        'filas': visibles, 'hay_filas': bool(filas), 'ver': ver, 'tipos_activos': activos, 'resumen': resumen,
        'con_gabinete': any(t == 'gabinete' for t, _ in activos), 'puede_nuevos': True,   # la pantalla ya exige `reg.proyectos.habilitar`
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


def _pmo_elegido(request, pmos, actual=None):
    """Id del PMO del proyecto elegido en el formulario (entre los candidatos o el que ya tenía, aunque haya dejado
    de ser «Project Manager»), o '' si no hay."""
    valido = request.POST.get('pmo', '')
    return valido if valido in {str(m.pk) for m in pmos} | ({str(actual.pk)} if actual else set()) else ''


def _leer_filas(request, proyecto, activos, contratistas):
    """(filas, errores, crudas) del formulario de habilitar. Con «Más de un servicio» apagado se toma solo la
    primera fila. El equipo no va aquí: el PMO es del proyecto (campo aparte) y supervisores y especialistas se
    agregan luego en cada servicio (`proyecto`), así que el equipo que ya tenga un servicio no se toca."""
    claves = request.POST.getlist('fila')
    if request.POST.get('varios') != 'on':
        claves = claves[:1]
    existentes = {str(s.pk): s for s in proyecto.servicios.all()} if proyecto else {}
    por_pk = {str(c.pk): c for c in contratistas}
    filas, errores, crudas, nombres = [], [], [], set()
    for k in claves:
        v = lambda c, k=k: request.POST.get(f'{c}_{k}', '').strip()   # noqa: E731
        nombre = ' '.join(v('nombre').split())
        cruda = {'id': v('id'), 'nombre': nombre, 'contratista': v('contratista'),
                 'con_contrato': request.POST.get(f'contrato_{k}') == 'on', 'numero_oc': ' '.join(v('oc').split())[:60],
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
                      'con_contrato': cruda['con_contrato'], 'numero_oc': cruda['numero_oc'],
                      'campo': cruda.get('campo', False), 'gabinete': cruda.get('gabinete', False),
                      })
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
    pmos = habilitacion.candidatos_pmo(empresa)
    # Un «Project Manager» que habilita sale elegido como PMO; los demás lo eligen.
    propia = membresia_activa(request.user, empresa)
    propio_pmo = str(propia.pk) if propia is not None and propia.pk in {m.pk for m in pmos} else ''
    errores, crudas, proyecto = [], [], None
    # Fase del proyecto (se ve y se cambia al habilitar). La actual de un candidato que ya no está en la lista de la
    # empresa también se ofrece, para no borrarla sin querer.
    fases = estados.opciones(empresa, estados.FASES)
    fuera = {p.fase: p for p in candidatos if p.fase and p.fase not in dict(fases)}
    fases += [(clave, p.fase_info['nombre']) for clave, p in fuera.items()]
    pid = request.POST.get('proyecto') or request.GET.get('proyecto') or ''
    if pid.isdigit():
        proyecto = candidatos.filter(pk=pid).first()
    if request.method == 'POST':
        if proyecto is None:
            errores.append(f'Elige el {empresa.termino_proyecto_singular.lower()} que vas a habilitar.')
        filas, mas, crudas = _leer_filas(request, proyecto, activos, contratistas)
        errores += mas
        fase = request.POST.get('fase', '')
        if fase not in dict(fases) and fase != '':
            errores.append('Esa fase no está en la lista de la empresa.')
        pmo_id = _pmo_elegido(request, pmos)
        if pmos and not pmo_id:
            errores.append('Elige el PMO responsable.')
        if not errores:
            if proyecto.fase != fase:
                proyecto.fase = fase
                proyecto.save(update_fields=['fase', 'actualizado'])
            hechos = habilitacion.habilitar(proyecto, filas, request.user, pmo_id=pmo_id)
            texto = f'{proyecto.nombre} habilitado en Reportes'
            if len(hechos) > 1:
                texto += f' con {len(hechos)} servicios'
            if any(f['gabinete'] for f in filas):
                texto += '. Para Supervisión Gabinete prepara luego su línea base: valores del contrato, ítems y cronograma'
            # Quien está acotado a sus proyectos y deja a otra persona como PMO ya no puede abrir este.
            if habilitacion.pmo_acotado(request.user, empresa) and not proyecto.servicios.filter(
                    pk__in=habilitacion.servicios_pmo(request.user, empresa)).exists():
                nombre = habilitacion.nombre_persona(habilitacion.pmo_proyecto(proyecto))
                messages.success(request, f'{texto}. Queda a cargo de {nombre}, que agrega los supervisores y '
                                          'especialistas de cada servicio.')
                return redirect('reg_base:proyectos')
            messages.success(request, texto + '. Agrega ahora los supervisores y especialistas de cada servicio.')
            return redirect('reg_base:proyecto', pk=proyecto.pk)
    # Servicios ya creados de cada proyecto (en Proyectos o antes de habilitar): salen precargados.
    existentes = {}
    for s in ServicioProyecto.objects.filter(proyecto__in=candidatos, activo=True).order_by('orden', 'pk'):
        existentes.setdefault(str(s.proyecto_id), []).append(
            {'id': str(s.pk), 'nombre': s.nombre, 'contratista': str(s.contratista_id or ''),
             'con_contrato': s.con_contrato, 'numero_oc': s.numero_oc})
    return render(request, 'reg_base/proyecto_habilitar.html', {
        'titulo': f'Habilitar {empresa.termino_proyecto_singular.lower()} para supervisión',
        # Quien habilita (Coordinador de Reportes) crea aquí proyecto y contratista aunque no lo sea en Inicio.
        'puede_contratistas': True,
        'url_nuevo_proyecto': f"{reverse('proyectos:nuevo')}?next={reverse('reg_base:proyecto_habilitar')}",
        'candidatos': candidatos, 'proyecto_sel': proyecto,
        'fases': fases, 'fase_sel': request.POST['fase'] if 'fase' in request.POST else getattr(proyecto, 'fase', ''),
        'pmos': pmos, 'pmo_sel': request.POST.get('pmo', propio_pmo), 'pmo_obligatorio': bool(pmos),
        'contratistas': contratistas, 'tipos_activos': activos,
        'errores': errores, 'datos_js': {
            'existentes': existentes, 'previas': crudas, 'varios': request.POST.get('varios') == 'on',
            'tipos': [t for t, _ in activos]},
    })


# ── Un proyecto habilitado: sus servicios ────────────────────────────────────

def _proyecto(request, pk):
    p = get_object_or_404(Proyecto.objects.de_empresa(request.empresa).activos(), pk=pk)
    if not habilitacion.esta_habilitado(p):
        raise Http404
    if habilitacion.pmo_acotado(request.user, request.empresa) and not p.servicios.filter(
            pk__in=habilitacion.servicios_pmo(request.user, request.empresa)).exists():
        raise Http404   # PMO acotado: solo los proyectos donde es PMO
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
    _proyecto(request, pk)   # PMO acotado: 404 en los proyectos donde no lo es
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
            s = habilitacion.habilitar(p, [{'servicio': None, 'nombre': form.cleaned_data['nombre'],
                                            'contratista': form.cleaned_data['contratista'],
                                            'con_contrato': form.cleaned_data['con_contrato'],
                                            'numero_oc': form.cleaned_data['numero_oc'],
                                            'campo': elegidos.get('campo', False),
                                            'gabinete': elegidos.get('gabinete', False),
                                            'supervisores': sup, 'especialistas': esp}], request.user)[0]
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
                      })
    return render(request, 'reg_base/proyecto.html', {
        'p': p, 'filas': filas, 'form': form, 'tipos_activos': activos, 'contratistas': list(_contratistas(empresa)),
        'puede_quitar': not any(f['en_uso'] for f in filas), 'volver': volver,
        'con_gabinete': any(t == 'gabinete' for t, _ in activos),
        'supervisores': candidatos[0], 'especialistas': candidatos[1], 'pmos': pmos,
        'cambia_pmo': not habilitacion.pmo_acotado(request.user, empresa),
        'pmo': (pmo_actual := habilitacion.pmo_proyecto(p)),
        'pmo_fuera': pmo_actual if pmo_actual and pmo_actual not in pmos else None,   # ya no es «Project Manager»
        'editar': request.GET.get('editar', ''),   # «Asignar supervisor» de la lista: abre la ventana de ese servicio
        'puede_contratistas': True,   # quien habilita crea contratistas desde aquí (ver `habilitar`)
        'aqui': request.get_full_path(),
    })


@_acceso
@require_POST
def proyecto_pmo(request, pk):
    """Fija el PMO del proyecto (uno para todos sus servicios; sale en el Reporte ejecutivo)."""
    p = _proyecto(request, pk)
    if habilitacion.pmo_acotado(request.user, request.empresa):   # el PMO no se cambia ni se quita a sí mismo
        raise PermissionDenied
    pmos = habilitacion.candidatos_pmo(request.empresa)
    actual = habilitacion.pmo_proyecto(p)
    elegido = _pmo_elegido(request, pmos, actual)
    habilitacion.fijar_pmo_proyecto(p, elegido)
    nombre = next((habilitacion.nombre_persona(m) for m in [*pmos, actual] if m and str(m.pk) == elegido), '')
    messages.success(request, f'PMO de {p.nombre}: {nombre}.' if nombre else f'{p.nombre} queda sin PMO.')
    return _volver(request, p)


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
