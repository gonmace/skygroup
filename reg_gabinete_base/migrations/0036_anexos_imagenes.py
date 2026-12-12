"""Anexos: la descripción del capítulo dice «imágenes» en vez de «fotos» en las plantillas ya creadas."""
from django.db import migrations

ANTES = 'Fotos de campo elegidas y otras imágenes propias.'
AHORA = 'Imágenes de campo elegidas y otras imágenes propias.'


def _cambiar(apps, antes, ahora):
    apps.get_model('reg_actividades', 'Paso').objects.filter(nombre='gb_anexos', descripcion=antes).update(descripcion=ahora)


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0035_anexos_obligatorio')]

    operations = [migrations.RunPython(lambda a, s: _cambiar(a, ANTES, AHORA), lambda a, s: _cambiar(a, AHORA, ANTES))]
