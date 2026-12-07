"""Menú por aplicaciones.

Cada módulo (Reportes, Tareas, Asistencia) se presenta como una APLICACIÓN con su icono,
su color y su propia barra lateral. La cabecera trae un selector de aplicaciones y la barra
lateral muestra solo las entradas de la aplicación activa. «Inicio» es el menú principal de la
empresa: reúne toda su información (proyectos, usuarios, contratistas, roles y marca, según los
permisos). «Plataforma» (superusuario) queda fuera de las empresas: se entra por el menú de usuario
y solo aparece en el selector mientras se está en ella.

La aplicación activa se deduce del primer segmento de la ruta (sin el prefijo de empresa):
/reportes/…, /tareas/…, /jornadas/…, /panel/…; cualquier otra (incluida /config/…) → «Inicio».

Cada módulo registra sus entradas (normalmente en `AppConfig.ready()`):

    registrar_item('tar', 'Tablero', 'tar_tickets:tablero', 'kanban', capacidad='tar.tickets.view_all')

Una aplicación de módulo está «disponible» si tiene al menos una entrada visible para el
usuario; si la empresa tiene el módulo pero aún no hay entradas, se muestra «Próximamente».
"""
from django.urls import NoReverseMatch, reverse

from cuentas import capacidades
from cuentas.roles import ROLES_FUERA, RolBase
from cuentas.capacidades import administra, fuera_del_modulo, solo_coordinador, tiene_capacidad

# El color de cada módulo (pastel fijo) vive en theme/static_src/src/styles.css: `.mod-chip` + `.mod-<código>`.
# El orden de este diccionario es el del selector de aplicaciones y el del lanzador de Inicio.
MODULOS = {
    'jor': dict(nombre='Asistencia', icono='clock', segmento='jornadas',   # la ruta /jornadas/ y el código `jor` no cambian
                descripcion='Control de asistencia: inicio y cierre de jornada, reportes diarios, ausencias y estadísticas del equipo.',
                clases='mod-chip mod-jor'),
    'reg': dict(nombre='Reportes', icono='clipboard', segmento='reportes',   # el código `reg` no cambia
                descripcion='Inspecciones y visitas de campo con fotos, mapas y reportes en PDF.',
                clases='mod-chip mod-reg'),
    'tar': dict(nombre='Tareas', icono='check-square', segmento='tareas',
                descripcion='Tablero de tickets con responsables, aprobación y seguimiento en tiempo real.',
                clases='mod-chip mod-tar'),
    'msj': dict(nombre='Mensajería', icono='chat', segmento='mensajes',
                descripcion='Chat del equipo: canal general, un canal por proyecto y mensajes directos, en tiempo real.',
                clases='mod-chip mod-msj',
                # No tiene páginas ni entradas de barra lateral: abre una ventana flotante sobre la pantalla actual.
                flotante=True, capacidad='msj.usar', accion='mensajeria', url_name='mje_mensajes:bandeja'),
    'apu': dict(nombre='APU IA', icono='calculator', segmento='apu', resalte='IA',
                descripcion='Análisis de Precios Unitarios con IA: costo de cada partida con materiales, mano de obra, equipos y rendimientos, calculado con inteligencia artificial.',
                clases='mod-chip mod-apu'),
    # Privado: solo superusuario, administradores y quien tenga el acceso activado (eva_evaluaciones/acceso.py).
    'eva': dict(nombre='Evaluaciones', icono='user-check', segmento='evaluaciones',
                descripcion='Evaluación de desempeño del personal por el cliente: enlace personal por correo, estadísticas de cada persona e informe en PDF.',
                clases='mod-chip mod-eva'),
}
# Módulos disponibles pero aún en pruebas: el lanzador y el selector los marcan con «Beta».
MODULOS_BETA = {'apu'}
SISTEMA = {
    'inicio': dict(nombre='Inicio', icono='home', clases='bg-base-300 text-base-content'),
    'plataforma': dict(nombre='Plataforma', icono='building', clases='bg-base-300 text-base-content'),
}
SEGMENTOS = {m['segmento']: codigo for codigo, m in MODULOS.items()}

def _apu_cerrado(user, empresa):
    # APU solo para superusuario y administradores (ver settings.APU_SOLO_ADMIN); el resto ve «Próximamente».
    from apu_catalogo.acceso import apu_cerrado_para
    return apu_cerrado_para(user, empresa)


_ITEMS = []  # dicts: modulo, nombre, url_name, icono, capacidad, orden


def registrar_item(modulo, nombre, url_name, icono, capacidad=None, orden=100, exacto=False,
                   solo_superusuario=False, por_tipo=False, seccion=None, activo_en=(), condicion=None,
                   solo_admin=False):
    """`exacto=True`: la entrada solo se marca activa en su URL exacta (p. ej. el tablero, que es
    prefijo de las demás rutas del módulo). `solo_superusuario=True`: la entrada es de administración de la
    plataforma; se separa con una línea del resto del menú y solo la ve el superusuario. `por_tipo=True`: la
    entrada se desdobla en una por cada tipo de proyecto de la empresa («TX/TSS Poste», «TX/TSS Torre»…), que
    abre la lista con `?tipo=<id>`; si la empresa no definió tipos, queda la entrada única.
    `capacidad` puede ser una tupla: basta con tener cualquiera. `seccion`: encabezado bajo el que se agrupa
    la entrada en la barra lateral (las entradas sin sección van primero, sin encabezado; el orden lo da `orden`).
    `activo_en`: url_names adicionales cuyas rutas también marcan activa esta entrada (p. ej. las pestañas).
    `condicion`: `fn(request) -> bool`; la entrada solo se muestra si devuelve True (p. ej. que la empresa tenga
    activo un tipo de registro). `solo_admin=True`: solo la ven el superusuario y los administradores de sistema de la
    empresa (contorno rosa)."""
    _ITEMS.append(dict(modulo=modulo, nombre=nombre, url_name=url_name, icono=icono, capacidad=capacidad,
                       orden=orden, exacto=exacto, solo_superusuario=solo_superusuario, por_tipo=por_tipo,
                       seccion=seccion, activo_en=tuple(activo_en), condicion=condicion, solo_admin=solo_admin))


def _terminos(texto, empresa):
    """Sustituye los términos propios de la empresa en nombres de menú: «{proyectos}» y «{certificado}»."""
    return texto.replace('{proyectos}', empresa.termino_proyecto_plural).replace('{certificado}', empresa.nombre_certificado)


def _url(url_name):
    try:
        return reverse(url_name)
    except NoReverseMatch:
        return None


def _nivel_item(capacidad=None, solo_super=False, solo_admin=False):
    """Quién accede a la entrada, para el contorno de la barra lateral: 'superusuario' (ámbar) · 'administrador'
    (rosa, administradores de sistema) · 'coordinador' (violeta, lo que el Ejecutor no tiene) · '' (accesos comunes,
    sin contorno)."""
    if solo_super:
        return 'superusuario'
    if solo_admin:
        return 'administrador'
    return 'coordinador' if solo_coordinador(capacidad) else ''


def _item(request, nombre, url_name, icono, exacto=False, grupo='general', seccion='', activo_en=(), nivel=''):
    url = _url(url_name)
    if url is None:
        return None
    activo = request.path == url if exacto else request.path.startswith(url)
    activo = activo or any(u and request.path.startswith(u) for u in map(_url, activo_en))
    return {'nombre': nombre, 'url': url, 'icono': icono, 'activo': activo, 'grupo': grupo, 'seccion': seccion or '', 'nivel': nivel}


def app_activa_codigo(request):
    primero = request.path_info.lstrip('/').split('/', 1)[0]
    if primero == 'proyectos':
        return 'inicio'
    if primero in SEGMENTOS:
        return SEGMENTOS[primero]
    return 'plataforma' if primero == 'panel' else 'inicio'


def _permitido(user, capacidad, empresa):
    if capacidad is None:
        return True
    if isinstance(capacidad, (tuple, list)):
        return any(tiene_capacidad(user, c, empresa) for c in capacidad)
    return tiene_capacidad(user, capacidad, empresa)


def _sin_secciones_solas(items):
    """Una sección con una sola entrada no lleva encabezado (se funde con lo anterior): un título para un único enlace
    solo añade ruido, y el mismo menú cambia de forma según el rol. «Administración» (superusuario) se conserva siempre."""
    cuenta = {}
    for i in items:
        if i.get('grupo') != 'superusuario' and i.get('seccion'):
            cuenta[i['seccion']] = cuenta.get(i['seccion'], 0) + 1
    for i in items:
        if i.get('grupo') != 'superusuario' and i.get('seccion') and cuenta[i['seccion']] == 1:
            i['seccion'] = ''
    return items


def _items_modulo(request, codigo):
    user, empresa = request.user, request.empresa
    visibles = [i for i in _ITEMS if i['modulo'] == codigo
                and (not i.get('solo_superusuario') or user.is_superuser)
                and (not i.get('solo_admin') or user.is_superuser or administra(user, empresa.pk))
                and (i.get('condicion') is None or i['condicion'](request))
                and _permitido(user, i['capacidad'], empresa)]
    # Primero las entradas generales y al final las de superusuario (el menú las separa con una línea).
    visibles.sort(key=lambda i: (bool(i.get('solo_superusuario')), i['orden']))
    salida = []
    for i in visibles:
        tipos = list(empresa.tipos_proyecto.all()) if i.get('por_tipo') else []
        if not tipos:
            item = _item(request, _terminos(i['nombre'], empresa), i['url_name'], i['icono'], exacto=i.get('exacto', False),
                         grupo='superusuario' if i.get('solo_superusuario') else 'general',
                         seccion=_terminos(i.get('seccion') or '', empresa),
                         activo_en=i.get('activo_en', ()),
                         nivel=_nivel_item(i['capacidad'], i.get('solo_superusuario'), i.get('solo_admin')))
            if item:
                item['capacidad'] = i['capacidad']
                salida.append(item)
            continue
        base = _url(i['url_name'])
        if base is None:
            continue
        elegido = request.GET.get('tipo', '')
        for t in tipos:
            salida.append({'nombre': f"{i['nombre']} {t.nombre}", 'url': f'{base}?tipo={t.pk}', 'icono': i['icono'],
                           'activo': request.path.startswith(base) and elegido == str(t.pk), 'grupo': 'general',
                           'seccion': i.get('seccion') or '', 'nivel': _nivel_item(i['capacidad'], i.get('solo_superusuario'), i.get('solo_admin'))})
    return _sin_secciones_solas(salida)


def _items_config(request):
    """Entradas de configuración de la empresa, agrupadas en secciones del menú lateral."""
    user, empresa = request.user, request.empresa
    candidatos = []
    cap = lambda c: _nivel_item(c)   # noqa: E731 — nivel por capacidad (coordinador si el Ejecutor no la tiene)
    # Sedes es estructura de la organización: va con las pantallas de trabajo (sin título), antes de las secciones.
    if tiene_capacidad(user, 'empresas.sedes.view', empresa):
        candidatos.append(('Sedes', 'panel:sedes', 'map-pin', False, 'general', '', (), cap('empresas.sedes.view')))
    if tiene_capacidad(user, 'cuentas.usuarios.manage', empresa):
        n = cap('cuentas.usuarios.manage')
        candidatos.append(('Usuarios', 'panel:miembros', 'users', False, 'general', 'Personas y accesos', (), n))
    if tiene_capacidad(user, 'cuentas.roles.manage', empresa):
        candidatos.append(('Cargos', 'panel:cargos', 'shield', False, 'general', 'Personas y accesos', (), cap('cuentas.roles.manage')))
        if not (user.is_superuser or administra(user, empresa.pk)):     # sin «Roles», su pestaña Permisos va suelta
            candidatos.append(('Permisos', 'panel:permisos_general', 'lock', False, 'general', 'Personas y accesos', (), cap('cuentas.roles.manage')))
    if user.is_superuser or administra(user, empresa.pk):
        candidatos.append(('Roles-Inicio', 'panel:roles', 'users', False, 'general', 'Personas y accesos', ('panel:permisos_general',), 'administrador'))
    if tiene_capacidad(user, 'cuentas.usuarios.manage', empresa):
        candidatos.append(('Alta por dominio', 'panel:acceso', 'lock', False, 'general', 'Personas y accesos', (), n))
    if tiene_capacidad(user, 'empresas.marca.manage', empresa):
        candidatos.append(('Marca', 'panel:marca', 'palette', False, 'general', 'Empresa', (), cap('empresas.marca.manage')))
    if user.is_superuser:        # servicios externos (claves de Google Maps y n8n, Nextcloud): propios de cada empresa, solo el superusuario
        candidatos.append(('Credenciales', 'panel:credenciales', 'lock', False, 'general', 'Empresa', (), 'superusuario'))
        candidatos.append(('Nextcloud', 'panel:nextcloud', 'cloud', False, 'general', 'Empresa', (), 'superusuario'))
    return [x for x in (_item(request, *c) for c in candidatos) if x]


def _items_plataforma(request):
    # La lista de empresas vive en /panel/, prefijo de todas las demás rutas de plataforma: solo se marca en su URL
    # exacta y en las de crear/editar empresa (/panel/empresas/…).
    empresas = _item(request, 'Empresas', 'panel:empresas', 'building', exacto=True, nivel='superusuario')
    if empresas and request.path.startswith(empresas['url'] + 'empresas/'):
        empresas['activo'] = True
    candidatos = [('Administradores', 'panel:administradores', 'shield'), ('Almacenamiento', 'panel:almacenamiento', 'database'),
                  ('Correo', 'panel:correo', 'mail')]
    return [x for x in [empresas, *(_item(request, *c, nivel='superusuario') for c in candidatos)] if x]


MARCAS = {'coordinador': 'Coordinador', 'ejecutor': 'Ejecutor', 'especialista': 'Especialista', 'observador': 'Observador',
          'admin': 'Administrador', 'super': 'Superusuario'}
PROPIAS_JORNADA = ('Mi jornada', 'Mis reportes', 'Mis ausencias')
ROLES_MARCA = (('coordinador', RolBase.COORDINADOR), ('ejecutor', RolBase.MIEMBRO), ('especialista', RolBase.ESPECIALISTA),
               ('observador', RolBase.OBSERVADOR))
# Entradas de Inicio y configuración (se crean a mano, sin `capacidad`): la que exige cada una.
CAPACIDAD_DE = {'Contratistas': 'empresas.contratistas.view', 'Sedes': 'empresas.sedes.view', 'Usuarios': 'cuentas.usuarios.manage',
                'Cargos': 'cuentas.roles.manage', 'Alta por dominio': 'cuentas.usuarios.manage', 'Marca': 'empresas.marca.manage'}


def _marcar_accesos(empresa, items_por_app):
    """Puntos de color que SOLO ve el superusuario: quién puede abrir cada entrada (los cuatro Roles por sus permisos de
    partida y el administrador de sistema). El ámbar del superusuario va solo en lo exclusivo suyo.
    """
    todas = capacidades.todas()
    base = {c.clave for c in todas.values() if c.de_admin}
    caps_admin = capacidades._ajustar_admin(base, empresa.pk)
    for app, items in items_por_app.items():
        fuera = {str(r) for r in ROLES_FUERA.get(app, {})}
        for i in items:
            claves = i.get('capacidad')
            claves = [c for c in (claves if isinstance(claves, (tuple, list)) else (claves,)) if c in todas]
            if not claves and i['nombre'] in CAPACIDAD_DE:
                claves = [CAPACIDAD_DE[i['nombre']]]
            if i['nivel'] == 'superusuario':
                quienes = []
            elif i['nivel'] == 'administrador' and i['nombre'] in PROPIAS_JORNADA:
                # El superusuario ve la versión «sin jornada»; en la práctica la entrada es de quien ficha.
                quienes = [n for n, rol in ROLES_MARCA if str(rol) in todas['jor.fichar'].roles_default] + ['admin']
            elif i['nivel'] == 'administrador':
                quienes = ['admin']
            else:
                quienes = [nombre for nombre, rol in ROLES_MARCA
                           if not claves or any(str(rol) in todas[c].roles_default for c in claves)]
                if not claves or any(c in caps_admin for c in claves):
                    quienes.append('admin')
            i['marcas'] = [{'clave': q, 'nombre': MARCAS[q]} for q in (quienes or ['super'])
                           if not (q == 'especialista' and str(RolBase.ESPECIALISTA) in fuera)]    # ámbar solo en lo exclusivo del superusuario


def _roles_al_pie(items):
    """La entrada «Roles» va siempre alineada abajo de la barra lateral, en todos los módulos."""
    pie = [i for i in items if i['nombre'].split('-')[0] == 'Roles']
    if not pie:
        return items
    for i in pie:
        i['grupo'], i['seccion'] = 'pie', ''
    return _sin_secciones_solas([i for i in items if i['nombre'].split('-')[0] != 'Roles']) + pie


def construir_menu(request):
    """{'apps': [...], 'app_activa': {...}, 'items': [...]} para el usuario y la empresa del request."""
    user = request.user
    empresa = getattr(request, 'empresa', None)
    activa = app_activa_codigo(request)
    apps, items_por_app = [], {}

    def agregar(codigo, meta, items, url, disponible=True, nivel='todos', accion=''):
        # nivel: quién accede → 'todos' · 'coordinadores' · 'superusuario'; el selector separa los grupos con una línea
        items_por_app[codigo] = items
        apps.append({'nivel': nivel,
            'codigo': codigo, 'nombre': meta['nombre'], 'icono': meta['icono'], 'clases': meta['clases'],
            'url': url, 'disponible': disponible, 'activa': codigo == activa, 'accion': accion,
            'beta': codigo in MODULOS_BETA,
        })

    if empresa is not None:
        inicio = _item(request, 'Inicio', 'home', 'home', exacto=True)
        items_inicio = [inicio] if inicio else []
        if tiene_capacidad(user, 'proyectos.view', empresa):
            proyectos = _item(request, empresa.termino_proyecto_plural, 'proyectos:lista', 'folder', nivel=_nivel_item('proyectos.view'))
            if proyectos:
                items_inicio.append(proyectos)
        if tiene_capacidad(user, 'empresas.contratistas.view', empresa):
            contratistas = _item(request, 'Contratistas', 'panel:contratistas', 'hardhat', nivel=_nivel_item('empresas.contratistas.view'))
            if contratistas:
                items_inicio.append(contratistas)
        items_inicio = _sin_secciones_solas(items_inicio + _items_config(request))
        agregar('inicio', SISTEMA['inicio'], items_inicio, inicio['url'] if inicio else '#')
        for codigo, meta in MODULOS.items():
            if meta.get('flotante'):
                # Sin páginas ni barra lateral: en el selector de aplicaciones abre su ventana flotante en vez de navegar.
                if empresa.tiene_modulo(codigo) and tiene_capacidad(user, meta['capacidad'], empresa):
                    agregar(codigo, meta, [], '#', accion=meta.get('accion', ''))
                continue
            if not empresa.tiene_modulo(codigo) or fuera_del_modulo(user, empresa, codigo):
                continue
            if codigo == 'apu' and _apu_cerrado(user, empresa):
                agregar(codigo, meta, [], '#', disponible=False)  # «Próximamente» para quien no administra
                continue
            items = _items_modulo(request, codigo)
            if not items and any(i['modulo'] == codigo for i in _ITEMS):
                continue  # el módulo tiene entradas pero ninguna para este usuario
            agregar(codigo, meta, items, items[0]['url'] if items else '#', disponible=bool(items))
    if user.is_superuser and (empresa is None or activa == 'plataforma'):
        plataforma = _items_plataforma(request)
        if plataforma:
            agregar('plataforma', SISTEMA['plataforma'], plataforma, plataforma[0]['url'], nivel='superusuario')

    # Puntos y resumen de Roles: superusuario y administradores de sistema de la empresa.
    ver_accesos = empresa is not None and (user.is_superuser or administra(user, empresa.pk))
    if ver_accesos:
        _marcar_accesos(empresa, items_por_app)

    items_por_app = {codigo: _roles_al_pie(items) for codigo, items in items_por_app.items()}

    activa_app = next((a for a in apps if a['activa']), None)
    # Todo lo que la persona puede abrir (módulos y sus entradas), para el buscador Ctrl/⌘ K. No es una lista aparte:
    # sale de las mismas entradas del menú, así que respeta permisos, módulos habilitados y términos de la empresa.
    paleta = []
    for a in apps:
        if a['accion'] or a['url'] in ('#', ''):
            continue
        propios = items_por_app.get(a['codigo'], [])
        if not any(i['url'] == a['url'] for i in propios):   # la entrada del módulo, salvo que ya sea su primera pantalla
            paleta.append({'nombre': a['nombre'], 'url': a['url'], 'icono': a['icono'], 'app': 'Módulos', 'seccion': ''})
        for i in propios:
            paleta.append({'nombre': i['nombre'], 'url': i['url'], 'icono': i['icono'], 'app': a['nombre'], 'seccion': i['seccion']})
    return {
        'apps': apps,
        'app_activa': activa_app,
        'items': items_por_app.get(activa_app['codigo'], []) if activa_app else [],
        'paleta': paleta,
        'ver_accesos': ver_accesos,
    }


def construir_lanzador(request, apps):
    """Todos los módulos SIEMPRE, cada uno con su estado para la empresa y el usuario:
    disponible | proximamente (activo, sin pantallas aún) | sin_acceso | no_habilitado."""
    empresa = getattr(request, 'empresa', None)
    por_codigo = {a['codigo']: a for a in apps}
    tarjetas = []
    for codigo, meta in MODULOS.items():
        app = por_codigo.get(codigo)
        if empresa is None or not empresa.tiene_modulo(codigo):
            estado = 'no_habilitado'
        elif meta.get('flotante'):
            estado = 'disponible' if tiene_capacidad(request.user, meta['capacidad'], empresa) else 'sin_acceso'
        elif app is None:
            estado = 'sin_acceso'
        else:
            estado = 'disponible' if app['disponible'] else 'proximamente'
        tarjetas.append({
            'codigo': codigo, 'nombre': meta['nombre'], 'icono': meta['icono'], 'clases': meta['clases'],
            'descripcion': meta['descripcion'], 'estado': estado,
            # `resalte`: parte final del nombre que la tarjeta destaca (p. ej. «con IA»); `nombre_base` es el resto.
            'beta': codigo in MODULOS_BETA,
            'resalte': meta.get('resalte', ''), 'nombre_base': meta['nombre'].removesuffix(meta.get('resalte', '')).rstrip(),
            # `accion`: la tarjeta no navega, abre la ventana flotante (el href queda como respaldo sin JS).
            'accion': meta.get('accion', '') if estado == 'disponible' else '',
            'url': (_url(meta['url_name']) if meta.get('flotante') else app['url']) if estado == 'disponible' else '',
        })
    return tarjetas


def menu_lateral(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {}
    menu = construir_menu(request)
    return {
        'apps_menu': menu['apps'], 'app_activa': menu['app_activa'], 'menu_lateral': menu['items'],
        'paleta_items': menu['paleta'],
        'ver_accesos': menu['ver_accesos'],
        'lanzador_modulos': construir_lanzador(request, menu['apps']),
    }
