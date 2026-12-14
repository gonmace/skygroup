"""Participación en un módulo: quién queda dentro y quién fuera (hoy se configura desde Tareas → Roles).

Manda la excepción de la persona (`AccesoModulo`) y, si no tiene, el interruptor de su cargo
(`RolEmpresa.modulos_excluidos`). No afecta al superusuario; un administrador de sistema conserva lo que le da serlo.
"""
from django.db import transaction

from .models import AccesoModulo, Membresia, RolEmpresa, RolPermiso, UsuarioPermiso
from .roles import AMBITOS, RolBase, ambito_de, rol_cargo, rol_de_grupo, rol_en

ALCANCE_REPORTES = 'reg.alcance.todo'   # interruptor «Ve todo» de Reportes → Roles


def cargo_participa(rol, modulo):
    return modulo not in (rol.modulos_excluidos or [])


def participa(membresia, modulo):
    for acceso in membresia.accesos.all():
        if acceso.modulo == modulo:
            return acceso.habilitado
    return cargo_participa(membresia.rol, modulo)


# ── Rol (RACI) por ámbito ─────────────────────────────────────────────────────
# El cargo no tiene nivel propio: cada cargo tiene un Rol en cada ámbito (general, reg, tar, jor, apu) y la persona
# puede tener uno distinto solo en un ámbito. «Coordina» un módulo = tener ahí el Rol Coordinador.

def es_coordinador(rol, ambito):
    return rol_cargo(rol, ambito) == str(RolBase.COORDINADOR)


def cargo_coordina(rol, modulo):
    return es_coordinador(rol, ambito_de(modulo))


def coordina(membresia, modulo):
    return rol_en(membresia, ambito_de(modulo)) == str(RolBase.COORDINADOR)


@transaction.atomic
def definir_rol_cargo(rol, ambito, rol_base):
    """Fija el Rol del cargo en un ámbito; las excepciones de las personas que ya coinciden sobran."""
    rol_base = str(rol_base)
    if rol_base not in {str(r) for r in RolBase}:
        raise ValueError(rol_base)
    roles = dict(rol.roles_modulo or {})
    cambia = rol_cargo(rol, ambito) != rol_base
    roles[ambito] = rol_base
    rol.roles_modulo = roles
    rol.save(update_fields=['roles_modulo'])
    if cambia and ambito == 'reg':      # «Ve todo» vuelve al del Rol nuevo, también el de quienes siguen al cargo
        RolPermiso.objects.filter(rol_empresa=rol, capacidad=ALCANCE_REPORTES).delete()
        siguen = [m.pk for m in Membresia.objects.filter(rol=rol) if not (m.roles_modulo or {}).get(ambito)]
        UsuarioPermiso.objects.filter(membresia_id__in=siguen, capacidad=ALCANCE_REPORTES).delete()
        from .capacidades import invalidar_rol
        invalidar_rol(rol.pk)
    for m in Membresia.objects.filter(rol=rol):
        if rol_de_grupo(m, ambito):     # administrador con Rol de grupo: su excepción se compara con el grupo, no con el cargo
            continue
        if (m.roles_modulo or {}).get(ambito) == rol_base:
            del m.roles_modulo[ambito]
            m.save(update_fields=['roles_modulo'])


def definir_rol_persona(membresia, ambito, rol_base):
    """Fija el Rol de la persona solo en un ámbito; vacío o igual al de su cargo = vuelve a seguir a su cargo."""
    excepciones = dict(membresia.roles_modulo or {})
    antes = excepciones.pop(ambito, None) or rol_cargo(membresia.rol, ambito)
    if rol_base and str(rol_base) != (rol_de_grupo(membresia, ambito) or rol_cargo(membresia.rol, ambito)):
        excepciones[ambito] = str(rol_base)
    membresia.roles_modulo = excepciones
    membresia.save(update_fields=['roles_modulo'])
    if ambito == 'reg' and antes != (excepciones.get(ambito) or rol_cargo(membresia.rol, ambito)):
        membresia.excepciones.filter(capacidad=ALCANCE_REPORTES).delete()
        membresia.user.__dict__.pop('_caps', None)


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
    AccesoModulo.objects.filter(membresia__rol=rol, modulo=modulo, habilitado=habilitado).delete()


@transaction.atomic
def definir_persona(membresia, modulo, habilitado):
    """Si coincide con el cargo no se guarda excepción: la persona lo sigue."""
    acceso = AccesoModulo.objects.filter(membresia=membresia, modulo=modulo).first()
    if habilitado == cargo_participa(membresia.rol, modulo):
        if acceso:
            acceso.delete()
        return
    AccesoModulo.objects.update_or_create(membresia=membresia, modulo=modulo, defaults={'habilitado': habilitado})


def sin_participantes(request):
    """Condición de menú: quien gestiona cargos pero no es administrador no ve «Roles» (pestaña hermana de
    «Permisos» en Tareas y Reportes), así que «Permisos» le sale como entrada propia."""
    from .capacidades import administra
    return not (request.user.is_superuser or administra(request.user, request.empresa.pk))


def ids_con_rol(empresa, ambito, roles, participantes=False, **filtros):
    """Ids de las membresías de la empresa cuyo Rol efectivo en el ámbito está entre `roles` (el Rol vive en JSON,
    así que se resuelve en Python). Con `participantes=True` salen solo quienes participan en ese módulo."""
    roles = {str(r) for r in roles}
    # `rol_en` lee `es_admin_aqui` (usuario y sus empresas administradas): se traen de una vez, no una consulta por persona.
    qs = (Membresia.objects.filter(empresa=empresa, **filtros).select_related('rol', 'user', 'empresa')
          .prefetch_related('user__empresas_administradas'))
    if participantes:
        qs = qs.prefetch_related('accesos')
    return [m.pk for m in qs if rol_en(m, ambito) in roles and (not participantes or participa(m, ambito))]


SOLO_SUPERUSUARIO_ROL_ADMIN = 'Solo el superusuario cambia el Rol o el cargo de un administrador.'


def puede_cambiar_rol(usuario, membresia):
    """El Rol (RACI) y el cargo de un administrador de sistema los asigna solo el superusuario; los de los demás, quien gestiona."""
    from cuentas.capacidades import administra
    return usuario.is_superuser or not administra(membresia.user, membresia.empresa_id)


def cargo_interno(empresa):
    """El cargo oculto «Administrador» de la empresa (se crea al primer uso)."""
    cargo = RolEmpresa.todos.filter(empresa=empresa, oculto=True).first()
    if cargo is None:
        nombre = 'Administrador'
        if RolEmpresa.todos.filter(empresa=empresa, nombre__iexact=nombre).exists():
            nombre = 'Administrador (sistema)'
        cargo = RolEmpresa.todos.create(
            empresa=empresa, nombre=nombre, oculto=True, rol_base=str(RolBase.OBSERVADOR), orden=999,
            modulos_excluidos=[a for a in AMBITOS if a != 'general'])
    return cargo


def definir_rol_administradores(empresa, ambito, rol_base):
    """Fija el Rol del grupo «Administrador» en el ámbito. Las excepciones de las personas que coinciden sobran."""
    cargo = cargo_interno(empresa)
    roles = dict(cargo.roles_modulo or {})
    roles[f'grupo_{ambito}'] = str(rol_base)
    cargo.roles_modulo = roles
    cargo.save(update_fields=['roles_modulo'])
    for m in Membresia.objects.filter(empresa=empresa, user__empresas_administradas=empresa):
        if (m.roles_modulo or {}).get(ambito) == str(rol_base):
            m.roles_modulo = {k: v for k, v in m.roles_modulo.items() if k != ambito}
            m.save(update_fields=['roles_modulo'])


def membresia_de_administrador(empresa, usuario):
    """Membresía de un administrador sin cargo, con el cargo interno «Administrador», donde se guarda su Rol por módulo.
    Se crea (o reactiva) al incluirlo en un módulo, con el Rol del grupo; no participa en los demás módulos."""
    cargo = cargo_interno(empresa)
    membresia, _ = Membresia.objects.get_or_create(user=usuario, empresa=empresa, defaults={'rol': cargo})
    if not membresia.activa:
        membresia.rol, membresia.activa = cargo, True
        membresia.save(update_fields=['rol', 'activa'])
    usuario.__dict__.pop('_membresias', None)
    usuario.__dict__.pop('_caps', None)
    return membresia
