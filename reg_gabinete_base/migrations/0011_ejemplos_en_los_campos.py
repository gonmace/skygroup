"""Los campos de texto del reporte traen un ejemplo gris escrito como lo escribiría un supervisor. Solo se completan los
que la empresa no había personalizado (placeholder vacío o el de antes)."""
from django.db import migrations

NUEVOS = {
    'resumen': ('Ej.: Se ha concluido el hormigonado de las fundaciones. La empresa tiene en obra todo el personal y los '
                'equipos ofrecidos.', ('Estado de la obra, hechos relevantes y riesgos', 'Lo que gerencia debe saber esta semana')),
    'conclusiones': ('Ej.: El avance real está en línea con lo programado, las fundaciones están concluidas y se inicia la '
                     'estructura.', ('',)),
    'recomendaciones': ('Ej.: El contratista debe reforzar la cuadrilla de armado para recuperar el ritmo. El supervisor '
                        'verificará el avance el viernes.', ('Qué debe hacerse, quién y para cuándo',)),
    'proxima_semana': ('Ej.: Armado y encofrado de columnas y recepción de los materiales de la estructura.', ('',)),
}


def aplicar(apps, schema_editor):
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    for w in PasoWidget.objects.filter(paso__nombre__in=('gb_periodo', 'gb_conclusiones'), widget_slug='form_dinamico_widget'):
        lineas, cambio = [], False
        for linea in (w.config or {}).get('campos', '').split('\n'):
            partes = [p.strip() for p in linea.split('|')]
            if len(partes) >= 4 and partes[0] in NUEVOS and partes[3] in NUEVOS[partes[0]][1]:
                partes[3] = NUEVOS[partes[0]][0]
                linea, cambio = ' | '.join(partes), True
            lineas.append(linea)
        if cambio:
            w.config = {**w.config, 'campos': '\n'.join(lineas)}
            w.save()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0010_capitulo_resumen_ejecutivo')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
