"""«Recursos presentes»: mínimo una línea (antes dos) y ninguna si los trabajos están «Paralizados». Solo se cambia
el botón que sigue igual al estándar anterior; lo ya cargado no se toca."""
from django.db import migrations

PLACEHOLDER_ANTES = 'Ej.: 12 trabajadores · 1 retroexcavadora'
DESCRIPCION_ANTES = 'Personal y equipo pesado que se vio en el frente.'
DESCRIPCION = DESCRIPCION_ANTES + ' Si los trabajos están paralizados, puede quedar vacío.'
CONDICION = {'paso': 'cb_datos', 'campo': 'situacion', 'valor': 'Paralizados',
             'aviso': 'Opcional: los trabajos están paralizados.'}


def nueva_config(config):
    """La configuración con la regla nueva; None si no es la estándar anterior."""
    if config.get('min_items') != 2 or config.get('placeholder') != PLACEHOLDER_ANTES:
        return None
    return {**config, 'min_items': 1, 'placeholder': 'Un recurso por línea', 'ayuda': '12 trabajadores\n1 retroexcavadora',
            'opcional_si': dict(CONDICION)}


def cambiar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for pw in PasoWidget.objects.filter(paso__nombre='cb_recursos', widget_slug='lista_widget').select_related('paso'):
        config = nueva_config(pw.config or {})
        if config is None:
            continue
        pw.config = config
        pw.save(update_fields=['config'])
        if pw.paso.descripcion == DESCRIPCION_ANTES:
            pw.paso.descripcion = DESCRIPCION
            pw.paso.save(update_fields=['descripcion'])


class Migration(migrations.Migration):

    dependencies = [('reg_construccion_base', '0011_opciones_de_situacion')]

    operations = [migrations.RunPython(cambiar, migrations.RunPython.noop)]
