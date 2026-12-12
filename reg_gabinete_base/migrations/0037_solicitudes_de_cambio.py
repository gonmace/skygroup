from django.db import migrations

ANTES, AHORA = 'Cambios y reclamos', 'Solicitudes de cambio'


def _renombrar(apps, antes, ahora):
    """El título del capítulo y la etiqueta de su widget en las plantillas ya creadas (solo si no se personalizaron)."""
    apps.get_model('reg_actividades', 'Paso').objects.filter(nombre='gb_cambios', titulo=antes).update(titulo=ahora)
    for pw in apps.get_model('reg_actividades', 'PasoWidget').objects.filter(paso__nombre='gb_cambios', widget_slug='cambios_widget'):
        if pw.config.get('label') == antes:
            pw.config = {**pw.config, 'label': ahora}
            pw.save(update_fields=['config'])


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0036_anexos_imagenes')]

    operations = [migrations.RunPython(lambda a, s: _renombrar(a, ANTES, AHORA), lambda a, s: _renombrar(a, AHORA, ANTES))]
