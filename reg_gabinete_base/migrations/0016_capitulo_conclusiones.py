"""El capítulo «Conclusiones y próxima semana» pasa a llamarse «Conclusiones» (la lista de capítulos queda más angosta),
salvo que la empresa lo haya renombrado."""
from django.db import migrations


def aplicar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    Paso.objects.filter(nombre='gb_conclusiones', titulo='Conclusiones y próxima semana').update(titulo='Conclusiones')


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0015_resumen_sin_descripcion')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
