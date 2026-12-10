"""El avance físico es una estimación del supervisor y no se mide en todos los reportes: el capítulo pasa a ser opcional."""
from django.db import migrations

ANTES = 'Cantidad ejecutada en el período por ítem del contrato.'
AHORA = 'Estimación del supervisor, no la medición definitiva. Opcional: no hace falta en todos los reportes.'


def aplicar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    Paso.objects.filter(nombre='gb_avance_fisico', descripcion=ANTES).update(descripcion=AHORA)
    for w in PasoWidget.objects.filter(paso__nombre='gb_avance_fisico', widget_slug='avance_items_widget'):
        config = dict(w.config or {})
        if not config.get('opcional'):
            config['opcional'] = True
            w.config = config
            w.save()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0017_periodo_en_vez_de_semana')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
