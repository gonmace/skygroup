import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('reg_construccion_base', '0021_pasos_observaciones'),
        ('reg_gabinete_base', '0030_cambio_historial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ComentarioObservacion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('texto', models.TextField(verbose_name='Comentario')),
                ('creado', models.DateTimeField(auto_now_add=True)),
                ('actualizado', models.DateTimeField(auto_now=True)),
                ('autor', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('hallazgo', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='comentarios_gabinete', to='reg_construccion_base.hallazgo')),
                ('informe', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='comentarios_observaciones', to='reg_gabinete_base.reggabinetebase')),
            ],
            options={'verbose_name': 'Comentario de observación', 'verbose_name_plural': 'Comentarios de observaciones'},
        ),
        migrations.AddConstraint(
            model_name='comentarioobservacion',
            constraint=models.UniqueConstraint(fields=('hallazgo', 'informe'), name='gb_comentario_obs_unico')),
    ]
