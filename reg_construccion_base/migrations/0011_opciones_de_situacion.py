"""Opciones de «Situación de los trabajos»: En ejecución, En ejecución con restricciones, Paralizados y Otro. Con
«Otro» el comentario también es obligatorio. Solo se cambian las líneas que siguen iguales al estándar; las respuestas
guardadas no se tocan."""
from django.db import migrations

OPCIONES_ANTES = ['En ejecución normal', 'Ejecución parcial', 'Detenidos', 'Sin personal en obra']
SITUACION = ('situacion | select | Situación de los trabajos | En ejecución,En ejecución con restricciones,Paralizados,'
             'Otro | * | Cómo estaban los trabajos al llegar. Si es «Otro», explícalo en el comentario.')
COMENTARIO_ANTES = ('comentario | textarea | Comentario | Contexto de la visita. Si hubo una afectación, indica la causa.'
                    ' | *si motivo=Extraordinaria | Obligatorio si la visita es extraordinaria.')
COMENTARIO = ('comentario | textarea | Comentario | Contexto de la visita. Si hubo una afectación, indica la causa. | '
              '*si motivo=Extraordinaria o si situacion=Otro | '
              'Obligatorio si la visita es extraordinaria o la situación es «Otro».')


def nueva_config(config):
    """La configuración con las opciones nuevas; None si la lista de situaciones no es la estándar anterior."""
    lineas = str(config.get('campos', '')).splitlines()
    for i, linea in enumerate(lineas):
        partes = [p.strip() for p in linea.split('|')]
        if partes[0] == 'situacion' and len(partes) > 3 and [o.strip() for o in partes[3].split(',')] == OPCIONES_ANTES:
            lineas[i] = SITUACION
            lineas = [COMENTARIO if l == COMENTARIO_ANTES else l for l in lineas]
            return {**config, 'campos': '\n'.join(lineas)}
    return None


def cambiar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for pw in PasoWidget.objects.filter(paso__nombre='cb_datos', widget_slug='form_dinamico_widget'):
        config = nueva_config(pw.config or {})
        if config is not None:
            pw.config = config
            pw.save(update_fields=['config'])


class Migration(migrations.Migration):

    dependencies = [('reg_construccion_base', '0010_comentario_en_visita_extraordinaria')]

    operations = [migrations.RunPython(cambiar, migrations.RunPython.noop)]
