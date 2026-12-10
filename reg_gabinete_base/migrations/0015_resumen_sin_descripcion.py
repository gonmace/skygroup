"""El capítulo «Resumen ejecutivo» no lleva descripción bajo el título."""
from django.db import migrations


def aplicar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    Paso.objects.filter(nombre='gb_periodo', descripcion='Lo esencial de la semana para la gerencia.').update(descripcion='')


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0014_resumen_titulos_pmbok')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
