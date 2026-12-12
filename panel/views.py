from collections import Counter
import os
import subprocess
import sys
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.utils.crypto import get_random_string
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db import models, transaction
from django.db.models import ProtectedError
from django.db.models import Count, F, Q, Value
from django.db.models.functions import Concat, Lower, StrIndex, Substr
from django.http import Http404, JsonResponse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from archivos.models import TareaMigracionMedia
from archivos.services import estado_almacenamiento
from archivos.storage import s3_activo
from cuentas import participacion
from cuentas import capacidades
from cuentas.capacidades import requiere_capacidad, tiene_capacidad
from cuentas import correos
from cuentas.models import (CorreoBloqueado, CorreoConfig, CredencialesEmpresa, DominioPermitido, Membresia, NextcloudConfig, RolEmpresa,
                            User)
from cuentas.services import agregar_miembro, sembrar_roles
from empresas.models import Contratista, Empresa, Sede
from proyectos import campos, estados

from .forms import (AdministradorForm, CambiarMiembroForm, ContratistaForm, CredencialesForm, SedeForm, CorreoBloqueadoForm, DominioPermitidoForm, EmpresaForm,
                    MarcaForm, MiembroForm, NextcloudForm, RolEmpresaForm)


def superusuario_requerido(vista):
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_superuser:
            raise PermissionDenied
        return vista(request, *args, **kwargs)
    return envoltura


def empresa_requerida(vista):
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if getattr(request, 'empresa', None) is None:
            raise Http404
        return vista(request, *args, **kwargs)
    return envoltura


# ── Plataforma (superusuario) ─────────────────────────────────────────────────

@superusuario_requerido
def empresas(request):
    lista = Empresa.objects.all()
    return render(request, 'panel/empresas.html', {'lista': lista})


@superusuario_requerido
@transaction.atomic
def empresa_editar(request, pk=None):
    empresa = get_object_or_404(Empresa, pk=pk) if pk else None
    form = EmpresaForm(request.POST or None, request.FILES or None, instance=empresa)
    if request.method == 'POST' and form.is_valid():
        nueva = empresa is None
        empresa = form.save()
        if nueva:
            sembrar_roles(empresa)
            form.save_tipos(empresa)
        messages.success(request, f'Empresa «{empresa.nombre}» guardada.')
        return redirect('panel:empresas')
    return render(request, 'panel/empresa_form.html', {'form': form, 'obj': empresa})


@superusuario_requerido
def campos_proyecto(request, pk):
    """Qué campos de proyecto usa la empresa y cómo se llaman. Cada cambio se guarda solo (POST por AJAX)."""
    empresa = get_object_or_404(Empresa, pk=pk)
    if request.method == 'POST':
        return _guardar_campo_proyecto(request, empresa)
    actual = campos.campos_de(empresa)
    activos = empresa.proyectos.filter(is_deleted=False)
    filas = []
    for c in campos.CAMPOS:
        if c.clave == 'tipo':
            con_datos = activos.filter(tipo__isnull=False).count()
        elif c.clave in ('gestion', 'presupuesto'):
            con_datos = activos.filter(**{f'{c.clave}__isnull': False}).count()
        else:
            con_datos = activos.exclude(**{c.clave: ''}).count()
        filas.append({'clave': c.clave, 'original': c.nombre, 'ayuda': c.ayuda, 'usar': actual[c.clave]['usar'],
                      'nombre': actual[c.clave]['nombre'], 'con_datos': con_datos})
    return render(request, 'panel/campos_proyecto.html', {
        'obj': empresa, 'fijos': _campos_fijos(empresa, activos), 'filas': filas, 'total': activos.count(),
        'largo': campos.LARGO_NOMBRE})


def _guardar_campo_proyecto(request, empresa):
    """Cambia un solo campo: llega `clave` y `usar` ('1' o vacío) o `nombre`; lo demás se conserva."""
    clave = request.POST.get('clave')
    actual = campos.campos_de(empresa)
    if clave not in actual:
        return JsonResponse({'ok': False, 'message': 'Ese campo no existe.'}, status=400)
    valores = {k: (v['usar'], v['nombre']) for k, v in actual.items()}
    usar, nombre = valores[clave]
    if 'usar' in request.POST:
        usar = request.POST['usar'] == '1'
    if 'nombre' in request.POST:
        nombre = request.POST['nombre']
    valores[clave] = (usar, nombre)
    repetido = campos.nombre_repetido(valores)
    if repetido and 'nombre' in request.POST:
        return JsonResponse({'ok': False, 'message': f'No se guardó: el nombre «{repetido}» quedaría en dos columnas. '
                                                     'Usa nombres distintos.'}, status=400)
    campos.guardar_campos(empresa, valores)
    final = campos.campos_de(empresa)[clave]
    if 'usar' in request.POST:
        mensaje = f'El campo «{final["nombre"]}» {"se usa" if final["usar"] else "ya no se usa"} en «{empresa.nombre}».'
    else:
        mensaje = f'Nombre guardado: «{final["nombre"]}».'
    return JsonResponse({'ok': True, 'message': mensaje, 'nombre': final['nombre']})


def _campos_fijos(empresa, activos):
    """Los que se usan siempre: nombre, cuántos tienen dato y, si tienen lista de opciones, dónde se define."""
    rutas = {'Fase': 'panel:fases_proyecto', 'Estado': 'panel:estados_proyecto'}
    con_datos = {'Fase': activos.exclude(fase='').count()}
    return [{'nombre': n, 'con_datos': con_datos.get(n, activos.count()),
             'opciones': reverse(rutas[n], args=[empresa.pk]) if n in rutas else ''} for n in campos.FIJOS]


@superusuario_requerido
def estados_proyecto(request, pk, fases=False):
    """La lista de estados (o de fases) de la empresa: nombre, color, orden y qué cuenta como obra o concluido."""
    empresa = get_object_or_404(Empresa, pk=pk)
    lista = estados.FASES if fases else estados.ESTADOS
    ruta = 'panel:fases_proyecto' if fases else 'panel:estados_proyecto'
    uso = estados.en_uso(empresa, lista)
    filas = None
    if request.method == 'POST':
        columnas = [request.POST.getlist(c) for c in ('clave', 'nombre', 'color', 'cuenta', 'orden')]
        filas = [dict(zip(('clave', 'nombre', 'color', 'cuenta', 'orden'), v)) for v in zip(*columnas)]
        quitar = set(request.POST.getlist('quitar'))
        # Las filas «nuevas» sin nombre se ignoran; el orden es el número escrito (a igualdad, el de la pantalla).
        validas = [f for f in filas if f['clave'] not in quitar and (f['clave'] or f['nombre'].strip())]
        validas.sort(key=lambda f: int(f['orden']) if f['orden'].isdecimal() else 999)
        errores = estados.guardar(empresa, validas, lista)
        if not errores:
            messages.success(request, f'{"Fases" if fases else "Estados"} de «{empresa.nombre}» guardad{"a" if fases else "o"}s.')
            return redirect(ruta, pk=empresa.pk)
        messages.error(request, 'No se guardó. ' + ' '.join(errores))
        for f in filas:
            f['quitar'] = f['clave'] in quitar
    if filas is None:
        filas = [{**e, 'orden': i} for i, e in enumerate(estados.lista_de(empresa, lista), 1)]
        filas += [{'clave': '', 'nombre': '', 'color': 'gris', 'cuenta': '', 'orden': len(filas) + i} for i in (1, 2, 3)]
    for f in filas:
        f['usos'] = uso.get(f['clave'], 0) if f['clave'] else 0
    return render(request, 'panel/estados_proyecto.html', {
        'obj': empresa, 'filas': filas, 'largo': estados.LARGO_NOMBRE, 'es_fases': fases,
        'colores': [(k, v[0]) for k, v in estados.COLORES.items()], 'cuentas': lista.cuenta})


@superusuario_requerido
def administradores(request):
    """Superusuarios y administradores de sistema con las empresas que administra cada uno."""
    lista = (User.objects.filter(is_deleted=False).filter(Q(is_superuser=True) | Q(empresas_administradas__isnull=False))
             .distinct().prefetch_related('empresas_administradas').order_by('-is_superuser', 'email'))
    return render(request, 'panel/administradores.html', {'lista': lista})


@superusuario_requerido
@transaction.atomic
def administrador_editar(request, pk=None):
    usuario = get_object_or_404(User, pk=pk, is_deleted=False) if pk else None
    volver = _destino(request, reverse('panel:administradores'))    # se llega también desde Usuarios de una empresa
    inicial = {}
    if usuario:
        inicial = {'email': usuario.email, 'first_name': usuario.first_name, 'last_name': usuario.last_name,
                   'empresas': usuario.empresas_administradas.all(), 'superusuario': usuario.is_superuser}
    form = AdministradorForm(request.POST or None, usuario=usuario, initial=inicial)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        creado = False
        if usuario is None:
            usuario, creado = User.objects.get_or_create(
                email__iexact=d['email'],
                defaults={'email': d['email'], 'first_name': d['first_name'], 'last_name': d['last_name']})
            if creado:
                usuario.set_unusable_password()
                usuario.save(update_fields=['password'])
        elif usuario.pk == request.user.pk and not d['superusuario']:
            messages.error(request, 'No puedes quitarte el rol de superusuario a ti mismo.')
            return redirect(volver)
        usuario.is_superuser = usuario.is_staff = d['superusuario']
        usuario.first_name, usuario.last_name = d['first_name'], d['last_name']
        usuario.save(update_fields=['is_superuser', 'is_staff', 'first_name', 'last_name'])
        usuario.empresas_administradas.set(d['empresas'])
        if creado and d.get('enviar_correo') and d['empresas']:
            transaction.on_commit(correos.sin_fallar(
                request, correos.preparar_invitacion_admin(request, usuario, d['empresas'][0]), usuario.email))
        messages.success(request, f'Administrador {usuario.email} guardado.')
        return redirect(volver)
    return render(request, 'panel/administrador_form.html', {'form': form, 'obj': usuario, 'volver': volver})


@require_POST
@superusuario_requerido
def administrador_reinvitar(request, pk):
    """Reenvía el correo para elegir contraseña a un administrador que aún no se registró."""
    usuario = get_object_or_404(User, pk=pk, is_deleted=False)
    activa = getattr(request, 'empresa', None)     # la URL de Plataforma no lleva empresa
    empresa = ((activa and usuario.empresas_administradas.filter(pk=activa.pk).first())
               or usuario.empresas_administradas.first() or activa)
    if empresa is None:
        messages.error(request, f'{usuario.email} no administra ninguna empresa.')
    elif usuario.has_usable_password():
        messages.warning(request, f'{usuario.email} ya tiene contraseña.')
    elif not usuario.is_active:
        messages.error(request, 'La cuenta está bloqueada.')
    else:
        try:
            correos.preparar_invitacion_admin(request, usuario, empresa)()
        except Exception:
            correos.logger.exception('No se pudo reenviar la invitación a %s', usuario.email)
            messages.error(request, f'No se pudo enviar el correo a {usuario.email}. Revisa que el buzón exista.')
        else:
            messages.success(request, f'Invitación reenviada a {usuario.email}.')
    return redirect('panel:administradores')


@require_POST
@superusuario_requerido
def administrador_quitar(request, pk):
    """Quita la administración de sistema (empresas y superusuario). La cuenta y sus membresías no se tocan."""
    usuario = get_object_or_404(User, pk=pk, is_deleted=False)
    if usuario.pk == request.user.pk:
        messages.error(request, 'No puedes quitarte tu propio rol.')
    else:
        usuario.is_superuser = usuario.is_staff = False
        usuario.save(update_fields=['is_superuser', 'is_staff'])
        usuario.empresas_administradas.clear()
        messages.success(request, f'{usuario.email} ya no es administrador.')
    return redirect('panel:administradores')


@superusuario_requerido
def almacenamiento(request):
    return render(request, 'panel/almacenamiento.html', {
        'estado': estado_almacenamiento(),
        'historial': TareaMigracionMedia.objects.all()[:10],
        's3': s3_activo(),
    })


@superusuario_requerido
@require_POST
def almacenamiento_migrar(request):
    if not s3_activo():
        messages.error(request, 'Activa el modo S3 en Admin → Almacenamiento de media / CDN primero.')
        return redirect('panel:almacenamiento')
    if TareaMigracionMedia.objects.filter(estado='EN_CURSO').exists():
        messages.warning(request, 'Ya hay una migración en curso.')
        return redirect('panel:almacenamiento')
    args = [sys.executable, str(os.path.join(settings.BASE_DIR, 'manage.py')), 'media_a_cdn']
    if request.POST.get('dry_run'):
        args.append('--dry-run')
    if request.POST.get('borrar_local'):
        args.append('--borrar-local')
    antiguedad = request.POST.get('antiguedad', '').strip()
    if antiguedad.isdigit() and int(antiguedad) > 0:
        args += ['--antiguedad', antiguedad]
    # Proceso independiente: sobrevive a la request y al worker de gunicorn.
    subprocess.Popen(args, cwd=settings.BASE_DIR, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    messages.success(request, 'Migración iniciada. Actualiza esta página para ver el progreso.')
    return redirect('panel:almacenamiento')


@superusuario_requerido
def correo(request):
    """Servidor SMTP de la plataforma (todas las empresas). Solo el superusuario."""
    from .forms import CorreoForm
    form = CorreoForm(request.POST or None, instance=CorreoConfig.de())
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Configuración de correo guardada.')
        return redirect('panel:correo')
    return render(request, 'panel/correo.html', {
        'form': form, 'destino_prueba': request.user.email,
        # Servidor de respaldo (.env): solo si el servidor define uno; si no, el correo va a la consola.
        'env_host': settings.EMAIL_HOST if 'smtp' in getattr(settings, 'EMAIL_BACKEND_BASE', '') else '',
    })


@require_POST
@superusuario_requerido
def correo_probar(request):
    """«Probar conexión» y «Enviar correo de prueba» con lo que hay en el formulario (aunque no esté guardado)."""
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email

    from cuentas import correo_backend as cb
    guardada = CorreoConfig.de()
    post = request.POST
    try:
        puerto = int(post.get('puerto') or 0)
    except ValueError:
        puerto = 0
    seguridad = post.get('seguridad') if post.get('seguridad') in dict(CorreoConfig.Seguridad.choices) else 'starttls'
    cfg = {'host': (post.get('host') or '').strip(), 'puerto': puerto, 'seguridad': seguridad,
           'usuario': (post.get('usuario') or '').strip(), 'password': post.get('password') or guardada.password,
           'remitente': (post.get('remitente') or '').strip(), 'remitente_nombre': (post.get('remitente_nombre') or '').strip()}
    if not cfg['host']:
        return JsonResponse({'ok': False, 'mensaje': 'Indica el servidor SMTP.'})
    if not 1 <= puerto <= 65535:
        return JsonResponse({'ok': False, 'mensaje': 'El puerto debe estar entre 1 y 65535.'})
    if post.get('accion') == 'envio':
        destino = (post.get('destino') or '').strip()
        try:
            validate_email(destino)
        except ValidationError:
            return JsonResponse({'ok': False, 'mensaje': 'Escribe un correo de destino válido.'})
        ok, mensaje = cb.enviar_prueba(cfg, destino)
    else:
        ok, mensaje = cb.probar_conexion(cfg)
    return JsonResponse({'ok': ok, 'mensaje': mensaje})


@superusuario_requerido
@empresa_requerida
def credenciales(request):
    """Credenciales de servicios externos PROPIAS de la empresa activa (nunca se comparten entre empresas). Solo el
    superusuario. Hoy: la clave de Google Maps (Static Maps API) de los mapas y la API de n8n con que se mide la IA."""
    from reg_actividades import mapas
    cred = CredencialesEmpresa.de(request.empresa)
    form = CredencialesForm(request.POST or None, instance=cred)
    if request.method == 'POST' and form.is_valid():
        if request.POST.get('accion') == 'probar':
            # Prueba la clave escrita (o, vacía, la guardada) sin guardarla.
            clave = form.cleaned_data['google_maps_api_key'] or mapas.clave_google(request.empresa)
            if not clave:
                messages.error(request, 'No hay ninguna clave que probar.')
            else:
                ok, mensaje = mapas.probar_clave(clave)
                (messages.success if ok else messages.error)(request, mensaje)
            return render(request, 'panel/credenciales.html', {'form': CredencialesForm(instance=cred), **_ctx_credenciales(cred)})
        if request.POST.get('accion') == 'probar_n8n':
            # Prueba la URL y la clave escritas (vacías, las guardadas o las del .env) sin guardarlas.
            from apu_generador import ia
            url_g, clave_g = CredencialesEmpresa.n8n_api(request.empresa)
            ok, mensaje = ia.probar_api_n8n(form.cleaned_data['n8n_api_url'] or url_g, form.cleaned_data['n8n_api_key'] or clave_g)
            (messages.success if ok else messages.error)(request, mensaje)
            return render(request, 'panel/credenciales.html', {'form': CredencialesForm(instance=cred), **_ctx_credenciales(cred)})
        form.save()
        messages.success(request, 'Credenciales guardadas.')
        return redirect('panel:credenciales')
    return render(request, 'panel/credenciales.html', {'form': form, **_ctx_credenciales(cred)})


def _ctx_credenciales(cred):
    from django.conf import settings
    clave = cred.google_maps_api_key
    return {
        'maps_guardada': bool(clave), 'maps_final': clave[-4:] if clave else '',
        'maps_env': bool(getattr(settings, 'GOOGLE_MAPS_API_KEY', '')) and not clave,
        'n8n_guardada': bool(cred.n8n_api_key), 'n8n_final': cred.n8n_api_key[-4:] if cred.n8n_api_key else '',
        'n8n_env': bool(getattr(settings, 'N8N_API_KEY', '')) and not cred.n8n_api_key,
    }


# ── Configuración de la empresa ───────────────────────────────────────────────

@empresa_requerida
@requiere_capacidad('empresas.marca.manage')
def marca(request):
    form = MarcaForm(request.POST or None, request.FILES or None, instance=request.empresa)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Marca actualizada.')
        return redirect('panel:marca')
    return render(request, 'panel/marca.html', {'form': form})


# Dominio del correo (lo que va después de la «@»), en minúsculas.
DOMINIO_CORREO = Lower(Substr('user__email', StrIndex('user__email', Value('@')) + 1))

# Columnas ordenables de la tabla de usuarios: clave de la URL → (título, expresión de orden).
COLUMNAS_MIEMBROS = [
    ('usuario', 'Usuario', Lower(Concat('user__first_name', 'user__last_name', 'user__email'))),
    ('telefono', 'Teléfono', Lower('user__telefono')),
    ('rol', 'Cargo', Lower('rol__nombre')),
    ('puesto', 'Puesto', Lower('perfil_jor__cargo')),
    ('contratista', 'Contratista', Lower('contratista__nombre')),
    ('sede', 'Sede', Lower('sede__nombre')),
    ('activo', 'Activo', F('activa')),
    ('conexion', 'Última conexión', F('user__last_login')),
]


@empresa_requerida
@requiere_capacidad('cuentas.usuarios.manage')
def miembros(request):
    lista = (Membresia.objects.filter(empresa=request.empresa, user__is_deleted=False, rol__oculto=False)
             .select_related('user', 'rol', 'contratista', 'sede', 'perfil_jor')
             .prefetch_related('user__empresas_administradas'))
    orden = request.GET.get('orden', '')
    descendente = request.GET.get('dir') == 'desc'
    expresion = {k: e for k, _, e in COLUMNAS_MIEMBROS}.get(orden)
    if expresion is None:
        orden = ''
        lista = lista.order_by(DOMINIO_CORREO.asc(), Lower('user__email'))   # por defecto: por dominio del correo
    else:
        lista = lista.order_by(expresion.desc(nulls_last=True) if descendente else expresion.asc(nulls_last=True),
                               'user__email')
    empresa = request.empresa
    con_puesto = empresa.tiene_modulo('jor')   # el puesto vive en el perfil de Jornadas
    columnas = []
    for clave, titulo, _ in COLUMNAS_MIEMBROS:
        if clave == 'puesto' and not con_puesto:
            continue
        siguiente = 'desc' if (orden == clave and not descendente) else 'asc'
        columnas.append({
            'titulo': titulo, 'url': f'?orden={clave}&dir={siguiente}',
            'activa': orden == clave, 'desc': orden == clave and descendente,
        })
    puestos = []
    if con_puesto:   # los ya usados, para sugerirlos y evitar variantes del mismo puesto
        puestos = sorted({m.perfil_jor.cargo for m in lista if getattr(m, 'perfil_jor', None) and m.perfil_jor.cargo})
    lista = list(lista)
    activos = [m for m in lista if m.activa]   # los desgloses por cargo y por sede cuentan solo a quienes están activos
    resumen = {
        'total': len(lista), 'activos': len(activos),
        'por_cargo': sorted(Counter(m.rol.nombre for m in activos).items()),
        'por_sede': sorted(Counter(m.sede.nombre if m.sede else 'Sin sede' for m in activos).items(),
                           key=lambda x: (x[0] == 'Sin sede', x[0])),
    }
    eliminados = None
    if request.user.is_superuser:  # papelera: solo la ve el superusuario
        eliminados = (Membresia.objects.filter(empresa=empresa, user__is_deleted=True)
                      .select_related('user', 'rol').order_by('-user__eliminado_en'))
    ver_elim, pestanas = pestanas_eliminados(request, eliminados)
    # Administradores de ESTA empresa que no son miembros. Un superusuario sin cargo ni asignación como administrador
    # no se lista: no recibe mensajes ni tareas de la empresa.
    administradores = (User.objects.filter(is_deleted=False, empresas_administradas=empresa)
                       .exclude(pk__in=Membresia.objects.filter(empresa=empresa, rol__oculto=False).values('user_id')).distinct().order_by('-is_superuser', 'email'))
    administradores = list(administradores)
    ids_admin = set(User.objects.filter(empresas_administradas=empresa).values_list('pk', flat=True))
    for u in administradores:
        u.admin_aqui = u.pk in ids_admin
    return render(request, 'panel/miembros.html', {
        'administradores': administradores,
        'resumen': resumen, 'con_puesto': con_puesto, 'puestos': puestos, 'eliminados': eliminados, 'ver_elim': ver_elim, 'pestanas': pestanas, 'lista': lista, 'columnas': columnas, 'roles': empresa.roles.filter(activo=True),
        'contratistas': empresa.contratistas.filter(is_deleted=False, activo=True),
        'sedes': empresa.sedes.filter(activo=True),
    })


def _destino(request, defecto):
    """Adónde volver tras guardar: el `next` del formulario si es una ruta interna segura."""
    destino = request.POST.get('next') or request.GET.get('next') or ''
    if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()},
                                                   require_https=request.is_secure()):
        return destino
    return defecto


def _volver_o_json(request, defecto):
    """Fin de una acción de la tabla de usuarios. Con AJAX (`X-Requested-With`) responde JSON con los mensajes y la
    página NO se recarga (así la tabla conserva el desplazamiento); sin AJAX, redirige como siempre."""
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        avisos = [{'texto': str(m), 'tipo': m.tags} for m in messages.get_messages(request)]
        return JsonResponse({'ok': not any(a['tipo'] == 'error' for a in avisos), 'mensajes': avisos})
    return redirect(_destino(request, defecto))


def _puede_desactivar(request, membresia):
    """Nadie puede desactivarse a sí mismo."""
    return membresia.user_id != request.user.pk


_CARACTERES_CLAVE = 'abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'    # sin caracteres ambiguos (0/O, 1/l/I)


@empresa_requerida
@requiere_capacidad('cuentas.usuarios.manage')
@transaction.atomic
def miembro_nuevo(request):
    form = MiembroForm(request.POST or None, empresa=request.empresa)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        user, creado = User.objects.get_or_create(
            email__iexact=d['email'],
            defaults={'email': d['email'], 'first_name': d['first_name'], 'last_name': d['last_name']},
        )
        acceso = d['acceso']
        clave = get_random_string(12, _CARACTERES_CLAVE) if creado and acceso == 'clave' else ''
        if creado:
            user.set_password(clave) if clave else user.set_unusable_password()
            user.save(update_fields=['password'])
        if Membresia.objects.filter(user=user, empresa=request.empresa, rol__oculto=False).exists():
            messages.warning(request, f'{user.email} ya pertenece a la empresa.')
            return redirect(_destino(request, 'panel:miembros'))
        membresia = agregar_miembro(user, request.empresa, d['rol'], d['contratista'], d['sede'])
        volver = _destino(request, 'panel:miembros')
        if clave:     # se muestra aquí, una sola vez y sin pasar por los mensajes (que pueden viajar en una cookie)
            respuesta = render(request, 'panel/miembro_credenciales.html', {'user_nuevo': user, 'clave': clave, 'volver': volver})
            respuesta['Cache-Control'] = 'no-store'
            return respuesta
        if acceso == 'correo':
            preparar = correos.preparar_invitacion if creado else correos.preparar_aviso_agregado
            transaction.on_commit(correos.sin_fallar(request, preparar(request, user, membresia), user.email))
            messages.success(request, f'{user.email} agregado · correo enviado.')
        elif creado:      # nextcloud
            messages.success(request, f'{user.email} agregado. Entrará con Nextcloud: su usuario allí debe ser este correo.')
        else:
            messages.success(request, f'{user.email} agregado.')
        return redirect(volver)
    return render(request, 'panel/miembro_form.html', {'form': form, 'obj': None, 'volver': _destino(request, reverse('panel:miembros'))})


@empresa_requerida
@requiere_capacidad('cuentas.usuarios.manage')
def miembro_editar(request, pk):
    membresia = get_object_or_404(Membresia.objects.select_related('user', 'rol'), pk=pk, empresa=request.empresa)
    define_admin = request.user.is_superuser and not request.impersonador
    form = CambiarMiembroForm(
        request.POST or None, empresa=request.empresa,
        puede_admin=request.user.is_superuser and membresia.user_id != request.user.pk,
        define_admin=define_admin,
        initial={'es_admin': define_admin and membresia.es_admin_aqui,
                 'rol': membresia.rol, 'activa': membresia.activa, 'contratista': membresia.contratista, 'sede': membresia.sede,
                 'first_name': membresia.user.first_name, 'last_name': membresia.user.last_name,
                 'telefono': membresia.user.telefono},
    )
    if request.method == 'POST' and form.is_valid():
        if not _puede_desactivar(request, membresia) and not form.cleaned_data['activa']:
            messages.error(request, 'No puedes desactivarte a ti mismo.')
        elif not participacion.puede_cambiar_rol(request.user, membresia) and form.cleaned_data['rol'] != membresia.rol:
            messages.error(request, participacion.SOLO_SUPERUSUARIO_ROL_ADMIN)
        elif not form.cleaned_data['rol']:
            # Cargo vacío (solo superusuario, ver el formulario): pasa a administrador de sistema y deja de ser miembro.
            persona = membresia.user
            try:
                with transaction.atomic():
                    persona.first_name = form.cleaned_data['first_name']
                    persona.last_name = form.cleaned_data['last_name']
                    persona.telefono = form.cleaned_data['telefono']
                    persona.save(update_fields=['first_name', 'last_name', 'telefono'])
                    persona.empresas_administradas.add(request.empresa)
                    membresia.delete()
                messages.success(request, f'{persona.email} ahora es administrador de {request.empresa}.')
                return redirect('panel:miembros')
            except ProtectedError:
                messages.error(request, 'No se pudo convertir en administrador: la membresía tiene registros asociados.')
        else:
            membresia.rol = form.cleaned_data['rol']
            membresia.contratista = form.cleaned_data['contratista']
            membresia.sede = form.cleaned_data['sede']
            membresia.activa = form.cleaned_data['activa']
            membresia.save()
            persona = membresia.user
            persona.first_name = form.cleaned_data['first_name']
            persona.last_name = form.cleaned_data['last_name']
            persona.telefono = form.cleaned_data['telefono']
            persona.save(update_fields=['first_name', 'last_name', 'telefono'])
            if 'es_admin' in form.fields:     # el campo solo existe para el superusuario
                cambiar = persona.empresas_administradas.add if form.cleaned_data['es_admin'] else persona.empresas_administradas.remove
                cambiar(request.empresa)
            messages.success(request, 'Miembro actualizado.')
            return redirect('panel:miembros')
    return render(request, 'panel/miembro_form.html', {'form': form, 'obj': membresia, 'volver': reverse('panel:miembros')})


@require_POST
@empresa_requerida
@requiere_capacidad('cuentas.usuarios.manage')
def miembro_rapido(request, pk):
    """Cambios de una sola cosa desde la tabla de usuarios: cargo, puesto, contratista, sede o activar/desactivar."""
    empresa = request.empresa
    membresia = get_object_or_404(Membresia.objects.select_related('user', 'rol'), pk=pk, empresa=empresa)
    if 'rol' in request.POST and not request.POST['rol'] and request.user.is_superuser:
        # Cargo vacío (solo superusuario): pasa a administrador de sistema de la empresa y deja de ser miembro.
        if membresia.user_id == request.user.pk:
            messages.error(request, 'No puedes cambiar tu propio cargo.')
        else:
            try:
                with transaction.atomic():
                    membresia.user.empresas_administradas.add(empresa)
                    membresia.delete()
                messages.success(request, f'{membresia.user.email} ahora es administrador de {empresa}.')
            except ProtectedError:
                messages.error(request, 'No se pudo convertir en administrador: la membresía tiene registros asociados.')
    elif 'rol' in request.POST and not participacion.puede_cambiar_rol(request.user, membresia):
        messages.error(request, participacion.SOLO_SUPERUSUARIO_ROL_ADMIN)
    elif 'rol' in request.POST:
        pk_rol = request.POST['rol']
        rol = empresa.roles.filter(activo=True, pk=pk_rol).first() if pk_rol.isdigit() else None
        if rol is None:
            messages.error(request, 'Cargo no válido.')
        else:
            membresia.rol = rol
            membresia.save(update_fields=['rol'])
            messages.success(request, f'Cargo de {membresia.user.email} actualizado.')
    elif 'puesto' in request.POST:
        from jor_empleados.models import Perfil
        perfil = Perfil.de(membresia)
        from jor_empleados.models import quitar_cargo
        perfil.cargo = quitar_cargo(request.POST['puesto'], membresia.rol.nombre)[:150]
        perfil.save(update_fields=['cargo'])
        messages.success(request, f'Puesto de {membresia.user.email} actualizado.')
    elif 'contratista' in request.POST:
        valor = request.POST['contratista']
        contratista = empresa.contratistas.filter(is_deleted=False, pk=valor).first() if valor else None
        if valor and contratista is None:
            messages.error(request, 'Contratista no válido.')
        else:
            membresia.contratista = contratista
            membresia.save(update_fields=['contratista'])
            messages.success(request, f'Contratista de {membresia.user.email} actualizado.')
    elif 'sede' in request.POST:
        valor = request.POST['sede']
        sede = empresa.sedes.filter(pk=valor).first() if valor.isdigit() else None
        if valor and sede is None:
            messages.error(request, 'Sede no válida.')
        else:
            membresia.sede = sede
            membresia.save(update_fields=['sede'])
            messages.success(request, f'Sede de {membresia.user.email} actualizada.')
    elif 'alternar_activa' in request.POST:
        if membresia.activa and not _puede_desactivar(request, membresia):
            messages.error(request, 'No puedes desactivarte a ti mismo.')
        else:
            membresia.activa = not membresia.activa
            membresia.save(update_fields=['activa'])
            messages.success(request, f'{membresia.user.email} {"activado" if membresia.activa else "desactivado"}.')
    return _volver_o_json(request, 'panel:miembros')


@require_POST
@empresa_requerida
@requiere_capacidad('cuentas.usuarios.manage')
def miembro_reinvitar(request, pk):
    """Reenvía la invitación a quien aún no eligió contraseña."""
    membresia = get_object_or_404(Membresia.objects.select_related('user', 'rol', 'empresa'), pk=pk, empresa=request.empresa)
    if membresia.user.has_usable_password():
        messages.warning(request, f'{membresia.user.email} ya tiene contraseña.')
    elif not membresia.user.is_active:
        messages.error(request, 'La cuenta está bloqueada.')
    else:
        correos.preparar_invitacion(request, membresia.user, membresia)()
        messages.success(request, f'Invitación reenviada a {membresia.user.email}.')
    return _volver_o_json(request, 'panel:miembros')


@require_POST
@empresa_requerida
@requiere_capacidad('cuentas.usuarios.manage')
def miembro_restablecer(request, pk):
    """Envía el correo para cambiar la contraseña a quien ya tiene una. Solo llega a su propio correo."""
    membresia = get_object_or_404(Membresia.objects.select_related('user', 'empresa'), pk=pk, empresa=request.empresa,
                                  user__is_deleted=False)
    user = membresia.user
    if not user.has_usable_password():
        messages.warning(request, f'{user.email} aún no tiene contraseña: reenvíale la invitación.')
    elif not user.is_active:
        messages.error(request, 'La cuenta está bloqueada.')
    else:
        try:
            correos.preparar_restablecimiento(request, user, membresia)()
        except Exception:
            correos.logger.exception('No se pudo enviar el restablecimiento a %s', user.email)
            messages.error(request, f'No se pudo enviar el correo a {user.email}. Revisa que el buzón exista.')
        else:
            messages.success(request, f'Correo para restablecer la contraseña enviado a {user.email}.')
    return _volver_o_json(request, 'panel:miembros')


def _protegido(request, user):
    """Cuentas sobre las que no se puede bloquear ni eliminar: la propia y otros superusuarios."""
    return user.pk == request.user.pk or user.is_superuser or request.impersonador is not None


@require_POST
@empresa_requerida
@superusuario_requerido
def miembro_bloquear(request, pk):
    """Bloqueo global de la cuenta (todas las empresas): alterna `is_active`."""
    membresia = get_object_or_404(Membresia.objects.select_related('user'), pk=pk, empresa=request.empresa)
    user = membresia.user
    if _protegido(request, user):
        messages.error(request, 'No se puede bloquear esta cuenta.')
    else:
        user.is_active = not user.is_active
        user.save(update_fields=['is_active'])
        messages.success(request, f'Cuenta de {user.email} {"desbloqueada" if user.is_active else "bloqueada en todas las empresas"}.')
    return _volver_o_json(request, 'panel:miembros')


@empresa_requerida
@superusuario_requerido
def miembro_eliminar(request, pk):
    """Elimina la CUENTA (todas las empresas) con borrado lógico: queda bloqueada, sin membresías activas y fuera de
    las listas, pero conserva todo su historial (tickets, jornadas, mensajes…). Solo superusuario; se restaura desde
    la papelera de Miembros."""
    membresia = get_object_or_404(Membresia.objects.select_related('user'), pk=pk, empresa=request.empresa,
                                  user__is_deleted=False)
    user = membresia.user
    if _protegido(request, user):
        messages.error(request, 'No se puede eliminar esta cuenta.')
        return redirect('panel:miembros')
    if request.method == 'POST':
        with transaction.atomic():
            user.is_deleted, user.is_active, user.eliminado_en = True, False, timezone.now()
            user.save(update_fields=['is_deleted', 'is_active', 'eliminado_en'])
            user.membresias.update(activa=False)
        messages.success(request, f'Cuenta de {user.email} eliminada. Puedes restaurarla desde «Eliminados».')
        return redirect('panel:miembros')
    return render(request, 'panel/miembro_eliminar.html', {
        'obj': membresia, 'empresas': user.membresias.select_related('empresa'),
    })


@require_POST
@empresa_requerida
@superusuario_requerido
def miembro_restaurar(request, pk):
    """Restaura una cuenta eliminada: vuelve a estar activa, con sus membresías reactivadas."""
    membresia = get_object_or_404(Membresia.objects.select_related('user'), pk=pk, empresa=request.empresa,
                                  user__is_deleted=True)
    user = membresia.user
    with transaction.atomic():
        user.is_deleted, user.is_active, user.eliminado_en = False, True, None
        user.save(update_fields=['is_deleted', 'is_active', 'eliminado_en'])
        user.membresias.update(activa=True)
    messages.success(request, f'Cuenta de {user.email} restaurada.')
    return redirect('panel:miembros')


@empresa_requerida
@requiere_capacidad('cuentas.usuarios.manage')
def acceso(request):
    """Alta automática: dominios permitidos y correos bloqueados de la empresa."""
    empresa = request.empresa
    form_dominio = DominioPermitidoForm(empresa=empresa)
    form_correo = CorreoBloqueadoForm(empresa=empresa)
    if request.method == 'POST':
        if 'dominio' in request.POST:
            form_dominio = DominioPermitidoForm(request.POST, empresa=empresa)
            if form_dominio.is_valid():
                form_dominio.save()
                messages.success(request, f'Dominio @{form_dominio.instance.dominio} habilitado.')
                return redirect('panel:acceso')
        elif 'email' in request.POST:
            form_correo = CorreoBloqueadoForm(request.POST, empresa=empresa)
            if form_correo.is_valid():
                form_correo.save()
                messages.success(request, f'{form_correo.instance.email} bloqueado para el alta automática.')
                return redirect('panel:acceso')
    return render(request, 'panel/acceso.html', {
        'form_dominio': form_dominio, 'form_correo': form_correo,
        'dominios': empresa.dominios_permitidos.select_related('rol'),
        'bloqueados': empresa.correos_bloqueados.all(),
    })


@require_POST
@empresa_requerida
@requiere_capacidad('cuentas.usuarios.manage')
def acceso_dominio_alternar(request, pk):
    dominio = get_object_or_404(DominioPermitido, pk=pk, empresa=request.empresa)
    dominio.activo = not dominio.activo
    dominio.save(update_fields=['activo'])
    return redirect('panel:acceso')


@require_POST
@empresa_requerida
@requiere_capacidad('cuentas.usuarios.manage')
def acceso_dominio_eliminar(request, pk):
    get_object_or_404(DominioPermitido, pk=pk, empresa=request.empresa).delete()
    messages.success(request, 'Dominio quitado.')
    return redirect('panel:acceso')


@require_POST
@empresa_requerida
@requiere_capacidad('cuentas.usuarios.manage')
def acceso_correo_eliminar(request, pk):
    get_object_or_404(CorreoBloqueado, pk=pk, empresa=request.empresa).delete()
    messages.success(request, 'Correo desbloqueado.')
    return redirect('panel:acceso')


@superusuario_requerido
@empresa_requerida
def nextcloud(request):
    """Inicio de sesión con el Nextcloud PROPIO de la empresa. Solo el superusuario: el servidor y el cliente OAuth
    deciden quién entra a la empresa, así que un administrador de la empresa no los puede cambiar."""
    from cuentas.nextcloud import redirect_uri
    form = NextcloudForm(request.POST or None, instance=NextcloudConfig.de(request.empresa))
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Configuración de Nextcloud guardada.')
        return redirect('panel:nextcloud')
    from cuentas.views import NC_PRUEBA
    return render(request, 'panel/nextcloud.html', {
        'form': form, 'redirect_uri': redirect_uri(request),
        'prueba': request.session.pop(NC_PRUEBA, None),                    # resultado de «Probar inicio de sesión» (una vez)
        'config_completa': NextcloudConfig.de(request.empresa).completo,   # lo GUARDADO: el flujo OAuth usa lo guardado
    })


@require_POST
@superusuario_requerido
@empresa_requerida
def nextcloud_probar(request):
    """«Probar conexión»: comprueba el servidor (URL, Nextcloud accesible, app OAuth 2.0) con lo que hay en el formulario,
    sin guardar y sin enviar credenciales."""
    from cuentas import nextcloud as nc
    url = request.POST.get('servidor_url') or NextcloudConfig.de(request.empresa).servidor_url
    return JsonResponse({'resultados': nc.probar_servidor(url)})


@empresa_requerida
@requiere_capacidad('cuentas.roles.manage')
def cargos(request):
    lista = request.empresa.roles.all().prefetch_related('membresias')
    return render(request, 'panel/cargos.html', {'lista': lista})


@empresa_requerida
@requiere_capacidad('cuentas.roles.manage')
def rol_editar(request, pk=None):
    rol = get_object_or_404(RolEmpresa, pk=pk, empresa=request.empresa) if pk else None
    form = RolEmpresaForm(request.POST or None, instance=rol, empresa=request.empresa)
    if request.method == 'POST' and form.is_valid():
        rol = form.save()
        messages.success(request, f'Cargo «{rol.nombre}» guardado.')
        return redirect('panel:cargos')
    return render(request, 'panel/rol_form.html', {'form': form, 'obj': rol})


def _refs_protegidas(rol):
    """(modelo, campo) de cada FK PROTECT que apunta al cargo (membresías, dominios, excepciones por módulo…)."""
    return [(r.related_model, r.field.name) for r in RolEmpresa._meta.get_fields(include_hidden=True)
            if r.auto_created and r.one_to_many and r.field.remote_field.on_delete is models.PROTECT]


@empresa_requerida
@requiere_capacidad('cuentas.roles.manage')
def rol_eliminar(request, pk):
    """Elimina un cargo. Si está en uso, pide a qué otro cargo pasar a todas esas personas (y dominios) y lo mueve en bloque."""
    rol = get_object_or_404(RolEmpresa, pk=pk, empresa=request.empresa)
    refs = _refs_protegidas(rol)
    n_miembros = rol.membresias.count()
    en_uso = sum(m.objects.filter(**{c: rol}).count() for m, c in refs)
    destinos = request.empresa.roles.filter(activo=True).exclude(pk=rol.pk).order_by('orden', 'nombre')
    if request.method == 'POST':
        destino = None
        if en_uso:
            destino = destinos.filter(pk=request.POST.get('destino') or 0).first()
            if destino is None:
                messages.error(request, f'«{rol.nombre}» está en uso: elige a qué cargo pasar a sus miembros.')
                return redirect('panel:rol_eliminar', pk=rol.pk)
        nombre = rol.nombre
        with transaction.atomic():
            for modelo, campo in refs:
                modelo.objects.filter(**{campo: rol}).update(**{campo: destino})
            rol.delete()
        extra = f' {n_miembros} miembro{"s" if n_miembros != 1 else ""} pasaron a «{destino.nombre}».' if n_miembros else ''
        messages.success(request, f'Cargo «{nombre}» eliminado.{extra}')
        return redirect('panel:cargos')
    return render(request, 'panel/rol_eliminar.html', {
        'obj': rol, 'n_miembros': n_miembros, 'en_uso': en_uso, 'destinos': destinos})


@empresa_requerida
@requiere_capacidad('cuentas.roles.manage')
def rol_matriz(request, pk):
    """URL de siempre de los permisos de un cargo: ahora se editan por módulo (`panel/permisos.py`)."""
    return redirect('panel:permisos_general')


# ── Contratistas (organizaciones dentro de la empresa) ────────────────────────

def pestanas_eliminados(request, eliminados, nombre='Activos'):
    """Pestañas «Activos / Eliminados» (solo el superusuario ve las eliminadas: `eliminados` es None para el resto).
    Devuelve (viendo_eliminados, pestanas). La lista de siempre y la papelera son dos pestañas de la misma pantalla."""
    if eliminados is None:
        return False, []
    ver = request.GET.get('ver') == 'eliminados'
    return ver, [{'nombre': nombre, 'url': request.path, 'activa': not ver},
                 {'nombre': f'Eliminados ({eliminados.count()})', 'url': f'{request.path}?ver=eliminados', 'activa': ver}]


@empresa_requerida
@requiere_capacidad('empresas.contratistas.view')
def contratistas(request):
    lista = (Contratista.objects.filter(empresa=request.empresa, is_deleted=False)
             .annotate(num_miembros=Count('membresias', filter=Q(membresias__activa=True))))
    puede_editar = tiene_capacidad(request.user, 'empresas.contratistas.manage', request.empresa)
    propia = capacidades.membresia_activa(request.user, request.empresa)
    if not puede_editar and propia and propia.contratista_id:     # personal de un contratista: solo ve el suyo
        lista = lista.filter(pk=propia.contratista_id)
    eliminados = None
    if request.user.is_superuser:  # papelera: solo la ve el superusuario
        eliminados = Contratista.objects.filter(empresa=request.empresa, is_deleted=True).order_by('-actualizado')
    ver_elim, pestanas = pestanas_eliminados(request, eliminados)
    return render(request, 'panel/contratistas.html', {'lista': lista, 'puede_editar': puede_editar, 'eliminados': eliminados, 'ver_elim': ver_elim, 'pestanas': pestanas})


@empresa_requerida
@requiere_capacidad('empresas.contratistas.manage')
def contratista_editar(request, pk=None):
    obj = get_object_or_404(Contratista, pk=pk, empresa=request.empresa, is_deleted=False) if pk else None
    form = ContratistaForm(request.POST or None, instance=obj, empresa=request.empresa)
    if request.method == 'POST' and form.is_valid():
        obj = form.save()
        messages.success(request, f'Contratista «{obj.nombre}» guardado.')
        return redirect('panel:contratistas')
    return render(request, 'panel/contratista_form.html', {'form': form, 'obj': obj})


def _codigo_libre(empresa, nombre):
    """Código para un contratista creado al paso sin código: iniciales del nombre (o su comienzo), sin repetir."""
    from django.utils.text import slugify
    palabras = [p for p in slugify(nombre).upper().split('-') if p]
    base = (''.join(p[0] for p in palabras) if len(palabras) > 1 else (palabras[0][:8] if palabras else 'CT'))[:12]
    usados = {c.upper() for c in Contratista.objects.filter(empresa=empresa, is_deleted=False)
              .values_list('codigo', flat=True)}
    codigo, n = base, 2
    while codigo in usados:
        codigo, n = f'{base}-{n}', n + 1
    return codigo


@empresa_requerida
@require_POST
def contratista_rapido(request):
    """Crea un contratista sin salir del formulario en curso (p. ej. Reportes → Habilitar proyecto). JSON. Lo puede
    quien gestiona contratistas y quien habilita proyectos en Reportes (Coordinador de Reportes)."""
    from proyectos.views import crea_desde_reportes
    if not (tiene_capacidad(request.user, 'empresas.contratistas.manage', request.empresa)
            or crea_desde_reportes(request, request.empresa)):
        raise PermissionDenied
    datos = {'nombre': ' '.join(request.POST.get('nombre', '').split()), 'activo': True,
             'codigo': request.POST.get('codigo', '').strip()}
    if not datos['nombre']:
        return JsonResponse({'ok': False, 'message': 'Escribe el nombre del contratista.'}, status=400)
    if not datos['codigo']:
        datos['codigo'] = _codigo_libre(request.empresa, datos['nombre'])
    if Contratista.objects.filter(empresa=request.empresa, is_deleted=False,
                                                      nombre__iexact=datos['nombre']).exists():
        return JsonResponse({'ok': False, 'message': f'Ya existe el contratista «{datos["nombre"]}»: elígelo de la lista.'},
                            status=400)
    form = ContratistaForm(datos, empresa=request.empresa)
    if not form.is_valid():
        errores = [e for lista in form.errors.values() for e in lista]
        return JsonResponse({'ok': False, 'message': ' '.join(errores) or 'Revisa los datos del contratista.'}, status=400)
    obj = form.save()
    return JsonResponse({'ok': True, 'id': obj.pk, 'nombre': obj.nombre, 'codigo': obj.codigo,
                         'message': f'Contratista «{obj.nombre}» creado ({obj.codigo}).'})


@empresa_requerida
@requiere_capacidad('empresas.contratistas.manage')
@require_POST
def contratista_eliminar(request, pk):
    obj = get_object_or_404(Contratista, pk=pk, empresa=request.empresa, is_deleted=False)
    if obj.membresias.filter(activa=True).exists():
        messages.error(request, f'«{obj.nombre}» tiene miembros activos; muévelos o desactívalos primero.')
    else:
        obj.is_deleted = True  # borrado lógico: libera el código y conserva el historial
        obj.activo = False
        obj.save(update_fields=['is_deleted', 'activo', 'actualizado'])
        messages.success(request, f'Contratista «{obj.nombre}» eliminado.')
    return redirect('panel:contratistas')


@empresa_requerida
@superusuario_requerido
def contratista_eliminar_definitivo(request, pk):
    """Borrado físico, solo superusuario y solo desde la papelera. Los registros ligados (visitas de
    Construcción) se conservan con el contratista vacío; la pantalla avisa cuántos son antes de confirmar.
    Con membresías ligadas (aunque inactivas) se rechaza: dejarlas sin contratista ampliaría su alcance."""
    obj = get_object_or_404(Contratista, pk=pk, empresa=request.empresa, is_deleted=True)
    n_registros = obj.reg_construcciones.count()
    n_membresias = obj.membresias.count()
    if request.method == 'POST':
        if n_membresias:
            messages.error(request, f'«{obj.nombre}» aún tiene {n_membresias} miembro(s) ligado(s); muévelos a otro contratista primero.')
            return redirect('panel:contratistas')
        nombre = obj.nombre
        with transaction.atomic():
            obj.delete()  # reg_construcciones.contratista → SET_NULL
        messages.success(request, f'Contratista «{nombre}» eliminado definitivamente.')
        return redirect('panel:contratistas')
    return render(request, 'panel/contratista_eliminar.html', {
        'obj': obj, 'n_registros': n_registros, 'n_membresias': n_membresias,
    })


@empresa_requerida
@requiere_capacidad('empresas.contratistas.manage')
@require_POST
def contratista_alternar(request, pk):
    """Activa o desactiva un contratista desde el interruptor de la tabla."""
    obj = get_object_or_404(Contratista, pk=pk, empresa=request.empresa, is_deleted=False)
    obj.activo = not obj.activo
    obj.save(update_fields=['activo', 'actualizado'])
    messages.success(request, f'Contratista «{obj.nombre}» {"activado" if obj.activo else "desactivado"}.')
    return redirect('panel:contratistas')


@empresa_requerida
@requiere_capacidad('empresas.contratistas.manage')
@require_POST
def contratista_restaurar(request, pk):
    if not request.user.is_superuser:
        raise Http404
    obj = get_object_or_404(Contratista, pk=pk, empresa=request.empresa, is_deleted=True)
    if Contratista.objects.filter(empresa=request.empresa, is_deleted=False, codigo__iexact=obj.codigo).exists():
        messages.error(request, f'No se puede restaurar «{obj.nombre}»: ya existe un contratista activo con el código {obj.codigo}.')
    else:
        obj.is_deleted = False
        obj.activo = True
        obj.save(update_fields=['is_deleted', 'activo', 'actualizado'])
        messages.success(request, f'Contratista «{obj.nombre}» restaurado.')
    return redirect('panel:contratistas')


# ── Sedes (opcionales; cada miembro puede tener una) ──────────────────────────

@empresa_requerida
@requiere_capacidad('empresas.sedes.view')
def sedes(request):
    lista = request.empresa.sedes.annotate(num_miembros=Count('membresias', filter=Q(membresias__activa=True)))
    return render(request, 'panel/sedes.html', {
        'lista': lista, 'puede_editar': tiene_capacidad(request.user, 'empresas.sedes.manage', request.empresa)})


@empresa_requerida
@requiere_capacidad('empresas.sedes.manage')
def sede_editar(request, pk=None):
    obj = get_object_or_404(Sede, pk=pk, empresa=request.empresa) if pk else None
    form = SedeForm(request.POST or None, instance=obj, empresa=request.empresa)
    if request.method == 'POST' and form.is_valid():
        obj = form.save()
        messages.success(request, f'Sede «{obj.nombre}» guardada.')
        return redirect('panel:sedes')
    return render(request, 'panel/sede_form.html', {'form': form, 'obj': obj})


@empresa_requerida
@requiere_capacidad('empresas.sedes.manage')
@require_POST
def sede_eliminar(request, pk):
    obj = get_object_or_404(Sede, pk=pk, empresa=request.empresa)
    if obj.membresias.exists():
        messages.error(request, f'«{obj.nombre}» tiene miembros; muévelos a otra sede o desactívala.')
    else:
        obj.delete()
        messages.success(request, f'Sede «{obj.nombre}» eliminada.')
    return redirect('panel:sedes')


@empresa_requerida
@requiere_capacidad('empresas.sedes.manage')
@require_POST
def sede_alternar(request, pk):
    obj = get_object_or_404(Sede, pk=pk, empresa=request.empresa)
    obj.activo = not obj.activo
    obj.save(update_fields=['activo'])
    messages.success(request, f'Sede «{obj.nombre}» {"activada" if obj.activo else "desactivada"}.')
    return redirect('panel:sedes')
