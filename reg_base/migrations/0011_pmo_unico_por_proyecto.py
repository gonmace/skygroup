"""El PMO pasa a ser uno por proyecto (todos sus servicios habilitados). Si un proyecto tenía PMOs distintos por
servicio, se queda el del primer servicio que tenga uno (por `orden` y `pk`: el mismo que lee `habilitacion.pmo_proyecto`)
y se escribe en todos los demás, también en los que no tenían."""
from django.db import migrations


def unificar(apps, schema_editor):
    ServicioReportes = apps.get_model('reg_base', 'ServicioReportes')
    habs = (ServicioReportes.objects.filter(pmo__isnull=False)
            .order_by('servicio__proyecto_id', 'servicio__orden', 'servicio_id')
            .values_list('servicio__proyecto_id', 'pmo_id'))
    elegido = {}
    for proyecto_id, pmo_id in habs:
        elegido.setdefault(proyecto_id, pmo_id)    # el primero de cada proyecto
    for proyecto_id, pmo_id in elegido.items():
        (ServicioReportes.objects.filter(servicio__proyecto_id=proyecto_id).exclude(pmo_id=pmo_id)
         .update(pmo_id=pmo_id))


class Migration(migrations.Migration):

    dependencies = [
        ('reg_base', '0010_servicioreportes_pmo'),
    ]

    operations = [
        migrations.RunPython(unificar, migrations.RunPython.noop),
    ]
