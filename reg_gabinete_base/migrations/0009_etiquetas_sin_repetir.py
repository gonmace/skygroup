"""Los títulos de los bloques «Resumen ejecutivo» y «Conclusiones» repetían la etiqueta de su primer campo. Se renombra el
campo del resumen y el bloque de conclusiones, solo donde la empresa no los había cambiado."""
from django.db import migrations

VIEJO_RESUMEN = 'resumen | textarea | Resumen ejecutivo | Lo que gerencia debe saber esta semana | *'
NUEVO_RESUMEN = 'resumen | textarea | Lo que la gerencia debe saber esta semana | Estado de la obra, hechos relevantes y riesgos | *'


def aplicar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for w in PasoWidget.objects.filter(paso__nombre='gb_periodo', widget_slug='form_dinamico_widget'):
        if VIEJO_RESUMEN in (w.config or {}).get('campos', ''):
            w.config = {**w.config, 'campos': w.config['campos'].replace(VIEJO_RESUMEN, NUEVO_RESUMEN)}
            w.save()
    for w in PasoWidget.objects.filter(paso__nombre='gb_conclusiones', widget_slug='form_dinamico_widget'):
        if (w.config or {}).get('label') == 'Conclusiones':
            w.config = {**w.config, 'label': 'Cierre de la semana'}
            w.save()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0008_estado_general_en_conclusiones')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
