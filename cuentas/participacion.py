"""Participación en un módulo: quién queda dentro y quién fuera (hoy se configura desde Tareas → Participantes).

Manda la excepción de la persona (`AccesoModulo`) y, si no tiene, el interruptor de su cargo
(`RolEmpresa.modulos_excluidos`). No afecta al superusuario; un administrador de sistema conserva lo que le da serlo.
"""
from django.db import transaction

from .models import AccesoModulo, Membresia
from .roles import RolBase


def cargo_participa(rol, modulo):
    return modulo not in (rol.modulos_excluidos or [])


def participa(membresia, modulo):
    for acceso in membresia.accesos.all():
        if acceso.modulo == modulo:
            return acceso.habilitado
    return cargo_participa(membresia.rol, modulo)


# ── Coordinar un módulo sin tener cargo de Coordinador ───────────────────────

def es_coordinador(rol):
    return str(rol.rol_base) == str(RolBase.COORDINADOR)


def cargo_coordina(rol, modulo):
    return es_coordinador(rol) or modulo in (rol.modulos_coordinador or [])


def coordina(membresia, modulo):
    """Un cargo Coordinador coordina siempre (sus permisos se ajustan en «Cargos y permisos»)."""
    if es_coordinador(membresia.rol):
        return True
    excepcion = (membresia.coordina_modulos or {}).get(modulo)
    return cargo_coordina(membresia.rol, modulo) if excepcion is None else excepcion


@transaction.atomic
def definir_cargo_coordina(rol, modulo, habilitado):
    modulos = set(rol.modulos_coordinador or [])
    modulos.add(modulo) if habilitado else modulos.discard(modulo)
    rol.modulos_coordinador = sorted(modulos)
    rol.save(update_fields=['modulos_coordinador'])
    for m in Membresia.objects.filter(rol=rol):    # las excepciones que ya coinciden sobran
        if (m.coordina_modulos or {}).get(modulo) == habilitado:
            del m.coordina_modulos[modulo]
            m.save(update_fields=['coordina_modulos'])


def definir_persona_coordina(membresia, modulo, habilitado):
    excepciones = dict(membresia.coordina_modulos or {})
    excepciones.pop(modulo, None)
    if habilitado != cargo_coordina(membresia.rol, modulo):
        excepciones[modulo] = habilitado
    membresia.coordina_modulos = excepciones
    membresia.save(update_fields=['coordina_modulos'])


def ids_excluidos(empresa, modulo):
    """Ids de las personas miembros de `empresa` que NO participan en el módulo."""
    miembros = Membresia.objects.filter(empresa=empresa).select_related('rol').prefetch_related('accesos')
    return {m.user_id for m in miembros if not participa(m, modulo)}


def cargos_que_participan(empresa, modulo):
    """Cargos activos que figuran en el módulo: habilitados, o con alguna persona habilitada por excepción."""
    con_excepcion = set(AccesoModulo.objects.filter(
        modulo=modulo, habilitado=True, membresia__empresa=empresa, membresia__activa=True,
    ).values_list('membresia__rol_id', flat=True))
    return [r for r in empresa.roles.filter(activo=True).order_by('orden', 'nombre')
            if cargo_participa(r, modulo) or r.pk in con_excepcion]


@transaction.atomic
def definir_cargo(rol, modulo, habilitado):
    excluidos = set(rol.modulos_excluidos or [])
    excluidos.discard(modulo) if habilitado else excluidos.add(modulo)
    rol.modulos_excluidos = sorted(excluidos)
    rol.save(update_fields=['modulos_excluidos'])
    # Las excepciones que ya coinciden con el cargo sobran: esas personas vuelven a seguirlo.
    AccesoModulo.objects.filter(membresia__rol=rol, modulo=modulo, habilitado=habilitado,
                                rol_override__isnull=True).delete()


@transaction.atomic
def definir_persona(membresia, modulo, habilitado):
    """Si coincide con el cargo no se guarda excepción: la persona lo sigue."""
    acceso = AccesoModulo.objects.filter(membresia=membresia, modulo=modulo).first()
    if habilitado == cargo_participa(membresia.rol, modulo) and (acceso is None or acceso.rol_override_id is None):
        if acceso:
            acceso.delete()
        return
    AccesoModulo.objects.update_or_create(membresia=membresia, modulo=modulo, defaults={'habilitado': habilitado})


def sin_participantes(request):
    """Condición de menú: quien gestiona cargos pero no es administrador no ve «Participantes» (pestaña hermana de
    «Permisos» en Tareas y Registros), así que «Permisos» le sale como entrada propia."""
    from .capacidades import administra
    return not (request.user.is_superuser or administra(request.user, request.empresa.pk))
