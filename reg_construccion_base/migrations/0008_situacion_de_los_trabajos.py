"""«Datos de la visita» suma «Situación de los trabajos» (obligatoria) en las empresas que ya tienen el paso. Solo se
agrega la línea del campo; de lo demás se actualiza únicamente lo que sigue igual al estándar anterior."""
from django.db import migrations

SITUACION = ('situacion | select | Situación de los trabajos | En ejecución normal,Ejecución parcial,Detenidos,'
             'Sin personal en obra | * | Cómo estaban los trabajos al llegar.')
COMENTARIO_ANTES = 'comentario | textarea | Comentario'
COMENTARIO = 'comentario | textarea | Comentario | Contexto de la visita. Si hubo una afectación, indica la causa.'
TITULOS_ANTES = ('Motivo de la visita', 'Objetivo de la Visita')
DESCRIPCIONES_ANTES = ('Motivo de la visita y ubicación de llegada.', 'Objetivo de la visita y ubicación de llegada.')
DESCRIPCION = 'Motivo de la visita, situación de los trabajos y ubicación de llegada.'


def nueva_config(config):
    """La configuración del formulario con el campo agregado; None si no corresponde tocarla."""
    lineas = [l.strip() for l in str(config.get('campos', '')).replace(';', '\n').splitlines() if l.strip()]
    nombres = [l.split('|')[0].strip() for l in lineas]
    if 'motivo' not in nombres or 'situacion' in nombres:
        return None
    motivo = nombres.index('motivo')
    partes = [p.strip() for p in lineas[motivo].split('|')]
    if len(partes) > 2 and partes[2] == 'Objetivo de la Visita':
        partes[2] = 'Motivo de la visita'
        lineas[motivo] = ' | '.join(partes)
    lineas.insert(motivo + 1, SITUACION)
    lineas = [COMENTARIO if l == COMENTARIO_ANTES else l for l in lineas]
    nueva = {**config, 'campos': '\n'.join(lineas)}
    if config.get('label') in TITULOS_ANTES:
        nueva['label'] = 'Motivo y situación'
    return nueva


def agregar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for pw in PasoWidget.objects.filter(paso__nombre='cb_datos', widget_slug='form_dinamico_widget').select_related('paso'):
        config = nueva_config(pw.config or {})
        if config is None:
            continue
        pw.config = config
        pw.save(update_fields=['config'])
        if pw.paso.descripcion in DESCRIPCIONES_ANTES:
            pw.paso.descripcion = DESCRIPCION
            pw.paso.save(update_fields=['descripcion'])


class Migration(migrations.Migration):

    dependencies = [
        ('reg_construccion_base', '0007_recursos_como_lista'),
        ('reg_actividades', '0006_icono_dron_imagenes'),
    ]

    operations = [migrations.RunPython(agregar, migrations.RunPython.noop)]
