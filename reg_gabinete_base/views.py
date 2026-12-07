"""Informes semanales: lista, alta, pantalla de escritorio por capítulos, emisión y PDF."""
from django.contrib import messages
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from cuentas.capacidades import tiene_capacidad
from proyectos.eleccion_servicio import con_varios_servicios, nombre_con_servicio
from reg_actividades import servicios as pasos
from reg_actividades.models import DatoPaso
from reg_actividades.terminos import terminos
from reg_actividades.widgets.base import Contexto
from reg_base import acciones, revisiones
from reg_base.acceso import acceso_tipo
from reg_base.alcance import puede_escribir, registros_visibles
from reg_base.estado import color_estado
from reg_base.tipos import tipo

from . import servicios


def pestanas(activa, puede_gestionar):
    """Pestañas de Supervisión Gabinete: Informes y, para quien gestiona, Línea base (antes dos entradas del menú)."""
    from django.urls import reverse
    if not puede_gestionar:
        return []
    return [{'nombre': 'Informes', 'url': reverse('reg_gabinete_base:lista'), 'activa': activa == 'informes'},
            {'nombre': 'Línea base', 'url': reverse('reg_gabinete_base:proyectos'), 'activa': activa == 'linea_base'}]

from .forms import NuevoInformeForm
from .models import CLAVE, ProyectoGabinete, RegGabineteBase

POR_PAGINA = 25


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
    if sel is not None:
        qs = qs.filter(servicio_id=sel)
    pagina = Paginator(qs.with_estado().select_related('proyecto', 'servicio', 'user').order_by('-fecha', '-id'),
                       POR_PAGINA).get_page(request.GET.get('page'))
    for r in pagina:
        r.color = color_estado(r)
    puede_gestionar = tiene_capacidad(user, 'reg.gabinete_base.linea_base', empresa)
    return render(request, 'reg_gabinete_base/lista.html', {
        'pestanas': pestanas('informes', puede_gestionar), 'pagina': pagina, 'habilitados': habilitados, 'sel': sel,
        'varios': con_varios_servicios(empresa),
        'sel_proyecto': next((pg.proyecto_id for pg in habilitados if pg.servicio_id == sel), None),
        'puede_nuevo': tiene_capacidad(user, 'reg.cargar_datos', empresa),
        'puede_gestionar': puede_gestionar})


@_acceso('reg.cargar_datos')
def nuevo(request):
    empresa, user = request.empresa, request.user
    habilitados = ProyectoGabinete.objects.filter(empresa=empresa, habilitado_en__isnull=False)
    if not habilitados.exists():
        messages.info(request, 'Primero habilita un proyecto para Supervisión Gabinete: sin su línea base no hay '
                               'contra qué medir el avance.')
        return redirect('reg_gabinete_base:proyectos')
    try:
        pg = habilitados.filter(proyecto_id=int(request.GET.get('proyecto', ''))).order_by('servicio__orden', 'pk')
        pg = pg.filter(servicio_id=int(request.GET['servicio'])).first() if request.GET.get('servicio') else pg.first()
    except ValueError:
        pg = None
    inicial = ({'proyecto': pg.proyecto_id, 'servicio': pg.servicio_id, 'fecha': servicios.proximo_corte(empresa, pg)}
               if pg else {})
    form = NuevoInformeForm(request.POST or None, initial=inicial, empresa=empresa, usuario=user,
                            puede_elegir_responsable=tiene_capacidad(user, 'reg.cambiar_responsable', empresa))
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        pg = habilitados.get(servicio=d['servicio'])
        ultimo = (RegGabineteBase.objects.filter(empresa=empresa, servicio=d['servicio'], is_deleted=False)
                  .order_by('-fecha').first())
        if d['fecha'] < pg.fecha_inicio:
            form.add_error('fecha', f'El contrato empieza el {pg.fecha_inicio:%d/%m/%Y}.')
        elif ultimo and d['fecha'] <= ultimo.fecha:
            form.add_error('fecha', f'El corte debe ser posterior al del informe {ultimo.numero} ({ultimo.fecha:%d/%m/%Y}).')
        else:
            try:
                r = RegGabineteBase.objects.create(
                    empresa=empresa, proyecto=d['proyecto'], servicio=d['servicio'], fecha=d['fecha'],
                    user=d.get('user') or user, periodo_desde=servicios.inicio_de_periodo(pg, d['fecha']))
            except ValidationError as exc:
                form.add_error(None, exc.messages[0])
            except IntegrityError:
                form.add_error(None, 'Otra persona acaba de crear un informe de este servicio: vuelve a intentarlo.')
            else:
                messages.success(request, f'Informe semanal {r.numero} de {nombre_con_servicio(r.proyecto, r.servicio)} creado.')
                return redirect('reg_gabinete_base:detalle', pk=r.pk)
    return render(request, 'reg_gabinete_base/nuevo.html', {'form': form})


def _estado_capitulo(bloques):
    """('ok' | 'parcial' | 'vacio' | 'opcional', texto) de un capítulo para la barra lateral."""
    obligatorios = [b['nivel'] for b in bloques if not b['opcional']]
    if obligatorios:
        color = pasos.nivel_paso(obligatorios, False)
        return {'verde': ('ok', 'Completo'), 'amarillo': ('parcial', 'Parcial'), 'rojo': ('vacio', 'Sin datos')}[color]
    if bloques and all(b['nivel'] >= 3 for b in bloques):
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
        capitulo = {'paso': a.paso, 'bloques': bloques, 'estado': estado, 'estado_texto': texto,
                    'n': len(capitulos) + 1}
        capitulos.append(capitulo)
        if a.paso.nombre == nombre:
            actual = capitulo
    if nombre and actual is None:
        raise Http404('Ese capítulo no pertenece a la plantilla del informe.')
    actual = actual or (capitulos[0] if capitulos else None)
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
    med = servicios.medicion(r)
    return render(request, 'reg_gabinete_base/detalle.html', {
        'r': r, 'tipo': tipo(CLAVE), 'terminos': terminos(r, CLAVE), 'med': med,
        'capitulos': capitulos, 'capitulo': actual, 'bloques': actual['bloques'] if actual else [],
        'anterior': capitulos[posicion - 1] if posicion > 0 else None,
        'siguiente': capitulos[posicion + 1] if posicion + 1 < len(capitulos) else None,
        'completos': sum(1 for c in capitulos if c['estado'] == 'ok'),
        'puede_escribir': escribe,
        'puede_emitir': puede_emitir,
        'aviso_faltan': f'Faltan datos en: {", ".join(faltan)}.' if faltan else '',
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
        raise Http404('Ese capítulo no pertenece a la plantilla del informe.')
    ok, errores = pasos.guardar_paso(r, asignado.paso, request.POST, request.FILES, user=request.user)
    r.__dict__.pop('_gb_memo', None)
    if ok:
        r.save(update_fields=['updated_at'])
        messages.success(request, f'«{asignado.paso.titulo}» guardado.')
        return redirect(f'{request.path.rsplit("/capitulo/", 1)[0]}/?capitulo={nombre}')
    primeros = [e for lista_ in errores.values() for e in lista_]
    messages.error(request, f'No se guardó nada. {" ".join(primeros[:3])}')
    return _pantalla(request, r, nombre, errores=errores, post=request.POST, status=422)


@require_POST
@_acceso('reg.concluir')
def emitir(request, pk):
    """Emite el informe (queda de solo lectura). Se puede emitir incompleto: queda el aviso de lo que faltó."""
    r = _obtener(request, pk)
    if r.concluido:
        raise Http404
    if not puede_escribir(request.user, r):
        raise PermissionDenied
    faltan = servicios.faltan_para_emitir(r)
    r.concluido, r.emitido_en, r.emitido_por = True, timezone.now(), request.user
    r.save(update_fields=['concluido', 'emitido_en', 'emitido_por', 'updated_at'])
    t = terminos(r, CLAVE)
    if faltan:
        messages.warning(request, f'{t.Doc} {t.hecho} con datos incompletos y de solo lectura. Faltan datos en: '
                                  f'{", ".join(faltan)}. Para completarlos, crea una revisión.')
    else:
        messages.success(request, f'{t.Doc} {t.hecho}: quedó de solo lectura.')
    return redirect('reg_gabinete_base:detalle', pk=pk)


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


@require_POST
@_acceso()
def eliminar(request, pk):
    acciones.exigir_superusuario(request.user)
    r = _obtener(request, pk)
    t = terminos(r, CLAVE)
    if r.concluido:
        messages.error(request, f'{t.Un} {t.doc} {t.hecho} no se puede eliminar: crea una revisión.')
        return redirect('reg_gabinete_base:detalle', pk=pk)
    r.soft_delete()
    if r.rev_vigente:
        resto = r.revisiones().order_by('-rev_numero').first()
        if resto is not None:
            revisiones.elegir_vigente(resto)
    messages.success(request, f'{t.Doc} {t.eliminado}.')
    return redirect('reg_gabinete_base:lista')


@_acceso()
def pdf(request, pk):
    from .pdf import reporte
    r = _obtener(request, pk)
    if servicios.medicion(r) is None:
        messages.error(request, 'El servicio ya no está habilitado: no se puede generar el informe.')
        return redirect('reg_gabinete_base:detalle', pk=pk)
    resp = HttpResponse(reporte.generar(r), content_type='application/pdf')
    resp['Content-Disposition'] = f'inline; filename="{reporte.nombre_archivo(r)}"'
    return resp
