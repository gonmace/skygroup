"""Datos para abrir la ventana «Editar servicio» (`reg_base/_editar_servicio_modal.html`) desde otras pantallas de Reportes
(la lista de Supervisión Campo) sin cambiar de ruta. Guardar usa `reg_base:servicio_editar`, que vuelve a `aqui`."""
from cuentas.capacidades import tiene_capacidad
from proyectos.models import ServicioProyecto

from . import habilitacion

CAPACIDAD = 'reg.proyectos.habilitar'


def contexto(request, ids_servicios):
    """Contexto extra de la pantalla: `puede_editar_servicio`, y si puede, una ventana por servicio (`modales`: {s, p, sup_ids,
    esp_ids}) con las listas que necesita (`supervisores`, `especialistas`, `contratistas`) y `aqui`."""
    empresa = request.empresa
    if not tiene_capacidad(request.user, CAPACIDAD, empresa):
        return {'puede_editar_servicio': False}
    servicios = (ServicioProyecto.objects.filter(empresa=empresa, pk__in=list(ids_servicios), reportes__isnull=False)
                 .select_related('proyecto', 'contratista', 'reportes').prefetch_related('reportes__equipo')
                 .order_by('proyecto__nombre', 'orden', 'pk'))
    if habilitacion.pmo_acotado(request.user, empresa):   # guardar en un proyecto ajeno daría 404
        servicios = servicios.filter(pk__in=habilitacion.servicios_pmo(request.user, empresa))
    modales = []
    for s in servicios:
        equipo = list(s.reportes.equipo.all())
        modales.append({'s': s, 'p': s.proyecto,
                        'sup_ids': [e.membresia_id for e in equipo if e.papel == 'supervisor'],
                        'esp_ids': [e.membresia_id for e in equipo if e.papel == 'especialista']})
    supervisores, especialistas = habilitacion.candidatos(empresa)
    return {'puede_editar_servicio': True, 'modales': modales, 'supervisores': supervisores,
            'especialistas': especialistas, 'aqui': request.get_full_path(), 'puede_contratistas': True,
            'contratistas': list(empresa.contratistas.filter(is_deleted=False, activo=True).order_by('nombre'))}
