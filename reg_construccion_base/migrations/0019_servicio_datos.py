"""Los reportes que ya existen quedan con el servicio de su proyecto: el primero que tenga o «Servicio 1»."""
from django.db import migrations


def asignar(apps, schema_editor):
    ServicioProyecto = apps.get_model('proyectos', 'ServicioProyecto')
    Modelo = apps.get_model('reg_construccion_base', 'RegConstruccionBase')
    pendientes = (Modelo.objects.filter(servicio__isnull=True, proyecto__isnull=False)
                  .values_list('proyecto_id', 'empresa_id').distinct())
    for proyecto_id, empresa_id in set(pendientes):
        s = ServicioProyecto.objects.filter(proyecto_id=proyecto_id).order_by('orden', 'pk').first()
        if s is None:
            s = ServicioProyecto.objects.create(proyecto_id=proyecto_id, empresa_id=empresa_id, nombre='Servicio 1')
        Modelo.objects.filter(servicio__isnull=True, proyecto_id=proyecto_id).update(servicio=s)


class Migration(migrations.Migration):

    dependencies = [('reg_construccion_base', '0018_servicio'), ('reg_gabinete_base', '0004_servicio_datos')]

    operations = [migrations.RunPython(asignar, migrations.RunPython.noop)]
