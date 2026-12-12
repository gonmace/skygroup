from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, OuterRef, Q, Subquery
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from proyectos.eleccion_servicio import servicio_para
from cuentas.capacidades import tiene_capacidad
from cuentas.roles import RolBase, rol_en
from reg_base.acceso import acceso_tipo
from reg_base import acciones
from reg_base.alcance import puede_escribir, registros_visibles
from reg_base.estado import color_estado
from reg_base.resumen import ordenar_por_proyecto
from reg_base.lista_sitios import (PLANTILLA, ListaSitios, completar_sitios, CAMPOS_SITIO, primera_fecha,
                                  recordar_filtros, url_lista)

from datetime import date

from cuentas.capacidades import membresia_activa

from reg_actividades.servicios import contexto_pasos
from reg_actividades.terminos import terminos

from .bloqueo import MENSAJE_POSTERIOR_CONCLUIDA, hay_posterior_concluida
from .forms import ActivarConstruccionForm, DatosObraForm
from .models import RegConstruccion

POR_PAGINA = 25
ESTADOS = {'rojo': 3, 'amarillo': 1, 'verde': 2}
FILTROS_LISTA = ('q', 'proyecto', 'estado', 'page')
LISTA = 'reg_construccion:lista'
CFG_LISTA = ListaSitios(titulo='Construcción', app='reg_construccion', ruta_activar='reg_construccion:activar',
                        texto_activar='Activar reporte', avance=True)


def _acceso(*caps):
    return acceso_tipo('construccion', 'reg.construccion.ver', *caps)


@_acceso()
def lista(request):
    empresa, user = request.empresa, request.user
    recordar_filtros(request, LISTA, FILTROS_LISTA)
    base = registros_visibles(user, empresa, RegConstruccion.objects.all())
    q = request.GET.get('q', '').strip()
    sitios_qs = base
    if q:
        sitios_qs = sitios_qs.filter(Q(proyecto__nombre__icontains=q) | Q(proyecto__codigo__icontains=q)
                                     | Q(nombre_obra__icontains=q))
    sitios = list(sitios_qs.order_by().values(*CAMPOS_SITIO)
                  .annotate(visitas=Count('id'), ultima=Max('fecha'),
                            inicio=primera_fecha(base),
                            avance=Subquery(base.filter(proyecto_id=OuterRef('proyecto_id')).order_by('-fecha', '-id')
                                            .values('avance_pct')[:1]),
                            ultimo_id=Subquery(base.filter(proyecto_id=OuterRef('proyecto_id')).order_by('-fecha', '-id')
                                               .values('id')[:1]),
                            ).order_by('proyecto__codigo', 'proyecto__nombre'))
    completar_sitios(sitios, empresa)
    sitios = ordenar_por_proyecto(sitios, user, empresa, lambda f: f['proyecto_id'])   # el orden propio (arrastrando)
    try:
        sel = int(request.GET.get('proyecto', ''))
    except ValueError:
        sel = None
    if sel is None and len(sitios) == 1:
        sel = sitios[0]['proyecto_id']
    estado = request.GET.get('estado', '')
    pagina = None
    if sel is not None:
        qs = (base.with_estado().filter(proyecto_id=sel)
              .select_related('proyecto', 'proyecto__empresa', 'proyecto__tipo', 'user', 'contratista'))
        if estado in ESTADOS:
            qs = qs.filter(orden_estado=ESTADOS[estado])
        pagina = Paginator(qs.order_by('-fecha', '-id'), POR_PAGINA).get_page(request.GET.get('page'))
        for r in pagina:
            r.color = color_estado(r)
            r.n_visita = r.numero_visita
    return render(request, PLANTILLA, {
        'cfg': CFG_LISTA,
        'pagina': pagina, 'q': q, 'estado': estado,
        'sitios': sitios, 'sel': sel,
        'sitio_sel': next((s for s in sitios if s['proyecto_id'] == sel), None),
        'puede_activar': tiene_capacidad(user, 'reg.activar', empresa),
        'puede_nueva': tiene_capacidad(user, 'reg.cargar_datos', empresa),
        'puede_editar_sitio': tiene_capacidad(user, 'proyectos.manage', empresa),
    })


@_acceso('reg.activar')
def activar(request):
    empresa, user = request.empresa, request.user
    puede_elegir = tiene_capacidad(user, 'reg.cambiar_responsable', empresa)
    inicial = {k: request.GET[k] for k in ('proyecto', 'servicio') if request.GET.get(k, '').isdigit()}
    form = ActivarConstruccionForm(request.POST or None, initial=inicial, empresa=empresa, usuario=user,
                                   puede_elegir_responsable=puede_elegir,
                                   puede_gestionar_servicios=tiene_capacidad(user, 'proyectos.manage', empresa))
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        responsable = d.get('user') or user
        clave = dict(empresa=empresa, proyecto=d['proyecto'], fecha=d['fecha'])
        previo = RegConstruccion.objects.filter(**clave).first()
        if previo and not previo.is_deleted:
            messages.error(request, 'Ya existe una visita de este proyecto en esa fecha.')
            return render(request, 'reg_construccion/activar.html', {'form': form})
        if RegConstruccion.objects.filter(empresa=empresa, proyecto=d['proyecto'], is_deleted=False,
                                          concluido=True, fecha__gt=d['fecha']).exists():
            messages.error(request, MENSAJE_POSTERIOR_CONCLUIDA)
            return render(request, 'reg_construccion/activar.html', {'form': form})
        try:
            with transaction.atomic():
                servicio = servicio_para(d['proyecto'], d.get('servicio'))
                contratista = d.get('contratista') or servicio.contratista
                if previo:   # borrada antes: se reactiva conservando lo cargado
                    previo.is_deleted, previo.is_active, previo.user = False, True, responsable
                    previo.contratista = contratista or previo.contratista
                    previo.servicio = servicio
                    previo.save()
                    r = previo
                else:
                    r = RegConstruccion.objects.create(user=responsable, contratista=contratista, servicio=servicio,
                                                       nombre_obra=d['proyecto'].nombre, **clave)
        except ValidationError as exc:
            form.add_error(None, exc.messages[0])
            return render(request, 'reg_construccion/activar.html', {'form': form})
        messages.success(request, f'Reporte activado para {r.proyecto.nombre} · {r.fecha:%d/%m/%Y}.')
        return redirect('reg_construccion:detalle', pk=r.pk)
    return render(request, 'reg_construccion/activar.html', {'form': form})


@_acceso()
def detalle(request, pk):
    r = acciones.obtener_registro(request, RegConstruccion, pk, 'contratista', 'proyecto__tipo')
    user, empresa = request.user, request.empresa
    from reg_construccion.models import RegConstruccion as M
    r.color = color_estado(M.objects.filter(pk=r.pk).with_estado().get())
    lat, lon = r.coordenadas
    escribe = puede_escribir(user, r)
    return render(request, 'reg_construccion/detalle.html', {
        'url_lista': url_lista(request, LISTA, r.proyecto_id),
        'r': r, **_fotos_ctx(r), **contexto_pasos(request, r, 'construccion', escribe), 'lat': lat, 'lon': lon, 'puede_escribir': escribe,
        'form': _form_datos(user, empresa, r) if escribe else None,
        'puede_nueva': tiene_capacidad(user, 'reg.cargar_datos', empresa),
        'aviso_bloqueo': MENSAJE_POSTERIOR_CONCLUIDA if hay_posterior_concluida(r) else None,
        'puede_concluir': tiene_capacidad(user, 'reg.reabrir' if r.concluido else 'reg.concluir', empresa),
        'visitas': registros_visibles(user, empresa, RegConstruccion.objects.filter(proyecto_id=r.proyecto_id)).order_by('fecha', 'id'),
    })


@require_POST
@_acceso('reg.cargar_datos')
def datos(request, pk):
    r = acciones.obtener_registro(request, RegConstruccion, pk, 'contratista')
    acciones.exigir_escritura(request.user, r)
    fecha_original = r.fecha
    form = _form_datos(request.user, request.empresa, r, request.POST)
    if form.is_valid():
        nueva = form.cleaned_data.get('fecha')
        if nueva and nueva != fecha_original and (
                hay_posterior_concluida(r, fecha_original) or hay_posterior_concluida(r, nueva)):
            messages.error(request, MENSAJE_POSTERIOR_CONCLUIDA)
            return redirect('reg_construccion:detalle', pk=pk)
        try:
            form.save()
            messages.success(request, 'Datos de la obra actualizados.')
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
    else:
        messages.error(request, '; '.join(e for errs in form.errors.values() for e in errs))
    return redirect('reg_construccion:detalle', pk=pk)


@require_POST
@_acceso()
def concluir(request, pk):
    r = acciones.obtener_registro(request, RegConstruccion, pk)
    concluido = acciones.alternar_concluido(request.user, r)
    t = terminos(r, 'construccion')
    messages.success(request, f'{t.Doc} {t.hecho if concluido else t.reabierto}.')
    return redirect('reg_construccion:detalle', pk=pk)


@require_POST
@_acceso()
def eliminar(request, pk):
    acciones.exigir_superusuario(request.user)
    r = acciones.obtener_registro(request, RegConstruccion, pk)
    if r.concluido:
        t = terminos(r, 'construccion')
        messages.error(request, f'{t.Un} {t.doc} {t.hecho} no se puede eliminar: reábre{t.lo} primero.')
        return redirect('reg_construccion:detalle', pk=pk)
    if hay_posterior_concluida(r):
        messages.error(request, MENSAJE_POSTERIOR_CONCLUIDA)
        return redirect('reg_construccion:detalle', pk=pk)
    t = terminos(r, 'construccion')
    r.soft_delete()
    messages.success(request, f'{t.Doc} {t.eliminado}.')
    return redirect(url_lista(request, LISTA))


def _form_datos(user, empresa, registro, post=None):
    return DatosObraForm(post, instance=registro, usuario=user,
                         puede_cambiar_responsable=tiene_capacidad(user, 'reg.cambiar_responsable', empresa))


@require_POST
@_acceso('reg.cargar_datos')
def nueva_visita(request, pk):
    """Otra visita del mismo proyecto (fecha distinta) copiando la cabecera de la última. Se puede crear desde una
    visita concluida: es el camino normal para seguir la obra."""
    base = acciones.obtener_registro(request, RegConstruccion, pk, 'contratista')
    try:
        fecha = date.fromisoformat(request.POST.get('fecha') or date.today().isoformat())
    except ValueError:
        messages.error(request, 'Fecha inválida.')
        return redirect('reg_construccion:detalle', pk=pk)
    if hay_posterior_concluida(base, fecha):
        messages.error(request, MENSAJE_POSTERIOR_CONCLUIDA)
        return redirect('reg_construccion:detalle', pk=pk)
    # Solo entre las visitas que esta persona puede ver: no hereda la cabecera de lo que no le corresponde.
    ultima = (registros_visibles(request.user, base.empresa, RegConstruccion.objects.filter(proyecto=base.proyecto))
              .order_by('-fecha', '-id').first() or base)
    m = membresia_activa(request.user, base.empresa)
    es_ito = m is not None and rol_en(m, 'reg') == str(RolBase.MIEMBRO)   # un ITO/Buscador queda como responsable de lo que crea
    heredado = base.user if not base.user or base.puede_ser_responsable(base.user, base.empresa_id) else request.user
    responsable = request.user if es_ito else heredado
    clave = dict(empresa=base.empresa, proyecto=base.proyecto, fecha=fecha)
    previo = RegConstruccion.objects.filter(**clave).first()
    if previo and not previo.is_deleted:
        messages.error(request, 'Ya existe una visita de este proyecto en esa fecha.')
        return redirect('reg_construccion:detalle', pk=previo.pk)
    cabecera = dict(contratista=ultima.contratista, nombre_obra=ultima.nombre_obra, descripcion=ultima.descripcion,
                    revision=ultima.revision)
    try:
        if previo:   # borrada antes: se reactiva conservando lo cargado
            previo.is_deleted, previo.is_active, previo.user = False, True, responsable
            for campo, valor in cabecera.items():
                setattr(previo, campo, valor)
            previo.save()
            nueva = previo
        else:
            nueva = RegConstruccion.objects.create(user=responsable, **cabecera, **clave)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect('reg_construccion:detalle', pk=pk)
    messages.success(request, f'Visita del {fecha:%d/%m/%Y} creada con la cabecera de la anterior.')
    return redirect('reg_construccion:detalle', pk=nueva.pk)


def _fotos_ctx(registro):
    return acciones.contexto_imagenes(registro, 12)


@_acceso()
def pdf(request, pk):
    """Reporte de avance en PDF. `?cols_actividades|libro|electrico=1|2` fija las fotos por fila de cada sección."""
    from django.http import HttpResponse
    from .pdf import reporte
    r = acciones.obtener_registro(request, RegConstruccion, pk, 'contratista', 'proyecto__tipo')
    columnas = {k: int(request.GET[f'cols_{k}']) for k, _, _ in reporte.SECCIONES_FOTOS
                if request.GET.get(f'cols_{k}') in ('1', '2')}
    respuesta = HttpResponse(reporte.generar(r, columnas), content_type='application/pdf')
    respuesta['Content-Disposition'] = f'inline; filename="{reporte.nombre_archivo(r)}"'
    return respuesta
