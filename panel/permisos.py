"""Permisos por módulo: una matriz «capacidades × cargos» para cada módulo (Tareas, Registros, Asistencia, APU) y otra
para lo general (Proyectos, Contratistas, Sedes, cuentas…). Sustituye a la matriz por cargo que mezclaba todos los módulos.

Arriba de cada matriz se fija el **Rol** (RACI) de cada cargo en ese módulo (o en «General»); solo se guardan las
DIFERENCIAS con los permisos de ese Rol (`RolPermiso`)."""
from django.contrib import messages
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from cuentas import capacidades
from cuentas.capacidades import administra, requiere_capacidad, tiene_capacidad
from cuentas.models import AdminPermiso, RolPermiso
from cuentas.participacion import definir_rol_cargo
from cuentas.roles import RolBase, ambito_de, jerarquia_de, opciones_rol, rol_cargo

MODULOS_PROPIOS = {'tar': 'Tareas', 'reg': 'Registros', 'jor': 'Asistencia', 'apu': 'APU', 'msj': 'Mensajería'}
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
    """Pestañas de una pantalla de gestión de un módulo con la de permisos: «Roles · Permisos» (Tareas,
    Registros, Asistencia e Inicio, con «Permisos generales»). Sin permiso para gestionar cargos no hay pestaña de permisos."""
    if not tiene_capacidad(request.user, 'cuentas.roles.manage', request.empresa):
        return []
    if alcance == GENERAL:
        if not (request.user.is_superuser or administra(request.user, request.empresa.pk)):
            return []                                   # sin acceso a Inicio → Roles: «Permisos» es su propia entrada
        return [{'nombre': 'Roles-Inicio', 'url': reverse('panel:roles'), 'activa': activa == 'principal'},
                {'nombre': 'Permisos', 'url': reverse('panel:permisos_general'), 'activa': activa == 'permisos'}]
    principal = {'tar': 'tar_tickets:participantes', 'reg': 'reg_base:participantes', 'jor': 'jor_diario:participantes',
                 'msj': 'mje_mensajes:participantes'}.get(alcance)
    if not principal:
        return []
    return [{'nombre': {'jor': 'Roles-Asistencia', 'reg': 'Roles-Registros', 'tar': 'Roles-Tareas', 'msj': 'Roles-Mensajería'}.get(alcance, 'Roles'), 'url': reverse(principal), 'activa': activa == 'principal'},
            {'nombre': 'Permisos', 'url': reverse(f'panel:permisos_{alcance}'), 'activa': activa == 'permisos'}]


def restablecer_permisos(rol, alcance):
    """Devuelve los permisos del cargo en `alcance` a los de su Rol (se borran sus diferencias guardadas)."""
    modulos = _modulos(rol.empresa, alcance)
    claves = [c.clave for c in capacidades.todas().values() if c.modulo in modulos]
    RolPermiso.objects.filter(rol_empresa=rol, capacidad__in=claves).delete()
    capacidades.invalidar_rol(rol.pk)


@requiere_capacidad('cuentas.roles.manage')
@transaction.atomic
def permisos(request, alcance):
    empresa = getattr(request, 'empresa', None)
    if empresa is None:
        raise Http404
    modulos = _modulos(empresa, alcance)
    caps = sorted((c for c in capacidades.todas().values() if c.modulo in modulos), key=lambda c: (c.modulo, c.clave))
    roles = list(empresa.roles.filter(activo=True).order_by('orden', 'nombre'))
    ambito = ambito_de(alcance)
    validos = {v for v, _ in opciones_rol(ambito)}
    if request.method == 'POST':
        marcadas = set(request.POST.getlist('cap'))          # «<id del cargo>:<capacidad>»
        claves = [c.clave for c in caps]
        cambiados = []
        for r in roles:                                      # Rol del cargo en este ámbito: <select name="rol_<id>">
            nuevo = request.POST.get(f'rol_{r.pk}')
            if nuevo in validos and nuevo != rol_cargo(r, ambito):
                definir_rol_cargo(r, ambito, nuevo)
                cambiados.append(r)
        RolPermiso.objects.filter(rol_empresa__in=roles, capacidad__in=claves).delete()
        # A quien cambió de Rol se le restablecen los permisos de este módulo a los del nuevo Rol (sus casillas eran del anterior).
        RolPermiso.objects.bulk_create([
            RolPermiso(rol_empresa=r, capacidad=c.clave, habilitado=(f'{r.pk}:{c.clave}' in marcadas))
            for r in roles if r not in cambiados for c in caps
            if (f'{r.pk}:{c.clave}' in marcadas) != (rol_cargo(r, ambito) in {str(x) for x in c.roles_default})])
        if request.user.is_superuser:                        # el Administrador de sistema: solo el superusuario lo modifica
            marcadas_admin = set(request.POST.getlist('adm'))
            AdminPermiso.objects.filter(empresa=empresa, capacidad__in=claves).delete()
            AdminPermiso.objects.bulk_create([
                AdminPermiso(empresa=empresa, capacidad=c.clave, habilitado=c.clave in marcadas_admin)
                for c in caps if (c.clave in marcadas_admin) != c.de_admin])
        if alcance == 'msj' and request.POST.get('con_grupos'):  # qué cargos tienen canal de grupo en el chat
            con_grupo = set(request.POST.getlist('grupo'))
            for r in roles:
                if r.grupo_chat != (str(r.pk) in con_grupo):
                    r.grupo_chat = str(r.pk) in con_grupo
                    r.save(update_fields=['grupo_chat'])
        for r in roles:
            capacidades.invalidar_rol(r.pk)
        if cambiados:
            texto = ('Permisos guardados. Cambió el Rol de ' + ', '.join(f'«{r.nombre}»' for r in cambiados)
                     + ': sus permisos de esta pantalla volvieron a los del nuevo Rol.')
        else:
            texto = 'Permisos guardados.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':      # cada cambio se guarda sin recargar la página
            return JsonResponse({'ok': True, 'mensajes': [{'texto': texto, 'tipo': 'success'}]})
        messages.success(request, texto)
        return redirect(request.path)
    efectivas = {r.pk: capacidades._conjunto_rol(r) for r in roles}
    # Una tarjeta por cargo: su Rol en este ámbito y, debajo, sus permisos (interruptores).
    tarjetas = []
    for r in roles:
        rol = rol_cargo(r, ambito)
        permisos = [{'cap': c, 'activa': c.clave in efectivas[r.pk],
                     'por_defecto': rol in {str(x) for x in c.roles_default}} for c in caps]
        tarjetas.append({'cargo': r, 'rol': rol, 'clase': f'badge-rol-{jerarquia_de(rol)}', 'permisos': permisos,
                         'activos': sum(p['activa'] for p in permisos), 'cambiados': sum(p['activa'] != p['por_defecto'] for p in permisos)})
    # Administrador de sistema (rosa) y Superusuario (ámbar): los ven solo ellos; solo el superusuario modifica al Administrador.
    admin = superusuario = None
    if request.user.is_superuser or administra(request.user, empresa.pk):
        ajustes = dict(AdminPermiso.objects.filter(empresa=empresa).values_list('capacidad', 'habilitado'))
        permisos_admin = [{'cap': c, 'activa': ajustes.get(c.clave, c.de_admin),
                           'por_defecto': c.de_admin} for c in caps]
        admin = {'permisos': permisos_admin, 'activos': sum(p['activa'] for p in permisos_admin),
                 'cambiados': sum(p['activa'] != p['por_defecto'] for p in permisos_admin), 'editable': request.user.is_superuser}
    if request.user.is_superuser:
        superusuario = {'permisos': [{'cap': c} for c in caps], 'activos': len(caps)}
    titulo = MODULOS_PROPIOS.get(alcance)
    return render(request, 'panel/permisos.html', {
        'alcance': alcance, 'roles': roles, 'tarjetas': tarjetas, 'admin': admin, 'superusuario': superusuario, 'varios_modulos': len(modulos) > 1,
        'opciones_rol': opciones_rol(ambito),
        'titulo': f'Permisos de {titulo}' if titulo else 'Permisos generales',
        'pestanas': pestanas_permisos(request, alcance, 'permisos')})

