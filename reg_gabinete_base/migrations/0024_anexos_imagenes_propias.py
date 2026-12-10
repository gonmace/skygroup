"""Anexos: además de elegir fotos de campo, se pueden agregar imágenes propias (planos, capturas…)."""
from django.db import migrations

ANTES = 'Fotos de campo elegidas.'
AHORA = 'Fotos de campo elegidas y otras imágenes propias.'


def aplicar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    Paso.objects.filter(nombre='gb_anexos', descripcion=ANTES).update(descripcion=AHORA)
    for w in PasoWidget.objects.filter(paso__nombre='gb_anexos', widget_slug='fotos_campo_widget'):
        config = dict(w.config or {})
        if config.get('label') == 'Fotos de campo para el anexo':
            config['label'] = 'Anexos'
            w.config = config
            w.save()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0023_anexos_sin_firma')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
