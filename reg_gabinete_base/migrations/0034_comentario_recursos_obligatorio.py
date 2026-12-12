from django.db import migrations


def _fijar(apps, opcional):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for pw in PasoWidget.objects.filter(paso__nombre='gb_recursos', widget_slug='comentario_widget'):
        pw.config = {**pw.config, 'opcional': opcional}
        pw.save(update_fields=['config'])


class Migration(migrations.Migration):
    """El comentario del capítulo Recursos pasa a ser obligatorio en las plantillas ya creadas (ver `estandar.py`)."""

    dependencies = [('reg_gabinete_base', '0033_planilla_numero_opcional')]

    operations = [migrations.RunPython(lambda a, s: _fijar(a, False), lambda a, s: _fijar(a, True))]
