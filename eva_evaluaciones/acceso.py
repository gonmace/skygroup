"""Quién entra al módulo Evaluaciones.

Superusuario y administradores de sistema siempre; cualquier otra persona solo si se le activa el acceso
(Evaluaciones → Acceso), que se guarda como excepción por persona de las capacidades del módulo (`UsuarioPermiso`).
"""
from django.db import transaction

from cuentas.models import UsuarioPermiso

CAPACIDADES = ('eva.gestionar', 'eva.resultados')


def tiene_acceso(membresia):
    return set(membresia.excepciones.filter(capacidad__in=CAPACIDADES, habilitado=True)
               .values_list('capacidad', flat=True)) == set(CAPACIDADES)


@transaction.atomic
def dar_acceso(membresia, habilitado):
    if habilitado:
        for c in CAPACIDADES:
            UsuarioPermiso.objects.update_or_create(membresia=membresia, capacidad=c, defaults={'habilitado': True})
    else:
        UsuarioPermiso.objects.filter(membresia=membresia, capacidad__in=CAPACIDADES).delete()
