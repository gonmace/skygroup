"""El libro de obras pide al menos una imagen. Solo se cambia el botón que sigue opcional y sin mínimo, como el
estándar anterior."""
from django.db import migrations

DESCRIPCION_ANTES = 'Opcional: lo que se indicó y se acordó, y el libro de obras.'
DESCRIPCION = 'Lo que se indicó y se acordó (opcional) y al menos una imagen del libro de obras.'


def cambiar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for pw in PasoWidget.objects.filter(paso__nombre='cb_instrucciones', widget_slug='camera_libro_widget').select_related('paso'):
        config = dict(pw.config or {})
        if config.get('foto_min') != 0 or not config.pop('opcional', False):
            continue
        pw.config = {**config, 'foto_min': 1}
        pw.save(update_fields=['config'])
        if pw.paso.descripcion == DESCRIPCION_ANTES:
            pw.paso.descripcion = DESCRIPCION
            pw.paso.save(update_fields=['descripcion'])


class Migration(migrations.Migration):

    dependencies = [('reg_construccion_base', '0014_instrucciones_lista_de_textos')]

    operations = [migrations.RunPython(cambiar, migrations.RunPython.noop)]
