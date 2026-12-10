"""Los dos campos opcionales del resumen ejecutivo lo dicen en su título."""
from django.db import migrations


def aplicar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for w in PasoWidget.objects.filter(paso__nombre='gb_periodo', widget_slug='form_dinamico_widget'):
        campos = (w.config or {}).get('campos', '')
        nuevo = campos.replace('| Qué preocupa |', '| Qué preocupa (opcional) |').replace(
            '| Qué se necesita de la gerencia |', '| Qué se necesita de la gerencia (opcional) |')
        if nuevo != campos:
            w.config = {**w.config, 'campos': nuevo}
            w.save()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0012_resumen_en_tres_partes')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
