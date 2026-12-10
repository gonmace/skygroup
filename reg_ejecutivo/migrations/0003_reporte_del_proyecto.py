"""El reporte ejecutivo pasa de ser de un servicio (con un reporte de Gabinete) a ser del proyecto, con todos sus servicios.
Los reportes que ya existían eran de prueba y de un solo servicio: se descartan (no hay forma fiel de convertirlos)."""
import datetime

import django.db.models.deletion
from django.db import migrations, models


def descartar_los_anteriores(apps, schema_editor):
    apps.get_model('reg_ejecutivo', 'ReporteEjecutivo').objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('proyectos', '0025_servicio_fecha_desde_gabinete'),
        ('reg_ejecutivo', '0002_guardado_en'),
    ]

    operations = [
        migrations.RunPython(descartar_los_anteriores, migrations.RunPython.noop),
        migrations.AlterModelOptions(name='reporteejecutivo', options={
            'ordering': ['-creado'], 'verbose_name': 'Reporte ejecutivo', 'verbose_name_plural': 'Reportes ejecutivos'}),
        migrations.RemoveField(model_name='reporteejecutivo', name='informe'),
        migrations.RemoveField(model_name='reporteejecutivo', name='servicio'),
        migrations.AddField(
            model_name='reporteejecutivo', name='proyecto',
            field=models.ForeignKey(default=1, on_delete=django.db.models.deletion.CASCADE, related_name='reportes_ejecutivos',
                                    to='proyectos.proyecto'),
            preserve_default=False),
        migrations.AddField(
            model_name='reporteejecutivo', name='numero',
            field=models.PositiveIntegerField(default=1, help_text='Consecutivo dentro del proyecto.', verbose_name='N.º'),
            preserve_default=False),
        migrations.AddField(
            model_name='reporteejecutivo', name='fecha',
            field=models.DateField(default=datetime.date(2026, 1, 1), verbose_name='Fecha de corte'),
            preserve_default=False),
        migrations.AddField(
            model_name='reporteejecutivo', name='fuentes',
            field=models.JSONField(blank=True, default=dict, verbose_name='Reporte de Gabinete de cada servicio')),
        migrations.AlterModelOptions(name='reporteejecutivo', options={
            'ordering': ['-fecha', '-numero'], 'verbose_name': 'Reporte ejecutivo', 'verbose_name_plural': 'Reportes ejecutivos'}),
        migrations.AddConstraint(
            model_name='reporteejecutivo',
            constraint=models.UniqueConstraint(fields=('proyecto', 'numero'), name='reg_ejecutivo_numero_unico')),
    ]
