from django.db import migrations


def registro_a_reporte(apps, schema_editor):
    """El módulo pasó a llamarse «Reportes»: la opción «Registro» del nombre del documento ya no existe."""
    apps.get_model('reg_actividades', 'Plantilla').objects.filter(documento='registro').update(documento='reporte')


class Migration(migrations.Migration):

    dependencies = [
        ('reg_actividades', '0008_nombre_reportes'),
    ]

    operations = [
        migrations.RunPython(registro_a_reporte, migrations.RunPython.noop),
    ]
