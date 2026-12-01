"""Quién puede asignar tickets (interruptor «Asigna» de Tareas → Participantes).

No es un dato aparte: usa los permisos del sistema, los mismos de «Cargos y permisos» (`RolPermiso`) y las excepciones
por persona (`UsuarioPermiso`). Se asigna dentro del formulario del ticket, así que al habilitarlo se concede también
«Crear tickets» a quien no pueda crear ni editar. No concede editar tickets ajenos, aprobar ni cerrar.
"""
from django.db import transaction

from cuentas import capacidades, participacion
from cuentas.models import Membresia, RolPermiso, UsuarioPermiso

ASIGNAR, CREAR, EDITAR = 'tar.tickets.assign', 'tar.tickets.create', 'tar.tickets.edit_any'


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
    """Para la ventana «?» del tablero: los cargos que pueden asignar y las personas que difieren de su cargo por una
    excepción (`ademas` asignan aunque su cargo no; `excepto` no asignan aunque su cargo sí). Sin superusuarios."""
    cargos = [r for r in participacion.cargos_que_participan(empresa, 'tar')
              if participacion.cargo_participa(r, 'tar') and cargo_asigna(r)]
    ids = {r.pk for r in cargos}
    ademas, excepto = [], []
    miembros = (Membresia.objects.filter(empresa=empresa, activa=True, user__is_active=True, user__is_superuser=False)
                .select_related('user', 'rol').prefetch_related('accesos')
                .order_by('user__first_name', 'user__last_name', 'user__email'))
    for m in miembros:
        if not participacion.participa(m, 'tar'):
            continue    # quien no participa no figura
        if puede(capacidades.capacidades_de(m.user, empresa)):
            if m.rol_id not in ids:
                ademas.append(m)
        elif m.rol_id in ids:
            excepto.append(m)
    return {'cargos': cargos, 'ademas': ademas, 'excepto': excepto}


@transaction.atomic
def definir_cargo(rol, habilitado):
    registro = capacidades.todas()
    # «Asignar» se rehace; de «Crear» solo se retira lo concedido (al quitar, vuelve a lo que dé su nivel de acceso).
    rol.permisos.filter(capacidad=ASIGNAR).delete()
    rol.permisos.filter(capacidad=CREAR, habilitado=True).delete()
    capacidades.invalidar_rol(rol.pk)
    base = {c for c in (ASIGNAR, CREAR, EDITAR) if str(rol.rol_base) in registro[c].roles_default}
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
    if cargo_asigna(membresia.rol) == habilitado:
        return    # coincide con su cargo: no hace falta excepción
    for clave, activo in _cambios(capacidades._conjunto_rol(membresia.rol), habilitado).items():
        UsuarioPermiso.objects.create(membresia=membresia, capacidad=clave, habilitado=activo)
