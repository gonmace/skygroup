"""Informes semanales: lista, alta, pantalla de escritorio por capítulos, emisión y PDF."""
from datetime import date
from urllib.parse import quote

from django.contrib import messages
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from cuentas.capacidades import tiene_capacidad
from proyectos.eleccion_servicio import con_varios_servicios, nombre_con_servicio
from reg_actividades import servicios as pasos
from reg_actividades.models import DatoPaso
from reg_actividades.terminos import terminos
from reg_actividades.widgets.base import Contexto
from reg_base import acciones, habilitacion, revisiones
from reg_base.acceso import acceso_tipo
from reg_base.alcance import puede_escribir, registros_visibles, ve_todo
from reg_base.estado import color_estado
from reg_base.tipos import tipo

from reg_fotos.models import Foto

from . import planilla, servicios


def pestanas(activa, puede_gestionar):
    """Pestañas de Supervisión Gabinete: Reportes y, para quien gestiona, Línea base (antes dos entradas del menú)."""
    from django.urls import reverse
    if not puede_gestionar:
        return []
    return [{'nombre': 'Reportes', 'url': reverse('reg_gabinete_base:lista'), 'activa': activa == 'informes'},
            {'nombre': 'Línea base', 'url': reverse('reg_gabinete_base:proyectos'), 'activa': activa == 'linea_base'}]

from .forms import DIAS, NuevoInformeForm
from proyectos import estados
from .models import CLAVE, ActualizacionBase, LineaBase, ProyectoGabinete, RegGabineteBase

POR_PAGINA = 25
ESTADOS_FILTRO = {'rojo': 3, 'amarillo': 1, 'verde': 2}   # situación del reporte → `orden_estado`


def _acceso(*caps):
    return acceso_tipo(CLAVE, 'reg.gabinete_base.ver', *caps)


def _visibles(request):
    return registros_visibles(request.user, request.empresa, RegGabineteBase.objects.all())


def _obtener(request, pk):
    return acciones.obtener_registro(request, RegGabineteBase, pk, 'proyecto__tipo', 'servicio')


@_acceso()
def lista(request):
    empresa, user = request.empresa, request.user
    qs = _visibles(request).vigentes()
    habilitados = list(ProyectoGabinete.objects.filter(empresa=empresa, habilitado_en__isnull=False)
                       .select_related('proyecto', 'servicio'))
    try:     # el filtro es por servicio; `?proyecto=` (enlaces de antes) elige el primero del proyecto
        sel = int(request.GET.get('servicio', ''))
    except ValueError:
        sel = next((pg.servicio_id for pg in habilitados if str(pg.proyecto_id) == request.GET.get('proyecto')), None)
    if sel is None and len(habilitados) == 1:   # con un solo servicio no hay nada que elegir
        sel = habilitados[0].servicio_id
    qs = qs.filter(servicio_id=sel) if sel is not None else qs.none()   # los reportes salen al elegir un servicio
    # Mismos filtros que Supervisión Campo: situación del reporte y rango de fechas de corte.
    estado = request.GET.get('estado', '')
    desde, hasta = request.GET.get('desde', ''), request.GET.get('hasta', '')
    qs = qs.with_estado()
    if estado in ESTADOS_FILTRO:
        qs = qs.filter(orden_estado=ESTADOS_FILTRO[estado])
    for campo, valor in (('fecha__gte', desde), ('fecha__lte', hasta)):
        try:
            qs = qs.filter(**{campo: date.fromisoformat(valor)}) if valor else qs
        except ValueError:
            pass
    pagina = Paginator(qs.select_related('proyecto', 'servicio__contratista', 'user').order_by('-fecha', '-id'),
                       POR_PAGINA).get_page(request.GET.get('page'))
    for r in pagina:
        r.color = color_estado(r)
        r.eliminable = puede_eliminar(user, r)
        med = servicios.medicion(r) if r.has_widgets or r.concluido else None
        r.avance_pct = med['ind']['pct_real'] if med else 0
    puede_gestionar = tiene_capacidad(user, 'reg.gabinete_base.linea_base', empresa)
    servicios_gb = _servicios_lista(request, puede_gestionar)
    actualizar_sel = next((f['actualizar'] for f in servicios_gb if f['s'].pk == sel), None)
    actualizar_sel_abierta = any(f['actualizar_abierta'] for f in servicios_gb if f['s'].pk == sel)   # antes de filtrar por la búsqueda
    # El servicio elegido aún sin línea base vigente (sin empezar o en preparación): en vez de reportes se explica qué falta.
    sel_sin_base = next((f for f in servicios_gb if f['s'].pk == sel and not (f['pg'] and f['pg'].habilitado)), None)
    nuevo_pk = request.session.pop('gb_nuevo', None)   # el reporte recién creado parpadea una vez
    q = request.GET.get('q', '').strip()
    if q:   # la búsqueda filtra la tabla de arriba por código, proyecto o servicio (como en Supervisión Campo)
        buscado = q.lower()
        servicios_gb = [f for f in servicios_gb if buscado in ' '.join(
            (f['s'].proyecto.codigo or '', f['s'].proyecto.nombre, f['s'].nombre)).lower()]
    from reg_base.lista_sitios import ordenar_columnas
    servicios_gb, cab = ordenar_columnas(request, servicios_gb, {
        'proyecto': lambda f: f['s'].proyecto.codigo or f['s'].proyecto.nombre, 'estado': lambda f: f['estado_info']['nombre'],
        'base': lambda f: f['estado'], 'reportes': lambda f: f['n_reportes'], 'corte': lambda f: f['ultimo']})
    return render(request, 'reg_gabinete_base/lista.html', {
        'cab': cab,
        'pestanas': pestanas('informes', puede_gestionar), 'pagina': pagina, 'habilitados': habilitados, 'sel': sel,
        'estado': estado, 'desde': desde, 'hasta': hasta, 'q': q,
        'servicios_gb': servicios_gb, 'sel_sin_base': sel_sin_base, 'en_preparacion': any(f['pg'] and not f['pg'].habilitado for f in servicios_gb), 'actualizar_sel': actualizar_sel, 'actualizar_sel_abierta': actualizar_sel_abierta, 'nuevo_pk': nuevo_pk, 'resumen': {
            'servicios': len(servicios_gb), 'vigentes': sum(1 for f in servicios_gb if f['pg'] and f['pg'].habilitado),
            'sin_base': sum(1 for f in servicios_gb if not (f['pg'] and f['pg'].habilitado)),
            'borradores': sum(f['borradores'] for f in servicios_gb)},
        'varios': con_varios_servicios(empresa),
        'sel_proyecto': next((pg.proyecto_id for pg in habilitados if pg.servicio_id == sel), None),
        'puede_nuevo': tiene_capacidad(user, 'reg.cargar_datos', empresa)
            and all(f['crea'] for f in servicios_gb if f['s'].pk == sel),
        'puede_gestionar': puede_gestionar, 'puede_dia_corte': puede_gestionar and ve_todo(user, empresa), 'dias': DIAS, 'dia_corte': empresa.dia_corte_gabinete,
        'dia_corte_nombre': dict(DIAS)[empresa.dia_corte_gabinete]})


def _ejecutor(user, empresa):
    """Su Rol en Reportes es Ejecutor (los PMO con ese Rol reciben las capacidades de Coordinador, acotadas a sus proyectos)."""
    from cuentas.capacidades import membresia_activa
    from cuentas.roles import RolBase, rol_en
    m = membresia_activa(user, empresa)
    return m is not None and str(rol_en(m, 'reg')) == str(RolBase.MIEMBRO)


def _servicios_lista(request, coordina):
    """Arriba de la lista: los servicios habilitados para Gabinete (Reportes → Proyectos) que la persona ve, con su
    línea base. Antes del primer reporte hay que prepararla (Coordinador o supervisor del equipo del servicio)."""
    from django.db.models import Count
    from django.urls import reverse
    empresa, user = request.empresa, request.user
    qs = habilitacion.servicios_habilitados(empresa, 'gabinete')
    from reg_base.alcance import ve_todo
    propios = habilitacion.servicios_del_usuario(user, empresa)
    acotado = not ve_todo(user, empresa) and (not coordina or (habilitacion.es_pmo(user, empresa) and _ejecutor(user, empresa)))
    if acotado:   # equipo del servicio y, con el Rol Ejecutor, los proyectos donde es PMO
        qs = qs.filter(pk__in=propios)
    supervisa = set(habilitacion.servicios_supervisados(user, empresa, 'gabinete').values_list('pk', flat=True))
    crea = tiene_capacidad(user, 'reg.cargar_datos', empresa)
    from django.db.models import Max, Q
    abiertas = {a.base.servicio_id: a for a in ActualizacionBase.objects.filter(
        base__empresa=empresa, estado__in=ActualizacionBase.ABIERTAS).select_related('base')}
    aprueba = tiene_capacidad(user, 'reg.gabinete_base.linea_base', empresa)
    versiones = dict(LineaBase.objects.filter(base__empresa=empresa).values_list('base_id').annotate(v=Max('version')))
    por_servicio = {x['servicio_id']: x for x in _visibles(request).vigentes().order_by().values('servicio_id')
                    .annotate(n=Count('pk'), borradores=Count('pk', filter=Q(concluido=False)), ultimo=Max('fecha'))}
    total = ve_todo(user, empresa)
    pmo = habilitacion.pmo_acotado(user, empresa)
    a_cargo = set() if total else habilitacion.servicios_a_cargo(user, empresa)
    filas = []
    for s in (qs.select_related('proyecto', 'proyecto__estado_por', 'estado_por', 'contratista', 'gabinete')
              .order_by('proyecto__codigo', 'proyecto__nombre', 'orden', 'pk')):
        pg = s.gabinete if hasattr(s, 'gabinete') else None
        en_cargo = total or s.pk in a_cargo
        prepara = (coordina and en_cargo) or s.pk in supervisa
        aprueba_aqui = aprueba and en_cargo
        crea_aqui = crea and (not pmo or en_cargo or s.pk in supervisa)
        supervisores, _ = habilitacion.equipo(s)
        if pg is None:
            estado, clase = 'Sin línea base', 'badge-error'
            accion = (('Preparar línea base', reverse('reg_gabinete_base:habilitar')
                       + f'?proyecto={s.proyecto_id}&servicio={s.pk}', 'plus') if prepara else None)
        elif not pg.habilitado:
            estado, clase = 'En preparación', 'badge-warning'
            accion = ('Continuar línea base', reverse('reg_gabinete_base:continuar', args=[pg.pk]), 'pencil') if prepara else None
        else:
            estado, clase = 'Vigente', 'badge-success'
            accion = (('Nuevo reporte', reverse('reg_gabinete_base:nuevo') + f'?proyecto={s.proyecto_id}&servicio={s.pk}', 'plus')
                      if crea_aqui else None)
        # Actualizar la línea base de un servicio vigente: la prepara el supervisor y la aprueba el Coordinador.
        actualizar = None
        if pg is not None and pg.habilitado:
            abierta = abiertas.get(s.pk)
            if abierta is None:
                actualizar = ('Actualizar línea base', reverse('reg_gabinete_base:actualizar', args=[pg.pk])) if prepara else None
            else:
                estado, clase = ('Por aprobar' if abierta.estado == ActualizacionBase.Estado.ENVIADA else 'En actualización'), 'badge-warning'
                if abierta.estado == ActualizacionBase.Estado.ENVIADA:
                    # 3.er valor: espera la aprobación de quien mira (el Coordinador) → icono animado
                    actualizar = ('Revisar y aprobar la actualización' if aprueba_aqui else 'Ver la actualización',
                                  reverse('reg_gabinete_base:linea_base', args=[pg.pk]), bool(aprueba_aqui)) if (prepara or aprueba_aqui) else None
                elif prepara:
                    actualizar = ('Continuar actualización', reverse('reg_gabinete_base:continuar', args=[pg.pk]))
        datos = por_servicio.get(s.pk, {})
        pr = s.proyecto   # fase y estado del proyecto, como en Supervisión Campo (reg_base.lista_sitios.completar_sitios)
        e_fecha, e_por, e_motivo = s.estado_origen   # el Estado es del servicio (o el del proyecto si no tiene propio)
        quien = e_por.get_full_name() if e_por else ''
        detalle = ' · '.join(filter(None, (f'Desde el {e_fecha:%d/%m/%Y}' if e_fecha else '', quien, e_motivo or '')))
        filas.append({'s': s, 'pg': pg, 'estado': estado, 'fase_info': estados.info(empresa, pr.fase, estados.FASES) if pr.fase else None,
                      'estado_info': estados.info(empresa, s.estado_efectivo), 'estado_detalle': detalle, 'n_reportes': datos.get('n', 0),
                      'crea': crea_aqui, 'borradores': datos.get('borradores', 0), 'ultimo': datos.get('ultimo'), 'clase': clase, 'accion': accion, 'actualizar': actualizar, 'actualizar_abierta': pg is not None and pg.habilitado and abiertas.get(s.pk) is not None,
                      'version': servicios.texto_version(versiones[pg.pk]) if pg is not None and pg.pk in versiones else '',
                      'ver_base': reverse('reg_gabinete_base:linea_base', args=[pg.pk]) if pg and pg.habilitado else '',
                      'supervisores': ', '.join(habilitacion.nombre_persona(m) for m in supervisores)})
    from reg_base import resumen as datos_resumen
    return datos_resumen.ordenar_por_proyecto(filas, user, empresa, lambda f: f['s'].proyecto_id)


def _crear_reporte(request, form, habilitados):
    """Crea el reporte con lo que `form` ya validó (proyecto, servicio y fecha de corte). Devuelve el reporte o None, con el
    motivo en `form`."""
    empresa, user = request.empresa, request.user
    d = form.cleaned_data
    pg = habilitados.get(servicio=d['servicio'])
    ultimo = (RegGabineteBase.objects.filter(empresa=empresa, servicio=d['servicio'], is_deleted=False)
              .order_by('-fecha').first())
    if d['fecha'] < pg.fecha_inicio:
        form.add_error('fecha', f'El contrato empieza el {pg.fecha_inicio:%d/%m/%Y}.')
    elif ultimo and d['fecha'] <= ultimo.fecha:
        form.add_error('fecha', f'El corte debe ser posterior al del reporte {ultimo.numero} ({ultimo.fecha:%d/%m/%Y}).')
    else:
        try:
            with transaction.atomic():
                nuevo = RegGabineteBase.objects.create(
                    empresa=empresa, proyecto=d['proyecto'], servicio=d['servicio'], fecha=d['fecha'],
                    user=habilitacion.responsable_para(d['servicio'], user), periodo_desde=servicios.inicio_de_periodo(pg, d['fecha']))
                servicios.heredar_de_anterior(nuevo, RegGabineteBase.objects.filter(
                    empresa=empresa, servicio=d['servicio'], is_deleted=False, rev_vigente=True, fecha__lt=d['fecha'])
                    .order_by('-fecha', '-numero').first())
            return nuevo
        except ValidationError as exc:
            form.add_error(None, exc.messages[0])
        except IntegrityError:
            form.add_error(None, 'Otra persona acaba de crear un reporte de este servicio: vuelve a intentarlo.')
    return None


@require_POST
@_acceso('reg.cargar_datos')
def crear(request):
    """El «+» del servicio en la lista: crea ya el reporte con corte de **hoy** y vuelve a la lista, donde queda arriba y
    parpadea para abrirlo e ingresar los datos. Sin formulario. El corte debe ser posterior al del último reporte."""
    empresa = request.empresa
    habilitados = ProyectoGabinete.objects.filter(empresa=empresa, habilitado_en__isnull=False)
    try:
        pg = habilitados.select_related('proyecto', 'servicio').get(servicio_id=int(request.POST.get('servicio', '')))
    except (ValueError, ProyectoGabinete.DoesNotExist):
        raise Http404
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    def responder(ok, texto):
        if ajax:   # la página no se recarga: `data-ajax` muestra el aviso y vuelve a pedir la tabla de reportes
            return JsonResponse({'ok': ok, 'message': texto, 'mensajes': [{'texto': texto, 'tipo': 'success' if ok else 'error'}],
                                 'url': (reverse('reg_gabinete_base:lista') + f'?servicio={r.servicio_id}') if ok else None},
                                status=200 if ok else 400)
        (messages.success if ok else messages.error)(request, texto)
        return redirect(reverse('reg_gabinete_base:lista') + f'?servicio={pg.servicio_id}#reportes')

    reportes = RegGabineteBase.objects.filter(empresa=empresa, servicio_id=pg.servicio_id, is_deleted=False)
    borrador = reportes.filter(concluido=False).order_by('-fecha').first()
    if borrador:   # uno a la vez: evita acumular reportes vacíos con cada clic
        return responder(False, f'Ya hay un reporte en borrador (n.º {borrador.numero}, corte del {borrador.fecha:%d/%m/%Y}): '
                                'ábrelo y emítelo antes de crear otro.')
    fecha, desde = servicios.corte_de_hoy(empresa, pg)
    if fecha is None:   # un reporte nunca lleva un corte a futuro
        ultimo = reportes.order_by('-fecha').first()
        return responder(False, (f'Hoy ya está cubierto por el reporte {ultimo.numero} (corte del {ultimo.fecha:%d/%m/%Y}): '
                                 f'el siguiente se puede crear desde el {desde:%d/%m/%Y}.') if ultimo else
                         f'El contrato empieza el {pg.fecha_inicio:%d/%m/%Y}: todavía no se puede crear un reporte.')
    form = NuevoInformeForm({'proyecto': pg.proyecto_id, 'servicio': pg.servicio_id, 'fecha': fecha.isoformat()},
                            empresa=empresa, usuario=request.user)
    r = _crear_reporte(request, form, habilitados) if form.is_valid() else None
    if r is None:
        return responder(False, ' '.join(m for lista in form.errors.values() for m in lista) or 'No se pudo crear el reporte.')
    request.session['gb_nuevo'] = r.pk
    return responder(True, f'Reporte {r.numero} de {nombre_con_servicio(r.proyecto, r.servicio)} creado, con corte de hoy '
                           f'({r.fecha:%d/%m/%Y}).')


@_acceso('reg.cargar_datos')
def nuevo(request):
    empresa, user = request.empresa, request.user
    habilitados = ProyectoGabinete.objects.filter(empresa=empresa, habilitado_en__isnull=False)
    if not habilitados.exists():
        if ProyectoGabinete.objects.filter(empresa=empresa, habilitado_en__isnull=True).exists():   # empezada, sin confirmar
            messages.info(request, 'La línea base está en preparación: termínala y confírmala para poder crear reportes.')
        else:
            messages.info(request, 'Primero prepara la línea base del servicio: sin ella no hay contra qué medir el avance.')
        return redirect('reg_gabinete_base:lista')
    try:
        pg = habilitados.filter(proyecto_id=int(request.GET.get('proyecto', ''))).order_by('servicio__orden', 'pk')
        pg = pg.filter(servicio_id=int(request.GET['servicio'])).first() if request.GET.get('servicio') else pg.first()
    except ValueError:
        pg = None
    inicial = ({'proyecto': pg.proyecto_id, 'servicio': pg.servicio_id, 'fecha': servicios.corte_de_hoy(empresa, pg)[0] or date.today()}
               if pg else {})
    form = NuevoInformeForm(request.POST or None, initial=inicial, empresa=empresa, usuario=user)
    if request.method == 'POST' and form.is_valid():
        r = _crear_reporte(request, form, habilitados)
        if r:
            messages.success(request, f'Reporte {r.numero} de {nombre_con_servicio(r.proyecto, r.servicio)} creado.')
            return redirect('reg_gabinete_base:detalle', pk=r.pk)
    return render(request, 'reg_gabinete_base/nuevo.html', {'form': form})


def _estado_capitulo(bloques):
    """('ok' | 'parcial' | 'vacio' | 'opcional', texto) de un capítulo para la barra lateral."""
    obligatorios = [b['nivel'] for b in bloques if not b['opcional']]
    if obligatorios:
        color = pasos.nivel_paso(obligatorios, False)
        return {'verde': ('ok', 'Completo'), 'amarillo': ('parcial', 'Parcial'), 'rojo': ('vacio', 'Sin datos')}[color]
    # Capítulo solo con opcionales: parcial si alguno lo está; completo si hay algo completo y nada parcial (un opcional
    # vacío no lo impide).
    if any(b['nivel'] == 2 for b in bloques):
        return 'parcial', 'Con pendientes'   # observaciones abiertas, no datos por llenar
    if any(b['nivel'] >= 3 for b in bloques) and all(b['nivel'] >= 3 or b['nivel'] <= 1 for b in bloques):
        return 'ok', 'Completo'
    return 'opcional', 'Opcional'


def _pantalla(request, r, nombre, errores=None, post=None, status=200):
    """La pantalla del informe con el capítulo `nombre` abierto. Con `errores`, se repinta lo que la persona escribió."""
    user, empresa = request.user, request.empresa
    escribe = puede_escribir(user, r)
    datos = pasos._datos_por_paso(r)
    capitulos, actual = [], None
    for a in pasos.asignados_de(r, CLAVE):
        bloques, _ = pasos.construir_paso(r, CLAVE, a.paso, datos.get(a.paso.nombre), user, escribe, datos)
        estado, texto = _estado_capitulo(bloques)
        dato = datos.get(a.paso.nombre)
        if dato and not dato.tiene_datos and a.paso.nombre in servicios.HEREDADOS:
            estado, texto = 'vacio', 'Sin datos'   # solo lo copiado del reporte anterior: falta revisarlo y guardar
        capitulo = {'paso': a.paso, 'bloques': bloques, 'estado': estado, 'estado_texto': texto,
                    'n': len(capitulos) + 1, 'opcional': not any(not b['opcional'] for b in bloques)}
        capitulos.append(capitulo)
        if a.paso.nombre == nombre:
            actual = capitulo
    if nombre and actual is None:
        raise Http404('Ese capítulo no pertenece a la plantilla del reporte.')
    if actual is None and capitulos:   # sin capítulo pedido: el primero con datos pendientes (si está en borrador)
        pendientes = [c for c in capitulos if c['estado'] in ('vacio', 'parcial')] if escribe and not r.concluido else []
        actual = (pendientes or capitulos)[0]
    if errores and actual:
        for b in actual['bloques']:
            b['errores'] = errores.get(b['pw'].widget_slug, [])
            if b['widget'].guarda_datos:
                contexto = Contexto(registro=r, paso=actual['paso'], clave=CLAVE, user=user, puede_escribir=True,
                                    extra={'previos': b['datos']})
                escrito, _errs = b['widget'].leer(post, request.FILES, b['pw'].config, contexto)
                b['datos'] = escrito
                b.update(b['widget'].contexto(escrito, b['pw'].config, contexto))
    posicion = actual['n'] - 1 if actual else 0
    puede_emitir = tiene_capacidad(user, 'reg.concluir', empresa) and not r.concluido
    faltan = servicios.faltan_para_emitir(r) if puede_emitir else []
    # Obligatorios sin ningún dato: el interruptor de emitir queda apagado hasta llenarlos.
    vacios = servicios.vacios_para_emitir(r) if puede_emitir else []
    med = servicios.medicion(r)
    # Sin el avance físico de la semana cargado, los indicadores darían «Crítico» por falta de datos, no por atraso.
    cap_avance = next((c for c in capitulos if c['paso'].nombre == 'gb_avance_fisico'), None)
    avance_pendiente = bool(cap_avance and cap_avance['estado'] == 'vacio' and not r.concluido)
    return render(request, 'reg_gabinete_base/detalle.html', {
        'titulo_migas': f'Reporte {r.numero} · {r.fecha:%d/%m/%Y}',
        'cap_avance': cap_avance, 'avance_pendiente': avance_pendiente, 'puede_eliminar': puede_eliminar(user, r),
        'r': r, 'tipo': tipo(CLAVE), 'terminos': terminos(r, CLAVE), 'med': med,
        'capitulos': capitulos, 'capitulo': actual, 'bloques': actual['bloques'] if actual else [],
        'anterior': capitulos[posicion - 1] if posicion > 0 else None,
        'siguiente': capitulos[posicion + 1] if posicion + 1 < len(capitulos) else None,
        'completos': sum(1 for c in capitulos if c['estado'] == 'ok'),
        'total_capitulos': len(capitulos),
        'puede_escribir': escribe,
        'puede_emitir': puede_emitir,
        'aviso_vacios': f'Para emitir, llena primero: {", ".join(vacios)}.' if vacios else '',
        'aviso_faltan': f'Puedes emitir, pero es conveniente completar todos los datos: {", ".join(faltan)}.' if faltan else '',
        'confirmar_incompleta': (f'Faltan datos en: {", ".join(faltan)}. Si emites ahora quedará incompleto y de solo '
                                 'lectura; para completarlo tendrás que crear una revisión.') if faltan else '',
        'puede_reabrir': r.concluido and (user.is_superuser or tiene_capacidad(user, 'reg.reabrir', empresa)),
        'informes': _visibles(request).vigentes().filter(servicio_id=r.servicio_id).order_by('numero'),
        'nombre_servicio': nombre_con_servicio(r.proyecto, r.servicio),
        **revisiones.contexto(user, r, tipo(CLAVE)),
    }, status=status)


@_acceso()
def detalle(request, pk):
    return _pantalla(request, _obtener(request, pk), request.GET.get('capitulo', ''))


@require_POST
@_acceso('reg.cargar_datos')
def guardar(request, pk, nombre):
    r = _obtener(request, pk)
    acciones.exigir_escritura(request.user, r)
    asignado = next((a for a in pasos.asignados_de(r, CLAVE) if a.paso.nombre == nombre), None)
    if asignado is None:
        raise Http404('Ese capítulo no pertenece a la plantilla del reporte.')
    ok, errores = pasos.guardar_paso(r, asignado.paso, request.POST, request.FILES, user=request.user)
    r.__dict__.pop('_gb_memo', None)
    if ok:
        r.save(update_fields=['updated_at'])
        messages.success(request, f'«{asignado.paso.titulo}» guardado.')
        seguir = request.POST.get('seguir', '')   # «Guardar y seguir»: abre el capítulo siguiente
        capitulos = [a.paso.nombre for a in pasos.asignados_de(r, CLAVE)]
        if nombre == capitulos[-1]:   # «Guardar y finalizar»: vuelve a la lista de Supervisión Gabinete
            return _volver_a_la_lista(request, r)
        if seguir not in capitulos:
            seguir = nombre
        return redirect(f'{request.path.rsplit("/capitulo/", 1)[0]}/?capitulo={quote(seguir)}')
    primeros = [e for lista_ in errores.values() for e in lista_]
    messages.error(request, f'No se guardó nada. {" ".join(primeros[:3])}')
    return _pantalla(request, r, nombre, errores=errores, post=request.POST, status=422)


def _volver_a_la_lista(request, r):
    """La lista con el servicio del reporte elegido, bajada a sus reportes y con esa fila parpadeando."""
    request.session['gb_nuevo'] = r.pk
    return redirect(reverse('reg_gabinete_base:lista') + f'?servicio={r.servicio_id or ""}#reportes')


def _filas_de_avance(registro):
    med = servicios.medicion(registro)
    return servicios.filas_avance(med, semana={}) if med else []


@_acceso('reg.cargar_datos')
def avance_planilla(request, pk):
    """Excel con los ítems del contrato para llenar «Este período» y volver a cargarlo."""
    r = _obtener(request, pk)
    resp = HttpResponse(planilla.plantilla_avance(_filas_de_avance(r)),
                        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="avance-reporte-{r.numero}.xlsx"'
    return resp


@require_POST
@_acceso('reg.cargar_datos')
def avance_excel(request, pk):
    """Lee el Excel y devuelve las cantidades por ítem (empareja por código). No guarda: el navegador rellena las
    casillas y la persona guarda el capítulo."""
    r = _obtener(request, pk)
    acciones.exigir_escritura(request.user, r)
    archivo = request.FILES.get('archivo')
    if archivo is None:
        return JsonResponse({'ok': False, 'message': 'Elige el archivo Excel.'}, status=400)
    try:
        valores, avisos = planilla.leer_avance_excel(archivo, _filas_de_avance(r))
    except ValidationError as exc:
        return JsonResponse({'ok': False, 'message': ' '.join(exc.messages)}, status=400)
    return JsonResponse({'ok': True, 'valores': {str(k): format(v.normalize(), 'f') for k, v in valores.items()},
                         'avisos': avisos,
                         'message': f'{len(valores)} ítem(s) cargados desde el Excel. Revísalos y guarda el capítulo.'})


def _anexo_json(foto):
    return {'id': foto.pk, 'miniatura': reverse('reg_fotos:miniatura', args=[foto.pk]),
            'imagen': reverse('reg_fotos:imagen', args=[foto.pk]), 'nombre': foto.descripcion}


@require_POST
@_acceso('reg.cargar_datos')
def anexo_subir(request, pk):
    """Agrega imágenes propias al anexo del reporte (planos, capturas, documentos…): no se exigen fecha ni ubicación, a
    diferencia de las fotos de campo. Responde JSON para el botón de «Anexos»."""
    from reg_fotos import servicios as fotos_servicios
    from .widgets import ETAPA_ANEXO, FotosCampoWidget
    r = _obtener(request, pk)
    acciones.exigir_escritura(request.user, r)
    archivos = request.FILES.getlist('imagenes')
    if not archivos:
        return JsonResponse({'ok': False, 'message': 'No se recibieron imágenes.'}, status=400)
    ct = ContentType.objects.get_for_model(RegGabineteBase)
    actuales = Foto.objects.filter(content_type=ct, object_id=r.pk, etapa=ETAPA_ANEXO).count()
    if actuales + len(archivos) > FotosCampoWidget.MAXIMO:
        return JsonResponse({'ok': False, 'message': f'El anexo admite hasta {FotosCampoWidget.MAXIMO} imágenes propias; '
                             f'ya hay {actuales}.'}, status=400)
    subidas, errores = [], []
    for f in archivos:
        try:
            subidas.append(fotos_servicios.guardar_foto(f, autor=request.user, registro=r, etapa=ETAPA_ANEXO,
                                                        exigir_metadatos=False))
        except ValidationError as exc:
            errores.append(f'{f.name}: {exc.messages[0]}')
        except Exception:
            errores.append(f'{f.name}: error de almacenamiento.')
    if not subidas:
        return JsonResponse({'ok': False, 'message': ' '.join(errores) or 'No se pudo subir ninguna imagen.'}, status=400)
    mensaje = f'Se agregó {len(subidas)} imagen' if len(subidas) == 1 else f'Se agregaron {len(subidas)} imágenes'
    if errores:
        mensaje += '. No se pudieron subir: ' + ' '.join(errores)
    return JsonResponse({'ok': True, 'message': mensaje + '.', 'fotos': [_anexo_json(x) for x in subidas]})


@require_POST
@_acceso('reg.cargar_datos')
def anexo_quitar(request, pk, foto_id):
    """Quita una imagen propia del anexo (las fotos de campo no se tocan: solo se desmarcan)."""
    from .widgets import ETAPA_ANEXO
    r = _obtener(request, pk)
    acciones.exigir_escritura(request.user, r)
    ct = ContentType.objects.get_for_model(RegGabineteBase)
    foto = Foto.objects.filter(pk=foto_id, content_type=ct, object_id=r.pk, etapa=ETAPA_ANEXO).first()
    if foto is None:
        return JsonResponse({'ok': False, 'message': 'Esa imagen ya no está en el anexo.'}, status=404)
    foto.delete()
    return JsonResponse({'ok': True, 'message': 'Imagen quitada del anexo.'})


@require_POST
@_acceso('reg.concluir')
def emitir(request, pk):
    """Emite el informe (queda de solo lectura). Se puede emitir incompleto: queda el aviso de lo que faltó."""
    r = _obtener(request, pk)
    if r.concluido:
        raise Http404
    if not puede_escribir(request.user, r):
        raise PermissionDenied
    vacios = servicios.vacios_para_emitir(r)
    if vacios:
        messages.error(request, f'No se emitió: estos capítulos obligatorios no tienen datos: {", ".join(vacios)}.')
        return redirect('reg_gabinete_base:detalle', pk=pk)
    servicios.ajustar_estado_general(r)   # lo emitido nunca sale mejor que el análisis
    faltan = servicios.faltan_para_emitir(r)
    r.concluido, r.emitido_en, r.emitido_por = True, timezone.now(), request.user
    r.save(update_fields=['concluido', 'emitido_en', 'emitido_por', 'updated_at'])
    t = terminos(r, CLAVE)
    if faltan:
        messages.warning(request, f'{t.Doc} {t.hecho} con datos incompletos y de solo lectura. Faltan datos en: '
                                  f'{", ".join(faltan)}. Para completarlos, crea una revisión.')
    else:
        messages.success(request, f'{t.Doc} {t.hecho}: quedó de solo lectura.')
    return _volver_a_la_lista(request, r)   # emitido: vuelve a la lista (el aviso sale allí)


@require_POST
@_acceso()
def reabrir(request, pk):
    r = _obtener(request, pk)
    if not r.concluido:
        raise Http404
    if not (request.user.is_superuser or tiene_capacidad(request.user, 'reg.reabrir', request.empresa)):
        raise PermissionDenied
    r.concluido, r.emitido_en, r.emitido_por = False, None, None
    r.save(update_fields=['concluido', 'emitido_en', 'emitido_por', 'updated_at'])
    t = terminos(r, CLAVE)
    messages.success(request, f'{t.Doc} {t.reabierto}: ya se puede editar.')
    return redirect('reg_gabinete_base:detalle', pk=pk)


def _sin_datos(r):
    """El reporte no tiene nada cargado (ningún capítulo con datos)."""
    ct = ContentType.objects.get_for_model(RegGabineteBase)
    return not DatoPaso.objects.filter(content_type=ct, object_id=r.pk, tiene_datos=True).exists()


def puede_eliminar(user, r):
    """El superusuario elimina cualquier borrador; quien puede cargar el reporte, solo si está vacío (lo creó por error)."""
    if r.concluido:
        return False
    return user.is_superuser or (puede_escribir(user, r) and _sin_datos(r))


@require_POST
@_acceso()
def eliminar(request, pk):
    r = _obtener(request, pk)
    t = terminos(r, CLAVE)
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    def responder(ok, texto, estado=200, destino=None):
        if ajax:
            return JsonResponse({'ok': ok, 'message': texto, 'mensajes': [{'texto': texto, 'tipo': 'success' if ok else 'error'}],
                                 'url': (reverse('reg_gabinete_base:lista') + f'?servicio={r.servicio_id}') if ok else None},
                                status=estado)
        (messages.success if ok else messages.error)(request, texto)
        return redirect(destino or 'reg_gabinete_base:lista')

    if r.concluido:
        return responder(False, f'{t.Un} {t.doc} {t.hecho} no se puede eliminar: crea una revisión.', 409,
                         reverse('reg_gabinete_base:detalle', args=[pk]))
    if not puede_eliminar(request.user, r):
        if puede_escribir(request.user, r):
            return responder(False, f'Este reporte ya tiene datos cargados: solo el superusuario puede eliminarlo.', 403,
                             reverse('reg_gabinete_base:detalle', args=[pk]))
        raise PermissionDenied
    r.soft_delete()
    if r.rev_vigente:
        resto = r.revisiones().order_by('-rev_numero').first()
        if resto is not None:
            revisiones.elegir_vigente(resto)
    return responder(True, f'Reporte {r.numero} eliminado.')


def _vista_previa(request, pk):
    """Solo el superusuario: el reporte como se vería en el PDF, sin generarlo."""
    if not request.user.is_superuser:
        raise PermissionDenied
    r = _obtener(request, pk)
    return r, servicios.medicion(r)


@_acceso()
def vista(request, pk):
    from .pdf import reporte
    r, med = _vista_previa(request, pk)
    if med is None:
        messages.error(request, 'El servicio ya no está habilitado: no se puede ver el reporte.')
        return redirect('reg_gabinete_base:detalle', pk=pk)
    return HttpResponse(reporte.html_vista(r, reverse('reg_gabinete_base:vista_css', args=[pk])))


@_acceso()
def vista_css(request, pk):
    from .pdf import reporte
    r, _ = _vista_previa(request, pk)
    return HttpResponse(reporte.css_vista(r), content_type='text/css; charset=utf-8')


@_acceso()
def pdf(request, pk):
    from .pdf import reporte
    r = _obtener(request, pk)
    if servicios.medicion(r) is None:
        messages.error(request, 'El servicio ya no está habilitado: no se puede generar el reporte.')
        return redirect('reg_gabinete_base:detalle', pk=pk)
    resp = HttpResponse(reporte.generar(r), content_type='application/pdf')
    resp['Content-Disposition'] = f'inline; filename="{reporte.nombre_archivo(r)}"'
    return resp


@require_POST
@_acceso('reg.cargar_datos')
def observacion_cerrar(request, pk, hallazgo_id):
    """Cierra una observación de campo desde el capítulo Calidad, con su argumento e imágenes. Responde JSON."""
    r = _obtener(request, pk)
    acciones.exigir_escritura(request.user, r)
    try:
        cierre = servicios.cerrar_observacion(r, hallazgo_id, request.POST.get('argumento', ''),
                                              request.FILES.getlist('imagenes'), request.user,
                                              sin_imagenes=request.POST.get('sin_imagenes') == '1')
    except ValidationError as exc:
        return JsonResponse({'ok': False, 'message': ' '.join(exc.messages)}, status=400)
    return JsonResponse({'ok': True, 'message': f'{cierre.hallazgo.codigo} quedó cerrada el {r.fecha:%d/%m/%Y} con su argumento{"" if cierre.fotos().exists() else " (sin imágenes)"}.'})


@require_POST
@_acceso('reg.cargar_datos')
def observacion_cierre_editar(request, pk, hallazgo_id):
    """Corrige el argumento y las imágenes de un cierre hecho desde este reporte. Responde JSON."""
    r = _obtener(request, pk)
    acciones.exigir_escritura(request.user, r)
    try:
        cierre = servicios.editar_cierre(r, hallazgo_id, request.POST.get('argumento', ''), request.FILES.getlist('imagenes'),
                                         request.POST.getlist('quitar'), request.user,
                                         sin_imagenes=request.POST.get('sin_imagenes') == '1')
    except ValidationError as exc:
        return JsonResponse({'ok': False, 'message': ' '.join(exc.messages)}, status=400)
    return JsonResponse({'ok': True, 'message': f'Cierre de {cierre.hallazgo.codigo} actualizado.'})


@require_POST
@_acceso('reg.cargar_datos')
def observacion_comentar(request, pk, hallazgo_id):
    """Deja el comentario del reporte sobre una observación abierta, sin cerrarla. Responde JSON."""
    r = _obtener(request, pk)
    acciones.exigir_escritura(request.user, r)
    try:
        c = servicios.comentar_observacion(r, hallazgo_id, request.POST.get('texto', ''), request.user)
    except ValidationError as exc:
        return JsonResponse({'ok': False, 'message': ' '.join(exc.messages)}, status=400)
    return JsonResponse({'ok': True, 'message': f'Comentario guardado en {c.hallazgo.codigo}; sigue abierta.'})


@require_POST
@_acceso('reg.cargar_datos')
def observacion_comentario_quitar(request, pk, hallazgo_id):
    r = _obtener(request, pk)
    acciones.exigir_escritura(request.user, r)
    try:
        servicios.quitar_comentario_observacion(r, hallazgo_id)
    except ValidationError as exc:
        return JsonResponse({'ok': False, 'message': ' '.join(exc.messages)}, status=400)
    return JsonResponse({'ok': True, 'message': 'Comentario quitado.'})


@require_POST
@_acceso('reg.cargar_datos')
def observacion_reabrir(request, pk, hallazgo_id):
    """Deshace el cierre hecho desde este reporte (solo mientras no esté emitido). Responde JSON."""
    r = _obtener(request, pk)
    acciones.exigir_escritura(request.user, r)
    try:
        h = servicios.reabrir_observacion(r, hallazgo_id)
    except ValidationError as exc:
        return JsonResponse({'ok': False, 'message': ' '.join(exc.messages)}, status=400)
    return JsonResponse({'ok': True, 'message': f'{h.codigo} volvió a quedar abierta.'})
