"""Permisos por módulo: una matriz «capacidades × cargos» para cada módulo (Tareas, Registros, Asistencia, APU) y otra
para lo general (Proyectos, Contratistas, Sedes, cuentas…). Sustituye a la matriz por cargo que mezclaba todos los módulos.

Solo se guardan las DIFERENCIAS con el nivel de acceso del cargo (`RolPermiso`), igual que antes."""
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse

from cuentas import capacidades
from cuentas.capacidades import requiere_capacidad, tiene_capacidad
from cuentas.models import RolPermiso

MODULOS_PROPIOS = {'tar': 'Tareas', 'reg': 'Registros', 'jor': 'Asistencia', 'apu': 'APU'}
GENERAL = 'general'


def _modulos(empresa, alcance):
    """Módulos de capacidades que muestra (y puede guardar) la matriz de `alcance`. Los de un módulo desactivado no
    se tocan: conservan sus excepciones guardadas."""
    if alcance in MODULOS_PROPIOS:
        if not empresa.tiene_modulo(alcance):
            raise Http404
        return {alcance}
    return (set(empresa.modulos or []) | {'cuentas', 'empresas', 'proyectos'}) - set(MODULOS_PROPIOS)


def pestanas_permisos(request, alcance, activa):
    """Pestañas de una pantalla de gestión de un módulo con la de permisos: «Participantes · Permisos» (Tareas y
    Registros) o «Cargos · Permisos generales». Sin permiso para gestionar cargos no hay pestaña de permisos."""
    if not tiene_capacidad(request.user, 'cuentas.roles.manage', request.empresa):
        return []
    if alcance == GENERAL:
        return [{'nombre': 'Cargos', 'url': reverse('panel:roles'), 'activa': activa == 'principal'},
                {'nombre': 'Permisos generales', 'url': reverse('panel:permisos_general'), 'activa': activa == 'permisos'}]
    principal = {'tar': 'tar_tickets:participantes', 'reg': 'reg_base:participantes'}.get(alcance)
    if not principal:
        return []
    return [{'nombre': 'Participantes', 'url': reverse(principal), 'activa': activa == 'principal'},
            {'nombre': 'Permisos', 'url': reverse(f'panel:permisos_{alcance}'), 'activa': activa == 'permisos'}]


@requiere_capacidad('cuentas.roles.manage')
@transaction.atomic
def permisos(request, alcance):
    empresa = getattr(request, 'empresa', None)
    if empresa is None:
        raise Http404
    modulos = _modulos(empresa, alcance)
    caps = sorted((c for c in capacidades.todas().values() if c.modulo in modulos), key=lambda c: (c.modulo, c.clave))
    roles = list(empresa.roles.filter(activo=True).order_by('orden', 'nombre'))
    if request.method == 'POST':
        marcadas = set(request.POST.getlist('cap'))          # «<id del cargo>:<capacidad>»
        claves = [c.clave for c in caps]
        RolPermiso.objects.filter(rol_empresa__in=roles, capacidad__in=claves).delete()
        RolPermiso.objects.bulk_create([
            RolPermiso(rol_empresa=r, capacidad=c.clave, habilitado=(f'{r.pk}:{c.clave}' in marcadas))
            for r in roles for c in caps
            if (f'{r.pk}:{c.clave}' in marcadas) != (r.rol_base in c.roles_default)])
        for r in roles:
            capacidades.invalidar_rol(r.pk)
        messages.success(request, 'Permisos guardados.')
        return redirect(request.path)
    efectivas = {r.pk: capacidades._conjunto_rol(r) for r in roles}
    filas = [{'cap': c, 'celdas': [{'rol': r, 'activa': c.clave in efectivas[r.pk], 'por_defecto': r.rol_base in c.roles_default}
                                   for r in roles]} for c in caps]
    titulo = MODULOS_PROPIOS.get(alcance)
    return render(request, 'panel/permisos.html', {
        'alcance': alcance, 'roles': roles, 'filas': filas, 'varios_modulos': len(modulos) > 1,
        'titulo': f'Permisos de {titulo}' if titulo else 'Permisos generales',
        'pestanas': pestanas_permisos(request, alcance, 'permisos')})

