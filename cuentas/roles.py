"""Catálogo fijo de roles base, alineado al RACI de PMBOK.

El código solo razona sobre estos roles base (o sobre capacidades). Cada empresa define
sus propios nombres visibles (`RolEmpresa`: «ITO», «Buscador», «Supervisor»…) colgados
de uno de estos roles base. El «Administrador» de la plataforma no es un rol de empresa:
es `User.is_superuser`.
"""
from django.db import models


class RolBase(models.TextChoices):
    COORDINADOR = 'COORDINADOR', 'Coordinador'
    MIEMBRO = 'MIEMBRO', 'Ejecutor'
    ESPECIALISTA = 'ESPECIALISTA', 'Especialista'
    OBSERVADOR = 'OBSERVADOR', 'Observador'


# Nombre con el que se siembra el RolEmpresa de cada rol base al crear una empresa.
NOMBRE_INICIAL = {rol.value: rol.label for rol in RolBase}

# Letra RACI: A=Accountable, R=Responsible, C=Consulted, I=Informed.
RACI_LETRA = {
    RolBase.COORDINADOR: 'A',
    RolBase.MIEMBRO: 'R',
    RolBase.ESPECIALISTA: 'C',
    RolBase.OBSERVADOR: 'I',
}


# ── Rol por ámbito ────────────────────────────────────────────────────────────
# El cargo no lleva nivel propio: el Rol (RACI) se fija en cada ámbito (módulo o «general»), por cargo, con excepción
# por persona. `RolEmpresa.rol_base` queda solo como respaldo cuando un ámbito no está en `roles_modulo`.
AMBITOS = ('general', 'reg', 'tar', 'jor', 'apu', 'msj')
# Ámbitos que, mientras no se fije su Rol, usan el de otro (Mensajería sigue al de Inicio).
HEREDA = {'msj': 'general'}
NOMBRE_AMBITO = {'general': 'General', 'reg': 'Registros', 'tar': 'Tareas', 'jor': 'Asistencia', 'apu': 'APU', 'msj': 'Mensajería'}


def ambito_de(modulo):
    """Ámbito del Rol al que pertenece un código de módulo o prefijo de capacidad (cuentas, proyectos, msj… → general)."""
    return modulo if modulo in AMBITOS else 'general'


# Roles que un ámbito no usa y por cuál se leen (Asistencia no tiene Especialista: ficha como un Ejecutor).
ROLES_FUERA = {'jor': {'ESPECIALISTA': 'MIEMBRO'}}


def opciones_rol(ambito):
    """[(valor, etiqueta)] de los Roles que se pueden elegir en el ámbito."""
    return [(v, e) for v, e in RolBase.choices if v not in ROLES_FUERA.get(ambito, {})]


def _del_ambito(valor, ambito):
    return ROLES_FUERA.get(ambito, {}).get(str(valor), str(valor))


def rol_cargo(rol, ambito):
    """Rol (RolBase) del cargo en el ámbito."""
    roles = rol.roles_modulo or {}
    valor = roles.get(ambito) or roles.get(HEREDA.get(ambito))
    return _del_ambito(valor or rol.rol_base, ambito)


# Ámbitos donde los administradores de sistema tienen un Rol de grupo (como si fueran un cargo más) y su Rol inicial.
AMBITOS_GRUPO_ADMIN = {'jor': 'COORDINADOR', 'reg': 'COORDINADOR', 'tar': 'COORDINADOR', 'msj': 'COORDINADOR'}


def clave_rol_admin(empresa_id, ambito):
    return f'rol_admin:{empresa_id}:{ambito}'


def rol_de_administradores(empresa_id, ambito):
    """Rol del grupo «Administrador» en el ámbito ('' si el ámbito no lo usa). Se guarda en el cargo interno."""
    if ambito not in AMBITOS_GRUPO_ADMIN:
        return ''
    from django.core.cache import cache
    clave = clave_rol_admin(empresa_id, ambito)
    valor = cache.get(clave)
    if valor is None:
        from .models import RolEmpresa
        interno = RolEmpresa.todos.filter(empresa_id=empresa_id, oculto=True).only('roles_modulo').first()
        valor = (interno.roles_modulo or {}).get(f'grupo_{ambito}') if interno else None
        valor = valor or AMBITOS_GRUPO_ADMIN[ambito]
        cache.set(clave, valor, 300)
    return valor


def rol_de_grupo(membresia, ambito):
    """El Rol de grupo que le toca a esta persona por administrar la empresa ('' si no administra)."""
    valor = rol_de_administradores(membresia.empresa_id, ambito)
    return valor if valor and membresia.es_admin_aqui else ''


def rol_en(membresia, ambito):
    """Rol efectivo de la persona en el ámbito: su excepción; si no, el del grupo «Administrador» (en los ámbitos que lo
    usan, si administra) y, si no, el de su cargo."""
    propios = membresia.roles_modulo or {}
    valor = propios.get(ambito) or rol_de_grupo(membresia, ambito) or propios.get(HEREDA.get(ambito))
    return _del_ambito(valor, ambito) if valor else rol_cargo(membresia.rol, ambito)


def jerarquia_de(rol_base):
    """0-3 según el Rol (0 = Coordinador … 3 = Observador): fija el color `badge-rol-N` dentro de un módulo."""
    return {'COORDINADOR': 0, 'MIEMBRO': 1, 'ESPECIALISTA': 2}.get(str(rol_base), 3)
