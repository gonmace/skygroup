"""Títulos del resumen ejecutivo en lenguaje de gestión de proyectos (PMBOK): logros, problemas y riesgos, solicitudes."""
from django.db import migrations

CAMBIOS = (('| Qué se hizo esta semana |', '| Logros del período |'),
           ('| Qué preocupa (opcional) |', '| Problemas y riesgos identificados (opcional) |'),
           ('| Qué se necesita de la gerencia (opcional) |', '| Solicitudes a la gerencia (opcional) |'))


def aplicar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for w in PasoWidget.objects.filter(paso__nombre='gb_periodo', widget_slug='form_dinamico_widget'):
        campos = (w.config or {}).get('campos', '')
        nuevo = campos
        for a, b in CAMBIOS:
            nuevo = nuevo.replace(a, b)
        if nuevo != campos:
            w.config = {**w.config, 'campos': nuevo}
            w.save()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0013_resumen_opcionales')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
