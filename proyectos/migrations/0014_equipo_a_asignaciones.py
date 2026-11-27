from django.db import migrations
from django.utils import timezone


def copiar(apps, schema_editor):
    """El antiguo «equipo» no guardaba fechas: las asignaciones quedan abiertas desde el día de la migración."""
    Proyecto = apps.get_model('proyectos', 'Proyecto')
    Asignacion = apps.get_model('proyectos', 'AsignacionProyecto')
    db = schema_editor.connection.alias
    hoy = timezone.localdate()
    Asignacion.objects.using(db).bulk_create(
        [Asignacion(proyecto_id=f.proyecto_id, membresia_id=f.membresia_id, desde=hoy)
         for f in Proyecto.equipo.through.objects.using(db).all()],
        ignore_conflicts=True)


def devolver(apps, schema_editor):
    Proyecto = apps.get_model('proyectos', 'Proyecto')
    Asignacion = apps.get_model('proyectos', 'AsignacionProyecto')
    db = schema_editor.connection.alias
    Fila = Proyecto.equipo.through
    Fila.objects.using(db).bulk_create(
        [Fila(proyecto_id=a.proyecto_id, membresia_id=a.membresia_id)
         for a in Asignacion.objects.using(db).filter(hasta__isnull=True)],
        ignore_conflicts=True)


class Migration(migrations.Migration):

    dependencies = [('proyectos', '0013_asignacion')]

    operations = [migrations.RunPython(copiar, devolver)]
