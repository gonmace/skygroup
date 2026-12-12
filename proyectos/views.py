from functools import wraps

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, Count, Exists, IntegerField, OuterRef, Prefetch, Q, Value, When
from django.db.models.functions import Coalesce, Lower, NullIf
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils.formats import date_format
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from cuentas.capacidades import administra, requiere_capacidad, tiene_capacidad

from . import estados, importacion
from .campos import campos_de
from .forms import ProyectoForm, ServicioForm, TipoProyectoForm, UbicacionFormSet
from .models import Proyecto, ProyectoUbicacion, ServicioProyecto, TipoProyecto

POR_PAGINA = 25

# Columnas ordenables de la tabla: clave de la URL → (título, expresión de orden). El estado se ordena por su
# lugar en el ciclo de vida, no alfabéticamente.
COLUMNAS = [
    ('codigo', 'Código', Lower('codigo')),
    ('nombre', 'Nombre', Lower('nombre')),
    ('tipo', 'Tipo de estructura', Lower('tipo__nombre')),
    ('tipo_inversion', 'Tipo de inversión', Lower(NullIf('tipo_inversion', Value('')))),
    ('ubicacion', 'Ubicación', Lower(Coalesce(NullIf('comuna', Value('')), 'ciudad'))),
    ('fase', 'Fase', None),        # estado y fase se ordenan según la lista de cada empresa
    ('estado', 'Estado', None),
]


def _lineas_titulo(titulo):
    """Un encabezado de más de dos palabras va en dos filas, cortado donde ambas quedan más parejas."""
    palabras = titulo.split()
    if len(palabras) <= 2:
        return [titulo]
    cortes = ([' '.join(palabras[:i]), ' '.join(palabras[i:])] for i in range(1, len(palabras)))
    return min(cortes, key=lambda c: max(map(len, c)))


def _empresa(request):
    empresa = getattr(request, 'empresa', None)
    if empresa is None:
        raise Http404
    return empresa


@requiere_capacidad('proyectos.view')
def lista(request):
    empresa = _empresa(request)
    qs = Proyecto.objects.de_empresa(empresa).activos().select_related('tipo', 'empresa')
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(Q(nombre__icontains=q) | Q(codigo__icontains=q)
                       | Q(ciudad__icontains=q) | Q(comuna__icontains=q))
    estado = request.GET.get('estado', '')
    lista_estados = estados.opciones(empresa)
    if estado in dict(lista_estados):
        qs = qs.filter(estado=estado)
    campos = campos_de(empresa)
    lista_fases = estados.opciones(empresa, estados.FASES)
    fase = request.GET.get('fase', '')
    if fase in dict(lista_fases):
        qs = qs.filter(fase=fase)
    else:
        fase = ''
    # Botones de tipo (con cantidad, según la búsqueda y el estado elegidos). El filtro por tipo solo rige en la lista:
    # el mapa tiene sus propios botones y filtra sin volver al servidor.
    cuenta_tipos = dict(qs.order_by().values_list('tipo').annotate(n=Count('pk')))
    tipo = request.GET.get('tipo', '')
    tipo = int(tipo) if tipo.isdigit() else None
    if tipo is not None and request.GET.get('vista') != 'mapa':
        qs = qs.filter(tipo_id=tipo)
    else:
        tipo = None
    usa = {k: c['usar'] for k, c in campos.items()}
    usa['ubicacion'] = usa['comuna'] or usa['ciudad']
    disponibles = [(k, campos[k]['nombre'] if k in campos else t, e) for k, t, e in COLUMNAS if usa.get(k, True)]
    orden = request.GET.get('orden', '')
    descendente = request.GET.get('dir') == 'desc'
    expresiones = {k: e for k, _, e in disponibles}
    for nombre, valores in (('estado', lista_estados), ('fase', lista_fases)):
        if nombre in expresiones:
            expresiones[nombre] = Case(*[When(**{nombre: v}, then=Value(i)) for i, (v, _) in enumerate(valores)],
                                       output_field=IntegerField())
    expresion = expresiones.get(orden)
    if expresion is not None:
        qs = qs.order_by(expresion.desc(nulls_last=True) if descendente else expresion.asc(nulls_last=True), 'pk')
    else:
        orden = ''
        qs = qs.order_by('-creado', '-pk')     # por defecto: los más recientes primero
    vista = 'mapa' if request.GET.get('vista') == 'mapa' else 'lista'
    ubicar = request.GET.get('ubicar', '')
    ubicar = int(ubicar) if ubicar.isdigit() else None   # proyecto al que volar al abrir el mapa
    pagina, puntos = None, []
    if vista == 'mapa':
        # Todos los proyectos filtrados (sin paginar) que tengan al menos una ubicación. `tipo` va en el punto para
        # que el mapa filtre por tipo sin volver al servidor.
        sin_tipo = empresa.termino_proyecto_singular
        for p in qs.prefetch_related(Prefetch('ubicaciones', queryset=ProyectoUbicacion.objects.order_by('pk'))):
            u = next(iter(p.ubicaciones.all()), None)
            if u:
                puntos.append({
                    'id': p.pk, 'lat': float(u.lat), 'lon': float(u.lon), 'nombre': p.nombre, 'codigo': p.codigo,
                    'estado_txt': p.get_estado_display(), 'color': p.estado_info['hex'],
                    'tipo': p.tipo.nombre if p.tipo_id else sin_tipo,
                    'url': reverse('proyectos:detalle', args=[p.pk]),
                })
    else:
        qs = qs.annotate(tiene_ubicacion=Exists(ProyectoUbicacion.objects.filter(proyecto=OuterRef('pk'))))
        pagina = Paginator(qs, POR_PAGINA).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    params.pop('vista', None)
    params.pop('ubicar', None)
    base_tipos = params.copy()
    base_tipos.pop('tipo', None)
    botones_tipo = []
    tipos_con_datos = [t for t in empresa.tipos_proyecto.all() if cuenta_tipos.get(t.pk)]
    if usa['tipo'] and len(tipos_con_datos) > 1:
        botones_tipo.append({'nombre': 'Todos', 'n': sum(cuenta_tipos.values()), 'activo': tipo is None,
                             'url': '?' + base_tipos.urlencode()})
        for t in tipos_con_datos:
            q_t = base_tipos.copy()
            q_t['tipo'] = t.pk
            botones_tipo.append({'nombre': t.nombre, 'n': cuenta_tipos[t.pk], 'activo': tipo == t.pk,
                                 'url': '?' + q_t.urlencode()})
    base = params.copy()
    for k in ('orden', 'dir'):
        base.pop(k, None)
    columnas = []
    for clave, titulo, _ in disponibles:
        siguiente = 'desc' if (orden == clave and not descendente) else 'asc'
        base_q = base.copy()
        base_q['orden'], base_q['dir'] = clave, siguiente
        columnas.append({
            'titulo': titulo, 'lineas': _lineas_titulo(titulo), 'clave': clave, 'url': '?' + base_q.urlencode(),
            'activa': orden == clave, 'desc': orden == clave and descendente,
        })
    return render(request, 'proyectos/lista.html', {
        'nombre_tipo': campos['tipo']['nombre'],
        'vista': vista, 'ubicar': ubicar, 'orden': orden, 'dir': 'desc' if descendente else 'asc', 'columnas': columnas, 'pagina': pagina, 'puntos': puntos, 'q': q, 'estado': estado,
        'usa': usa, 'n_columnas': len(columnas) + 1,
        'tipo_sel': tipo, 'qs_filtros': params.urlencode(), 'botones_tipo': botones_tipo,
        'estados': lista_estados, 'fases': lista_fases, 'fase_sel': fase,
        'puede_gestionar': tiene_capacidad(request.user, 'proyectos.manage', empresa),
        'puede_importar': _puede_importar(request),
        'etiquetas_pendientes': _etiquetas_pendientes(request, empresa),
    })


def _etiquetas_pendientes(request, empresa):
    """Proyectos que Jornadas detectó en los reportes y aún no están en el modelo (solo para quien puede agregarlos)."""
    if not (empresa.tiene_modulo('jor') and tiene_capacidad(request.user, 'proyectos.manage', empresa)
            and tiene_capacidad(request.user, 'jor.etiquetas.manage', empresa)):
        return []
    from jor_actividades.servicios import etiquetas_pendientes_de_proyecto
    return list(etiquetas_pendientes_de_proyecto(empresa))


@requiere_capacidad('proyectos.view')
def detalle(request, pk):
    proyecto = get_object_or_404(
        Proyecto.objects.de_empresa(_empresa(request)).activos().select_related('tipo', 'empresa'), pk=pk,
    )
    empresa = _empresa(request)
    puede_chat = empresa.tiene_modulo('msj') and tiene_capacidad(request.user, 'msj.usar', empresa)
    if puede_chat:
        from mje_mensajes.servicios import puede_ver_proyecto
        puede_chat = puede_ver_proyecto(request.user, empresa, proyecto)
    campos = campos_de(empresa)
    puede_gestionar = tiene_capacidad(request.user, 'proyectos.manage', empresa)
    datos = []
    if proyecto.fecha_estado:
        datos.append(('Estado desde', date_format(proyecto.fecha_estado, 'd/m/Y')))
    for clave in ('codigo_operador', 'region', 'comuna', 'ciudad', 'gestion', 'tipo_inversion', 'solicitante',
                  'cuenta', 'presupuesto'):
        valor = getattr(proyecto, clave)
        if campos[clave]['usar'] and valor not in (None, '') and (clave != 'presupuesto' or puede_gestionar):
            datos.append((campos[clave]['nombre'], floatformat(valor, '2g') if clave == 'presupuesto' else valor))
    return render(request, 'proyectos/detalle.html', {
        'servicios': list(proyecto.servicios.select_related('contratista')),
        'p': proyecto, 'ubicaciones': proyecto.ubicaciones.all(), 'puede_chat': puede_chat, 'puede_gestionar': puede_gestionar,
        'datos': datos, 'usa': {k: c['usar'] for k, c in campos.items()},
    })


def crea_desde_reportes(request, empresa):
    """Sin `proyectos.manage`, quien habilita proyectos en Reportes (Coordinador de Reportes) puede crear uno nuevo
    (no editar) para habilitarlo; al guardar vuelve a Reportes → Habilitar. Con el mismo acceso que
    `reg_base.views_proyectos` (módulo, participación y jornada)."""
    from empresas.acceso import _puede_entrar
    clave = 'reg.proyectos.habilitar'
    return (empresa is not None and empresa.tiene_modulo('reg')
            and _puede_entrar(request.user, empresa, (clave,), 'reg') and tiene_capacidad(request.user, clave, empresa))


def editar(request, pk=None):
    if not request.user.is_authenticated:
        from django.contrib.auth.views import redirect_to_login
        return redirect_to_login(request.get_full_path())
    empresa = _empresa(request)
    gestiona = tiene_capacidad(request.user, 'proyectos.manage', empresa)
    if not gestiona and (pk is not None or not crea_desde_reportes(request, empresa)):
        raise PermissionDenied
    proyecto = get_object_or_404(Proyecto.objects.de_empresa(empresa).activos(), pk=pk) if pk else None
    form = ProyectoForm(request.POST or None, instance=proyecto, empresa=empresa,
                        es_superusuario=request.user.is_superuser)
    formset = UbicacionFormSet(request.POST or None, instance=proyecto or Proyecto(empresa=empresa))
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        if 'estado' in form.changed_data:
            form.instance.estado_por, form.instance.estado_motivo = request.user, ''
        proyecto = form.save()
        if pk is not None and 'estado' in form.changed_data:
            proyecto.heredar_estado_en_servicios()
        formset.instance = proyecto
        formset.save()
        messages.success(request, f'{request.empresa.termino_proyecto_singular} «{proyecto.nombre}» guardado.')
        volver = _volver(request) or ('' if gestiona else reverse('reg_base:proyecto_habilitar'))
        if volver and pk is None:
            # Creado desde otro formulario (p. ej. Reportes → Habilitar proyecto): de vuelta allí, ya elegido.
            return redirect(f'{volver}{"&" if "?" in volver else "?"}proyecto={proyecto.pk}')
        if volver:   # editado desde otra pantalla (p. ej. la lista de Reportes → Proyectos): de vuelta allí
            return redirect(volver)
        return redirect('proyectos:detalle', pk=proyecto.pk)
    return render(request, 'proyectos/form.html', {'form': form, 'formset': formset, 'obj': proyecto,
                                                   'volver': _volver(request) or ('' if gestiona or pk else reverse('reg_base:proyecto_habilitar'))})


@requiere_capacidad('proyectos.manage')
@require_POST
def eliminar(request, pk):
    proyecto = get_object_or_404(Proyecto.objects.de_empresa(_empresa(request)).activos(), pk=pk)
    proyecto.is_deleted = True  # borrado lógico: libera el código y conserva el historial
    proyecto.save(update_fields=['is_deleted', 'actualizado'])
    messages.success(request, f'«{proyecto.nombre}» eliminado.')
    return redirect('proyectos:lista')


# ── Importar desde Excel ──────────────────────────────────────────────────────

def _puede_importar(request):
    """Importar masivamente es solo de superusuarios y administradores de la empresa."""
    return request.user.is_superuser or administra(request.user, getattr(request.empresa, 'pk', None))


def _solo_admin(vista):
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not _puede_importar(request):
            raise PermissionDenied
        return vista(request, *args, **kwargs)
    return requiere_capacidad('proyectos.manage')(envoltura)


@_solo_admin
def plantilla(request):
    r = HttpResponse(importacion.plantilla_xlsx(_empresa(request)),
                     content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    r['Content-Disposition'] = 'attachment; filename="plantilla-proyectos.xlsx"'
    return r


@_solo_admin
def importar(request):
    empresa = _empresa(request)
    ctx = {'errores': [], 'error_archivo': ''}
    if request.method == 'POST':
        archivo = request.FILES.get('archivo')
        if archivo is None:
            ctx['error_archivo'] = 'Elige un archivo Excel (.xlsx).'
        else:
            try:
                datos, errores = importacion.leer(archivo, empresa)
            except importacion.ErrorArchivo as e:
                ctx['error_archivo'] = str(e)
            else:
                if errores:
                    ctx['errores'] = errores[:100]
                    ctx['mas_errores'] = max(0, len(errores) - 100)
                else:
                    creados, actualizados = importacion.guardar(datos, empresa)
                    messages.success(request, f'Importación lista: {creados} creados, {actualizados} actualizados.')
                    return redirect('proyectos:lista')
    return render(request, 'proyectos/importar.html', ctx)


# ── Tipos ─────────────────────────────────────────────────────────────────────

@requiere_capacidad('proyectos.manage')
def tipos(request):
    empresa = _empresa(request)
    form = TipoProyectoForm(request.POST or None, empresa=empresa)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Tipo creado.')
        return redirect('proyectos:tipos')
    lista = empresa.tipos_proyecto.all()
    cuenta = {t.pk: t.proyectos.filter(is_deleted=False).count() for t in lista}
    return render(request, 'proyectos/tipos.html', {
        'nombre_campo': campos_de(empresa)['tipo']['nombre'], 'form': form, 'tipos': [(t, cuenta[t.pk]) for t in lista],
    })


@requiere_capacidad('proyectos.manage')
@require_POST
def tipo_eliminar(request, pk):
    tipo = get_object_or_404(TipoProyecto, pk=pk, empresa=_empresa(request))
    if tipo.proyectos.filter(is_deleted=False).exists():          # los eliminados (papelera) no cuentan: la lista tampoco
        messages.error(request, f'«{tipo.nombre}» tiene {request.empresa.termino_proyecto_plural.lower()} asociados.')
    else:
        with transaction.atomic():
            tipo.proyectos.update(tipo=None)      # los eliminados solo conservaban la referencia (FK PROTECT)
            tipo.delete()
        messages.success(request, 'Tipo eliminado.')
    return redirect('proyectos:tipos')


# ── Servicios del proyecto ────────────────────────────────────────────────────

def _volver(request):
    """Destino seguro de `?next=` (p. ej. el formulario de Reportes desde el que se vino), o ''."""
    destino = request.POST.get('next') or request.GET.get('next') or ''
    if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()},
                                                   require_https=request.is_secure()):
        return destino
    return ''


def _servicios_en_reportes(request, proyecto):
    """URL de Reportes → Proyectos para este proyecto, si la empresa usa Supervisión Campo o Gabinete."""
    from reg_base.tipos import esta_habilitado
    empresa = request.empresa
    if not (empresa.tiene_modulo('reg') and any(esta_habilitado(empresa, c) for c in ('construccion-base', 'gabinete-base'))):
        return ''
    url = reverse('reg_base:proyecto', args=[proyecto.pk])
    volver = _volver(request)
    return f'{url}?next={volver}' if volver else url


def _a_servicios(request, proyecto):
    url = reverse('proyectos:servicios', args=[proyecto.pk])
    volver = _volver(request)
    return redirect(f'{url}?next={volver}' if volver else url)


@requiere_capacidad('proyectos.manage')
def servicios(request, pk):
    """Servicios del proyecto: cada uno con su contrato en Supervisión Gabinete y sus reportes de campo. Si la empresa
    usa Supervisión Campo o Gabinete, se gestionan en Reportes → Proyectos (con qué supervisión se hace de cada uno)."""
    proyecto = get_object_or_404(Proyecto.objects.de_empresa(_empresa(request)).activos(), pk=pk)
    destino = _servicios_en_reportes(request, proyecto)
    if destino:
        return redirect(destino)
    form = ServicioForm(request.POST or None, proyecto=proyecto, prefix='nuevo')
    if request.method == 'POST' and form.is_valid():
        s = form.save(commit=False)
        s.orden = (max(proyecto.servicios.values_list('orden', flat=True), default=0) or 0) + 1
        s.save()
        messages.success(request, f'Servicio «{s.nombre}» agregado.')
        return _a_servicios(request, proyecto)
    filas = [(s, s.en_uso) for s in proyecto.servicios.select_related('contratista')]
    return render(request, 'proyectos/servicios.html', {
        'p': proyecto, 'filas': filas, 'form': form, 'volver': _volver(request),
        'contratistas': form.fields['contratista'].queryset,
    })


def _servicio(request, pk, sid):
    proyecto = get_object_or_404(Proyecto.objects.de_empresa(_empresa(request)).activos(), pk=pk)
    return proyecto, get_object_or_404(ServicioProyecto, pk=sid, proyecto=proyecto)


@requiere_capacidad('proyectos.manage')
@require_POST
def servicio_editar(request, pk, sid):
    proyecto, s = _servicio(request, pk, sid)
    form = ServicioForm(request.POST, instance=s, proyecto=proyecto, prefix=f's{s.pk}')
    if form.is_valid():
        form.save()
        messages.success(request, f'Servicio «{s.nombre}» guardado.')
    else:
        messages.error(request, ' '.join(e for errores in form.errors.values() for e in errores))
    return _a_servicios(request, proyecto)


@requiere_capacidad('proyectos.manage')
@require_POST
def servicio_alternar(request, pk, sid):
    proyecto, s = _servicio(request, pk, sid)
    s.activo = not s.activo
    s.save(update_fields=['activo'])
    messages.success(request, f'Servicio «{s.nombre}» {"activado" if s.activo else "desactivado"}.')
    return _a_servicios(request, proyecto)


@requiere_capacidad('proyectos.manage')
@require_POST
def servicio_eliminar(request, pk, sid):
    proyecto, s = _servicio(request, pk, sid)
    if s.en_uso:
        messages.error(request, f'«{s.nombre}» tiene línea base o reportes: desactívalo en lugar de eliminarlo.')
    else:
        s.delete()
        messages.success(request, f'Servicio «{s.nombre}» eliminado.')
    return _a_servicios(request, proyecto)
