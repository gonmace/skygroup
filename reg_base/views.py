from django.contrib import messages
from django.http import Http404, JsonResponse
from django.db.models import Count, OuterRef, Subquery
from django.urls import reverse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from cuentas.capacidades import tiene_capacidad
from empresas.acceso import acceso_modulo
from proyectos.estados import criterio_obra, estados_de

from . import resumen as datos_resumen, tipos
from .alcance import es_coordinador, registros_visibles


@acceso_modulo('reg')
@require_POST
def orden_resumen(request):
    """Guarda el orden de los proyectos del Resumen para la persona que lo pide (AJAX, JSON {ids: [...]})."""
    import json
    try:
        ids = [int(i) for i in json.loads(request.body or '{}').get('ids', [])]
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'message': 'No se entendió el orden enviado.'}, status=400)
    datos_resumen.guardar_orden(request.user, request.empresa, list(dict.fromkeys(ids)))
    return JsonResponse({'message': 'Tu orden de proyectos quedó guardado.'})


@acceso_modulo('reg')
def inicio(request):
    """Resumen del módulo: cuántos reportes hay en cada estado, dentro del alcance de la persona. Solo de los
    tipos de reporte activos en la empresa."""
    user, empresa = request.user, request.empresa
    activos = {t.clave: t for t in tipos.habilitados(empresa)}

    # Panel propio de cada tipo activo que lo defina (el mapa de proyectos solo se pinta una vez por página).
    paneles, acciones, hay_mapa = [], [], False
    coordina = es_coordinador(user, empresa)
    for t in activos.values():
        if not t.panel or not tiene_capacidad(user, t.capacidad_ver, empresa):
            continue
        ctx = t.panel(user, empresa)
        if not ctx:
            continue
        if ctx.get('puntos') and not coordina:     # el mapa de proyectos es solo de quien coordina
            ctx['puntos'] = []
        if ctx.get('puntos'):
            if hay_mapa:
                ctx['puntos'] = []
            hay_mapa = True
        acciones += ctx.get('acciones', [])
        if t.plantilla_panel:     # Gabinete no tiene panel propio: sus cifras están en la tabla por servicio
            paneles.append({'tipo': t, 'html': mark_safe(render_to_string(t.plantilla_panel, ctx, request=request))})
    # Vista por servicio (Campo y Gabinete juntos) y «Para ti».
    ve_campo = 'construccion-base' in activos and tiene_capacidad(user, activos['construccion-base'].capacidad_ver, empresa)
    ve_gabinete = 'gabinete-base' in activos and tiene_capacidad(user, activos['gabinete-base'].capacidad_ver, empresa)
    # El Resumen se divide en pestañas (`?panel=`): «Resumen» (cartera: lo que requiere atención, lo tuyo y la tabla),
    # Supervisión Gabinete (cifras y gráficos de la cartera), y un panel por cada otro tipo (Supervisión Campo…).
    panel_gabinete = next((p for p in paneles if p['tipo'].clave == 'gabinete-base'), None)
    otros = [p for p in paneles if p is not panel_gabinete]
    claves = (['gabinete-base'] if (ve_gabinete or panel_gabinete) else []) + [p['tipo'].clave for p in otros]
    elegido = request.GET.get('panel', '')
    if elegido not in claves:
        elegido = ''
    base = reverse('reg_base:inicio')
    pestanas = []
    if claves:
        nombres = {'gabinete-base': activos['gabinete-base'].nombre if 'gabinete-base' in activos else 'Supervisión Gabinete',
                   **{p['tipo'].clave: p['tipo'].nombre for p in otros}}
        pestanas = [{'nombre': 'Resumen', 'url': base, 'activa': elegido == ''}] + [
            {'nombre': nombres[c], 'url': f'{base}?panel={c}', 'activa': elegido == c,
             'corto': nombres[c].removeprefix('Supervisión ')} for c in claves]
    en_general = elegido == ''
    en_gabinete = elegido == 'gabinete-base'
    paneles = [p for p in otros if p['tipo'].clave == elegido]
    if not en_gabinete:
        panel_gabinete = None
    tabla = (datos_resumen.filas(user, empresa, ve_campo, ve_gabinete)
             if (en_general or en_gabinete or elegido == 'construccion-base') and (ve_campo or ve_gabinete) else [])
    avisos = datos_resumen.para_ti(user, empresa, tabla, ve_campo, ve_gabinete,
                                   tiene_capacidad(user, 'reg.ejecutivo.generar', empresa)) if tabla else []
    todos_atencion = (datos_resumen.requieren_atencion(tabla, timezone.localdate(),
                                                       tiene_capacidad(user, 'reg.gabinete_base.linea_base', empresa))['todos']
                      if tabla else [])
    avisos_todos = avisos
    if tabla and en_general:   # «Requieren atención» ya lo dice: no se repite en «Para ti»
        ya = {(a['detalle'], a['url']) for a in todos_atencion[:datos_resumen.MAX_ATENCION]}
        avisos = [a for a in avisos if (a['detalle'], a['url']) not in ya]
    # Pestañas de Gabinete y de Campo: sus pendientes (lo que requiere atención y lo propio), sin repetir.
    pendientes = []
    if tabla and not en_general:
        tipo = 'gabinete' if en_gabinete else 'campo'
        vistos = set()
        for a in [*todos_atencion, *avisos]:
            clave = (a['detalle'], a['url'], a['titulo'])
            if a.get('tipo') in (tipo, 'ambos') and clave not in vistos:
                vistos.add(clave)
                pendientes.append(a)
    # Contador de pendientes en cada pestaña (se calcula aunque la pestaña abierta sea otra): Resumen = lo que requiere atención;
    # Gabinete y Campo = lo mismo que lista su pestaña (atención + lo propio, sin repetir).
    if pestanas and (ve_campo or ve_gabinete):
        base_t = tabla or datos_resumen.filas(user, empresa, ve_campo, ve_gabinete)
        if not tabla:
            todos_c = datos_resumen.requieren_atencion(base_t, timezone.localdate(),
                                                       tiene_capacidad(user, 'reg.gabinete_base.linea_base', empresa))['todos']
            avisos_c = datos_resumen.para_ti(user, empresa, base_t, ve_campo, ve_gabinete,
                                             tiene_capacidad(user, 'reg.ejecutivo.generar', empresa))
        else:
            todos_c, avisos_c = todos_atencion, avisos_todos

        def _cuenta(tipo):
            vistos = {(a['detalle'], a['url'], a['titulo']) for a in [*todos_c, *avisos_c] if a.get('tipo') in (tipo, 'ambos')}
            return len(vistos)
        for pst in pestanas:
            if pst['url'] == base:
                pst['cuenta'] = len(todos_c)
            elif pst['url'].endswith('?panel=gabinete-base'):
                pst['cuenta'] = _cuenta('gabinete')
            elif pst['url'].endswith('?panel=construccion-base'):
                pst['cuenta'] = _cuenta('campo')
    # Lo que la persona puede abrir: el Resumen puede no tener nada que mostrar y aun así haber acceso.
    accesos = [{'nombre': t.nombre, 'url': reverse(f"{t.url_detalle.split(':')[0]}:lista")}
               for t in activos.values() if tiene_capacidad(user, t.capacidad_ver, empresa)]
    puede_habilitar = (ve_campo or ve_gabinete) and tiene_capacidad(user, 'reg.proyectos.habilitar', empresa)
    cartera = atencion = proximo = None
    if tabla:
        hoy = timezone.localdate()
        atencion = datos_resumen.requieren_atencion(tabla, hoy, tiene_capacidad(user, 'reg.gabinete_base.linea_base', empresa))
        if en_gabinete and ve_gabinete:
            cartera = datos_resumen.cartera(tabla)
            proximo = datos_resumen.lo_que_viene(tabla, hoy)
    filtros = datos_resumen.filtros_de(request.GET)
    visibles = datos_resumen.filtrar(tabla, filtros, atencion['servicios'] if atencion else set()) if tabla else []
    return render(request, 'reg_base/inicio.html', {
        'cartera': cartera, 'atencion': atencion, 'proximo': proximo, 'panel_gabinete': panel_gabinete,
        'filtros': filtros, 'hay_filtro': any(filtros.values()), 'grupos': datos_resumen.agrupar(visibles, datos_resumen.orden_guardado(user, empresa)), 'n_servicios': len(visibles),
        'n_visibles': len(visibles),
        'ncols': 1 + (1 if ve_campo else 0) + (4 if ve_gabinete else 0),
        'tabla': tabla, 'totales': datos_resumen.totales(tabla) if tabla else None, 'avisos': avisos, 'pendientes': pendientes[:12],
        'pendientes_mas': max(len(pendientes) - 12, 0),
        'accesos': accesos, 'puede_habilitar': puede_habilitar,
        've_campo': ve_campo, 've_gabinete': ve_gabinete, 'en_general': en_general, 'en_gabinete': en_gabinete,
        'pestanas': pestanas, 'titulo_panel': next((p['nombre'] for p in pestanas if p['activa']), 'Resumen'), 'paneles': paneles, 'acciones': acciones, 'hay_mapa': hay_mapa,
        'puede_configurar': tiene_capacidad(user, 'reg.config.manage', empresa),
        'hoy': timezone.localdate(),
        'puede_activar': tiene_capacidad(user, 'reg.activar', empresa),
    })


def pestanas_config(activa):
    """Pestañas de la configuración de Reportes (una sola entrada del menú, `Configuración`)."""
    from django.urls import reverse
    return [{'nombre': n, 'url': reverse(u), 'activa': c == activa} for c, n, u in (
        ('tipos_registro', 'Tipos de reporte', 'reg_base:tipos'),
        ('pasos', 'Pasos', 'reg_actividades:pasos_config'), ('plantillas', 'Plantillas', 'reg_actividades:plantillas'),
        ('tipos_proyecto', 'Tipos de proyecto', 'proyectos:tipos'))]    # se gestionan en Proyectos (una sola pantalla)


@acceso_modulo('reg', 'reg.config.manage')
def config(request):
    """URL de siempre de la configuración: los tipos de proyecto se gestionan solo en Proyectos → Tipos."""
    return redirect('proyectos:tipos')


@acceso_modulo('reg', 'reg.config.manage')
def tipos_registro(request):
    """Catálogo de TODOS los tipos de reporte de la plataforma, con el interruptor que los activa en la empresa."""
    empresa = request.empresa
    activos = {t.clave for t in tipos.habilitados(empresa)}
    filas = [{'tipo': t, 'activo': t.clave in activos,
              'registros': t.modelo.objects.filter(empresa=empresa, is_deleted=False).count()} for t in tipos.todos()]
    return render(request, 'reg_base/tipos.html', {'filas': filas, 'pestanas': pestanas_config('tipos_registro')})


@acceso_modulo('reg', 'reg.config.manage')
@require_POST
def tipo_alternar(request, clave):
    t = tipos.tipo(clave)
    if tipos.esta_habilitado(request.empresa, clave):
        tipos.deshabilitar(request.empresa, clave)
        messages.success(request, f'«{t.nombre}» desactivado: se oculta, pero sus reportes se conservan.')
    else:
        tipos.habilitar(request.empresa, clave)
        messages.success(request, f'«{t.nombre}» activado.')
    return redirect('reg_base:tipos')


@acceso_modulo('reg', 'reg.config.manage')
@require_POST
def tipo_restaurar(request, clave):
    t = tipos.tipo(clave)
    if t.restaurar is None or not tipos.esta_habilitado(request.empresa, clave):
        raise Http404
    t.restaurar(request.empresa)
    messages.success(request, f'Plantilla estándar de «{t.nombre}» restaurada.')
    return redirect('reg_base:tipos')


# ── Revisiones (tipos con `con_revisiones`) ─────────────────────────────────────────────────────────

def _registro_con_revisiones(request, clave, pk):
    from django.core.exceptions import PermissionDenied

    from . import acciones
    t = tipos.tipo_de_request(request, clave)
    if not t.con_revisiones or not tiene_capacidad(request.user, t.capacidad_ver, request.empresa):
        raise Http404
    return t, acciones.obtener_registro(request, t.modelo, pk)


@acceso_modulo('reg')
@require_POST
def revision_nueva(request, clave, pk):
    """Crea una revisión copiando la indicada; exige comentario. Se puede revisar un registro ya concluido."""
    from django.core.exceptions import ValidationError

    from . import revisiones
    t, origen = _registro_con_revisiones(request, clave, pk)
    revisiones.exigir_crear(request.user, origen)
    try:
        nuevo = revisiones.crear_revision(origen, request.user, request.POST.get('comentario'))
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect(_url_detalle(t, origen))
    messages.success(request, f'{nuevo.rev_etiqueta} creada a partir de {origen.rev_etiqueta} y marcada como vigente.')
    return redirect(_url_detalle(t, nuevo))


@acceso_modulo('reg')
@require_POST
def revision_vigente(request, clave, pk):
    from . import revisiones
    t, registro = _registro_con_revisiones(request, clave, pk)
    revisiones.exigir_elegir(request.user, registro)
    revisiones.elegir_vigente(registro)
    messages.success(request, f'{registro.rev_etiqueta} es ahora la revisión vigente.')
    return redirect(_url_detalle(t, registro))


def _url_detalle(tipo, registro):
    from django.urls import reverse
    return reverse(tipo.url_detalle, kwargs={'pk': registro.pk})


def redirigir_registros(request, resto=''):
    """El módulo se llamaba «Registros» y vivía en /registros/…: los enlaces guardados (notificaciones, correos,
    marcadores) se envían con 301 a la misma ruta bajo /reportes/, conservando la empresa y la consulta."""
    from django.http import HttpResponsePermanentRedirect
    from django.urls import get_script_prefix
    resto = resto.replace('config/tipos-de-registro/', 'config/tipos-de-reporte/', 1)
    destino = f'{get_script_prefix()}reportes/{resto}'
    if request.META.get('QUERY_STRING'):
        destino += '?' + request.META['QUERY_STRING']
    return HttpResponsePermanentRedirect(destino)
