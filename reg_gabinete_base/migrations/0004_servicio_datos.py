"""Cada proyecto ya habilitado pasa a tener su servicio: el primero que tenga o «Servicio 1» (con el contratista de
su contrato). Sus informes miden ese servicio."""
from django.db import migrations


def servicio_de(ServicioProyecto, proyecto_id, empresa_id, contratista_id=None):
    s = ServicioProyecto.objects.filter(proyecto_id=proyecto_id).order_by('orden', 'pk').first()
    if s is None:
        s = ServicioProyecto.objects.create(proyecto_id=proyecto_id, empresa_id=empresa_id, nombre='Servicio 1',
                                            contratista_id=contratista_id)
    return s


def asignar(apps, schema_editor):
    ServicioProyecto = apps.get_model('proyectos', 'ServicioProyecto')
    ProyectoGabinete = apps.get_model('reg_gabinete_base', 'ProyectoGabinete')
    RegGabineteBase = apps.get_model('reg_gabinete_base', 'RegGabineteBase')
    for pg in ProyectoGabinete.objects.filter(servicio__isnull=True):
        pg.servicio = servicio_de(ServicioProyecto, pg.proyecto_id, pg.empresa_id, pg.contratista_id)
        pg.save(update_fields=['servicio'])
    por_proyecto = dict(ProyectoGabinete.objects.values_list('proyecto_id', 'servicio_id'))
    for r in RegGabineteBase.objects.filter(servicio__isnull=True, proyecto__isnull=False):
        sid = por_proyecto.get(r.proyecto_id) or servicio_de(ServicioProyecto, r.proyecto_id, r.empresa_id).pk
        RegGabineteBase.objects.filter(pk=r.pk).update(servicio_id=sid)


class Migration(migrations.Migration):

    dependencies = [('reg_gabinete_base', '0003_servicio')]

    operations = [
        migrations.RunPython(asignar, migrations.RunPython.noop),
    ]
