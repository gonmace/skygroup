"""Conclusiones ya no pide «Actividades previstas para el próximo período»: se quita el campo del capítulo. Lo que ya se
escribió en reportes anteriores se conserva en sus datos (solo deja de mostrarse)."""
import re

from django.db import migrations

ANTES = 'Estado general, conclusiones, recomendaciones y lo previsto.'
AHORA = 'Estado general, conclusiones y recomendaciones.'


def aplicar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    Paso.objects.filter(nombre='gb_conclusiones', descripcion=ANTES).update(descripcion=AHORA)
    for w in PasoWidget.objects.filter(paso__nombre='gb_conclusiones', widget_slug='form_dinamico_widget'):
        config = dict(w.config or {})
        lineas = [x for x in re.split(r'\n', config.get('campos', '')) if not x.strip().startswith('proxima_semana')]
        nuevo = '\n'.join(lineas)
        if nuevo != config.get('campos'):
            config['campos'] = nuevo
            w.config = config
            w.save()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0021_planilla_tipo')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
