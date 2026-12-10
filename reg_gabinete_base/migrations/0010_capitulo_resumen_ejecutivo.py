"""El primer capítulo ya no lleva el período (sale de la fecha de corte): pasa a llamarse «Resumen ejecutivo», salvo que
la empresa lo haya renombrado."""
from django.db import migrations


def aplicar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    Paso.objects.filter(nombre='gb_periodo', titulo='Período y resumen ejecutivo').update(titulo='Resumen ejecutivo')


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0009_etiquetas_sin_repetir')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
