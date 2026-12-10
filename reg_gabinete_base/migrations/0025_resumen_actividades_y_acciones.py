"""Resumen ejecutivo: «Logros del período» pasa a «Actividades ejecutadas» y «Solicitudes a la gerencia» a «Acciones pendientes»."""
from django.db import migrations

CAMBIOS = (('| Logros del período |', '| Actividades ejecutadas |'),
           ('| Solicitudes a la gerencia (opcional) |', '| Acciones pendientes (opcional) |'))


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
    dependencies = [('reg_gabinete_base', '0024_anexos_imagenes_propias')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
