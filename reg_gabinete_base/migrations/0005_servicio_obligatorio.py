from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('reg_gabinete_base', '0004_servicio_datos')]

    operations = [
        migrations.AlterField(
            model_name='proyectogabinete', name='servicio',
            field=models.OneToOneField(on_delete=models.deletion.CASCADE, related_name='gabinete',
                                       to='proyectos.servicioproyecto', verbose_name='Servicio'),
        ),
    ]
