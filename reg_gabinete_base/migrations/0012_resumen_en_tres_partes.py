"""El resumen ejecutivo pasa de un texto libre a tres partes: qué se hizo, qué preocupa y qué se necesita de la gerencia
(las dos últimas opcionales). Solo donde el capítulo sigue con el campo único de la plantilla estándar."""
from django.db import migrations

CAMPOS = (
    'resumen | textarea | Logros del período | Ej.: Se ha concluido el hormigonado de las fundaciones. La empresa tiene en obra todo el personal y los equipos ofrecidos. | *\n'
    'preocupaciones | textarea | Problemas y riesgos identificados (opcional) | Ej.: Retraso en la llegada del acero de refuerzo. Riesgo de lluvias sobre el vaciado de la próxima semana. | | Atrasos, riesgos o problemas con el contratista. Déjalo vacío si no hay.\n'
    'requerimientos | textarea | Solicitudes a la gerencia (opcional) | Ej.: Aprobar la ampliación de plazo solicitada. Confirmar el pago de la planilla 2. | | Decisiones o aprobaciones pendientes. Déjalo vacío si no hay.')


def aplicar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for w in PasoWidget.objects.filter(paso__nombre='gb_periodo', widget_slug='form_dinamico_widget'):
        lineas = [l for l in (w.config or {}).get('campos', '').split('\n') if l.strip()]
        if len(lineas) == 1 and lineas[0].startswith('resumen |'):
            w.config = {**w.config, 'campos': CAMPOS}
            w.save()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0011_ejemplos_en_los_campos')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
