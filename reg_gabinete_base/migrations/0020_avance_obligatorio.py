"""El avance físico es la mejor estimación del supervisor en cada reporte: el capítulo vuelve a ser obligatorio."""
from django.db import migrations


def aplicar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for w in PasoWidget.objects.filter(paso__nombre='gb_avance_fisico', widget_slug='avance_items_widget'):
        config = dict(w.config or {})
        if config.pop('opcional', None) is not None:
            w.config = config
            w.save()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0019_avance_ayuda_en_icono')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
