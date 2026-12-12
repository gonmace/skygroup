from django.db import migrations


def _fijar(apps, opcional):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for pw in PasoWidget.objects.filter(paso__nombre='gb_anexos', widget_slug='fotos_campo_widget'):
        pw.config = {**pw.config, 'opcional': opcional}
        pw.save(update_fields=['config'])


class Migration(migrations.Migration):
    """El capítulo Anexos pasa a ser obligatorio (mínimo de imágenes) en las plantillas ya creadas (ver `estandar.py`)."""

    dependencies = [('reg_gabinete_base', '0034_comentario_recursos_obligatorio')]

    operations = [migrations.RunPython(lambda a, s: _fijar(a, False), lambda a, s: _fijar(a, True))]
