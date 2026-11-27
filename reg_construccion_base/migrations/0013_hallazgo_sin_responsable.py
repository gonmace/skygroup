"""El hallazgo ya no tiene «Responsable de corregirlo» (y la descripción estándar del paso deja de nombrarlo)."""
from django.db import migrations

ANTES = 'Lo encontrado en esta visita: código, descripción, tipo, severidad, responsable y plazo.'
AHORA = 'Lo encontrado en esta visita que requiere atención o seguimiento.'


def describir(apps, schema_editor):
    apps.get_model('reg_actividades', 'Paso').objects.filter(nombre='cb_hallazgos', descripcion=ANTES).update(descripcion=AHORA)


class Migration(migrations.Migration):

    dependencies = [('reg_construccion_base', '0012_recursos_minimo_uno')]

    operations = [
        migrations.RunPython(describir, migrations.RunPython.noop),
        migrations.RemoveField(model_name='hallazgo', name='responsable'),
    ]
