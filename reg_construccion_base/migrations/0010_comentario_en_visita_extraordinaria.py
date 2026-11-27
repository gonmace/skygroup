"""En una visita «Extraordinaria» el comentario es obligatorio. Solo se cambia la línea que sigue igual al estándar."""
from django.db import migrations

ANTES = 'comentario | textarea | Comentario | Contexto de la visita. Si hubo una afectación, indica la causa.'
DESPUES = ANTES + ' | *si motivo=Extraordinaria | Obligatorio si la visita es extraordinaria.'


def nueva_config(config):
    """La configuración con la condición; None si no corresponde (línea propia o sin la opción «Extraordinaria»)."""
    lineas = str(config.get('campos', '')).splitlines()
    tiene_opcion = any(l.split('|')[0].strip() == 'motivo' and len(l.split('|')) > 3
                       and 'Extraordinaria' in [o.strip() for o in l.split('|')[3].split(',')] for l in lineas)
    if not tiene_opcion or ANTES not in lineas:
        return None
    lineas[lineas.index(ANTES)] = DESPUES
    return {**config, 'campos': '\n'.join(lineas)}


def cambiar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for pw in PasoWidget.objects.filter(paso__nombre='cb_datos', widget_slug='form_dinamico_widget'):
        config = nueva_config(pw.config or {})
        if config is not None:
            pw.config = config
            pw.save(update_fields=['config'])


class Migration(migrations.Migration):

    dependencies = [('reg_construccion_base', '0009_tipo_de_visita')]

    operations = [migrations.RunPython(cambiar, migrations.RunPython.noop)]
