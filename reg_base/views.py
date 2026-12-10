from django.contrib import messages
from django.http import Http404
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
def inicio(request):
    """Resumen del módulo: cuántos reportes hay en cada estado, dentro del alcance de la persona. Solo de los
    tipos de reporte activos en la empresa."""
    user, empresa = request.user, request.empresa
    activos = {t.clave: t for t in tipos.habilitados(empresa)}

    def resumen(modelo, capacidad, url_name, nombre, con_estado_obra=False, tipo=None):
        if not tiene_capacidad(user, capacidad, empresa):
            return None
        base = registros_visibles(user, empresa, modelo.objects.all())
        if tipo:
            base = base.filter(proyecto__tipo=tipo)
        qs = base.with_estado()
        por_estado = {r['orden_estado']: r['n'] for r in qs.values('orden_estado').annotate(n=Count('pk'))}
        sitios = base.exclude(proyecto__isnull=True).values('proyecto_id').distinct().count()
        tarjeta = {
            'nombre': nombre, 'url': url_name, 'url_query': f'?tipo={tipo.pk}' if tipo else '',
            'con_estados': not con_estado_obra,   # en construcción importa el estado de la obra, no vacío/en proceso/concluido
            'sitios': sitios, 'reportes': sum(por_estado.values()), 'avance_medio': None,
            'en_proceso': por_estado.get(1, 0), 'concluidos': por_estado.get(2, 0), 'vacios': por_estado.get(3, 0),
            'por_obra': [],
        }
        if con_estado_obra:   # sitios por estado de obra, según su reporte más reciente
            lista_estados = estados_de(empresa)
            es_obra = criterio_obra(empresa)
            ultimo_avance = Subquery(base.filter(proyecto_id=OuterRef('proyecto_id')).order_by('-fecha', '-id')
                                     .values('avance_pct')[:1])
            conteo, avances = {}, []
            for _, e, fase, av in (base.exclude(proyecto__isnull=True).order_by()
                                   .values('proyecto_id', 'proyecto__estado', 'proyecto__fase').annotate(av=ultimo_avance)
                                   .values_list('proyecto_id', 'proyecto__estado', 'proyecto__fase', 'av')
                                   .distinct()):                          # una fila por sitio, no por visita
                conteo[e] = conteo.get(e, 0) + 1
                if es_obra(e, fase):   # el avance medio es el de las obras en curso
                    avances.append(av or 0)
            if avances:
                tarjeta['avance_medio'] = round(sum(avances) / len(avances))
            tarjeta['por_obra'] = [(e, f'{e["nombre"]} {conteo[e["clave"]]}') for e in lista_estados
                                   if conteo.get(e['clave'])]
        return tarjeta

    tarjetas = []
    if 'txtss' in activos:
        from reg_txtss.models import RegTxtss
        por_tipo = list(empresa.tipos_proyecto.all())
        for t in por_tipo:
            tarjetas.append(resumen(RegTxtss, 'reg.txtss.ver', 'reg_txtss:lista', f'TX/TSS {t.nombre}', tipo=t))
        if not por_tipo:
            tarjetas.append(resumen(RegTxtss, 'reg.txtss.ver', 'reg_txtss:lista', 'TX/TSS'))
    if 'construccion' in activos:
        from reg_construccion.models import RegConstruccion
        tarjetas.append(resumen(RegConstruccion, 'reg.construccion.ver', 'reg_construccion:lista',
                                activos['construccion'].nombre, con_estado_obra=True))
    if 'construccion-base' in activos:
        t = activos['construccion-base']
        tarjetas.append(resumen(t.modelo, t.capacidad_ver, 'reg_construccion_base:lista', t.nombre))
    if 'gabinete-base' in activos:
        t = activos['gabinete-base']
        tarjetas.append(resumen(t.modelo, t.capacidad_ver, 'reg_gabinete_base:lista', t.nombre))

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
    # Con 3 o más paneles el Resumen se divide: tarjetas cortas en «General» y un panel por pestaña (`?panel=<clave>`).
    pestanas = []
    if len(paneles) >= 3:
        elegido = request.GET.get('panel', '')
        base = reverse('reg_base:inicio')
        pestanas = [{'nombre': 'General', 'url': base, 'activa': elegido not in {p['tipo'].clave for p in paneles}}] + [
            {'nombre': p['tipo'].nombre, 'url': f"{base}?panel={p['tipo'].clave}", 'activa': elegido == p['tipo'].clave}
            for p in paneles]
        paneles = [p for p in paneles if p['tipo'].clave == elegido]
        if paneles:
            tarjetas = []
    # La parte de Gabinete va antes que la de Campo y con su propio encabezado en la plantilla.
    panel_gabinete = next((p for p in paneles if p['tipo'].clave == 'gabinete-base'), None)
    paneles = [p for p in paneles if p is not panel_gabinete]
    # Vista por servicio (Campo y Gabinete juntos) y «Para ti». Se ve en «General»; las pestañas de panel muestran solo su panel.
    ve_campo = 'construccion-base' in activos and tiene_capacidad(user, activos['construccion-base'].capacidad_ver, empresa)
    ve_gabinete = 'gabinete-base' in activos and tiene_capacidad(user, activos['gabinete-base'].capacidad_ver, empresa)
    en_general = not (pestanas and paneles)
    tabla = datos_resumen.filas(user, empresa, ve_campo, ve_gabinete) if en_general and (ve_campo or ve_gabinete) else []
    avisos = datos_resumen.para_ti(user, empresa, tabla, ve_campo, ve_gabinete,
                                   tiene_capacidad(user, 'reg.ejecutivo.generar', empresa)) if tabla else []
    cartera = atencion = proximo = None
    if tabla and ve_gabinete:
        hoy = timezone.localdate()
        cartera = datos_resumen.cartera(tabla)
        atencion = datos_resumen.requieren_atencion(tabla, hoy, tiene_capacidad(user, 'reg.gabinete_base.linea_base', empresa))
        proximo = datos_resumen.lo_que_viene(tabla, hoy)
    filtros = datos_resumen.filtros_de(request.GET)
    visibles = datos_resumen.filtrar(tabla, filtros, atencion['servicios'] if atencion else set()) if tabla else []
    fases_op, estados_op = datos_resumen.opciones_filtro(empresa, tabla) if tabla else ([], [])
    return render(request, 'reg_base/inicio.html', {
        'cartera': cartera, 'atencion': atencion, 'proximo': proximo, 'panel_gabinete': panel_gabinete,
        'filtros': filtros, 'hay_filtro': any(filtros.values()), 'grupos': datos_resumen.agrupar(visibles),
        'n_visibles': len(visibles), 'fases_op': fases_op, 'estados_op': estados_op,
        'situaciones_op': datos_resumen.SITUACIONES,
        'ncols': 2 + (1 if ve_campo else 0) + (6 if ve_gabinete else 0),
        'tabla': tabla, 'totales': datos_resumen.totales(tabla) if tabla else None, 'avisos': avisos,
        've_campo': ve_campo, 've_gabinete': ve_gabinete, 'en_general': en_general,
        'pestanas': pestanas, 'tarjetas': [t for t in tarjetas if t],
        'paneles': paneles, 'acciones': acciones, 'hay_mapa': hay_mapa,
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
