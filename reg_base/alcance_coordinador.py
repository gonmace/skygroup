"""Interruptor «Ve todo» de Reportes → Roles: si un Coordinador ve toda la empresa o solo sus proyectos (donde es PMO).

No es un dato aparte: usa el permiso `reg.alcance.todo`, el de la matriz de permisos (`RolPermiso`) y las excepciones por
persona (`UsuarioPermiso`). Sin él, `habilitacion.pmo_acotado` limita al Coordinador a sus proyectos. Al cambiar el Rol,
`cuentas.participacion` lo devuelve al del Rol nuevo."""
from django.db import transaction

from cuentas import capacidades
from cuentas.models import RolPermiso, UsuarioPermiso
from cuentas.participacion import ALCANCE_REPORTES
from cuentas.roles import rol_cargo

CLAVE = ALCANCE_REPORTES


def puede(caps):
    return CLAVE in caps


def cargo_ve_todo(rol):
    return puede(capacidades._conjunto_rol(rol))


def _olvidar(user):
    for memo in ('_caps', '_membresias'):
        user.__dict__.pop(memo, None)


@transaction.atomic
def definir_cargo(rol, habilitado):
    rol.permisos.filter(capacidad=CLAVE).delete()
    por_rol = rol_cargo(rol, 'reg') in {str(r) for r in capacidades.todas()[CLAVE].roles_default}
    if por_rol != habilitado:
        RolPermiso.objects.create(rol_empresa=rol, capacidad=CLAVE, habilitado=habilitado)
    capacidades.invalidar_rol(rol.pk)
    # Las excepciones personales que ya coinciden con el cargo sobran: esas personas vuelven a seguirlo.
    UsuarioPermiso.objects.filter(membresia__rol=rol, capacidad=CLAVE, habilitado=habilitado).delete()


@transaction.atomic
def definir_persona(membresia, habilitado):
    membresia.excepciones.filter(capacidad=CLAVE).delete()
    _olvidar(membresia.user)
    if puede(capacidades.capacidades_de(membresia.user, membresia.empresa)) != habilitado:
        UsuarioPermiso.objects.create(membresia=membresia, capacidad=CLAVE, habilitado=habilitado)
    _olvidar(membresia.user)
