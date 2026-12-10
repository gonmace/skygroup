"""La nota «Avance estimado» pasa a un icono de ayuda junto al título del capítulo: se quita la descripción bajo el título."""
from django.db import migrations

ANTES = 'Estimación del supervisor, no la medición definitiva. Opcional: no hace falta en todos los reportes.'


def aplicar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    Paso.objects.filter(nombre='gb_avance_fisico', descripcion=ANTES).update(descripcion='')


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0018_avance_estimado_opcional')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
