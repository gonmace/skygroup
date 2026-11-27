"""«Ingeniería» y «Construcción» dejan de ser estados: pasan a fase, con estado «En curso», en todas las empresas
(proyectos eliminados incluidos). Las listas propias iguales a las de antes vuelven a la lista por defecto; las
personalizadas se conservan, sin esas dos opciones. No se revierte: no se sabe cuáles eran antes estado."""
from django.db import migrations

ERAN_FASES = ('INGENIERIA', 'CONSTRUCCION')
EN_CURSO = {'clave': 'EN_CURSO', 'nombre': 'En curso', 'color': 'celeste', 'cuenta': 'marcha'}
# (clave, nombre, cuenta) de las listas de antes; el orden y el color no cuentan como personalización.
FASES_ANTES = {('INGENIERIA', 'Ingeniería', ''), ('CONSTRUCCION', 'Construcción', 'obra')}
ESTADOS_AHORA = {('SIN_INICIAR', 'Sin iniciar', ''), ('EN_CURSO', 'En curso', 'marcha'), ('PARALIZADO', 'Paralizado', ''),
                 ('STAND_BY', 'Postergado', ''), ('CONCLUIDO', 'Concluido', 'concluido'), ('CANCELADO', 'Cancelado', '')}


def _firma(lista):
    return {(e['clave'], e['nombre'], e['cuenta']) for e in lista}


def estados_nuevos(lista):
    """La lista propia de estados de una empresa, ya sin las fases. [] = la lista por defecto."""
    if not lista:
        return []
    salida = []
    for e in lista:
        if e['clave'] in ERAN_FASES:
            continue
        if e['clave'] == 'STAND_BY' and e['nombre'] == 'Stand by':
            e = {**e, 'nombre': 'Postergado', 'color': 'violeta'}
        if e['clave'] == 'EN_CURSO' and not e['cuenta']:
            e = {**e, 'cuenta': 'marcha'}
        salida.append(e)
    if not any(e['clave'] == 'EN_CURSO' for e in salida):
        salida.insert(0, dict(EN_CURSO))    # los proyectos migrados quedan en este estado
    return [] if _firma(salida) == ESTADOS_AHORA else salida


def separar(apps, schema_editor):
    Proyecto = apps.get_model('proyectos', 'Proyecto')
    Empresa = apps.get_model('empresas', 'Empresa')
    db = schema_editor.connection.alias
    for clave in ERAN_FASES:
        con_ese_estado = Proyecto.objects.using(db).filter(estado=clave)
        con_ese_estado.filter(fase='').update(fase=clave)
        con_ese_estado.update(estado='EN_CURSO')       # si ya tenía otra fase, se respeta
    for e in Empresa.objects.using(db).all():
        estados = estados_nuevos(e.estados_proyecto)
        fases = [] if _firma(e.fases_proyecto or []) == FASES_ANTES else e.fases_proyecto
        if (estados, fases) != (e.estados_proyecto, e.fases_proyecto):
            e.estados_proyecto, e.fases_proyecto = estados, fases
            e.save(update_fields=['estados_proyecto', 'fases_proyecto'])


class Migration(migrations.Migration):

    dependencies = [('proyectos', '0018_estados_y_fases_pmi'), ('empresas', '0014_fases_proyecto')]

    operations = [migrations.RunPython(separar, migrations.RunPython.noop)]
