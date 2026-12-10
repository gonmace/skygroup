"""El reporte cubre un período (no siempre una semana): los textos de los capítulos dicen «período»."""
from django.db import migrations


def aplicar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    Paso.objects.filter(nombre='gb_avance_fisico', descripcion='Cantidad ejecutada en la semana por ítem del contrato.').update(
        descripcion='Cantidad ejecutada en el período por ítem del contrato.')
    for w in PasoWidget.objects.filter(paso__nombre='gb_conclusiones', widget_slug='form_dinamico_widget'):
        config = dict(w.config or {})
        if config.get('label') == 'Cierre de la semana':
            config['label'] = 'Cierre del período'
        config['campos'] = config.get('campos', '').replace('Actividades previstas para la próxima semana',
                                                            'Actividades previstas para el próximo período')
        if config != w.config:
            w.config = config
            w.save()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0016_capitulo_conclusiones')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
