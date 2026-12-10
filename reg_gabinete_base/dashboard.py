"""Panel de «Supervisión Gabinete» en el Resumen de Reportes (la parte de abajo del Resumen, como la de Campo pero sin mapa):
actividad (reportes por semana), últimos reportes con su situación y los cambios y reclamos abiertos. Lo que mide cada
servicio (SPI, avance, plazos) está en la tabla y la cartera de arriba (`reg_base.resumen`). Respeta el alcance de la persona."""
from datetime import date, timedelta

from django.urls import reverse

from cuentas.capacidades import tiene_capacidad
from proyectos.eleccion_servicio import con_varios_servicios
from reg_base import resumen
from reg_base.alcance import registros_visibles

from . import servicios
from .models import OrdenCambio, RegGabineteBase

ULTIMOS = 6
CAMBIOS = 6


def _nombre(servicio, varios):
    p = servicio.proyecto if servicio else None
    if p is None:
        return '—'
    return f'{p.nombre} · {servicio.nombre}' if p.pk in varios else p.nombre


def contexto_inicio(user, empresa):
    hoy = date.today()
    lunes = hoy - timedelta(days=hoy.weekday())
    visibles = registros_visibles(user, empresa, RegGabineteBase.objects.all()).filter(rev_vigente=True)
    emitidos = visibles.filter(concluido=True)
    varios = con_varios_servicios(empresa)
    # Reportes por semana (por su fecha de corte), de las últimas 8 semanas.
    desde = lunes - timedelta(weeks=resumen.SEMANAS - 1)
    barras = resumen.barras_semanales(emitidos.filter(fecha__gte=desde).values_list('fecha', flat=True), hoy)
    ultimos = []
    for r in visibles.select_related('proyecto', 'servicio').order_by('-fecha', '-id')[:ULTIMOS]:
        med = servicios.medicion(r) if r.concluido else None
        ultimos.append({'url': reverse('reg_gabinete_base:detalle', args=[r.pk]), 'donde': _nombre(r.servicio, varios),
                        'numero': r.numero, 'fecha': r.fecha, 'emitido': r.concluido, 'estado': med['estado_sugerido'] if med else None,
                        'spi': med['ind']['spi'] if med else None})
    # Cambios y reclamos identificados (sin resolver) de los servicios que la persona ve.
    lista = resumen._servicios(user, empresa, False, True)
    abiertos = (OrdenCambio.objects.filter(base__servicio__in=lista, estado=OrdenCambio.Estado.SOLICITADA)
                .select_related('base__servicio__proyecto').order_by('fecha_solicitud', 'pk'))
    cambios = [{'codigo': c.codigo, 'texto': c.descripcion, 'donde': _nombre(c.base.servicio, varios), 'fecha': c.fecha_solicitud,
                'dias': c.dias, 'url': reverse('reg_gabinete_base:lista') + f'?servicio={c.base.servicio_id}'}
               for c in abiertos[:CAMBIOS]]
    acciones = [{'url': reverse('reg_gabinete_base:lista'), 'texto': 'Reportes de Gabinete', 'icono': 'chart', 'primaria': True}]
    if tiene_capacidad(user, 'reg.cargar_datos', empresa):
        acciones.append({'url': reverse('reg_gabinete_base:nuevo'), 'texto': 'Nuevo reporte de Gabinete', 'icono': 'plus'})
    return {
        'acciones': acciones, 'barras_gb': barras, 'ultimos_gb': ultimos, 'cambios_gb': cambios,
        'kpis_gb': {
            'semana': emitidos.filter(emitido_en__date__gte=lunes).count(), 'emitidos': emitidos.count(),
            'borradores': visibles.filter(concluido=False).count(),
            'cambios': abiertos.count(), 'dias_cambios': sum(c.dias for c in abiertos if c.dias),
        },
    }
