from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('proyectos', '0006_cartera_y_estados')]

    operations = [
        migrations.RenameField(model_name='proyecto', old_name='area', new_name='solicitante'),
        migrations.AlterField(model_name='proyecto', name='solicitante',
                              field=models.CharField(blank=True, max_length=60, verbose_name='Solicitante')),
        migrations.RemoveField(model_name='proyecto', name='cuenta'),
    ]
