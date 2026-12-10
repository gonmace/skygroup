"""El estado general se confirma en «Conclusiones y próxima semana», no en el primer capítulo: ahí ya se cargó el avance
y se redacta el cierre. Mueve el widget (y lo ya guardado) en las empresas que tienen la plantilla estándar."""
from django.db import migrations

SLUG = 'estado_general_widget'


def aplicar(apps, schema_editor):
    Paso = apps.get_model('reg_actividades', 'Paso')
    PasoWidget = apps.get_model('reg_actividades', 'PasoWidget')
    DatoPaso = apps.get_model('reg_actividades', 'DatoPaso')
    for periodo in Paso.objects.filter(nombre='gb_periodo'):
        w = periodo.widgets.filter(widget_slug=SLUG).first()
        conclusiones = Paso.objects.filter(empresa_id=periodo.empresa_id, nombre='gb_conclusiones').first()
        if w is None or conclusiones is None or conclusiones.widgets.filter(widget_slug=SLUG).exists():
            continue
        for otro in conclusiones.widgets.all().order_by('-orden'):
            otro.orden += 1
            otro.save()
        PasoWidget.objects.create(paso=conclusiones, widget_slug=SLUG, orden=1, config=w.config)
        w.delete()
        if periodo.descripcion == 'Estado general del proyecto y lo esencial de la semana.':
            periodo.descripcion = 'Lo esencial de la semana para la gerencia.'
            periodo.save()
        if conclusiones.descripcion == 'Conclusiones, recomendaciones y lo previsto.':
            conclusiones.descripcion = 'Estado general, conclusiones, recomendaciones y lo previsto.'
            conclusiones.save()
        # lo ya guardado de los reportes de esa empresa pasa al capítulo nuevo
        for d in DatoPaso.objects.filter(empresa_id=periodo.empresa_id, paso_nombre='gb_periodo'):
            if SLUG not in (d.datos or {}):
                continue
            estado = d.datos.pop(SLUG)
            d.tiene_datos = any(bool(v) for b in d.datos.values() for v in b.values())
            d.save()
            if estado:
                destino, _ = DatoPaso.objects.get_or_create(
                    empresa_id=d.empresa_id, content_type_id=d.content_type_id, object_id=d.object_id,
                    paso_nombre='gb_conclusiones')
                destino.datos = {**(destino.datos or {}), SLUG: estado}
                destino.tiene_datos = True
                destino.save()


class Migration(migrations.Migration):
    dependencies = [('reg_gabinete_base', '0007_estado_general_por_analisis')]
    operations = [migrations.RunPython(aplicar, migrations.RunPython.noop)]
