"""Proyectos habilitados en Reportes: qué servicios se supervisan y con qué supervisión (Campo, Gabinete).

Supervisión Campo y Supervisión Gabinete solo ofrecen los servicios habilitados para ellas; Construcción y TX/TSS no
pasan por aquí. Se habilita en Reportes → Proyectos (`reg_base.views_proyectos`)."""
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models import Exists, OuterRef

from proyectos.models import Proyecto, ServicioProyecto

from .models import ServicioReportes

TIPOS = {'campo': ('construccion-base', 'Supervisión Campo'), 'gabinete': ('gabinete-base', 'Supervisión Gabinete')}


def servicios_habilitados(empresa, tipo=None):
    """Servicios activos de proyectos activos habilitados en Reportes; con `tipo` ('campo'/'gabinete'), solo los
    que tienen esa supervisión."""
    qs = ServicioProyecto.objects.filter(empresa=empresa, activo=True, reportes__isnull=False,
                                         proyecto__is_deleted=False)
    if tipo:
        qs = qs.filter(**{f'reportes__{tipo}': True})
    return qs


def proyectos_habilitados(empresa, tipo=None):
    """Proyectos activos con algún servicio habilitado (para `tipo`, si se indica)."""
    servicios = servicios_habilitados(empresa, tipo).filter(proyecto=OuterRef('pk'))
    return Proyecto.objects.de_empresa(empresa).activos().filter(Exists(servicios))


def proyectos_en_reportes(empresa):
    """Proyectos activos habilitados en Reportes (con algún servicio habilitado, aunque esté apagado o inactivo)."""
    habilitados = ServicioReportes.objects.filter(servicio__proyecto=OuterRef('pk'))
    return Proyecto.objects.de_empresa(empresa).activos().filter(Exists(habilitados))


def esta_habilitado(proyecto):
    return ServicioReportes.objects.filter(servicio__proyecto=proyecto).exists()


@transaction.atomic
def habilitar(proyecto, filas, usuario=None):
    """Habilita el proyecto con sus servicios. `filas`: dicts {servicio (existente o None), nombre, contratista,
    campo, gabinete y, opcionales, supervisores y especialistas (ids de membresías)}. Crea o actualiza cada servicio,
    su habilitación y su equipo. Devuelve la lista de servicios."""
    hechos = []
    orden = max(proyecto.servicios.values_list('orden', flat=True), default=0) or 0
    for f in filas:
        s = f.get('servicio')
        if s is None:
            orden += 1
            s = ServicioProyecto(empresa_id=proyecto.empresa_id, proyecto=proyecto, orden=orden)
        s.nombre, s.contratista, s.activo = f['nombre'], f.get('contratista'), True
        s.save()
        hab, _ = ServicioReportes.objects.update_or_create(
            servicio=s, defaults={'empresa_id': proyecto.empresa_id, 'campo': f['campo'], 'gabinete': f['gabinete']},
            create_defaults={'empresa_id': proyecto.empresa_id, 'campo': f['campo'], 'gabinete': f['gabinete'],
                             'habilitado_por': usuario})
        if 'supervisores' in f or 'especialistas' in f:
            fijar_equipo(hab, f.get('supervisores', []), f.get('especialistas', []))
        if 'pmo' in f:
            fijar_pmo(hab, f['pmo'])
        hechos.append(s)
    return hechos


def en_uso(servicio, tipo):
    """El servicio ya tiene reportes de esa supervisión (apagarla no borra nada, pero se confirma)."""
    from django.apps import apps
    modelos = {'campo': (('reg_construccion_base', 'RegConstruccionBase'),),
               'gabinete': (('reg_gabinete_base', 'ProyectoGabinete'), ('reg_gabinete_base', 'RegGabineteBase'))}
    for etiqueta, nombre in modelos[tipo]:
        try:
            M = apps.get_model(etiqueta, nombre)
        except LookupError:
            continue
        if M._base_manager.filter(servicio=servicio).exists():
            return True
    return False


# ── Equipo de cada servicio: supervisores y especialistas ────────────────────

def candidatos(empresa):
    """(supervisores, especialistas): membresías activas que participan en Reportes con Rol Ejecutor y con Rol
    Especialista. Son las que se pueden poner en el equipo de un servicio."""
    from cuentas.models import Membresia
    from cuentas.participacion import ids_con_rol
    from cuentas.roles import RolBase

    def de(rol):
        ids = ids_con_rol(empresa, 'reg', [rol], participantes=True, activa=True)
        return list(Membresia.objects.filter(pk__in=ids, user__is_active=True).select_related('user')
                    .order_by('user__first_name', 'user__last_name', 'user__email'))
    return de(RolBase.MIEMBRO), de(RolBase.ESPECIALISTA)


CARGO_PMO = 'Project Manager'


def candidatos_pmo(empresa):
    """Membresías que se pueden poner como PMO de un servicio: solo las activas con el cargo «Project Manager» de la empresa
    (el PMO es una función de la organización: se define por cargo, no por Rol RACI ni por participar en Reportes)."""
    from cuentas.models import Membresia
    return list(Membresia.objects.filter(empresa=empresa, activa=True, user__is_active=True, rol__nombre__iexact=CARGO_PMO)
                .select_related('user').order_by('user__first_name', 'user__last_name', 'user__email'))


def fijar_pmo(hab, membresia_id):
    """Deja a esa membresía (id; vacío = nadie) como PMO del servicio habilitado."""
    nuevo = int(membresia_id) if str(membresia_id or '').isdigit() else None
    if hab.pmo_id != nuevo:
        hab.pmo_id = nuevo
        hab.save(update_fields=['pmo'])


def pmo(servicio):
    """La membresía que es PMO del servicio (`ServicioProyecto`), o None."""
    hab = getattr(servicio, 'reportes', None) if _tiene(servicio) else None
    return hab.pmo if hab is not None and hab.pmo_id else None


def nombre_persona(membresia):
    u = membresia.user
    return u.get_full_name() or u.email


@transaction.atomic
def fijar_equipo(hab, supervisores, especialistas):
    """Deja el equipo del servicio habilitado (`ServicioReportes`) con esas membresías (listas de ids)."""
    from .models import EquipoServicio
    P = EquipoServicio.Papel
    deseado = {int(i): P.SUPERVISOR for i in supervisores}
    deseado.update({int(i): P.ESPECIALISTA for i in especialistas if int(i) not in deseado})
    actuales = {e.membresia_id: e for e in hab.equipo.all()}
    for mid, e in actuales.items():
        if mid not in deseado:
            e.delete()
        elif e.papel != deseado[mid]:
            e.papel = deseado[mid]
            e.save(update_fields=['papel'])
    EquipoServicio.objects.bulk_create([EquipoServicio(servicio=hab, membresia_id=mid, papel=papel)
                                        for mid, papel in deseado.items() if mid not in actuales])


def equipo(servicio):
    """(supervisores, especialistas) del servicio: listas de membresías."""
    hab = getattr(servicio, 'reportes', None) if _tiene(servicio) else None
    if hab is None:
        return [], []
    filas = list(hab.equipo.select_related('membresia__user'))
    return ([e.membresia for e in filas if e.papel == 'supervisor'],
            [e.membresia for e in filas if e.papel == 'especialista'])


def _tiene(servicio):
    try:
        servicio.reportes
    except ServicioReportes.DoesNotExist:
        return False
    return True


def responsable_para(servicio, user):
    """Responsable de un reporte nuevo del servicio: quien lo crea, si es supervisor del servicio; si no, el primer
    supervisor del equipo; sin supervisores, quien lo crea."""
    supervisores, _ = equipo(servicio)
    for m in supervisores:
        if m.user_id == user.pk:
            return user
    return supervisores[0].user if supervisores else user


def servicios_supervisados(user, empresa, tipo):
    """Servicios habilitados para `tipo` en cuyo equipo la persona es supervisor: puede crear sus reportes aunque su
    Rol no tenga `reg.activar` (el Ejecutor del equipo)."""
    from .models import EquipoServicio
    return servicios_habilitados(empresa, tipo).filter(pk__in=EquipoServicio.objects.filter(
        papel='supervisor', membresia__user=user, membresia__empresa=empresa, membresia__activa=True,
    ).values('servicio__servicio_id'))


def servicios_del_usuario(user, empresa):
    """Ids de los servicios en cuyo equipo está la persona (supervisor o especialista)."""
    from .models import EquipoServicio
    return EquipoServicio.objects.filter(servicio__empresa=empresa, membresia__user=user,
                                         membresia__activa=True).values('servicio__servicio_id')


# ── Fecha de inicio (orden de proceder) del servicio ──────────────────────────
# Se fija en Supervisión Campo (lista, proyecto elegido) o en Supervisión Gabinete (Valores del contrato). Es la misma
# orden de proceder: Gabinete la toma del servicio y se la devuelve.

def _gabinete(servicio):
    try:
        return servicio.gabinete if servicio.pk else None
    except (ObjectDoesNotExist, AttributeError):    # sin línea base, o sin la app de Gabinete
        return None


def inicio_fijo(servicio):
    """La línea base de Gabinete ya está vigente: la fecha de inicio no se cambia."""
    pg = _gabinete(servicio)
    return bool(pg and pg.habilitado)


def fijar_inicio(servicio, fecha):
    """Guarda la fecha de inicio del servicio y la pasa a su línea base de Gabinete en preparación."""
    servicio.fecha_inicio = fecha
    servicio.save(update_fields=['fecha_inicio'])
    pg = _gabinete(servicio)
    if pg and not pg.habilitado and fecha and pg.fecha_inicio != fecha:
        pg.fecha_inicio = fecha
        pg.save(update_fields=['fecha_inicio'])

