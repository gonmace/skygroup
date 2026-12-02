"""Registros → Participantes (superusuario y administradores de sistema): quién participa en el módulo y quién actúa
como Coordinador solo en Registros. La regla vive en `cuentas.participacion`."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from cuentas import participacion
from cuentas.capacidades import administra
from cuentas.models import Membresia, RolEmpresa
from empresas.acceso import acceso_modulo

MODULO = 'reg'


def _empresa(request):
    if not (request.user.is_superuser or administra(request.user, request.empresa.pk)):
        raise PermissionDenied
    return request.empresa


def _fin(request, mensaje):
    """Con AJAX responde JSON (la pantalla refresca sus zonas sin recargar); sin él, vuelve a la lista."""
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'mensajes': [{'texto': mensaje, 'tipo': 'success'}]})
    messages.success(request, mensaje)
    return redirect('reg_base:participantes')


def _nombre(user):
    return user.get_full_name().strip() or user.email


@acceso_modulo(MODULO)
def participantes(request):
    empresa = _empresa(request)
    miembros = list(Membresia.objects.filter(empresa=empresa, activa=True, user__is_active=True, user__is_deleted=False)
                    .select_related('user', 'rol', 'contratista').prefetch_related('accesos', 'user__empresas_administradas')
                    .order_by('user__first_name', 'user__last_name', 'user__email'))
    grupos = []
    for rol in empresa.roles.order_by('orden', 'nombre'):
        personas = [m for m in miembros if m.rol_id == rol.pk]
        if not rol.activo and not personas:
            continue
        activo = participacion.cargo_participa(rol, MODULO)
        coordina_cargo = participacion.cargo_coordina(rol, MODULO)
        for m in personas:
            m.rol = rol
            m.participa = participacion.participa(m, MODULO)
            m.es_excepcion = m.participa != activo
            m.coordina = m.participa and (m.user.is_superuser or participacion.coordina(m, MODULO))
            m.coordina_excepcion = m.participa and not m.user.is_superuser and m.coordina != coordina_cargo
        grupos.append({'rol': rol, 'participa': activo, 'coordina': activo and coordina_cargo,
                       'es_coordinador': participacion.es_coordinador(rol), 'personas': personas})
    from panel.permisos import pestanas_permisos
    return render(request, 'reg_base/participantes.html', {
        'pestanas': pestanas_permisos(request, 'reg', 'principal'), 'grupos': grupos, 'total': len(miembros), 'dentro': sum(m.participa for m in miembros),
    })


@require_POST
@acceso_modulo(MODULO)
def cargo(request, pk):
    rol = get_object_or_404(RolEmpresa, pk=pk, empresa=_empresa(request))
    habilitar = request.POST.get('participa') == '1'
    participacion.definir_cargo(rol, MODULO, habilitar)
    return _fin(request, f'El cargo «{rol.nombre}» {"ahora participa" if habilitar else "ya no participa"} en Registros.')


@require_POST
@acceso_modulo(MODULO)
def persona(request, pk):
    membresia = get_object_or_404(Membresia.objects.select_related('user', 'rol'), pk=pk, empresa=_empresa(request))
    habilitar = request.POST.get('participa') == '1'
    participacion.definir_persona(membresia, MODULO, habilitar)
    return _fin(request, f'{_nombre(membresia.user)} {"ahora participa" if habilitar else "ya no participa"} en Registros.')


@require_POST
@acceso_modulo(MODULO)
def cargo_coordina(request, pk):
    rol = get_object_or_404(RolEmpresa, pk=pk, empresa=_empresa(request))
    if participacion.es_coordinador(rol):
        raise PermissionDenied    # coordina por su nivel de acceso: se ajusta en «Cargos y permisos»
    habilitar = request.POST.get('coordina') == '1'
    participacion.definir_cargo_coordina(rol, MODULO, habilitar)
    return _fin(request, f'El cargo «{rol.nombre}» {"ahora coordina" if habilitar else "ya no coordina"} en Registros.')


@require_POST
@acceso_modulo(MODULO)
def persona_coordina(request, pk):
    membresia = get_object_or_404(Membresia.objects.select_related('user', 'rol'), pk=pk, empresa=_empresa(request))
    if participacion.es_coordinador(membresia.rol):
        raise PermissionDenied
    habilitar = request.POST.get('coordina') == '1'
    participacion.definir_persona_coordina(membresia, MODULO, habilitar)
    return _fin(request, f'{_nombre(membresia.user)} {"ahora coordina" if habilitar else "ya no coordina"} en Registros.')
