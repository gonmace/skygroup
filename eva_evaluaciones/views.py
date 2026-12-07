"""Administración de las evaluaciones (con sesión, módulo Evaluaciones)."""
from functools import wraps

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from cuentas.capacidades import administra, tiene_capacidad
from empresas.acceso import acceso_modulo

from . import acceso as permisos_eva, correos, cuestionario, servicios
from .forms import CriterioForm, EvaluadoresForm, RondaForm
from .models import Asignacion, Criterio, Evaluado, Evaluador, Ronda

GESTIONA, VE = 'eva.gestionar', 'eva.resultados'


def _acceso(*capacidades):
    """Módulo Evaluaciones + cualquiera de las capacidades indicadas."""
    def decorador(vista):
        @acceso_modulo('eva')
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            if not any(tiene_capacidad(request.user, c, request.empresa) for c in capacidades):
                raise PermissionDenied
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador


def _ronda(request, pk):
    return get_object_or_404(Ronda, pk=pk, empresa=request.empresa)


def _gestiona(request):
    return tiene_capacidad(request.user, GESTIONA, request.empresa)


def _pestanas(request, ronda, activa):
    lista = []
    if _gestiona(request):
        lista += [('evaluadores', 'Evaluadores', 'eva_evaluaciones:ronda'),
                  ('evaluados', 'Evaluados', 'eva_evaluaciones:evaluados'),
                  ('cuestionario', 'Cuestionario', 'eva_evaluaciones:cuestionario')]
    if tiene_capacidad(request.user, VE, request.empresa) or _gestiona(request):
        lista.append(('resultados', 'Resultados', 'eva_evaluaciones:resultados'))
    return [{'nombre': n, 'url': reverse(u, args=[ronda.pk]), 'activa': c == activa} for c, n, u in lista]


def _contexto(request, ronda, activa, **extra):
    return {'ronda': ronda, 'pestanas': _pestanas(request, ronda, activa), 'gestiona': _gestiona(request),
            'volver_url': reverse('eva_evaluaciones:rondas'),
            'descripcion': f'Personal activo de Asistencia. Estadísticas del {ronda.desde:%d/%m/%Y} al {ronda.hasta:%d/%m/%Y}.',
            **extra}


# ── Rondas ───────────────────────────────────────────────────────────────────────────────────────
@_acceso(GESTIONA, VE)
def rondas(request):
    lista = (Ronda.objects.filter(empresa=request.empresa)
             .annotate(n_evaluados=Count('evaluados', filter=Q(evaluados__excluido=False), distinct=True),
                       n_evaluadores=Count('evaluadores', filter=Q(evaluadores__activo=True), distinct=True)))
    return render(request, 'eva_evaluaciones/rondas.html', {'rondas': lista, 'gestiona': _gestiona(request)})


@_acceso(GESTIONA)
def ronda_nueva(request):
    form = RondaForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            ronda = form.save(commit=False)
            ronda.empresa, ronda.creada_por = request.empresa, request.user
            ronda.save()
            cuestionario.copiar_a(ronda)
            n = servicios.sincronizar(ronda)
        messages.success(request, f'Ronda creada con {n} persona{"s" if n != 1 else ""} del personal activo de Asistencia. '
                                  'Ahora agregue a los evaluadores.')
        return redirect('eva_evaluaciones:ronda', ronda.pk)
    return render(request, 'eva_evaluaciones/ronda_form.html', {'form': form, 'titulo': 'Nueva evaluación',
                                                                 'volver_url': reverse('eva_evaluaciones:rondas')})


@_acceso(GESTIONA)
def ronda_editar(request, pk):
    ronda = _ronda(request, pk)
    form = RondaForm(request.POST or None, instance=ronda)
    if request.method == 'POST' and form.is_valid():
        cambio_periodo = {'desde', 'hasta'} & set(form.changed_data)
        form.save()
        if cambio_periodo:
            n = servicios.sincronizar(ronda)
            messages.success(request, f'Cambios guardados. {n} persona{"s" if n != 1 else ""} nueva{"s" if n != 1 else ""} '
                                      'en la ronda por el nuevo período.' if n else 'Cambios guardados.')
        else:
            messages.success(request, 'Cambios guardados.')
        return redirect('eva_evaluaciones:ronda', ronda.pk)
    return render(request, 'eva_evaluaciones/ronda_form.html', {
        'form': form, 'titulo': f'Editar «{ronda.nombre}»', 'ronda': ronda,
        'volver_url': reverse('eva_evaluaciones:ronda', args=[ronda.pk])})


@_acceso(GESTIONA)
@require_POST
def ronda_estado(request, pk):
    ronda = _ronda(request, pk)
    nuevo = request.POST.get('estado')
    if nuevo not in (Ronda.Estado.ABIERTA, Ronda.Estado.CERRADA):
        raise PermissionDenied
    ronda.estado = nuevo
    ronda.save(update_fields=['estado'])
    if nuevo == Ronda.Estado.ABIERTA:
        ok, fallos = _invitar_pendientes(ronda)          # los que se agregaron en borrador reciben su invitación
        (messages.warning if fallos else messages.success)(
            request, 'La ronda está abierta: los enlaces ya aceptan respuestas.' + _texto_envio(ok, fallos))
    else:
        messages.success(request, 'La ronda está cerrada: los enlaces ya no aceptan respuestas.')
    return redirect(request.POST.get('volver') or reverse('eva_evaluaciones:ronda', args=[ronda.pk]))


@_acceso(GESTIONA)
@require_POST
def ronda_eliminar(request, pk):
    ronda = _ronda(request, pk)
    if Asignacion.objects.filter(evaluador__ronda=ronda, completada_en__isnull=False).exists():
        messages.error(request, 'La ronda ya tiene respuestas y no se puede eliminar. Puede cerrarla.')
        return redirect('eva_evaluaciones:ronda', ronda.pk)
    nombre = ronda.nombre
    ronda.delete()
    messages.success(request, f'Se eliminó la ronda «{nombre}».')
    return redirect('eva_evaluaciones:rondas')


# ── Evaluadores (pestaña principal: avance por evaluador) ────────────────────────────────────────
@_acceso(GESTIONA, VE)
def ronda(request, pk):
    ronda = _ronda(request, pk)
    if not _gestiona(request):          # quien solo ve resultados entra directo a ellos
        return redirect('eva_evaluaciones:resultados', ronda.pk)
    form = EvaluadoresForm()
    evaluadores = (ronda.evaluadores.annotate(
        n=Count('asignaciones', filter=Q(asignaciones__evaluado__excluido=False)),
        hechas=Count('asignaciones', filter=Q(asignaciones__evaluado__excluido=False,
                                              asignaciones__completada_en__isnull=False))))
    for e in evaluadores:
        e.pct = round(100 * e.hechas / e.n) if e.n else 0
        e.enlace = correos.enlace(e)
    total = sum(e.n for e in evaluadores if e.activo)
    hechas = sum(e.hechas for e in evaluadores if e.activo)
    return render(request, 'eva_evaluaciones/ronda.html', _contexto(
        request, ronda, 'evaluadores', form=form, evaluadores=evaluadores,
        n_evaluados=ronda.evaluados.filter(excluido=False).count(),
        resumen={'total': total, 'hechas': hechas, 'pct': round(100 * hechas / total) if total else 0,
                 'sin_invitar': sum(1 for e in evaluadores if e.activo and not e.invitado_en and e.n),
                 'por_recordar': sum(1 for e in evaluadores if e.activo and e.invitado_en and e.hechas < e.n)}))


def _invitar_pendientes(ronda, evaluadores=None):
    """Envía la invitación a los evaluadores activos aún no invitados (con al menos una persona asignada).
    Devuelve (enviadas, fallidas). Solo con la ronda abierta."""
    if not ronda.acepta_respuestas():
        return 0, 0
    destino = evaluadores if evaluadores is not None else ronda.evaluadores.all()
    ok = fallos = 0
    for ev in destino:
        if not ev.activo or ev.invitado_en or not ev.asignaciones.filter(evaluado__excluido=False).exists():
            continue
        if correos.enviar(ev):
            ok += 1
        else:
            fallos += 1
    return ok, fallos


def _texto_envio(ok, fallos):
    texto = f' Se envi{"aron" if ok != 1 else "ó"} {ok} invitaci{"ones" if ok != 1 else "ón"} por correo.' if ok else ''
    if fallos:
        texto += f' {fallos} correo{"s" if fallos != 1 else ""} no salieron: revise las direcciones.'
    return texto


@_acceso(GESTIONA)
@require_POST
def evaluadores_agregar(request, pk):
    ronda = _ronda(request, pk)
    form = EvaluadoresForm(request.POST)
    if not form.is_valid():
        for e in form.errors.get('lineas', []):
            messages.error(request, e)
        return redirect('eva_evaluaciones:ronda', ronda.pk)
    nuevos, repetidos = [], 0
    for p in form.cleaned_data['lineas']:
        try:
            with transaction.atomic():
                ev = Evaluador.objects.create(ronda=ronda, **p)
        except IntegrityError:
            repetidos += 1
            continue
        servicios.asignar_todos(ev)
        nuevos.append(ev)
    # Con la ronda abierta, la invitación sale sola al agregar; en borrador, al abrir la ronda.
    ok, fallos = _invitar_pendientes(ronda, nuevos)
    n = len(nuevos)
    texto = f'Se agreg{"aron" if n != 1 else "ó"} {n} evaluador{"es" if n != 1 else ""}.' + _texto_envio(ok, fallos)
    if n and not ronda.acepta_respuestas() and ronda.estado == Ronda.Estado.BORRADOR:
        texto += ' Recibirán la invitación al abrir la ronda.'
    if repetidos:
        texto += f' {repetidos} ya estaba{"n" if repetidos != 1 else ""} en la ronda.'
    if fallos:
        messages.warning(request, texto)
    else:
        messages.success(request, texto) if n else messages.warning(request, texto)
    return redirect('eva_evaluaciones:ronda', ronda.pk)


@_acceso(GESTIONA)
@require_POST
def evaluador_accion(request, pk, eid):
    ronda = _ronda(request, pk)
    ev = get_object_or_404(Evaluador, pk=eid, ronda=ronda)
    accion = request.POST.get('accion')
    if accion in ('invitar', 'recordar'):
        if not ronda.acepta_respuestas():
            messages.error(request, 'Primero abra la ronda: con la ronda cerrada o en borrador el enlace no acepta respuestas.')
        elif correos.enviar(ev, recordatorio=accion == 'recordar'):
            messages.success(request, f'Se envió el correo a {ev.email}.')
        else:
            messages.error(request, f'No se pudo enviar el correo a {ev.email}. Revise que la dirección exista y la '
                                    'configuración de correo.')
    elif accion == 'regenerar':
        ev.regenerar_token()
        ev.save(update_fields=['token'])
        messages.success(request, f'Se generó un enlace nuevo para {ev.nombre_visible}; el anterior ya no funciona. Vuelva a enviarle la invitación.')
    elif accion in ('desactivar', 'activar'):
        ev.activo = accion == 'activar'
        ev.save(update_fields=['activo'])
        messages.success(request, f'{ev.nombre_visible}: enlace {"activado" if ev.activo else "desactivado"}.')
    elif accion == 'eliminar':
        hechas = ev.asignaciones.filter(completada_en__isnull=False).count()
        if not request.user.is_superuser:
            raise PermissionDenied   # solo el superusuario elimina evaluadores; los demás lo desactivan
        else:
            # Aunque haya respondido: se borran en cascada sus evaluaciones y respuestas.
            nombre = ev.nombre_visible
            ev.delete()
            messages.success(request, f'Se eliminó a {nombre} de la ronda' + (
                f', con sus {hechas} evaluaci{"ón" if hechas == 1 else "ones"} y respuestas.' if hechas else '.'))
    else:
        raise PermissionDenied
    return redirect('eva_evaluaciones:ronda', ronda.pk)


@_acceso(GESTIONA)
@require_POST
def invitar_todos(request, pk):
    """Invitación a los activos aún no invitados; con `recordar=1`, recordatorio a quienes tienen pendientes."""
    ronda = _ronda(request, pk)
    if not ronda.acepta_respuestas():
        messages.error(request, 'Primero abra la ronda: con la ronda cerrada o en borrador el enlace no acepta respuestas.')
        return redirect('eva_evaluaciones:ronda', ronda.pk)
    recordar = request.POST.get('recordar') == '1'
    destino = ronda.evaluadores.filter(activo=True, asignaciones__evaluado__excluido=False).distinct()
    if recordar:
        destino = destino.filter(asignaciones__completada_en__isnull=True, invitado_en__isnull=False).distinct()
    else:
        destino = destino.filter(invitado_en__isnull=True)
    ok = fallos = 0
    for ev in destino:
        if correos.enviar(ev, recordatorio=recordar):
            ok += 1
        else:
            fallos += 1
    if not ok and not fallos:
        messages.info(request, 'No hay a quién enviarle: ' + ('nadie tiene evaluaciones pendientes.' if recordar
                                                                else 'todos los evaluadores ya fueron invitados.'))
    elif fallos:
        messages.warning(request, f'Se enviaron {ok} correos; {fallos} no salieron. Revise las direcciones y la configuración de correo.')
    else:
        messages.success(request, f'Se envi{"aron" if ok != 1 else "ó"} {ok} {"recordatorio" if recordar else "invitación"}'
                                  f'{("s" if recordar else "es") if ok != 1 else ""}.')
    return redirect('eva_evaluaciones:ronda', ronda.pk)


@_acceso(GESTIONA)
def evaluador_asignaciones(request, pk, eid):
    ronda = _ronda(request, pk)
    ev = get_object_or_404(Evaluador, pk=eid, ronda=ronda)
    evaluados = ronda.evaluados.filter(excluido=False).select_related('perfil__membresia__user', 'perfil__membresia__rol')
    if request.method == 'POST':
        ids = [int(i) for i in request.POST.getlist('evaluados') if i.isdigit()]
        servicios.fijar_asignaciones(ev, ids)
        messages.success(request, f'Se actualizó a quién evalúa {ev.nombre_visible}.')
        return redirect('eva_evaluaciones:ronda', ronda.pk)
    asignadas = dict(ev.asignaciones.values_list('evaluado_id', 'completada_en'))
    filas = [{'e': e, 'marcado': e.pk in asignadas, 'respondida': bool(asignadas.get(e.pk))} for e in evaluados]
    return render(request, 'eva_evaluaciones/asignaciones.html', {
        'ronda': ronda, 'evaluador': ev, 'filas': filas,
        'volver_url': reverse('eva_evaluaciones:ronda', args=[ronda.pk])})


# ── Evaluados ────────────────────────────────────────────────────────────────────────────────────
@_acceso(GESTIONA)
def evaluados(request, pk):
    ronda = _ronda(request, pk)
    lista = (ronda.evaluados.select_related('perfil__membresia__user', 'perfil__membresia__rol')
             .annotate(n=Count('asignaciones', filter=Q(asignaciones__evaluador__activo=True)),
                       hechas=Count('asignaciones', filter=Q(asignaciones__evaluador__activo=True,
                                                             asignaciones__completada_en__isnull=False)),
                       calificadas=Count('asignaciones', filter=Q(asignaciones__evaluador__activo=True,
                                                                  asignaciones__completada_en__isnull=False)
                                         & ~Q(asignaciones__frecuencia=Asignacion.Frecuencia.SIN_TRATO))))
    return render(request, 'eva_evaluaciones/evaluados.html', _contexto(
        request, ronda, 'evaluados', evaluados=lista, umbral=servicios.UMBRAL_REPRESENTATIVO))


@_acceso(GESTIONA)
@require_POST
def sincronizar(request, pk):
    ronda = _ronda(request, pk)
    n = servicios.sincronizar(ronda)
    messages.success(request, f'Se sumaron {n} persona{"s" if n != 1 else ""} del personal activo de Asistencia.' if n
                     else 'No hay personas nuevas: todo el personal activo de Asistencia ya está en la ronda.')
    return redirect('eva_evaluaciones:evaluados', ronda.pk)


@_acceso(GESTIONA)
@require_POST
def evaluado_excluir(request, pk, vid):
    ronda = _ronda(request, pk)
    e = get_object_or_404(Evaluado, pk=vid, ronda=ronda)
    e.excluido = not e.excluido
    e.save(update_fields=['excluido'])
    if not e.excluido:
        for ev in ronda.evaluadores.filter(evalua_a_todos=True):
            servicios.asignar_todos(ev)
    messages.success(request, f'{e.nombre} {"quedó fuera de" if e.excluido else "volvió a"} la ronda.')
    return redirect('eva_evaluaciones:evaluados', ronda.pk)


# ── Cuestionario ─────────────────────────────────────────────────────────────────────────────────
@_acceso(GESTIONA)
def cuestionario_ver(request, pk):
    ronda = _ronda(request, pk)
    criterios = list(ronda.criterios.all())
    bloques = [{'nombre': n, 'criterios': [c for c in criterios if c.bloque == b]} for b, n in Criterio.Bloque.choices]
    cargos = sorted({e.cargo for e in ronda.evaluados.filter(excluido=False)
                     .select_related('perfil__membresia__rol')})
    matriz = [{'cargo': cargo, 'n': sum(1 for c in criterios if c.tipo == Criterio.Tipo.ESCALA and c.aplica(cargo)
                                           and c.codigo != cuestionario.GENERAL)} for cargo in cargos]
    return render(request, 'eva_evaluaciones/cuestionario.html', _contexto(
        request, ronda, 'cuestionario', bloques=bloques, matriz=matriz))


@_acceso(GESTIONA)
def criterio_editar(request, pk, cid):
    ronda = _ronda(request, pk)
    criterio = get_object_or_404(Criterio, pk=cid, ronda=ronda)
    if not ronda.editable:
        messages.error(request, 'El cuestionario solo se edita mientras la ronda está en borrador.')
        return redirect('eva_evaluaciones:cuestionario', ronda.pk)
    form = CriterioForm(request.POST or None, instance=criterio)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Pregunta guardada.')
        return redirect('eva_evaluaciones:cuestionario', ronda.pk)
    return render(request, 'eva_evaluaciones/ronda_form.html', {
        'form': form, 'titulo': 'Editar pregunta', 'ronda': ronda,
        'volver_url': reverse('eva_evaluaciones:cuestionario', args=[ronda.pk])})


# ── Resultados ───────────────────────────────────────────────────────────────────────────────────
@_acceso(GESTIONA, VE)
def resultados(request, pk):
    ronda = _ronda(request, pk)
    res = servicios.resultados(ronda)
    anterior = servicios.resultados_anterior(ronda)
    if anterior:
        for f in res['filas']:
            f['anterior'] = anterior['por_perfil'].get(f['evaluado'].perfil_id)
    elegido = request.GET.get('persona', '')
    ficha = next((f for f in res['filas'] if str(f['id']) == elegido), None)
    return render(request, 'eva_evaluaciones/resultados.html', _contexto(
        request, ronda, 'resultados', r=res, anterior=anterior, ficha=ficha))


@_acceso(GESTIONA, VE)
def resultados_pdf(request, pk):
    from .pdf import informe
    ronda = _ronda(request, pk)
    contenido = informe.generar(ronda)
    r = HttpResponse(contenido, content_type='application/pdf')
    r['Content-Disposition'] = f'attachment; filename="informe-evaluacion-{slugify(ronda.nombre)}.pdf"'
    return r


@_acceso(GESTIONA, VE)
def resultados_excel(request, pk):
    from . import excel
    from jor_reportes.views import _descarga
    ronda = _ronda(request, pk)
    return _descarga(excel.libro(ronda), f'evaluacion-{slugify(ronda.nombre)}.xlsx')


# ── Acceso al módulo (solo superusuario y administradores) ──────────────────────────────────────
def _solo_admin(vista):
    @acceso_modulo('eva')
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not (request.user.is_superuser or administra(request.user, request.empresa.pk)):
            raise PermissionDenied
        return vista(request, *args, **kwargs)
    return envoltura


@_solo_admin
def acceso(request):
    miembros = (request.empresa.membresias.filter(activa=True, rol__oculto=False, user__is_active=True)
                .select_related('user', 'rol').order_by('user__first_name', 'user__last_name', 'user__email'))
    filas = []
    for m in miembros:
        admin = m.user.is_superuser or administra(m.user, request.empresa.pk)
        filas.append({'m': m, 'admin': admin, 'acceso': admin or permisos_eva.tiene_acceso(m)})
    return render(request, 'eva_evaluaciones/acceso.html', {'filas': filas})


@_solo_admin
@require_POST
def acceso_persona(request, mid):
    m = get_object_or_404(request.empresa.membresias.select_related('user'), pk=mid, activa=True)
    habilitado = request.POST.get('acceso') == '1'
    permisos_eva.dar_acceso(m, habilitado)
    nombre = m.user.get_full_name() or m.user.email
    if habilitado:
        messages.success(request, f'{nombre} ya puede entrar a Evaluaciones.')
    else:
        messages.success(request, f'{nombre} ya no entra a Evaluaciones.')
    return redirect('eva_evaluaciones:acceso')
