"""Pantalla «Roles» de un módulo (Asistencia, Reportes y Tareas comparten arquitectura): una tarjeta por cargo, la del
Administrador (con el Rol del grupo) y la del Superusuario. Cada app declara sus vistas y URLs (`participantes`,
`participantes_cargo`, `…_cargo_rol`, `…_persona`, `…_persona_rol`, `…_administrador`, `…_administradores`,
`…_administradores_rol`) y llama aquí. La regla vive en `cuentas.participacion`."""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from cuentas import participacion
from cuentas.capacidades import administra, capacidades_de
from cuentas.models import Membresia, RolEmpresa
from cuentas.roles import RolBase, jerarquia_de, opciones_rol, rol_cargo, rol_de_administradores, rol_en

NOMBRES = {'jor': 'Asistencia', 'reg': 'Reportes', 'tar': 'Tareas', 'msj': 'Mensajería'}
URLS = {'jor': 'jor_diario', 'reg': 'reg_base', 'tar': 'tar_tickets', 'msj': 'mje_mensajes'}


def empresa_de(request):
    if not (request.user.is_superuser or administra(request.user, request.empresa.pk)):
        raise PermissionDenied
    return request.empresa


def fin(request, modulo, mensaje):
    """Con AJAX responde JSON (la pantalla refresca sus zonas sin recargar); sin él, vuelve a la lista."""
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'mensajes': [{'texto': mensaje, 'tipo': 'success'}]})
    messages.success(request, mensaje)
    return redirect(f'{URLS[modulo]}:participantes')


def nombre(user):
    return user.get_full_name().strip() or user.email


def _administradores(empresa):
    return list(get_user_model().objects.filter(empresas_administradas=empresa, is_active=True, is_deleted=False)
                .order_by('first_name', 'last_name', 'email'))


def _membresia(request, pk):
    """La membresía sobre la que se actúa; la de un administrador solo la cambia el superusuario."""
    m = get_object_or_404(Membresia.objects.select_related('user', 'rol'), pk=pk, empresa=empresa_de(request))
    if not participacion.puede_cambiar_rol(request.user, m):
        raise PermissionDenied
    return m


def _solo_superusuario(request):
    empresa = empresa_de(request)
    if not request.user.is_superuser:
        raise PermissionDenied
    return empresa


def _rol_valido(request, modulo, vacio=False):
    valor = request.POST.get('rol', '')
    if valor == '' and vacio:
        return ''
    if valor not in {v for v, _ in opciones_rol(modulo)}:
        raise PermissionDenied
    return valor


def pantalla(request, modulo, descripcion, ayuda, asignacion=None, alcance=None):
    """`asignacion` (solo Tareas) agrega la columna «Asigna»; `alcance` (solo Reportes), la columna «Ve todo»."""
    from panel.permisos import pestanas_permisos
    empresa = empresa_de(request)
    miembros = list(Membresia.objects.filter(empresa=empresa, activa=True, user__is_active=True, user__is_deleted=False)
                    .select_related('user', 'rol', 'contratista').prefetch_related('accesos', 'user__empresas_administradas')
                    .order_by('user__first_name', 'user__last_name', 'user__email'))
    for m in miembros:
        m.participa = participacion.participa(m, modulo)
        m.asigna = bool(asignacion) and asignacion.puede(capacidades_de(m.user, empresa))
        if alcance:
            m.ve_todo = alcance.puede(capacidades_de(m.user, empresa))
            m.sin_alcance = _sin_alcance(m, modulo)

    def sin_permiso(m):
        if m.user.is_superuser:
            return 'Esta cuenta lo puede todo'
        return '' if participacion.puede_cambiar_rol(request.user, m) else participacion.SOLO_SUPERUSUARIO_ROL_ADMIN

    grupos = []
    for rol in empresa.roles.order_by('orden', 'nombre'):
        # Los administradores de sistema no van en la tarjeta de su cargo: tienen la suya, donde se define su Rol.
        personas = [m for m in miembros if m.rol_id == rol.pk and not m.es_admin_aqui]
        if not rol.activo and not personas:
            continue
        activo = participacion.cargo_participa(rol, modulo)
        asigna = bool(asignacion) and activo and asignacion.cargo_asigna(rol)
        rol_modulo = rol_cargo(rol, modulo)
        coordina = rol_modulo == str(RolBase.COORDINADOR)
        ve_todo = bool(alcance) and activo and coordina and alcance.cargo_ve_todo(rol)
        for m in personas:
            m.rol = rol
            m.es_excepcion = m.participa != activo
            m.asigna_excepcion = (bool(asignacion) and m.participa and not m.user.is_superuser
                                  and m.asigna != asignacion.cargo_asigna(rol))
            m.rol_propio = (m.roles_modulo or {}).get(modulo, '')   # vacío = sigue a su cargo
            m.sin_rol = sin_permiso(m)
        grupos.append({'rol': rol, 'participa': activo, 'asigna': asigna, 'personas': personas,
                       'rol_modulo': rol_modulo, 'coordina': coordina, 've_todo': ve_todo})
    administradores = _administradores(empresa)
    por_usuario = {m.user_id: m for m in miembros}
    for u in administradores:
        u.m = por_usuario.get(u.pk)
        u.participa = bool(u.m and u.m.participa)
        u.asigna = bool(u.m and u.m.asigna)
        if u.m:   # participando, su Rol se elige desde esta tarjeta: el del grupo o uno propio
            u.rol_propio = (u.m.roles_modulo or {}).get(modulo, '')
            u.sin_rol = sin_permiso(u.m)
    participantes = [u for u in administradores if u.participa]
    rol_grupo = rol_de_administradores(empresa.pk, modulo)
    superusuarios = list(get_user_model().objects.filter(is_superuser=True, is_active=True, is_deleted=False)
                         .order_by('first_name', 'last_name', 'email')) if request.user.is_superuser else []
    base = f'{URLS[modulo]}:participantes'
    urls = {k: f'{base}_{k}' for k in ('cargo', 'cargo_rol', 'persona', 'persona_rol', 'administrador', 'administradores',
                                       'administradores_rol')}
    if asignacion:
        urls.update({k: f'{base}_{k}' for k in ('cargo_asigna', 'persona_asigna', 'administradores_asigna')})
    if alcance:
        urls.update({k: f'{base}_{k}' for k in ('cargo_alcance', 'persona_alcance')})
    return render(request, 'panel/roles_modulo.html', {
        'modulo': modulo, 'modulo_nombre': NOMBRES[modulo], 'titulo': f'Roles en {NOMBRES[modulo]}' if modulo == 'tar' else f'Roles-{NOMBRES[modulo]}',
        'descripcion': descripcion, 'ayuda': ayuda, 'urls': urls, 'con_asigna': bool(asignacion),
        'con_alcance': bool(alcance),
        'pestanas': pestanas_permisos(request, modulo, 'principal'), 'grupos': grupos, 'opciones_rol': opciones_rol(modulo),
        'total': len(miembros), 'dentro': sum(m.participa for m in miembros),
        'administradores': administradores, 'superusuarios': superusuarios,
        'rol_grupo': rol_grupo, 'rol_grupo_clase': f'badge-rol-{jerarquia_de(rol_grupo)}',
        'alguno_participa': bool(participantes), 'todos_participan': bool(administradores) and len(participantes) == len(administradores),
        'todos_asignan': bool(participantes) and all(u.asigna for u in participantes),
        'rol_grupo_bloqueado': '' if request.user.is_superuser else participacion.SOLO_SUPERUSUARIO_ROL_ADMIN,
    })


def _sin_alcance(m, modulo):
    """Por qué no se puede elegir «Ve todo» para la persona (vacío = se puede)."""
    if m.user.is_superuser:
        return 'Esta cuenta lo ve todo'
    if not m.participa:
        return f'No participa en {NOMBRES[modulo]}'
    if rol_en(m, modulo) != str(RolBase.COORDINADOR):
        return 'Solo para el Rol Coordinador'
    if m.contratista_id:
        return 'Ve los reportes de su contratista'
    return ''


def cargo(request, modulo, pk):
    rol = get_object_or_404(RolEmpresa, pk=pk, empresa=empresa_de(request))
    habilitar = request.POST.get('participa') == '1'
    participacion.definir_cargo(rol, modulo, habilitar)
    estado = 'ahora participa' if habilitar else 'ya no participa'
    return fin(request, modulo, f'El cargo «{rol.nombre}» {estado} en {NOMBRES[modulo]}.')


def persona(request, modulo, pk):
    m = _membresia(request, pk)
    habilitar = request.POST.get('participa') == '1'
    participacion.definir_persona(m, modulo, habilitar)
    return fin(request, modulo, f'{nombre(m.user)} {"ahora participa" if habilitar else "ya no participa"} en {NOMBRES[modulo]}.')


def cargo_rol(request, modulo, pk):
    rol = get_object_or_404(RolEmpresa, pk=pk, empresa=empresa_de(request))
    valor = _rol_valido(request, modulo)
    participacion.definir_rol_cargo(rol, modulo, valor)
    return fin(request, modulo, f'El cargo «{rol.nombre}» ahora es {RolBase(valor).label} en {NOMBRES[modulo]}.')


def persona_rol(request, modulo, pk):
    m = _membresia(request, pk)
    valor = _rol_valido(request, modulo, vacio=True)
    participacion.definir_rol_persona(m, modulo, valor)
    if valor:
        return fin(request, modulo, f'{nombre(m.user)} ahora es {RolBase(valor).label} en {NOMBRES[modulo]}.')
    de = 'del grupo' if m.es_admin_aqui else 'de su cargo'
    return fin(request, modulo, f'{nombre(m.user)} vuelve a tener en {NOMBRES[modulo]} el Rol {de}.')


def cargo_alcance(request, modulo, pk, alcance):
    rol = get_object_or_404(RolEmpresa, pk=pk, empresa=empresa_de(request))
    if rol_cargo(rol, modulo) != str(RolBase.COORDINADOR):
        raise PermissionDenied
    habilitar = request.POST.get('ve_todo') == '1'
    alcance.definir_cargo(rol, habilitar)
    estado = 've todos los proyectos' if habilitar else 've solo sus proyectos'
    return fin(request, modulo, f'El cargo «{rol.nombre}» ahora {estado} en {NOMBRES[modulo]}.')


def persona_alcance(request, modulo, pk, alcance):
    m = _membresia(request, pk)
    m.participa = participacion.participa(m, modulo)
    if _sin_alcance(m, modulo):
        raise PermissionDenied
    habilitar = request.POST.get('ve_todo') == '1'
    alcance.definir_persona(m, habilitar)
    estado = 've todos los proyectos' if habilitar else 've solo sus proyectos'
    return fin(request, modulo, f'{nombre(m.user)} ahora {estado} en {NOMBRES[modulo]}.')


def administrador(request, modulo, pk):
    """Que un administrador de sistema participe en el módulo (solo el superusuario). Sin cargo, al incluirlo se le crea la
    membresía interna donde se guarda su Rol (con el Rol del grupo)."""
    empresa = _solo_superusuario(request)
    usuario = get_object_or_404(get_user_model(), pk=pk, empresas_administradas=empresa)
    habilitar = request.POST.get('participa') == '1'
    m = Membresia.objects.filter(user=usuario, empresa=empresa, activa=True).select_related('rol').first()
    if m is None:
        if not habilitar:
            return fin(request, modulo, f'{nombre(usuario)} no participa en {NOMBRES[modulo]}.')
        m = participacion.membresia_de_administrador(empresa, usuario)
    participacion.definir_persona(m, modulo, habilitar)
    estado = 'ahora participa' if habilitar else 'ya no participa'
    return fin(request, modulo, f'{nombre(usuario)} {estado} en {NOMBRES[modulo]}.')


def administradores(request, modulo):
    """Interruptor del grupo «Administrador»: incluye o quita a TODOS los administradores de sistema (solo el superusuario)."""
    empresa = _solo_superusuario(request)
    habilitar = request.POST.get('participa') == '1'
    usuarios = _administradores(empresa)
    existentes = {m.user_id: m for m in Membresia.objects.filter(empresa=empresa, activa=True, user__in=usuarios)}
    for u in usuarios:
        m = existentes.get(u.pk)
        if m is None and habilitar:
            m = participacion.membresia_de_administrador(empresa, u)
        if m is not None:
            participacion.definir_persona(m, modulo, habilitar)
    estado = 'ahora participan' if habilitar else 'ya no participan'
    return fin(request, modulo, f'Los administradores {estado} en {NOMBRES[modulo]}.')


def administradores_rol(request, modulo):
    empresa = _solo_superusuario(request)
    valor = _rol_valido(request, modulo)
    participacion.definir_rol_administradores(empresa, modulo, valor)
    return fin(request, modulo, f'Los administradores ahora son {RolBase(valor).label} en {NOMBRES[modulo]}.')


def administradores_asigna(request, asignacion):
    """«Asigna» para todos los administradores que participan en Tareas (solo el superusuario)."""
    empresa = _solo_superusuario(request)
    habilitar = request.POST.get('asigna') == '1'
    ids = [u.pk for u in _administradores(empresa) if not u.is_superuser]
    for m in Membresia.objects.filter(empresa=empresa, activa=True, user_id__in=ids).select_related('user', 'rol'):
        if participacion.participa(m, 'tar'):
            asignacion.definir_persona(m, habilitar)
    estado = 'ahora pueden' if habilitar else 'ya no pueden'
    return fin(request, 'tar', f'Los administradores {estado} asignar tickets.')
