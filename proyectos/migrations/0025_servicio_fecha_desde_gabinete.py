from django.db import migrations


def copiar(apps, schema_editor):
    """Los servicios con línea base de Supervisión Gabinete toman de ella su fecha de inicio (orden de proceder)."""
    ProyectoGabinete = apps.get_model('reg_gabinete_base', 'ProyectoGabinete')
    ServicioProyecto = apps.get_model('proyectos', 'ServicioProyecto')
    for pg in ProyectoGabinete.objects.filter(servicio__fecha_inicio__isnull=True).only('servicio_id', 'fecha_inicio'):
        ServicioProyecto.objects.filter(pk=pg.servicio_id).update(fecha_inicio=pg.fecha_inicio)


class Migration(migrations.Migration):
    dependencies = [
        ('proyectos', '0024_servicio_fecha_inicio'),
        ('reg_gabinete_base', '0005_servicio_obligatorio'),
    ]
    operations = [migrations.RunPython(copiar, migrations.RunPython.noop)]
