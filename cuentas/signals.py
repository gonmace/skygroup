from django.core.cache import cache
from django.contrib.auth import get_user_model
from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver

from .capacidades import invalidar_rol
from .models import Membresia, RolEmpresa, RolPermiso
from .roles import AMBITOS_GRUPO_ADMIN, clave_rol_admin


@receiver([post_save, post_delete], sender=RolPermiso)
def _rol_permiso_cambio(sender, instance, **kwargs):
    invalidar_rol(instance.rol_empresa_id)


@receiver([post_save, post_delete], sender=RolEmpresa)
def _rol_empresa_cambio(sender, instance, **kwargs):
    cache.delete(f'rol_tonos:{instance.empresa_id}')   # tono del avatar (RolEmpresa.tono)
    for ambito in AMBITOS_GRUPO_ADMIN:
        cache.delete(clave_rol_admin(instance.empresa_id, ambito))
    # Cambiar el Rol de un ámbito cambia los defaults efectivos.
    invalidar_rol(instance.pk)


@receiver(m2m_changed, sender=get_user_model().empresas_administradas.through)
def _dejo_de_administrar(sender, instance, action, reverse, pk_set, **kwargs):
    """Quien deja de administrar una empresa pierde la membresía interna que solo existía por serlo."""
    if action not in ('post_remove', 'post_clear'):
        return
    qs = Membresia.objects.filter(rol__oculto=True)
    if reverse:     # empresa.<administradores>.remove(usuarios)
        qs = qs.filter(empresa=instance, **({'user_id__in': pk_set} if pk_set else {}))
    else:
        qs = qs.filter(user=instance, **({'empresa_id__in': pk_set} if pk_set else {}))
    qs.update(activa=False)
