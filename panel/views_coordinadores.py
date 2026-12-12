"""Inicio → Roles (superusuario y administradores de sistema): quién es Coordinador en lo general de la empresa
(ámbito «general»: Proyectos, Contratistas, Sedes). En Inicio todos entran, así que no hay participación que elegir, y el Rol de
cada módulo se fija en su propia pantalla."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from cuentas import participacion
from cuentas.capacidades import administra
from cuentas.models import Membresia, RolEmpresa
from cuentas.roles import RolBase, rol_cargo, rol_en
from .permisos import pestanas_permisos, restablecer_permisos
from .views import empresa_requerida

AMBITO = 'general'


def _empresa(request):
    if not (request.user.is_superuser or administra(request.user, request.empresa.pk)):
        raise PermissionDenied
    return request.empresa


def _fin(request, mensaje):
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'mensajes': [{'texto': mensaje, 'tipo': 'success'}]})
    messages.success(request, mensaje)
    return redirect('panel:roles')


def _nombre(user):
    return user.get_full_name().strip() or user.email


def _es_coordinador(rol):
    return str(rol) == str(RolBase.COORDINADOR)


@login_required
@empresa_requerida
def roles(request):
    empresa = _empresa(request)
    # Sin el cargo interno de los administradores sin cargo: no se lista (`empresa.roles` tampoco lo incluye).
    miembros = list(Membresia.objects.filter(empresa=empresa, activa=True, user__is_active=True, user__is_deleted=False,
                                             rol__oculto=False)
                    .select_related('user', 'rol').order_by('user__first_name', 'user__last_name', 'user__email'))
    grupos = []
    for rol in empresa.roles.order_by('orden', 'nombre'):
        personas = [m for m in miembros if m.rol_id == rol.pk]
        if not rol.activo and not personas:
            continue
        del_cargo = _es_coordinador(rol_cargo(rol, AMBITO))
        for m in personas:
            m.rol = rol
            m.coordina = _es_coordinador(rol_en(m, AMBITO))
            m.es_excepcion = m.coordina != del_cargo
            m.bloqueo = ('' if participacion.puede_cambiar_rol(request.user, m)
                         else participacion.SOLO_SUPERUSUARIO_ROL_ADMIN)
        grupos.append({'rol': rol, 'coordina': del_cargo, 'personas': personas})
    return render(request, 'panel/roles.html', {
        'grupos': grupos, 'total': sum(m.coordina for g in grupos for m in g['personas']),
        'pestanas': pestanas_permisos(request, AMBITO, 'principal')})


@login_required
@require_POST
@empresa_requerida
def cargo(request, pk):
    rol = get_object_or_404(RolEmpresa, pk=pk, empresa=_empresa(request))
    si = request.POST.get('coordina') == '1'
    nuevo = str(RolBase.COORDINADOR if si else RolBase.MIEMBRO)
    if nuevo != rol_cargo(rol, AMBITO):
        participacion.definir_rol_cargo(rol, AMBITO, nuevo)
        restablecer_permisos(rol, AMBITO)           # igual que al cambiar el Rol en la pestaña Permisos
    return _fin(request, f'El cargo «{rol.nombre}» {"ahora es" if si else "ya no es"} Coordinador en Inicio.')


@login_required
@require_POST
@empresa_requerida
def persona(request, pk):
    membresia = get_object_or_404(Membresia.objects.select_related('user', 'rol'), pk=pk, empresa=_empresa(request))
    if not participacion.puede_cambiar_rol(request.user, membresia):
        raise PermissionDenied
    si = request.POST.get('coordina') == '1'
    # Igual que su cargo: sin excepción. Distinto: Rol propio solo en este ámbito.
    if si == _es_coordinador(rol_cargo(membresia.rol, AMBITO)):
        valor = ''
    else:
        valor = str(RolBase.COORDINADOR if si else RolBase.MIEMBRO)
    participacion.definir_rol_persona(membresia, AMBITO, valor)
    return _fin(request, f'{_nombre(membresia.user)} {"ahora es" if si else "ya no es"} Coordinador en Inicio.')
