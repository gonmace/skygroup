"""Mensajería → Roles: la pantalla y sus acciones viven en `panel.roles_modulo`. Se abre desde la ventana del chat; solo
superusuario y administradores de sistema (que no necesitan participar para configurarla)."""
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.http import Http404
from django.views.decorators.http import require_POST

from panel import roles_modulo as pantalla_roles

MODULO = 'msj'
DESCRIPCION = ('Elige quién participa en Mensajería en la empresa. Quien no participa no ve el chat ni recibe sus mensajes; las conversaciones anteriores se conservan. El cargo marca la regla y puedes hacer excepciones por persona.')
AYUDA = ('Los cuatro Roles usan el chat; el Coordinador ve además el chat de todos los proyectos. Cada cargo empieza con el Rol que tiene en Inicio, y cambiarlo aquí no afecta a otros módulos.')


def de_mensajeria(vista):
    """Sesión y empresa con Mensajería; quién puede (superusuario o administrador) lo exige cada acción."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        empresa = getattr(request, 'empresa', None)
        if empresa is None or not empresa.tiene_modulo(MODULO):
            raise Http404
        return vista(request, *args, **kwargs)
    return envoltura


@de_mensajeria
def participantes(request):
    return pantalla_roles.pantalla(request, MODULO, DESCRIPCION, AYUDA)


@require_POST
@de_mensajeria
def cargo(request, pk):
    return pantalla_roles.cargo(request, MODULO, pk)


@require_POST
@de_mensajeria
def cargo_rol(request, pk):
    return pantalla_roles.cargo_rol(request, MODULO, pk)


@require_POST
@de_mensajeria
def persona(request, pk):
    return pantalla_roles.persona(request, MODULO, pk)


@require_POST
@de_mensajeria
def persona_rol(request, pk):
    return pantalla_roles.persona_rol(request, MODULO, pk)


@require_POST
@de_mensajeria
def administrador(request, pk):
    return pantalla_roles.administrador(request, MODULO, pk)


@require_POST
@de_mensajeria
def administradores(request):
    return pantalla_roles.administradores(request, MODULO)


@require_POST
@de_mensajeria
def administradores_rol(request):
    return pantalla_roles.administradores_rol(request, MODULO)
