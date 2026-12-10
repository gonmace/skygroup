"""El estado general deja de ser un select libre del formulario: pasa a un widget propio que lo propone el análisis del
avance y lo confirma el supervisor. Actualiza el capítulo «Período y resumen ejecutivo» de las empresas que ya lo tienen."""
from django.db import migrations

LINEA = 'estado_general |'


def aplicar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for paso in Paso.objects.filter(nombre='gb_periodo'):
        if paso.widgets.filter(widget_slug='estado_general_widget').exists():
            continue
        form = paso.widgets.filter(widget_slug='form_dinamico_widget').first()
        if form is None or LINEA not in (form.config or {}).get('campos', ''):
            continue   # capítulo personalizado por la empresa: no se toca
        lineas = [l for l in form.config['campos'].split('\n') if not l.strip().startswith(LINEA)]
        # el `|…` de la ayuda del campo quitado puede haber seguido en otra línea: la ayuda del estado era de una sola
        form.config = {**form.config, 'campos': '\n'.join(lineas)}
        form.orden += 1
        form.save()
        PasoWidget.objects.create(paso=paso, widget_slug='estado_general_widget', orden=form.orden - 1,
                                  config={'label': 'Estado general'})


def revertir(apps, schema_editor):
    pass   # el estado queda en su widget; el formulario antiguo no se reconstruye


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0006_hito_de_contrato'), ('reg_actividades', '0009_documento_registro_a_reporte')]
    operations = [migrations.RunPython(aplicar, revertir)]
