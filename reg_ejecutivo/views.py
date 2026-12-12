"""Reporte ejecutivo (Reportes → Reporte ejecutivo): es **del proyecto** e incluye todos sus servicios con Supervisión Gabinete.
Cada servicio aporta un reporte de Gabinete (por defecto el último emitido); se completa lo que Gabinete no captura y se
descarga en PDF y PowerPoint, solo cuando está guardado. Solo el Rol Coordinador (capacidad `reg.ejecutivo.generar`)."""
import re
from datetime import date
from functools import wraps

from django.contrib import messages
from django.db.models import Max
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from proyectos.models import Proyecto
from reg_base import habilitacion
from reg_base.acceso import acceso_tipo
from reg_base.alcance import registros_visibles, ve_todo
from reg_gabinete_base.models import CLAVE, RegGabineteBase

from . import contenido as ct
from .models import ReporteEjecutivo

_acceso = acceso_tipo(CLAVE, 'reg.ejecutivo.generar')


def _informes(request):
    """Reportes de Gabinete que la persona ve (vigentes, con servicio), del más nuevo al más antiguo."""
    qs = registros_visibles(request.user, request.empresa, RegGabineteBase.objects.all()).vigentes()
    if habilitacion.pmo_acotado(request.user, request.empresa):   # estar en el equipo de otro proyecto no lo habilita aquí
        qs = qs.filter(servicio_id__in=habilitacion.servicios_pmo(request.user, request.empresa))
    return qs.filter(servicio__isnull=False, is_deleted=False).select_related('proyecto', 'servicio').order_by('-fecha', '-id')


def _etiqueta(r):
    return f'#{r.numero} · corte {r.fecha:%d/%m/%Y} · {"Emitido" if r.concluido else "Borrador"}'


def _por_servicio(informes):
    """{servicio_id: [informes del más nuevo al más antiguo]} y los servicios, en el orden del proyecto."""
    por, servicios = {}, {}
    for r in informes:
        por.setdefault(r.servicio_id, []).append(r)
        servicios[r.servicio_id] = r.servicio
    orden = sorted(servicios.values(), key=lambda s: (s.orden, s.pk))
    return por, orden


def _fuentes_por_defecto(informes):
    """Por servicio, el último reporte emitido (si no hay ninguno emitido, el último borrador)."""
    por, _ = _por_servicio(informes)
    return {str(sid): str(next((r for r in rs if r.concluido), rs[0]).pk) for sid, rs in por.items()}


class NoExiste(Exception):
    """El reporte ejecutivo pedido no existe (p. ej. un enlace guardado de antes de que fuera del proyecto)."""


def _reporte(request, pk):
    try:
        reporte = ReporteEjecutivo.objects.filter(empresa=request.empresa).select_related('proyecto').get(pk=pk)
    except ReporteEjecutivo.DoesNotExist:
        raise NoExiste
    # Alcance acotado: solo sus proyectos (como PMO o porque ve sus reportes de Gabinete).
    if not (ve_todo(request.user, request.empresa)
            or reporte.proyecto.servicios.filter(pk__in=habilitacion.servicios_pmo(request.user, request.empresa)).exists()
            or _informes(request).filter(proyecto_id=reporte.proyecto_id).exists()):
        raise Http404
    return reporte


def _tolerante(vista):
    """Un reporte ejecutivo que ya no existe lleva a la lista con un aviso, no a un 404."""
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        try:
            return vista(request, *args, **kwargs)
        except NoExiste:
            messages.warning(request, 'Ese reporte ejecutivo ya no existe. El reporte ejecutivo ahora es del proyecto: elige el proyecto y '
                                      'crea uno nuevo o abre uno de la lista.')
            return redirect('reg_ejecutivo:lista')
    return envuelta


def _guardado(reporte):
    """El reporte ejecutivo ya se guardó (con «Guardar») al menos una vez."""
    return bool(reporte and reporte.guardado_en)


def _formatos(reporte):
    """(clave, nombre, icono, url) de cada descarga, para `_descargas.html`."""
    return [('pdf', 'PDF', 'pdf', reverse('reg_ejecutivo:pdf', args=[reporte.pk])),
            ('pptx', 'PowerPoint', 'powerpoint', reverse('reg_ejecutivo:pptx', args=[reporte.pk]))]


@_acceso
def lista(request):
    informes = list(_informes(request))
    proyectos = {}
    for r in informes:
        proyectos.setdefault(r.proyecto_id, r.proyecto)
    proyectos = sorted(proyectos.values(), key=lambda p: (p.codigo or '', p.nombre))
    try:
        elegido = int(request.GET.get('proyecto', ''))
    except ValueError:
        elegido = None
    proyecto = next((p for p in proyectos if p.pk == elegido), None) or (proyectos[0] if len(proyectos) == 1 else None)
    reportes, fuentes = [], []
    if proyecto:
        del_proyecto = [r for r in informes if r.proyecto_id == proyecto.pk]
        por, servicios = _por_servicio(del_proyecto)
        defecto = _fuentes_por_defecto(del_proyecto)
        pk_a_informe = {str(r.pk): r for r in del_proyecto}
        fuentes = [(s, pk_a_informe[defecto[str(s.pk)]]) for s in servicios]
        for e in ReporteEjecutivo.objects.filter(empresa=request.empresa, proyecto=proyecto):
            e.guardado = _guardado(e)
            e.formatos = _formatos(e)
            reportes.append(e)
    return render(request, 'reg_ejecutivo/lista.html', {
        'proyectos': proyectos, 'proyecto': proyecto, 'reportes': reportes, 'fuentes': fuentes,
        'varios_servicios': len(fuentes) > 1, 'hay_algo': bool(informes)})


@require_POST
@_acceso
def crear(request):
    informes = [r for r in _informes(request) if str(r.proyecto_id) == request.POST.get('proyecto', '')]
    if not informes:
        raise Http404
    proyecto = informes[0].proyecto
    ultimo = ReporteEjecutivo.objects.filter(proyecto=proyecto).aggregate(m=Max('numero'))['m'] or 0
    reporte = ReporteEjecutivo.objects.create(
        empresa=request.empresa, proyecto=proyecto, numero=ultimo + 1, fecha=timezone.localdate(),
        fuentes=_fuentes_por_defecto(informes), creado_por=request.user)
    messages.success(request, f'Reporte ejecutivo #{reporte.numero} creado con el último reporte de cada servicio. Revísalo y guárdalo.')
    return redirect('reg_ejecutivo:editar', pk=reporte.pk)


def _fuentes_de_post(request, reporte, informes):
    """Reporte de Gabinete elegido por servicio en el formulario (solo entre los que la persona ve); lo no enviado se conserva."""
    por, servicios = _por_servicio(informes)
    fuentes = dict(reporte.fuentes or {})
    for s in servicios:
        elegido = request.POST.get(f'fuente_{s.pk}', '')
        if elegido in {str(r.pk) for r in por[s.pk]}:
            fuentes[str(s.pk)] = elegido
    return {k: v for k, v in fuentes.items() if int(k) in por}


def _resumen_bases(bases):
    if not bases:
        return 'Ningún servicio tiene una versión nueva de la línea base: no hay nada que explicar.'
    nuevas = sum(1 for x in bases if x['nueva'])
    futuras = sum(1 for x in bases if x['futura'])
    return (f"{len(bases)} versión{'es' if len(bases) != 1 else ''} nueva{'s' if len(bases) != 1 else ''} de la línea base"
            + (f" ({futuras} aprobada{'s' if futuras != 1 else ''} que aún no rige{'n' if futuras != 1 else ''}: se anuncia{'n' if futuras != 1 else ''} con su fecha de vigencia)" if futuras else '')
            + '; ' + (f"{nuevas} sin explicar en un reporte ejecutivo anterior." if nuevas else 'todas ya se explicaron en un reporte ejecutivo anterior.'))


def _resumen_cambios(cambios):
    if not cambios:
        return 'Los servicios no tienen solicitudes de cambio registradas: no hay nada que mostrar.'
    nuevos = sum(1 for x in cambios if x['nuevo'])
    return (f"{len(cambios)} {'solicitudes' if len(cambios) != 1 else 'solicitud'} de cambio en total; "
            + (f"{nuevos} sin mostrar en un reporte ejecutivo anterior." if nuevos else 'todos ya se mostraron en un reporte ejecutivo anterior.'))


def _lo_que_muestra(auto, ajustes):
    """(ids de los cambios y reclamos, ids de las versiones de línea base) que sale mostrando el reporte: ninguno si su interruptor está apagado."""
    def ids(clave, lista):
        return [x['id'] for x in lista] if ajustes.get(clave, auto[clave]) else []
    return ids('incluir_cambios', auto['fijos']['cambios']), ids('incluir_base', auto['fijos']['bases'])


@_acceso
@_tolerante
def editar(request, pk):
    reporte = _reporte(request, pk)
    informes = [r for r in _informes(request) if r.proyecto_id == reporte.proyecto_id]
    if request.method == 'POST':
        reporte.fuentes = _fuentes_de_post(request, reporte, informes)
        try:
            corte = date.fromisoformat(request.POST.get('fecha', ''))
        except ValueError:
            corte = reporte.fecha
        reporte.fecha = min(corte, timezone.localdate())   # un corte nunca va a futuro
        auto = ct.automatico(reporte)
        ajustes = ct.ajustes_desde_post(request.POST, auto)
        for clave in ct.RECORDADOS:   # cada reporte guarda los suyos, así uno ya emitido no cambia si luego se corrige otro
            if request.POST.get(clave, '').strip():
                ajustes[clave] = ' '.join(request.POST[clave].split())
        if request.POST.get('fotos_form'):   # lo que no quedó marcado se quita; lo marcado sigue llegando de Gabinete
            marcadas = set(request.POST.getlist('foto_incluida'))
            todas = [f['id'] for f in auto['fotos']] + [f['id'] for f in ct.propias(reporte)]
            quitadas = [i for i in todas if str(i) not in marcadas]
            if quitadas:
                ajustes['fotos_excluidas'] = quitadas
            orden = [int(x) for x in request.POST.get('foto_orden', '').split(',') if x.strip().isdigit()]
            if orden and orden != todas:   # solo se guarda si difiere del orden de siempre
                ajustes['fotos_orden'] = orden
            for foto in _fotos_propias(reporte):
                pie = ' '.join(request.POST.get(f'pie_{foto.pk}', foto.descripcion).split())[:128]
                if pie != foto.descripcion:
                    foto.descripcion = pie
                    foto.save(update_fields=['descripcion'])
        else:
            ajustes.update({k: v for k, v in (reporte.datos or {}).items() if k in ('fotos_excluidas', 'fotos_orden')})
        reporte.datos = ajustes
        reporte.cambios_mostrados, reporte.bases_mostradas = _lo_que_muestra(auto, ajustes)
        reporte.guardado_en = timezone.now()
        reporte.save()
        messages.success(request, 'Reporte ejecutivo guardado. Ya puedes descargar el PDF y el PowerPoint.')
        return redirect('reg_ejecutivo:editar', pk=reporte.pk)
    auto = ct.automatico(reporte)
    efectivo = {**{clave: auto[clave] for clave, *_ in ct.CAMPOS}, **reporte.datos}
    campos = []
    notas = {'incluir_cambios': _resumen_cambios(auto['fijos']['cambios']), 'incluir_base': _resumen_bases(auto['fijos']['bases'])}
    sin_nada = {clave for clave, lista in (('incluir_cambios', auto['fijos']['cambios']), ('incluir_base', auto['fijos']['bases'])) if not lista}   # nada que mostrar: interruptor deshabilitado
    sugerencias, del_equipo = _sugerencias_patrocinador(reporte.proyecto)
    for clave, etiqueta, tipo, ayuda in ct.CAMPOS:
        valor = efectivo[clave]
        if clave == 'patrocinador' and not str(valor).strip():
            valor = ', '.join(del_equipo)   # sin nada recordado, parte de los especialistas del equipo
        campos.append({'sugerencias': sugerencias if clave == 'patrocinador' else [], 'clave': clave, 'etiqueta': etiqueta,
                       'tipo': tipo, 'ayuda': ayuda, 'nota': notas.get(clave, ''), 'vacio': clave in sin_nada, 'ajustado': clave in reporte.datos,
                       'valor': '\n'.join(valor) if tipo == 'lista' else valor})
    por, servicios = _por_servicio(informes)
    elegidas = reporte.fuentes or {}
    selectores = [{'servicio': s, 'opciones': [(r.pk, _etiqueta(r)) for r in por[s.pk]],
                   'elegido': int(elegidas.get(str(s.pk), 0) or 0)} for s in servicios]
    return render(request, 'reg_ejecutivo/editar.html', {
        'reporte': reporte, 'guardado': _guardado(reporte), 'formatos': _formatos(reporte), 'campos': campos, 'recordados': ct.RECORDADOS,
        'url_lista': f"{reverse('reg_ejecutivo:lista')}?proyecto={reporte.proyecto_id}",
        'titulo': f'Reporte ejecutivo #{reporte.numero}', 'selectores': selectores, 'varios_servicios': len(selectores) > 1,
        'galeria': _galeria(reporte, auto), 'hoy': timezone.localdate()})


def _fotos_propias(reporte):
    from django.contrib.contenttypes.models import ContentType
    from reg_fotos.models import Foto
    ct_ = ContentType.objects.get_for_model(ReporteEjecutivo)
    return list(Foto.objects.filter(content_type=ct_, object_id=reporte.pk, etapa=ct.ETAPA_FOTOS,
                                    empresa_id=reporte.empresa_id).order_by('orden', 'id'))


def _item_galeria(reporte, f, propia, incluida, leyenda, servicio=''):
    miniatura = (reverse('reg_ejecutivo:foto', args=[reporte.pk, f.pk, 'miniatura']) if propia
                 else reverse('reg_fotos:miniatura', args=[f.pk]))
    imagen = (reverse('reg_ejecutivo:foto', args=[reporte.pk, f.pk, 'imagen']) if propia
              else reverse('reg_fotos:imagen', args=[f.pk]))
    return {'id': f.pk, 'miniatura': miniatura, 'imagen': imagen, 'propia': propia, 'incluida': incluida,
            'leyenda': leyenda, 'servicio': servicio}


def _galeria(reporte, auto):
    """Todas las fotos que puede llevar el reporte: las de Gabinete (elegidas por defecto) y las propias, con su estado."""
    quitadas = {int(x) for x in (reporte.datos or {}).get('fotos_excluidas', []) if str(x).isdigit()}
    class _F:   # lo mínimo de una foto de Gabinete para armar sus enlaces
        def __init__(self, pk): self.pk = pk
    salida = [_item_galeria(reporte, _F(f['id']), False, f['id'] not in quitadas, f.get('leyenda', ''), f.get('servicio', ''))
              for f in auto['fotos']]
    salida += [_item_galeria(reporte, f, True, f.pk not in quitadas, f.descripcion) for f in _fotos_propias(reporte)]
    return ct.ordenar(salida, (reporte.datos or {}).get('fotos_orden'))


def _json_foto(reporte, f):
    return _item_galeria(reporte, f, True, True, f.descripcion)


@require_POST
@_acceso
def foto_subir(request, pk):
    """Sube imágenes propias al reporte ejecutivo (planos, capturas, fotos que no están en Gabinete…). Responde JSON."""
    from django.core.exceptions import ValidationError
    from django.http import JsonResponse
    from reg_fotos import servicios as fotos_servicios
    try:
        reporte = _reporte(request, pk)
    except NoExiste:
        return JsonResponse({'ok': False, 'message': 'Ese reporte ejecutivo ya no existe.'}, status=404)
    archivos = request.FILES.getlist('imagenes')
    if not archivos:
        return JsonResponse({'ok': False, 'message': 'No se recibieron imágenes.'}, status=400)
    actuales = len(_fotos_propias(reporte))
    if actuales + len(archivos) > ct.MAXIMO_PROPIAS:
        return JsonResponse({'ok': False, 'message': f'Se admiten hasta {ct.MAXIMO_PROPIAS} imágenes propias; ya hay {actuales}.'}, status=400)
    subidas, errores = [], []
    for a in archivos:
        try:
            subidas.append(fotos_servicios.guardar_foto(a, autor=request.user, registro=reporte, etapa=ct.ETAPA_FOTOS, exigir_metadatos=False))
        except ValidationError as exc:
            errores.append(f'{a.name}: {exc.messages[0]}')
        except Exception:
            errores.append(f'{a.name}: error de almacenamiento.')
    if not subidas:
        return JsonResponse({'ok': False, 'message': ' '.join(errores) or 'No se pudo subir ninguna imagen.'}, status=400)
    mensaje = f'Se agregó {len(subidas)} imagen' if len(subidas) == 1 else f'Se agregaron {len(subidas)} imágenes'
    if errores:
        mensaje += '. No se pudieron subir: ' + ' '.join(errores)
    return JsonResponse({'ok': True, 'message': mensaje + '. Guarda el reporte para incluirlas en el PDF y el PowerPoint.',
                         'fotos': [_json_foto(reporte, f) for f in subidas]})


@require_POST
@_acceso
def foto_quitar(request, pk, foto_id):
    from django.http import JsonResponse
    try:
        reporte = _reporte(request, pk)
    except NoExiste:
        return JsonResponse({'ok': False, 'message': 'Ese reporte ejecutivo ya no existe.'}, status=404)
    foto = next((f for f in _fotos_propias(reporte) if f.pk == foto_id), None)
    if foto is None:
        return JsonResponse({'ok': False, 'message': 'Esa imagen ya no está en el reporte.'}, status=404)
    foto.delete()
    return JsonResponse({'ok': True, 'message': 'Imagen eliminada del reporte ejecutivo.'})


@_acceso
def foto_ver(request, pk, foto_id, tam):
    """Sirve una imagen propia del reporte ejecutivo (`tam`: miniatura | imagen)."""
    from reg_fotos.views import _servir
    try:
        reporte = _reporte(request, pk)
    except NoExiste:
        raise Http404
    foto = next((f for f in _fotos_propias(reporte) if f.pk == foto_id), None)
    if foto is None:
        raise Http404
    return _servir(request, foto, (foto.miniatura or foto.imagen) if tam == 'miniatura' else foto.imagen)


def _sugerencias_patrocinador(proyecto):
    """Nombres que se ofrecen como patrocinador: los especialistas de los equipos de los servicios del proyecto y, después, los
    demás especialistas de la empresa en Reportes. Es solo una ayuda: el campo admite cualquier texto."""
    from reg_base import habilitacion as hab
    del_equipo = []
    for s in proyecto.servicios.order_by('orden', 'pk'):
        del_equipo += [m for m in hab.equipo(s)[1] if m.pk not in {x.pk for x in del_equipo}]
    otros = [m for m in hab.candidatos(proyecto.empresa)[1] if m.pk not in {x.pk for x in del_equipo}]
    nombres = []
    for m in del_equipo + otros:
        n = hab.nombre_persona(m)
        if n not in nombres:
            nombres.append(n)
    return nombres, list(dict.fromkeys(hab.nombre_persona(m) for m in del_equipo))


@require_POST
@_acceso
@_tolerante
def restablecer(request, pk):
    reporte = _reporte(request, pk)
    reporte.datos = {}
    reporte.cambios_mostrados, reporte.bases_mostradas = _lo_que_muestra(ct.automatico(reporte), {})
    reporte.save(update_fields=['datos', 'cambios_mostrados', 'bases_mostradas', 'actualizado'])
    messages.success(request, 'Todo volvió a lo que sale de los reportes de Gabinete.')
    return redirect('reg_ejecutivo:editar', pk=reporte.pk)


@require_POST
@_acceso
@_tolerante
def eliminar(request, pk):
    reporte = _reporte(request, pk)
    proyecto_id, numero = reporte.proyecto_id, reporte.numero
    reporte.delete()
    messages.success(request, f'Reporte ejecutivo #{numero} eliminado.')
    return redirect(reverse('reg_ejecutivo:lista') + f'?proyecto={proyecto_id}')


def _nombre(reporte, extension):
    codigo = re.sub(r'[\\/:*?"<>|]', '', reporte.proyecto.codigo or '').strip()
    return '-'.join(p for p in (codigo, 'reporte-ejecutivo', str(reporte.numero), f'{reporte.fecha:%Y%m%d}') if p) + f'.{extension}'


def _descarga(request, pk):
    """(reporte, contenido) del reporte ejecutivo guardado; contenido None si todavía no se guardó (se descarga solo lo guardado)."""
    reporte = _reporte(request, pk)
    if not _guardado(reporte):
        messages.error(request, 'Guarda el reporte ejecutivo antes de descargarlo: el PDF y el PowerPoint salen de lo guardado.')
        return reporte, None
    return reporte, ct.contenido(reporte, reporte.datos)


@_acceso
@_tolerante
def pdf(request, pk):
    from .pdf import generar
    reporte, c = _descarga(request, pk)
    if c is None:
        return redirect('reg_ejecutivo:editar', pk=reporte.pk)
    resp = HttpResponse(generar.pdf(c), content_type='application/pdf')
    resp['Content-Disposition'] = f'attachment; filename="{_nombre(reporte, "pdf")}"'
    return resp


@_acceso
@_tolerante
def pptx(request, pk):
    from .pdf import powerpoint
    reporte, c = _descarga(request, pk)
    if c is None:
        return redirect('reg_ejecutivo:editar', pk=reporte.pk)
    resp = HttpResponse(powerpoint.pptx(c), content_type='application/vnd.openxmlformats-officedocument.presentationml.presentation')
    resp['Content-Disposition'] = f'attachment; filename="{_nombre(reporte, "pptx")}"'
    return resp
