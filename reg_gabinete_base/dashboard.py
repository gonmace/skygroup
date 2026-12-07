"""Panel de «Supervisión Gabinete» en el Resumen de Reportes: por servicio habilitado, su último informe (avance
programado y real, SPI) y si ya toca el informe de la semana."""
from datetime import date, timedelta

from django.urls import reverse

from cuentas.capacidades import tiene_capacidad
from proyectos.eleccion_servicio import con_varios_servicios
from reg_base.alcance import registros_visibles

from . import calculo, servicios
from .models import ProyectoGabinete, RegGabineteBase

MAX_PROYECTOS = 30


def contexto_inicio(user, empresa):
    visibles = registros_visibles(user, empresa, RegGabineteBase.objects.all()).filter(rev_vigente=True)
    ultimos = {}
    for r in visibles.select_related('proyecto').order_by('fecha', 'id'):
        ultimos[r.servicio_id] = r
    hoy = date.today()
    corte_semana = hoy - timedelta(days=(hoy.weekday() - empresa.dia_corte_gabinete) % 7)
    cortes = dict(RegGabineteBase.objects.filter(empresa=empresa, is_deleted=False, rev_vigente=True)
                  .order_by('fecha').values_list('servicio_id', 'fecha'))
    habilitados = list(ProyectoGabinete.objects.filter(empresa=empresa, habilitado_en__isnull=False)
                       .select_related('proyecto', 'servicio'))
    varios = con_varios_servicios(empresa)
    filas, con_atraso, pendientes = [], 0, 0
    for pg in habilitados[:MAX_PROYECTOS]:
        ultimo = ultimos.get(pg.servicio_id)
        med = servicios.medicion(ultimo) if ultimo else None
        # Pendiente: ya pasó un día de corte desde el inicio y no hay informe que lo cubra.
        pendiente = (corte_semana >= pg.fecha_inicio
                     and (cortes.get(pg.servicio_id) is None or cortes[pg.servicio_id] < corte_semana))
        estado = calculo.estado_sugerido(med['ind']) if med else None
        con_atraso += bool(estado and estado[0] != 'ok')
        pendientes += pendiente
        filas.append({'proyecto': pg.proyecto, 'servicio': pg.servicio if pg.proyecto_id in varios else None,
                      'informe': ultimo, 'med': med, 'estado': estado, 'pendiente': pendiente,
                      'url': reverse('reg_gabinete_base:detalle', args=[ultimo.pk]) if ultimo else ''})
    acciones = [{'url': reverse('reg_gabinete_base:lista'), 'texto': 'Ver informes', 'icono': 'chart', 'primaria': True}]
    if tiene_capacidad(user, 'reg.cargar_datos', empresa):
        acciones.append({'url': reverse('reg_gabinete_base:nuevo'), 'texto': 'Nuevo informe', 'icono': 'plus'})
    return {'filas_gb': filas, 'habilitados_gb': len(habilitados), 'con_atraso_gb': con_atraso,
            'pendientes_gb': pendientes, 'acciones': acciones}
