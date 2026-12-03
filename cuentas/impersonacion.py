"""Impersonación: un superusuario (o un administrador de sistema, dentro de su empresa) navega como otro usuario
sin conocer su contraseña.

Un administrador de sistema solo puede imitar a un miembro activo de una empresa que administra, que no sea
superusuario ni administrador; la sesión guarda esa empresa (`EMPRESA_KEY`) y solo puede navegar en ella.

La sesión sigue siendo la del superusuario (no se hace `login()` del otro, así que no se dispara
`user_logged_in` ni se registran visitas falsas). Solo se guarda en sesión a quién se imita y el
middleware sustituye `request.user` en cada petición, revalidando que el real siga siendo superusuario.
"""
import logging

from django.contrib.auth import get_user_model

SESSION_KEY = 'impersonar_id'
EMPRESA_KEY = 'impersonar_empresa_id'  # solo cuando quien imita es administrador (no superusuario)
audit = logging.getLogger('cuentas.impersonacion')


def objetivo_valido(real, pk, empresa_id=None):
    """Usuario `pk` si `real` puede imitarlo (y en qué empresa, para un administrador); si no, None."""
    if not real.is_authenticated:
        return None
    User = get_user_model()
    if real.is_superuser:
        return User.objects.filter(pk=pk, is_active=True, is_superuser=False).first()
    if not empresa_id or pk == real.pk:
        return None
    if not real.empresas_administradas.filter(pk=empresa_id, activa=True).exists():
        return None
    return (User.objects
            .filter(pk=pk, is_active=True, is_superuser=False, empresas_administradas__isnull=True,
                    membresias__empresa_id=empresa_id, membresias__activa=True)
            .first())


class ImpersonacionMiddleware:
    """Debe ir DESPUÉS de AuthenticationMiddleware y ANTES de EmpresaMiddleware."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.impersonador = None
        pk = request.session.get(SESSION_KEY)
        if pk:
            real = request.user
            objetivo = objetivo_valido(real, pk, request.session.get(EMPRESA_KEY))
            if objetivo is None:
                request.session.pop(SESSION_KEY, None)  # estado inválido: se descarta
                request.session.pop(EMPRESA_KEY, None)
            else:
                request.impersonador = real
                request.impersonar_empresa_id = None if real.is_superuser else request.session.get(EMPRESA_KEY)
                request.user = objetivo
        return self.get_response(request)
