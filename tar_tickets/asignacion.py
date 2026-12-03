"""Quién puede asignar tickets (interruptor «Asigna» de Tareas → Roles).

No es un dato aparte: usa los permisos del sistema, los mismos de la matriz de permisos (`RolPermiso`) y las excepciones
por persona (`UsuarioPermiso`). Se asigna dentro del formulario del ticket, así que al habilitarlo se concede también
«Crear tickets» a quien no pueda crear ni editar. No concede editar tickets ajenos, aprobar ni cerrar.
"""
from django.db import transaction

from cuentas.roles import rol_cargo
from cuentas import capacidades, participacion
from cuentas.models import Membresia, RolPermiso, UsuarioPermiso

ASIGNAR, CREAR, EDITAR = 'tar.tickets.assign', 'tar.tickets.create', 'tar.tickets.edit_any'
CERRAR = 'tar.tickets.close'


def puede(caps):
    return ASIGNAR in caps and (CREAR in caps or EDITAR in caps)


def cargo_asigna(rol):
    return puede(capacidades._conjunto_rol(rol))


def _cambios(base, habilitado):
    """Diferencias a guardar sobre `base` para que quede (o deje de estar) habilitado."""
    if not habilitado:
        return {ASIGNAR: False} if ASIGNAR in base else {}
    cambios = {} if ASIGNAR in base else {ASIGNAR: True}
    if CREAR not in base and EDITAR not in base:
        cambios[CREAR] = True
    return cambios


def quienes_asignan(empresa):
    """Para la ventana «?» del tablero: quién puede asignar tickets (ver `_quienes`)."""
    return _quienes(empresa, cargo_asigna, puede)


def quienes_cierran(empresa):
    """Para la ventana «?» del tablero: quién aprueba, rechaza, suspende o cancela."""
    return _quienes(empresa, lambda rol: CERRAR in capacidades._conjunto_rol(rol), lambda caps: CERRAR in caps)


def _quienes(empresa, del_cargo, de_persona):
    """Los cargos que pueden algo y las personas que difieren de su cargo (`ademas` pueden aunque su cargo no, por
    excepción, Rol propio o por ser administradores; `excepto` no pueden aunque su cargo sí). Sin superusuarios."""
    cargos = [r for r in participacion.cargos_que_participan(empresa, 'tar')
              if participacion.cargo_participa(r, 'tar') and del_cargo(r)]
    ids = {r.pk for r in cargos}
    ademas, excepto = [], []
    miembros = (Membresia.objects.filter(empresa=empresa, activa=True, user__is_active=True, user__is_superuser=False)
                .select_related('user', 'rol').prefetch_related('accesos')
                .order_by('user__first_name', 'user__last_name', 'user__email'))
    for m in miembros:
        if not participacion.participa(m, 'tar'):
            continue    # quien no participa no figura
        if de_persona(capacidades.capacidades_de(m.user, empresa)):
            if m.rol_id not in ids:
                ademas.append(m)
        elif m.rol_id in ids:
            excepto.append(m)
    return {'cargos': cargos, 'ademas': ademas, 'excepto': excepto}


@transaction.atomic
def definir_cargo(rol, habilitado):
    registro = capacidades.todas()
    # «Asignar» se rehace; de «Crear» solo se retira lo concedido (al quitar, vuelve a lo que dé su Rol en Tareas).
    rol.permisos.filter(capacidad=ASIGNAR).delete()
    rol.permisos.filter(capacidad=CREAR, habilitado=True).delete()
    capacidades.invalidar_rol(rol.pk)
    base = {c for c in (ASIGNAR, CREAR, EDITAR) if rol_cargo(rol, 'tar') in {str(r) for r in registro[c].roles_default}}
    guardados = dict(rol.permisos.filter(capacidad__in=(CREAR, EDITAR)).values_list('capacidad', 'habilitado'))
    for clave, activo in guardados.items():
        base.add(clave) if activo else base.discard(clave)
    for clave, activo in _cambios(base, habilitado).items():
        RolPermiso.objects.update_or_create(rol_empresa=rol, capacidad=clave, defaults={'habilitado': activo})
    capacidades.invalidar_rol(rol.pk)
    # Las excepciones personales que ya coinciden con el cargo sobran: esas personas vuelven a seguirlo.
    redundantes = UsuarioPermiso.objects.filter(membresia__rol=rol, capacidad=ASIGNAR, habilitado=habilitado)
    UsuarioPermiso.objects.filter(membresia_id__in=list(redundantes.values_list('membresia_id', flat=True)),
                                  capacidad__in=(ASIGNAR, CREAR)).delete()


@transaction.atomic
def definir_persona(membresia, habilitado):
    membresia.excepciones.filter(capacidad__in=(ASIGNAR, CREAR)).delete()
    for memo in ('_caps', '_membresias'):
        membresia.user.__dict__.pop(memo, None)
    # Lo que tiene sin excepción: cuenta su cargo, su Rol propio y, si administra, el del grupo.
    base = capacidades.capacidades_de(membresia.user, membresia.empresa)
    if puede(base) != habilitado:
        for clave, activo in _cambios(base, habilitado).items():
            UsuarioPermiso.objects.create(membresia=membresia, capacidad=clave, habilitado=activo)
    membresia.user.__dict__.pop('_caps', None)
