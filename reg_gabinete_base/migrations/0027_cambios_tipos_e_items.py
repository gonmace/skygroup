from django.db import migrations, models


def tipo_a_tipos(apps, schema_editor):
    OrdenCambio = apps.get_model('reg_gabinete_base', 'OrdenCambio')
    equivalencia = {'adicional': ['nuevas'], 'plazo': ['plazo']}
    for o in OrdenCambio.objects.all():
        o.tipos = equivalencia.get(o.tipo, [])
        o.save(update_fields=['tipos'])


def tipos_a_tipo(apps, schema_editor):
    OrdenCambio = apps.get_model('reg_gabinete_base', 'OrdenCambio')
    for o in OrdenCambio.objects.all():
        o.tipo = 'plazo' if o.tipos == ['plazo'] else 'adicional' if 'nuevas' in o.tipos else 'cambio'
        o.save(update_fields=['tipo'])


class Migration(migrations.Migration):

    dependencies = [
        ('reg_gabinete_base', '0026_umbrales_en_linea_base'),
    ]

    operations = [
        migrations.AddField(model_name='ordencambio', name='tipos',
                            field=models.JSONField(blank=True, default=list, verbose_name='Qué cambia')),
        migrations.AddField(model_name='ordencambio', name='items',
                            field=models.JSONField(blank=True, default=list, verbose_name='Ítems afectados')),
        migrations.AlterField(model_name='ordencambio', name='descripcion',
                              field=models.TextField(verbose_name='Necesidad identificada')),
        migrations.RunPython(tipo_a_tipos, tipos_a_tipo),
        migrations.RemoveField(model_name='ordencambio', name='tipo'),
    ]
