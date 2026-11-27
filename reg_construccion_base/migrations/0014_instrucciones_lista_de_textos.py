"""«Instrucciones y acuerdos» pasa a la lista de textos (cada elemento admite varias líneas). Se cambia el botón que
sigue igual al estándar anterior y lo ya cargado se mueve a la clave del componente nuevo."""
from django.db import migrations

VIEJO, NUEVO = 'lista_widget', 'lista_texto_widget'
PLACEHOLDER_ANTES = 'Una instrucción o acuerdo por línea'
NOTA = 'Registra cada instrucción o acuerdo por separado: qué se indicó o acordó, con quién y para cuándo.'


def convertir(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    DatoPaso = apps.get_model('reg_actividades', 'DatoPaso')
    empresas = []
    for pw in PasoWidget.objects.filter(paso__nombre='cb_instrucciones', widget_slug=VIEJO).select_related('paso'):
        if (pw.config or {}).get('placeholder') != PLACEHOLDER_ANTES:
            continue
        pw.widget_slug = NUEVO
        pw.config = {**pw.config, 'placeholder': 'Describe la instrucción o el acuerdo', 'nota': NOTA}
        pw.save(update_fields=['widget_slug', 'config'])
        empresas.append(pw.paso.empresa_id)
    for d in DatoPaso.objects.filter(paso_nombre='cb_instrucciones', empresa_id__in=empresas):
        if VIEJO in (d.datos or {}):
            d.datos = {**{k: v for k, v in d.datos.items() if k != VIEJO}, NUEVO: d.datos[VIEJO]}
            d.save(update_fields=['datos'])


class Migration(migrations.Migration):

    dependencies = [('reg_construccion_base', '0013_hallazgo_sin_responsable')]

    operations = [migrations.RunPython(convertir, migrations.RunPython.noop)]
