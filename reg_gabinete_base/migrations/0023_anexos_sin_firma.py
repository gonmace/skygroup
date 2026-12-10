"""La firma del supervisor se retira por ahora: el capítulo «Anexos y firma» pasa a ser «Anexos» y pierde su elemento de firma.
Lo ya firmado se conserva en los datos de cada reporte (solo deja de mostrarse)."""
from django.db import migrations


def aplicar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    Paso.objects.filter(nombre='gb_anexos', titulo='Anexos y firma').update(titulo='Anexos')
    Paso.objects.filter(nombre='gb_anexos', descripcion='Fotos de campo elegidas y firma del supervisor.').update(
        descripcion='Fotos de campo elegidas.')
    PasoWidget.objects.filter(paso__nombre='gb_anexos', widget_slug='firma_widget').delete()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0022_conclusiones_sin_proxima')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
