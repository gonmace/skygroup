from django.db import migrations, models


def sin_en_tramite(apps, schema_editor):
    """«En trámite» ya no existe: esos cambios vuelven a «Identificado»."""
    apps.get_model('reg_gabinete_base', 'OrdenCambio').objects.filter(estado='revision').update(estado='solicitada')


class Migration(migrations.Migration):

    dependencies = [('reg_gabinete_base', '0029_cierre_observacion')]

    operations = [
        migrations.RunPython(sin_en_tramite, migrations.RunPython.noop),
        migrations.AddField(
            model_name='ordencambio', name='historial',
            field=models.JSONField(blank=True, default=list, verbose_name='Seguimiento')),
        migrations.AlterField(
            model_name='ordencambio', name='estado',
            field=models.CharField(choices=[('solicitada', 'Identificado'), ('aprobada', 'Resuelto'), ('rechazada', 'Descartado')],
                                   default='solicitada', max_length=10, verbose_name='Estado')),
    ]
