"""El Rol (RACI) pasa de ser un nivel del cargo a fijarse por ámbito (general, reg, tar, jor, apu).

Cada cargo recibe su nivel actual en todos los ámbitos (nada cambia el primer día) y la coordinación por módulo
(`modulos_coordinador`, `coordina_modulos`) y `AccesoModulo.rol_override` se absorben como Rol Coordinador / el nivel
del cargo elegido en ese ámbito.
"""
from django.db import migrations, models

AMBITOS = ('general', 'reg', 'tar', 'jor', 'apu')


def absorber(apps, schema_editor):
    RolEmpresa = apps.get_model('cuentas', 'RolEmpresa')
    Membresia = apps.get_model('cuentas', 'Membresia')
    AccesoModulo = apps.get_model('cuentas', 'AccesoModulo')
    for rol in RolEmpresa.objects.all():
        roles = {a: rol.rol_base for a in AMBITOS}
        for modulo in rol.modulos_coordinador or []:
            if modulo in AMBITOS:
                roles[modulo] = 'COORDINADOR'
        rol.roles_modulo = roles
        rol.save(update_fields=['roles_modulo'])
    for m in Membresia.objects.select_related('rol'):
        excepciones = {}
        for modulo, coordina in (m.coordina_modulos or {}).items():
            if modulo not in AMBITOS:
                continue
            if coordina:
                excepciones[modulo] = 'COORDINADOR'
            elif m.rol.roles_modulo.get(modulo) == 'COORDINADOR' and m.rol.rol_base != 'COORDINADOR':
                excepciones[modulo] = m.rol.rol_base    # su cargo lo coordinaba y la persona no
        if excepciones:
            m.roles_modulo = excepciones
            m.save(update_fields=['roles_modulo'])
    for acceso in AccesoModulo.objects.filter(rol_override__isnull=False).select_related('rol_override', 'membresia'):
        if acceso.modulo in AMBITOS:
            m = acceso.membresia
            m.roles_modulo = {**(m.roles_modulo or {}), acceso.modulo: acceso.rol_override.rol_base}
            m.save(update_fields=['roles_modulo'])


class Migration(migrations.Migration):

    dependencies = [
        ('cuentas', '0028_coordinacion_por_modulo'),
    ]

    operations = [
        migrations.AddField(
            model_name='rolempresa', name='roles_modulo',
            field=models.JSONField(blank=True, default=dict, verbose_name='Rol por ámbito',
                                   help_text='{ámbito: Rol RACI} del cargo (general, reg, tar, jor, apu); sin la clave vale `rol_base`.'),
        ),
        migrations.AddField(
            model_name='membresia', name='roles_modulo',
            field=models.JSONField(blank=True, default=dict, verbose_name='Rol por ámbito'),
        ),
        migrations.AlterField(
            model_name='rolempresa', name='rol_base',
            field=models.CharField(choices=[('COORDINADOR', 'Coordinador'), ('MIEMBRO', 'Ejecutor'), ('ESPECIALISTA', 'Especialista'), ('OBSERVADOR', 'Observador')],
                                   help_text='Solo respaldo: el Rol de cada ámbito vive en `roles_modulo`.', max_length=20, verbose_name='Rol de respaldo'),
        ),
        migrations.RunPython(absorber, migrations.RunPython.noop),
    ]
