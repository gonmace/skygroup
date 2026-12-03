from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('cuentas', '0029_rol_por_ambito'),
    ]

    operations = [
        migrations.RemoveField(model_name='rolempresa', name='modulos_coordinador'),
        migrations.RemoveField(model_name='membresia', name='coordina_modulos'),
        migrations.RemoveField(model_name='accesomodulo', name='rol_override'),
    ]
