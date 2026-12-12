"""Alcance de datos (qué registros ve cada persona) y permisos de escritura sobre un registro.

- `reg.alcance.todo`        → todos los de la empresa (Coordinador, Observador/Visita).
- `reg.alcance.contratista` → los de las personas de SU contratista (Coordinador acotado = administrador de contratista).
- ninguno                   → solo los propios (Ejecutor = ITO / Buscador).
Siempre acotado a la empresa; el superusuario ve todo."""
from django.db.models import Q

from cuentas.capacidades import membresia_activa, tiene_capacidad
from cuentas.participacion import ids_con_rol, ids_excluidos
from cuentas.roles import RolBase


def ve_todo(user, empresa):
    """Alcance sobre toda la empresa (superusuario o `reg.alcance.todo`). Quien no lo tiene queda acotado a sus servicios
    (equipo y proyectos donde es PMO), aunque tenga capacidades de Coordinador."""
    return user.is_superuser or tiene_capacidad(user, 'reg.alcance.todo', empresa)


def es_coordinador(user, empresa):
    """Coordinador en Reportes: quien tiene el Rol Coordinador en el módulo, y también el superusuario y los administradores
    de la empresa (que lo ven todo). Para lo que se reserva a quien coordina (p. ej. el mapa del Resumen)."""
    if user.is_superuser:
        return True
    m = membresia_activa(user, empresa)
    if m is None:
        return False
    from cuentas.roles import rol_en
    return bool(m.es_admin_aqui) or str(rol_en(m, 'reg')) == str(RolBase.COORDINADOR)


def registros_visibles(user, empresa, qs):
    """Además del alcance por Rol, quien está en el equipo de un servicio (supervisor o especialista, Reportes →
    Proyectos) ve todos los reportes de ese servicio (solo en los tipos que tienen `servicio`: Campo y Gabinete)."""
    qs = qs.filter(empresa=empresa, is_deleted=False)
    if user.is_superuser or tiene_capacidad(user, 'reg.alcance.todo', empresa):
        return qs
    de_su_equipo = Q(pk__in=[])
    if any(f.name == 'servicio' for f in qs.model._meta.get_fields()):
        from .habilitacion import servicios_del_usuario
        de_su_equipo = Q(servicio_id__in=servicios_del_usuario(user, empresa))
    if tiene_capacidad(user, 'reg.alcance.contratista', empresa):
        m = membresia_activa(user, empresa)
        if m is not None and m.contratista_id:
            return qs.filter(
                Q(user__membresias__empresa=empresa, user__membresias__activa=True,
                  user__membresias__contratista_id=m.contratista_id) | de_su_equipo,
            ).distinct()
    return qs.filter(Q(user=user) | de_su_equipo)


def puede_ver(user, registro):
    return registros_visibles(user, registro.empresa, type(registro).objects.filter(pk=registro.pk)).exists()


def puede_escribir(user, registro):
    """Cargar datos exige permiso, estar en el alcance y que el registro no esté concluido."""
    return (not registro.concluido and tiene_capacidad(user, 'reg.cargar_datos', registro.empresa)
            and puede_ver(user, registro))


def responsables_posibles(user, empresa):
    """Personas que pueden figurar como responsables (ITO/Buscador = Rol Ejecutor en Reportes). Quien tiene
    alcance de contratista solo puede elegir a gente de su contratista."""
    from django.contrib.auth import get_user_model
    # Un solo filter(): todas las condiciones deben cumplirse en LA MISMA membresía (si no, una persona
    # de varias empresas podría cruzar filas de empresas distintas).
    criterios = {
        'is_active': True, 'membresias__empresa': empresa, 'membresias__activa': True,
        'membresias__in': ids_con_rol(empresa, 'reg', [RolBase.MIEMBRO], activa=True),
    }
    if not user.is_superuser and not tiene_capacidad(user, 'reg.alcance.todo', empresa) \
            and tiene_capacidad(user, 'reg.alcance.contratista', empresa):
        m = membresia_activa(user, empresa)
        if m is not None and m.contratista_id:
            criterios['membresias__contratista_id'] = m.contratista_id
    return (get_user_model().objects.filter(**criterios).exclude(pk__in=ids_excluidos(empresa, 'reg'))
            .distinct().order_by('first_name', 'email'))
