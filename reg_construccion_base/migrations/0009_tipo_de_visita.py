"""«Motivo de la visita» pasa a «Tipo de visita» con cuatro opciones (la verificación de observaciones ya es un paso).
La clave interna sigue siendo `motivo`; las respuestas guardadas no se tocan. Solo se cambia la lista que sigue igual
al estándar anterior."""
from django.db import migrations

OPCIONES_ANTES = ['Rutinaria', 'Inspección de actividad', 'Recepción', 'Prueba o ensayo',
                  'Verificación de observaciones', 'Otro']
TIPO = ('motivo | select | Tipo de visita | Rutinaria,Control de actividad crítica,Recepción,Extraordinaria | * | '
        'Extraordinaria: por un incidente, reclamo o solicitud (explícalo en el comentario).')
DESCRIPCION_ANTES = 'Motivo de la visita, situación de los trabajos y ubicación de llegada.'
DESCRIPCION = 'Tipo de visita, situación de los trabajos y ubicación de llegada.'


def nueva_config(config):
    """La configuración con el campo actualizado; None si no corresponde tocarla."""
    lineas = str(config.get('campos', '')).splitlines()
    for i, linea in enumerate(lineas):
        partes = [p.strip() for p in linea.split('|')]
        if partes[0] == 'motivo' and len(partes) > 3 and [o.strip() for o in partes[3].split(',')] == OPCIONES_ANTES:
            lineas[i] = TIPO
            nueva = {**config, 'campos': '\n'.join(lineas)}
            if config.get('label') == 'Motivo y situación':
                nueva['label'] = 'Tipo de visita y situación'
            return nueva
    return None


def cambiar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for pw in PasoWidget.objects.filter(paso__nombre='cb_datos', widget_slug='form_dinamico_widget').select_related('paso'):
        config = nueva_config(pw.config or {})
        if config is None:
            continue
        pw.config = config
        pw.save(update_fields=['config'])
        if pw.paso.descripcion == DESCRIPCION_ANTES:
            pw.paso.descripcion = DESCRIPCION
            pw.paso.save(update_fields=['descripcion'])


class Migration(migrations.Migration):

    dependencies = [('reg_construccion_base', '0008_situacion_de_los_trabajos')]

    operations = [migrations.RunPython(cambiar, migrations.RunPython.noop)]
