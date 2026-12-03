"""Reglas del chat. Es la ÚNICA puerta de escritura: las vistas y otros módulos pasan por aquí.

Visibilidad: General → toda la empresa · Proyecto → las personas asignadas + quien tenga `mensajes.ver_todos_proyectos`
(coordinadores) · Directo → solo las dos personas.
No leídos: cada persona guarda hasta qué mensaje leyó (`Participacion.ultimo_leido`). Una conversación que
nunca abrió cuenta como leída hasta que llega algo nuevo (`enviar` crea la participación justo antes del mensaje).
"""
import hashlib
import re
import unicodedata

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, F, Max, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone

from cuentas.capacidades import administra, membresia_activa, tiene_capacidad, usuarios_con_capacidad
from cuentas.models import User
from notificaciones.services import notificar
from cuentas.models import Membresia
from cuentas.participacion import participa
from proyectos.models import AsignacionProyecto, Proyecto

from . import realtime
from .models import AdjuntoMensaje, Conversacion, Mensaje, Participacion

MAX_TEXTO = 4000
MAX_ADJUNTOS = 5
POR_PAGINA = 40
VER_TODOS = 'msj.ver_todos_proyectos'
_MENCION = re.compile(r'(?<![\w/.])@([\w.\-]+)')


class ErrorMensaje(Exception):
    """Mensaje que no se puede enviar (vacío, muy largo, adjunto inválido…); el texto es apto para el usuario."""


# ── Menciones ────────────────────────────────────────────────────────────────────────────────────

CON_HILOS = (Conversacion.Tipo.DIRECTO, Conversacion.Tipo.GRUPO)     # admiten un hilo por proyecto

def handle(user):
    """Nombre con el que se menciona a alguien: la parte local de su correo, sin caracteres raros (ana@x.cl → ana)."""
    return re.sub(r'[^\w.\-]', '', (user.email or '').split('@')[0]).lower()


def handles_en(texto):
    """Conjunto de @nombres escritos en el texto (en minúsculas, sin el punto final de una frase)."""
    return {h.rstrip('.-').lower() for h in _MENCION.findall(texto or '') if h.rstrip('.-')}


# ── Quién ve qué ─────────────────────────────────────────────────────────────────────────────────

def _usuarios_activos(empresa):
    """Miembros de la empresa que participan en Mensajería (ver Roles-Mensajería)."""
    miembros = Membresia.objects.filter(empresa=empresa, activa=True).select_related('rol').prefetch_related('accesos')
    return User.objects.filter(is_active=True, pk__in=[m.user_id for m in miembros if participa(m, 'msj')])


def participantes(conv):
    """Usuarios que pueden leer la conversación (a ellos se les avisa y cuentan sus no leídos)."""
    if conv.tipo == Conversacion.Tipo.DIRECTO:
        return list(User.objects.filter(pk__in=[conv.directo_a_id, conv.directo_b_id], is_active=True))
    if conv.tipo == Conversacion.Tipo.GENERAL:
        return list(_usuarios_activos(conv.empresa))
    if conv.tipo == Conversacion.Tipo.GRUPO:     # las personas del cargo y quienes ven todos los grupos
        if not _grupo_activo(conv):
            return []
        activos = _usuarios_activos(conv.empresa)
        return list({u.pk: u for u in activos.filter(
            Q(membresias__empresa=conv.empresa, membresias__rol_id=conv.cargo_id)
            | Q(empresas_administradas=conv.empresa) | Q(is_superuser=True))}.values())
    asignados = AsignacionProyecto.objects.vigentes().filter(proyecto_id=conv.proyecto_id, membresia__activa=True)
    mencionados = Mensaje.objects.filter(conversacion=conv, menciones__isnull=False).values('menciones')
    todos = {u.pk: u for u in _usuarios_activos(conv.empresa).filter(
        Q(pk__in=asignados.values('membresia__user_id')) | Q(pk__in=mencionados))}
    for u in usuarios_con_capacidad(conv.empresa, VER_TODOS):
        todos.setdefault(u.pk, u)
    return list(todos.values())


def _grupo_activo(conv):
    return conv.cargo_id is not None and conv.cargo.activo and conv.cargo.grupo_chat


def _ve_todos_los_grupos(user, empresa_id):
    return user.is_superuser or administra(user, empresa_id)


def _cargos_visibles(user, empresa):
    """Cargos cuyo canal ve `user`: el suyo; superusuario y administradores, todos. Solo cargos con alguien que participe."""
    con_gente = {}
    for pk in Membresia.objects.filter(empresa=empresa, user__in=_usuarios_activos(empresa)).values_list('rol_id', flat=True):
        con_gente[pk] = con_gente.get(pk, 0) + 1
    cargos = empresa.roles.filter(activo=True, grupo_chat=True, pk__in=con_gente).order_by('orden', 'nombre')
    if not _ve_todos_los_grupos(user, empresa.pk):
        mia = membresia_activa(user, empresa.pk)
        cargos = cargos.filter(pk=mia.rol_id if mia else 0)
    return [(c, con_gente[c.pk]) for c in cargos]


def grupos(user, empresa):
    """Canales de grupo visibles (se crean al primer uso), cada uno con `.cargo` y `.integrantes`."""
    cargos = _cargos_visibles(user, empresa)
    ids = [c.pk for c, _ in cargos]
    existentes = {c.cargo_id: c for c in Conversacion.objects.filter(empresa=empresa, tipo=Conversacion.Tipo.GRUPO, cargo_id__in=ids,
                                                               proyecto__isnull=True)}
    faltan = [Conversacion(empresa=empresa, tipo=Conversacion.Tipo.GRUPO, cargo=c) for c, _ in cargos if c.pk not in existentes]
    if faltan:
        Conversacion.objects.bulk_create(faltan, ignore_conflicts=True)
        existentes = {c.cargo_id: c for c in Conversacion.objects.filter(
            empresa=empresa, tipo=Conversacion.Tipo.GRUPO, cargo_id__in=ids, proyecto__isnull=True)}
    salida = []
    for cargo, n in cargos:
        conv = existentes[cargo.pk]
        conv.cargo, conv.integrantes = cargo, n
        salida.append(conv)
    return salida


def buscar_grupos(user, empresa, q):
    """Canales de grupo cuyo cargo coincide con lo escrito (admite plural: «supervisores» → Supervisor)."""
    palabras = [p.lstrip('@') for p in _sin_tildes(q).split()]
    if not any(palabras):
        return []
    def esta(palabra, nombre):
        return any(v in nombre for v in (palabra, palabra.removesuffix('s'), palabra.removesuffix('es')) if v)
    return [c for c in grupos(user, empresa) if all(esta(p, _sin_tildes(c.cargo.nombre)) for p in palabras)]


def mencionables(conv):
    """A quién se puede dirigir con @: en un canal de proyecto, a cualquiera que participe en Mensajería (al mencionarlo
    pasa a poder leer el canal); en General y en un directo, a quienes ya la leen."""
    if conv.tipo == Conversacion.Tipo.PROYECTO:
        return list(_usuarios_activos(conv.empresa))
    return participantes(conv)


def _mencionado(user, empresa):
    """Ids (subconsulta) de las conversaciones de la empresa donde alguien mencionó a `user`."""
    return Mensaje.objects.filter(menciones=user, conversacion__empresa=empresa).values('conversacion_id')


def _en_equipo(user, proyecto_id):
    return AsignacionProyecto.objects.vigentes().de_usuario(user).filter(proyecto_id=proyecto_id).exists()


def puede_ver(user, conv):
    """¿Puede `user` leer y escribir en `conv`? (la empresa del request ya se validó al buscarla)."""
    if conv.tipo in CON_HILOS and conv.proyecto_id and conv.proyecto.is_deleted:
        return False
    if conv.tipo == Conversacion.Tipo.DIRECTO:
        return user.pk in (conv.directo_a_id, conv.directo_b_id)
    if not user.is_superuser and membresia_activa(user, conv.empresa_id) is None:
        return False
    if conv.tipo == Conversacion.Tipo.GENERAL:
        return True
    if conv.tipo == Conversacion.Tipo.GRUPO:
        if not _grupo_activo(conv):
            return False
        if _ve_todos_los_grupos(user, conv.empresa_id):
            return True
        mia = membresia_activa(user, conv.empresa_id)
        return mia is not None and mia.rol_id == conv.cargo_id
    if conv.proyecto.is_deleted:
        return False
    return (tiene_capacidad(user, VER_TODOS, conv.empresa) or _en_equipo(user, conv.proyecto_id)
            or conv.mensajes.filter(menciones=user).exists())


def puede_ver_proyecto(user, empresa, proyecto):
    """¿Puede `user` abrir el canal de este proyecto? (sin crearlo; para decidir si se ofrece el botón)"""
    return (tiene_capacidad(user, VER_TODOS, empresa) or _en_equipo(user, proyecto.pk)
            or Conversacion.objects.filter(proyecto=proyecto, tipo=Conversacion.Tipo.PROYECTO,
                                           pk__in=_mencionado(user, empresa)).exists())


def _filtro_visibles(user, empresa, prefijo=''):
    """Q sobre Conversacion (o sobre Mensaje con prefijo `conversacion__`) con lo que `user` puede ver."""
    q = Q(**{f'{prefijo}tipo': 'general'}) | (
        Q(**{f'{prefijo}tipo': 'directo'}) & (Q(**{f'{prefijo}directo_a': user}) | Q(**{f'{prefijo}directo_b': user})))
    proyectos = Q(**{f'{prefijo}tipo': 'proyecto', f'{prefijo}proyecto__is_deleted': False})
    if not tiene_capacidad(user, VER_TODOS, empresa):
        mios = AsignacionProyecto.objects.vigentes().de_usuario(user).values('proyecto_id')
        mencionado = Q(**{f'{prefijo}pk__in': _mencionado(user, empresa)})
        proyectos &= Q(**{f'{prefijo}proyecto__in': mios}) | mencionado
    mios = Q(**{f'{prefijo}tipo': 'grupo', f'{prefijo}cargo__activo': True, f'{prefijo}cargo__grupo_chat': True})
    if not _ve_todos_los_grupos(user, empresa.pk):
        mia = membresia_activa(user, empresa.pk)
        mios &= Q(**{f'{prefijo}cargo_id': mia.rol_id if mia else 0})
    vivo = Q(**{f'{prefijo}proyecto__isnull': True}) | Q(**{f'{prefijo}proyecto__is_deleted': False})
    general_, personales = Q(**{f'{prefijo}tipo': 'general'}), q & ~Q(**{f'{prefijo}tipo': 'general'})
    return general_ | proyectos | ((personales | mios) & vivo)


# ── Conversaciones ───────────────────────────────────────────────────────────────────────────────

def general(empresa):
    return Conversacion.objects.get_or_create(empresa=empresa, tipo=Conversacion.Tipo.GENERAL)[0]


def de_proyecto(proyecto):
    return Conversacion.objects.get_or_create(
        proyecto=proyecto, tipo=Conversacion.Tipo.PROYECTO, defaults={'empresa_id': proyecto.empresa_id})[0]


def directo(empresa, user, otro, proyecto=None):
    """El directo entre dos personas de la empresa, o su hilo de un proyecto (se crea la primera vez)."""
    if user.pk == otro.pk:
        raise ErrorMensaje('No puedes escribirte a ti mismo.')
    a, b = sorted((user, otro), key=lambda u: u.pk)
    return Conversacion.objects.get_or_create(
        empresa=empresa, tipo=Conversacion.Tipo.DIRECTO, directo_a=a, directo_b=b, proyecto=proyecto)[0]


# ── Hilos por proyecto (directos y grupos) ───────────────────────────────────────────────────────

def _hermanos(conv):
    """Todos los hilos de la misma persona o del mismo grupo que `conv`."""
    qs = Conversacion.objects.filter(empresa_id=conv.empresa_id, tipo=conv.tipo)
    if conv.tipo == Conversacion.Tipo.GRUPO:
        return qs.filter(cargo_id=conv.cargo_id)
    return qs.filter(directo_a_id=conv.directo_a_id, directo_b_id=conv.directo_b_id)


def _proyectos_para_hilo(user, empresa):
    """Proyectos con los que `user` puede abrir un hilo: los mismos cuyo canal puede ver."""
    qs = Proyecto.objects.de_empresa(empresa).activos().order_by('nombre')
    if not tiene_capacidad(user, VER_TODOS, empresa):
        qs = qs.filter(pk__in=AsignacionProyecto.objects.vigentes().de_usuario(user).values('proyecto_id'))
    return list(qs)


def hilos(user, conv):
    """Opciones del selector de hilo de un directo o un grupo: {'con_mensajes': [...], 'otros': [...], 'general': {...}},
    cada una {id (proyecto, 0 = General), nombre, no_leidos, actual}. Vacío si no hay ningún proyecto que elegir."""
    if conv.tipo not in CON_HILOS:
        return None
    existentes = list(_hermanos(conv).select_related('proyecto'))
    nl = _contar_no_leidos(user, conv.empresa, solo=[c.pk for c in existentes])
    con = set(Mensaje.objects.filter(conversacion__in=existentes).values_list('conversacion_id', flat=True))
    def opcion(pid, nombre, c=None):
        return {'id': pid, 'nombre': nombre, 'no_leidos': nl.get(c.pk, 0) if c else 0, 'actual': pid == (conv.proyecto_id or 0)}
    base = next((c for c in existentes if not c.proyecto_id), None)
    usados = {c.proyecto_id: c for c in existentes
              if c.proyecto_id and not c.proyecto.is_deleted and (c.pk in con or c.pk == conv.pk)}
    con_mensajes = sorted((opcion(pid, c.proyecto.nombre, c) for pid, c in usados.items()), key=lambda o: o['nombre'].lower())
    otros = [opcion(p.pk, p.nombre) for p in _proyectos_para_hilo(user, conv.empresa) if p.pk not in usados]
    if not con_mensajes and not otros:
        return None
    return {'general': opcion(0, 'General', base), 'con_mensajes': con_mensajes, 'otros': otros}


def hilo(user, conv, proyecto_id):
    """El hilo de `proyecto_id` (0 = General) de la misma persona o grupo que `conv`; lo crea la primera vez."""
    if conv.tipo not in CON_HILOS:
        raise ErrorMensaje('Esta conversación no tiene hilos por proyecto.')
    existente = _hermanos(conv).filter(proyecto_id=proyecto_id or None).select_related('proyecto').first()
    if existente and (not existente.proyecto_id or not existente.proyecto.is_deleted):
        if not proyecto_id or existente.mensajes.exists():
            return existente
    proyecto = None
    if proyecto_id:
        proyecto = next((p for p in _proyectos_para_hilo(user, conv.empresa) if p.pk == proyecto_id), None)
        if proyecto is None:
            raise ErrorMensaje('No tienes acceso a ese proyecto.')
    datos = {'empresa_id': conv.empresa_id, 'tipo': conv.tipo, 'proyecto': proyecto}
    if conv.tipo == Conversacion.Tipo.GRUPO:
        datos['cargo_id'] = conv.cargo_id
    else:
        datos.update(directo_a_id=conv.directo_a_id, directo_b_id=conv.directo_b_id)
    return Conversacion.objects.get_or_create(**datos)[0]


def _contar_no_leidos(user, empresa, solo=None):
    """{conversacion_id: n} de mensajes ajenos posteriores a lo leído, en una sola consulta."""
    leido = Participacion.objects.filter(conversacion_id=OuterRef('conversacion_id'), user=user).values('ultimo_leido')[:1]
    tope = Mensaje.objects.filter(conversacion_id=OuterRef('conversacion_id')).order_by('-id').values('id')[:1]
    qs = Mensaje.objects.filter(conversacion__empresa=empresa).filter(_filtro_visibles(user, empresa, 'conversacion__'))
    if solo is not None:
        qs = qs.filter(conversacion_id__in=solo)
    filas = (qs.exclude(autor=user).annotate(leido=Coalesce(Subquery(leido), Subquery(tope)))
             .filter(id__gt=F('leido')).values('conversacion_id').annotate(n=Count('id')))
    return {f['conversacion_id']: f['n'] for f in filas}


def no_leidos(user, empresa):
    """(total, {conversacion_id: n}) para la barra superior."""
    por_conv = _contar_no_leidos(user, empresa)
    return sum(por_conv.values()), por_conv


def _fila(hilos_de_alguien):
    """La conversación que representa en la lista a una persona o grupo: se abre el hilo con algo sin leer más
    reciente (o, si no hay, el del último mensaje); sus contadores suman todos los hilos."""
    reciente = lambda c: (c.ultimo.pk if c.ultimo else 0, 0 if c.proyecto_id else 1)
    fila = max(hilos_de_alguien, key=lambda c: (c.no_leidos > 0, reciente(c)))
    ultima = max(hilos_de_alguien, key=reciente)
    sin_leer = sum(c.no_leidos for c in hilos_de_alguien)
    fila.ids_contador = ','.join(str(c.pk) for c in hilos_de_alguien)
    fila.ultimo, fila.ultimo_mensaje_en = ultima.ultimo, ultima.ultimo_mensaje_en
    fila.proyecto_ultimo = ultima.proyecto.nombre if ultima.proyecto_id else ''
    fila.no_leidos = sin_leer
    return fila


def conversaciones_visibles(user, empresa):
    """Lista para el panel: General, proyectos y directos, cada una con `.no_leidos`, `.titulo_para` y
    `.ultimo` (último mensaje). Orden: con actividad reciente primero dentro de cada grupo."""
    gen = general(empresa)
    por_mencion = set(Conversacion.objects.filter(pk__in=_mencionado(user, empresa), tipo=Conversacion.Tipo.PROYECTO)
                      .values_list('proyecto_id', flat=True))
    visibles = [p for p in Proyecto.objects.de_empresa(empresa).activos().order_by('nombre')
                if tiene_capacidad(user, VER_TODOS, empresa) or _en_equipo(user, p.pk) or p.pk in por_mencion]
    existentes = {c.proyecto_id: c for c in Conversacion.objects.filter(
        empresa=empresa, tipo=Conversacion.Tipo.PROYECTO, proyecto__in=[p.pk for p in visibles])}
    faltan = [Conversacion(empresa=empresa, tipo=Conversacion.Tipo.PROYECTO, proyecto=p)
              for p in visibles if p.pk not in existentes]
    if faltan:
        Conversacion.objects.bulk_create(faltan, ignore_conflicts=True)
        existentes = {c.proyecto_id: c for c in Conversacion.objects.filter(
            empresa=empresa, tipo=Conversacion.Tipo.PROYECTO, proyecto__in=[p.pk for p in visibles])}
    proyectos = [existentes[p.pk] for p in visibles if p.pk in existentes]
    for c, p in zip(proyectos, [p for p in visibles if p.pk in existentes]):
        c.proyecto = p
    directos = list(Conversacion.objects.filter(
        Q(directo_a=user) | Q(directo_b=user), empresa=empresa, tipo=Conversacion.Tipo.DIRECTO,
    ).filter(Q(proyecto__isnull=True) | Q(proyecto__is_deleted=False)).select_related('directo_a', 'directo_b', 'proyecto'))
    de_grupo = grupos(user, empresa)
    hilos_grupo = list(Conversacion.objects.filter(
        empresa=empresa, tipo=Conversacion.Tipo.GRUPO, cargo_id__in=[g.cargo_id for g in de_grupo],
        proyecto__is_deleted=False).select_related('proyecto'))
    todas = [gen, *proyectos, *directos, *de_grupo, *hilos_grupo]
    nl = _contar_no_leidos(user, empresa, solo=[c.pk for c in todas])
    ids_ultimos = list(Mensaje.objects.filter(conversacion__in=todas).values('conversacion_id')
                       .annotate(m=Max('id')).values_list('m', flat=True))
    ultimos = {m.conversacion_id: m for m in Mensaje.objects.filter(id__in=ids_ultimos).select_related('autor')}
    for c in todas:
        c.no_leidos = nl.get(c.pk, 0)
        c.titulo_para = c.titulo(user)
        c.otro_usuario = c.otro(user)
        c.ultimo = ultimos.get(c.pk)
        c.ids_contador = str(c.pk)
    # Una fila por persona y por grupo, aunque tenga varios hilos.
    por_persona = {}
    for c in directos:
        por_persona.setdefault((c.directo_a_id, c.directo_b_id), []).append(c)
    directos = [_fila(lista) for lista in por_persona.values()]
    filas_grupo = []
    for base in de_grupo:
        fila = _fila([base, *(h for h in hilos_grupo if h.cargo_id == base.cargo_id)])
        fila.cargo, fila.integrantes = base.cargo, base.integrantes
        fila.titulo_para = base.titulo_para
        filas_grupo.append(fila)
    de_grupo = filas_grupo
    # Sin mensajes todavía no se listan: ni canales de proyecto (se abren desde el botón «Chat» del proyecto) ni
    # directos (se abren buscando a la persona). General sí, siempre.
    proyectos = [c for c in proyectos if c.ultimo]
    directos = [c for c in directos if c.ultimo]
    directos.sort(key=lambda c: c.ultimo_mensaje_en or c.creada, reverse=True)
    proyectos.sort(key=lambda c: (-(c.no_leidos > 0), -(c.ultimo_mensaje_en.timestamp() if c.ultimo_mensaje_en else 0),
                                  c.titulo_para.lower()))
    return {'general': gen, 'proyectos': proyectos, 'directos': directos, 'grupos': de_grupo, 'total': sum(nl.values())}


def marcar_leido(conv, user):
    """Marca como leída la conversación hasta su último mensaje y avisa a las otras pestañas de la persona."""
    ultimo = conv.mensajes.order_by('-id').values_list('id', flat=True).first() or 0
    Participacion.objects.update_or_create(conversacion=conv, user=user, defaults={'ultimo_leido': ultimo})
    realtime.leido(conv, user)
    return ultimo


# ── Enviar / editar / borrar ─────────────────────────────────────────────────────────────────────

def _validar_archivos(archivos):
    from tar_adjuntos.servicios import validar_subida
    if len(archivos) > MAX_ADJUNTOS:
        raise ErrorMensaje(f'Máximo {MAX_ADJUNTOS} archivos por mensaje.')
    for f in archivos:
        try:
            validar_subida(f)
        except ValidationError as exc:
            raise ErrorMensaje('; '.join(exc.messages)) from exc


def _guardar_adjunto(mensaje, archivo):
    from tar_adjuntos.servicios import nombre_seguro
    h = hashlib.sha256()
    for bloque in archivo.chunks():
        h.update(bloque)
    archivo.seek(0)
    nombre = nombre_seguro(archivo.name)
    adj = AdjuntoMensaje(mensaje=mensaje, nombre=nombre, sha256=h.hexdigest(), tamano=archivo.size or 0,
                         mime_type=(archivo.content_type or 'application/octet-stream')[:100])
    adj.archivo.save(nombre, archivo, save=False)
    adj.save()
    return adj


def _hay_sin_leer(conv, user, excepto):
    """¿Ya tenía `user` mensajes ajenos sin leer en `conv` antes de `excepto`? (para no avisar en cada mensaje)"""
    leido = Participacion.objects.filter(conversacion=conv, user=user).values_list('ultimo_leido', flat=True).first() or 0
    return conv.mensajes.filter(id__gt=leido).exclude(autor=user).exclude(pk=excepto.pk).exists()


def enviar(conv, autor, texto, archivos=()):
    """Guarda el mensaje (con sus adjuntos y menciones), avisa a quien corresponda y lo empuja en vivo."""
    texto = (texto or '').strip()
    archivos = list(archivos)
    if not texto and not archivos:
        raise ErrorMensaje('Escribe un mensaje o adjunta un archivo.')
    if len(texto) > MAX_TEXTO:
        raise ErrorMensaje(f'El mensaje supera los {MAX_TEXTO} caracteres.')
    _validar_archivos(archivos)
    with transaction.atomic():
        msg = Mensaje.objects.create(conversacion=conv, autor=autor, texto=texto)
        gente = participantes(conv)
        # Todos los que pueden verlo tienen participación: este mensaje queda sin leer para ellos.
        Participacion.objects.bulk_create(
            [Participacion(conversacion=conv, user=u, ultimo_leido=msg.pk - 1) for u in gente], ignore_conflicts=True)
        if autor is not None:
            Participacion.objects.update_or_create(conversacion=conv, user=autor, defaults={'ultimo_leido': msg.pk})
        pedidos = handles_en(texto)
        mencionados = [u for u in (mencionables(conv) if pedidos else [])
                       if (autor is None or u.pk != autor.pk) and handle(u) in pedidos]
        nuevos = [u for u in mencionados if u.pk not in {g.pk for g in gente}]     # entran al canal por la mención
        if nuevos:
            gente += nuevos
            Participacion.objects.bulk_create(
                [Participacion(conversacion=conv, user=u, ultimo_leido=msg.pk - 1) for u in nuevos], ignore_conflicts=True)
        if mencionados:
            msg.menciones.set(mencionados)
        for f in archivos:
            _guardar_adjunto(msg, f)
        Conversacion.objects.filter(pk=conv.pk).update(ultimo_mensaje_en=msg.creado)
        _avisar(conv, msg, autor, gente, mencionados)
    realtime.mensaje_nuevo(conv, msg, [u.pk for u in gente])
    return msg


def _avisar(conv, msg, autor, gente, mencionados):
    """Campana: siempre a los mencionados; en un directo, al otro solo si era el primer mensaje sin leer."""
    url = f'/mensajes/?c={conv.pk}'
    quien = msg.nombre_autor
    resumen = (msg.texto[:100] + '…') if len(msg.texto) > 100 else (msg.texto or 'envió un archivo')
    if conv.tipo in CON_HILOS and conv.proyecto_id:
        resumen = f'[{conv.proyecto.nombre}] {resumen}'
    vistos = set()
    for u in mencionados:
        notificar(u, conv.empresa, f'{quien} te mencionó en {conv.titulo(u)}: {resumen}', url=url, actor=autor)
        vistos.add(u.pk)
    if conv.tipo == Conversacion.Tipo.DIRECTO:
        for u in gente:
            if u.pk not in vistos and not _hay_sin_leer(conv, u, msg):
                notificar(u, conv.empresa, f'{quien}: {resumen}', url=url, actor=autor)


def editar(msg, texto):
    texto = (texto or '').strip()
    if not texto and not msg.adjuntos.exists():
        raise ErrorMensaje('El mensaje no puede quedar vacío.')
    if len(texto) > MAX_TEXTO:
        raise ErrorMensaje(f'El mensaje supera los {MAX_TEXTO} caracteres.')
    msg.texto, msg.editado = texto, timezone.now()
    msg.save(update_fields=['texto', 'editado'])
    msg.menciones.set([u for u in mencionables(msg.conversacion)
                       if u.pk != msg.autor_id and handle(u) in handles_en(texto)])
    realtime.mensaje_cambio(msg.conversacion, msg.pk)
    return msg


def borrar(msg):
    conv, pk = msg.conversacion, msg.pk
    msg.delete()   # los archivos se borran con la señal post_delete
    realtime.mensaje_cambio(conv, pk)


def puede_moderar(user, msg):
    """Solo la autora o el autor edita o borra su propio mensaje."""
    return msg.autor_id is not None and msg.autor_id == user.pk


# ── Avisos del sistema (reemplazan a los de skyBot de la antigua bandeja) ────────────────────────

def aviso_sistema(empresa, user, texto, url=''):
    """Aviso automático a una persona: va a la campana de notificaciones."""
    return notificar(user, empresa, texto, url=url)


# ── Mención: a quién se puede mencionar / escribir ───────────────────────────────────────────────

def colores(empresa):
    """{user_id: clase de color del avatar} en el chat: el Rol de cada persona en Mensajería; administradores en rosa
    y superusuario en ámbar (rosa si además está asignado como administrador)."""
    admins = set(User.objects.filter(empresas_administradas=empresa).values_list('pk', flat=True))
    salida = {pk: 'badge-plat-super' for pk in User.objects.filter(is_superuser=True).values_list('pk', flat=True)}
    salida.update({pk: 'badge-plat-admin' for pk in admins})
    for m in Membresia.objects.filter(empresa=empresa).select_related('user', 'rol'):
        if m.user_id not in admins and not m.user.is_superuser:
            salida[m.user_id] = 'badge-plat-admin' if m.rol.oculto else m.clase_en('msj')
    return salida


def _sin_tildes(texto):
    return ''.join(c for c in unicodedata.normalize('NFKD', texto or '') if not unicodedata.combining(c)).lower()


def personas(empresa, user, conv=None, q=''):
    """Personas a las que se puede mencionar en `conv` (ver `mencionables`) o escribir (todas las que participan)."""
    gente = mencionables(conv) if conv is not None else list(_usuarios_activos(empresa))
    # Cada palabra escrita debe aparecer en el nombre, el @ o el correo; sin distinguir mayúsculas ni tildes.
    # La «@» inicial se ignora: «@Man» y «Man» buscan lo mismo.
    palabras = [p.lstrip('@') for p in _sin_tildes(q).split()]
    salida = [u for u in gente if u.pk != user.pk
              and all(p in _sin_tildes(f'{u.get_full_name()} {handle(u)} {u.email}') for p in palabras)]
    salida.sort(key=lambda u: (u.get_full_name() or u.email).lower())
    return salida[:20]
