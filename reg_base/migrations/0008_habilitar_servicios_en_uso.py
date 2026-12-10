"""Habilita en Reportes los servicios que ya se supervisan, para que ningún proyecto deje de aparecer:
con línea base de Gabinete → Gabinete; con visitas de Supervisión Campo → Campo. Las visitas sin servicio (anteriores
a los servicios) habilitan el servicio por defecto de su proyecto (se crea «Servicio 1» si no tiene ninguno); las
visitas no se modifican."""
from django.db import migrations


def habilitar(apps, schema_editor):
    Servicio = apps.get_model('proyectos', 'ServicioProyecto')
    Habilitado = apps.get_model('reg_base', 'ServicioReportes')
    Gabinete = apps.get_model('reg_gabinete_base', 'ProyectoGabinete')
    Visita = apps.get_model('reg_construccion_base', 'RegConstruccionBase')

    def marcar(servicio, campo):
        h, _ = Habilitado.objects.get_or_create(servicio=servicio, defaults={'empresa_id': servicio.empresa_id})
        setattr(h, campo, True)
        h.save(update_fields=[campo])

    for pg in Gabinete.objects.select_related('servicio'):
        marcar(pg.servicio, 'gabinete')
    visitas = Visita.objects.filter(is_deleted=False)
    for sid in set(visitas.exclude(servicio=None).values_list('servicio_id', flat=True)):
        marcar(Servicio.objects.get(pk=sid), 'campo')
    for pid in set(visitas.filter(servicio=None).exclude(proyecto=None).values_list('proyecto_id', flat=True)):
        activos = list(Servicio.objects.filter(proyecto_id=pid, activo=True).order_by('orden', 'pk')[:1])
        if activos:
            servicio = activos[0]
        else:
            usados = {n.lower() for n in Servicio.objects.filter(proyecto_id=pid).values_list('nombre', flat=True)}
            n = 1
            while f'servicio {n}' in usados:
                n += 1
            empresa_id = visitas.filter(proyecto_id=pid).values_list('empresa_id', flat=True).first()
            servicio = Servicio.objects.create(empresa_id=empresa_id, proyecto_id=pid, nombre=f'Servicio {n}', orden=1)
        marcar(servicio, 'campo')


class Migration(migrations.Migration):

    dependencies = [
        ('reg_base', '0007_servicios_reportes'),
        ('proyectos', '0021_servicios'),
        ('reg_gabinete_base', '0005_servicio_obligatorio'),
        ('reg_construccion_base', '0019_servicio_datos'),
    ]

    operations = [migrations.RunPython(habilitar, migrations.RunPython.noop)]
