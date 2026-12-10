"""El paso «Hallazgos y observaciones» y su botón pasan a llamarse «Observaciones» en las empresas que conservan el
nombre estándar (si una empresa lo cambió, se respeta)."""
from django.db import migrations


def renombrar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    Paso.objects.filter(nombre='cb_hallazgos', titulo='Hallazgos y observaciones').update(titulo='Observaciones')
    for pw in PasoWidget.objects.filter(paso__nombre='cb_hallazgos', widget_slug='hallazgos_widget'):
        if (pw.config or {}).get('label') == 'Hallazgos de esta visita':
            pw.config['label'] = 'Observaciones de esta visita'
            pw.save(update_fields=['config'])
    Paso.objects.filter(nombre='gb_calidad', descripcion='Hallazgos de campo del período, ensayos y no conformidades.').update(
        descripcion='Observaciones de campo del período, ensayos y no conformidades.')


class Migration(migrations.Migration):
    dependencies = [
        ('reg_construccion_base', '0020_nombre_observaciones'),
        ('reg_actividades', '0009_documento_registro_a_reporte'),
    ]
    operations = [migrations.RunPython(renombrar, migrations.RunPython.noop)]
