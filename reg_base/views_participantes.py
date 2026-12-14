"""Reportes → Roles: la pantalla y sus acciones viven en `panel.roles_modulo`."""
from django.views.decorators.http import require_POST

from empresas.acceso import acceso_modulo
from panel import roles_modulo as pantalla_roles

from . import alcance_coordinador

MODULO = 'reg'
DESCRIPCION = ('Elige quién participa en Reportes en la empresa. Quien no participa no ve el módulo ni se le puede poner como responsable; sus reportes anteriores se conservan. El cargo marca la regla y puedes hacer excepciones por persona.')
AYUDA = ('Un Coordinador puede activar reportes, cambiar el responsable, concluir y reabrir, y habilitar la línea base de Gabinete. Con «Ve todo» lo hace en todos los proyectos; sin él, solo en los proyectos donde es PMO (además ve los reportes de los servicios en cuyo equipo está). Cambiarlo aquí no afecta a otros módulos; cada cargo tiene su Rol en cada uno, y una persona puede tener uno propio solo en Reportes. Quien pertenece a un contratista solo alcanza los reportes de ese contratista.')


@acceso_modulo(MODULO)
def participantes(request):
    return pantalla_roles.pantalla(request, MODULO, DESCRIPCION, AYUDA, alcance=alcance_coordinador)


@require_POST
@acceso_modulo(MODULO)
def cargo(request, pk):
    return pantalla_roles.cargo(request, MODULO, pk)


@require_POST
@acceso_modulo(MODULO)
def persona(request, pk):
    return pantalla_roles.persona(request, MODULO, pk)


@require_POST
@acceso_modulo(MODULO)
def cargo_rol(request, pk):
    return pantalla_roles.cargo_rol(request, MODULO, pk)


@require_POST
@acceso_modulo(MODULO)
def persona_rol(request, pk):
    return pantalla_roles.persona_rol(request, MODULO, pk)


@require_POST
@acceso_modulo(MODULO)
def administrador(request, pk):
    return pantalla_roles.administrador(request, MODULO, pk)


@require_POST
@acceso_modulo(MODULO)
def administradores(request):
    return pantalla_roles.administradores(request, MODULO)


@require_POST
@acceso_modulo(MODULO)
def administradores_rol(request):
    return pantalla_roles.administradores_rol(request, MODULO)


@require_POST
@acceso_modulo(MODULO)
def cargo_alcance(request, pk):
    return pantalla_roles.cargo_alcance(request, MODULO, pk, alcance_coordinador)


@require_POST
@acceso_modulo(MODULO)
def persona_alcance(request, pk):
    return pantalla_roles.persona_alcance(request, MODULO, pk, alcance_coordinador)
