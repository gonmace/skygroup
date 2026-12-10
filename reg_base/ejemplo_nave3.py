"""Proyecto de ejemplo «Ampliación de planta de envasado – Nave 3» (SCZ.ED.2801): exportar, cargar y eliminar.

Es un proyecto completo de Reportes para mostrar el módulo: dos servicios (Obras civiles y Estructura metálica y
cubierta) con su equipo, línea base (con una actualización aprobada), 14 visitas de Supervisión Campo con sus
observaciones y fotos, 7 reportes de Supervisión Gabinete y 2 reportes ejecutivos.

    python manage.py cargar_ejemplo_nave3 <empresa>       # lo crea en la empresa
    python manage.py borrar_ejemplo_nave3 <empresa>       # elimina todo lo que creó (y sus fotos)
    python manage.py exportar_ejemplo_nave3 [--proyecto N]  # regenera los datos a partir de un proyecto existente

Los datos viven en `reg_base/datos_ejemplo/nave3/` (`datos.json` + fotos recomprimidas). Nada va por id: al cargar se
crean filas nuevas y se reescriben los ids que viajan dentro de los JSON (ítems, hitos, fotos, observaciones…), así que
funciona en cualquier base. Las personas se buscan por correo en la empresa; las que no existen se reemplazan por la
persona que se indique con `--usuario` (o el primer superusuario) y el equipo del servicio se arma solo con las que sí existen.
"""
import io
import json
import re
import uuid
from collections import Counter
from pathlib import Path

from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.core.files.base import ContentFile
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction

CARPETA = Path(__file__).resolve().parent / 'datos_ejemplo' / 'nave3'
CODIGO = 'SCZ.ED.2801'
# Marca con la que se crea todo lo que el script puede borrar (`legacy_source` del proyecto y de los contratistas de ejemplo).
# El borrado solo toca lo marcado: un proyecto real con el mismo código o nombre nunca se elimina.
MARCA = 'ejemplo-nave3'

# Orden de creación: cada modelo solo apunta a los anteriores (lo que no, se completa al final).
MODELOS = [
    'proyectos.Proyecto', 'proyectos.ProyectoUbicacion', 'proyectos.ServicioProyecto',
    'reg_base.ServicioReportes', 'reg_base.EquipoServicio',
    'reg_gabinete_base.ProyectoGabinete', 'reg_gabinete_base.ItemContrato', 'reg_gabinete_base.Hito',
    'reg_gabinete_base.LineaBase', 'reg_gabinete_base.OrdenCambio', 'reg_gabinete_base.ActualizacionBase',
    'reg_gabinete_base.PlanillaPago',
    'reg_construccion_base.RegConstruccionBase', 'reg_construccion_base.Hallazgo',
    'reg_construccion_base.SeguimientoHallazgo',
    'reg_gabinete_base.RegGabineteBase', 'reg_gabinete_base.ComentarioObservacion',
    'reg_fotos.Foto', 'reg_actividades.ImagenMapa', 'reg_actividades.DatoPaso',
    'reg_ejecutivo.ReporteEjecutivo',
]
REGISTROS = ('reg_construccion_base.RegConstruccionBase', 'reg_gabinete_base.RegGabineteBase')
GENERICOS = ('reg_fotos.Foto', 'reg_actividades.ImagenMapa', 'reg_actividades.DatoPaso')
RE_ETAPA = re.compile(r'^(hallazgo|seguimiento|gb_cierre)-(\d+)$')

# Compresión de las imágenes del ejemplo: lo más liviano que aún se lee bien en pantalla y en el PDF.
LADO_FOTO, CALIDAD_FOTO = 800, 40
LADO_MINIATURA, CALIDAD_MINIATURA = 200, 35
LADO_MAPA, CALIDAD_MAPA = 640, 45


def _modelo(label):
    return apps.get_model(label)


def _comprimir(datos, lado, calidad):
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(datos)) as img:
        img = ImageOps.exif_transpose(img)
        img.thumbnail((lado, lado), Image.LANCZOS)
        salida = io.BytesIO()
        img.convert('RGB').save(salida, format='JPEG', quality=calidad, optimize=True, progressive=True)
    return salida.getvalue()


# ── Exportar ────────────────────────────────────────────────────────────────────────────────────────────────
def _consultas(proyecto):
    from reg_construccion_base.models import RegConstruccionBase
    from reg_gabinete_base.models import RegGabineteBase
    p = proyecto
    ids = {l: list(_modelo(l).objects.filter(proyecto=p).values_list('pk', flat=True)) for l in REGISTROS}
    cts = {l: ContentType.objects.get_for_model(_modelo(l)) for l in REGISTROS}

    def por_registro(label):
        modelo, q = _modelo(label), None
        for l in REGISTROS:
            parte = modelo.objects.filter(content_type=cts[l], object_id__in=ids[l])
            q = parte if q is None else q | parte
        return q

    return {
        'proyectos.Proyecto': _modelo('proyectos.Proyecto')._base_manager.filter(pk=p.pk),
        'proyectos.ProyectoUbicacion': _modelo('proyectos.ProyectoUbicacion').objects.filter(proyecto=p),
        'proyectos.ServicioProyecto': _modelo('proyectos.ServicioProyecto')._base_manager.filter(proyecto=p),
        'reg_base.ServicioReportes': _modelo('reg_base.ServicioReportes').objects.filter(servicio__proyecto=p),
        'reg_base.EquipoServicio': _modelo('reg_base.EquipoServicio').objects.filter(servicio__servicio__proyecto=p),
        'reg_gabinete_base.ProyectoGabinete': _modelo('reg_gabinete_base.ProyectoGabinete').objects.filter(proyecto=p),
        'reg_gabinete_base.ItemContrato': _modelo('reg_gabinete_base.ItemContrato').objects.filter(base__proyecto=p),
        'reg_gabinete_base.Hito': _modelo('reg_gabinete_base.Hito').objects.filter(base__proyecto=p),
        'reg_gabinete_base.LineaBase': _modelo('reg_gabinete_base.LineaBase').objects.filter(base__proyecto=p),
        'reg_gabinete_base.OrdenCambio': _modelo('reg_gabinete_base.OrdenCambio').objects.filter(base__proyecto=p),
        'reg_gabinete_base.ActualizacionBase':
            _modelo('reg_gabinete_base.ActualizacionBase').objects.filter(base__proyecto=p),
        'reg_gabinete_base.PlanillaPago': _modelo('reg_gabinete_base.PlanillaPago').objects.filter(base__proyecto=p),
        'reg_construccion_base.RegConstruccionBase': RegConstruccionBase._base_manager.filter(proyecto=p),
        'reg_construccion_base.Hallazgo': _modelo('reg_construccion_base.Hallazgo')._base_manager.filter(proyecto=p),
        'reg_construccion_base.SeguimientoHallazgo':
            _modelo('reg_construccion_base.SeguimientoHallazgo').objects.filter(hallazgo__proyecto=p),
        'reg_gabinete_base.RegGabineteBase': RegGabineteBase._base_manager.filter(proyecto=p),
        'reg_gabinete_base.ComentarioObservacion':
            _modelo('reg_gabinete_base.ComentarioObservacion').objects.filter(hallazgo__proyecto=p),
        'reg_fotos.Foto': por_registro('reg_fotos.Foto'),
        'reg_actividades.ImagenMapa': por_registro('reg_actividades.ImagenMapa'),
        'reg_actividades.DatoPaso': por_registro('reg_actividades.DatoPaso'),
        'reg_ejecutivo.ReporteEjecutivo': _modelo('reg_ejecutivo.ReporteEjecutivo').objects.filter(proyecto=p),
    }


def exportar(proyecto_pk, salida=print):
    from empresas.models import Contratista
    from proyectos.models import Proyecto
    proyecto = Proyecto._base_manager.get(pk=proyecto_pk)
    consultas = _consultas(proyecto)
    CARPETA.mkdir(parents=True, exist_ok=True)
    for viejo in (CARPETA / 'fotos').glob('*') if (CARPETA / 'fotos').exists() else []:
        viejo.unlink()
    (CARPETA / 'fotos').mkdir(exist_ok=True)
    contratistas, registros, bytes_total = {}, {}, 0
    for label in MODELOS:
        modelo, filas = _modelo(label), []
        for obj in consultas[label].order_by('pk'):
            fila = {'k': obj.pk, 'f': {}}
            for f in modelo._meta.concrete_fields:
                if f.primary_key or f.name in ('empresa', 'content_type', 'object_id'):
                    continue
                if f.name in ('imagen', 'miniatura'):
                    continue
                valor = f.value_from_object(obj)
                if f.is_relation:
                    fila['f'][f.name] = _referencia(f, getattr(obj, f.name), contratistas)
                else:
                    fila['f'][f.name] = json.loads(json.dumps(valor, cls=DjangoJSONEncoder))
            for m2m in modelo._meta.many_to_many:
                fila.setdefault('m2m', {})[m2m.name] = list(getattr(obj, m2m.name).values_list('pk', flat=True))
            if label in GENERICOS:
                reg = obj.registro
                fila['f']['registro'] = [reg._meta.label, reg.pk]
            if label in ('reg_fotos.Foto', 'reg_actividades.ImagenMapa'):
                bytes_total += _exportar_archivos(label, obj, fila)
            filas.append(fila)
        registros[label] = filas
        salida(f'  {label}: {len(filas)}')
    tipo = proyecto.tipo
    datos = {'version': 1, 'proyecto_codigo': proyecto.codigo,
             'tipo': {'nombre': tipo.nombre, 'descripcion': tipo.descripcion, 'orden': tipo.orden},
             'contratistas': list(contratistas.values()), 'registros': registros}
    with open(CARPETA / 'datos.json', 'w', encoding='utf-8') as fh:
        json.dump(datos, fh, ensure_ascii=False, separators=(',', ':'))
    peso = sum(f.stat().st_size for f in CARPETA.rglob('*') if f.is_file())
    salida(f'Imágenes: {bytes_total / 1024:.0f} KB · carpeta completa: {peso / 1024:.0f} KB')


def _referencia(campo, destino, contratistas):
    if destino is None:
        return None
    label = destino._meta.label
    if label in MODELOS:
        return {'r': [label, destino.pk]}
    if label == 'cuentas.User':
        return {'u': destino.email}
    if label == 'cuentas.Membresia':
        return {'m': destino.user.email}
    if label == 'empresas.Contratista':
        contratistas[destino.codigo] = {'codigo': destino.codigo, 'nombre': destino.nombre, 'activo': destino.activo}
        return {'c': destino.codigo}
    if label == 'proyectos.TipoProyecto':
        return {'t': destino.nombre}
    raise ValueError(f'Relación no prevista: {campo.model._meta.label}.{campo.name} → {label}')


def _exportar_archivos(label, obj, fila):
    """Guarda la imagen (y la miniatura) recomprimidas y anota sus nombres. Devuelve los bytes escritos."""
    total, archivos = 0, {}
    nombre_original = Path(obj.imagen.name).name.split('-', 1)[-1]
    with obj.imagen.open('rb') as fh:
        crudo = fh.read()
    if label == 'reg_actividades.ImagenMapa':
        datos, base = _comprimir(crudo, LADO_MAPA, CALIDAD_MAPA), f'mapa-{obj.pk}'
    else:
        datos, base = _comprimir(crudo, LADO_FOTO, CALIDAD_FOTO), f'foto-{obj.pk}'
        if obj.miniatura:
            with obj.miniatura.open('rb') as fh:
                mini = _comprimir(fh.read(), LADO_MINIATURA, CALIDAD_MINIATURA)
            (CARPETA / 'fotos' / f'{base}-m.jpg').write_bytes(mini)
            archivos['miniatura'] = f'fotos/{base}-m.jpg'
            total += len(mini)
    (CARPETA / 'fotos' / f'{base}.jpg').write_bytes(datos)
    archivos['imagen'] = f'fotos/{base}.jpg'
    archivos['nombre'] = Path(nombre_original).stem[:80] + '.jpg'
    fila['archivos'] = archivos
    return total + len(datos)


# ── Cargar ──────────────────────────────────────────────────────────────────────────────────────────────────
class _Cargador:
    def __init__(self, empresa, usuario_email, dry_run, salida):
        from cuentas.models import User
        self.empresa, self.dry_run, self.salida = empresa, dry_run, salida
        self.mapas = {label: {} for label in MODELOS}
        self.pendientes = []           # (label, pk nuevo, campo, label destino, pk original)
        self.archivos_escritos = []    # para limpiar si algo falla
        self.contratistas, self.avisos, self.conteo = {}, Counter(), Counter()
        self.series = {}
        self._usuarios = {}
        self.fallback = None
        if usuario_email:
            self.fallback = User.objects.filter(email__iexact=usuario_email).first()
            if not self.fallback:
                raise ValueError(f'No existe el usuario «{usuario_email}».')
        else:
            self.fallback = (User.objects.filter(is_superuser=True, is_active=True).order_by('pk').first()
                             or User.objects.filter(membresias__empresa=empresa).order_by('pk').first())
        if not self.fallback:
            raise ValueError('No hay a quién atribuir los reportes: indica un usuario con --usuario.')

    # Personas ----------------------------------------------------------------------------------------
    def usuario(self, email, nulo):
        from cuentas.models import User
        if email not in self._usuarios:
            self._usuarios[email] = User.objects.filter(email__iexact=email).first()
        u = self._usuarios[email]
        if u:
            return u.pk
        self.avisos[f'persona sin cuenta: {email}'] += 1
        return None if nulo else self.fallback.pk

    def membresia(self, email):
        from cuentas.models import Membresia
        m = Membresia.objects.filter(empresa=self.empresa, user__email__iexact=email, activa=True).first()
        if not m:
            self.avisos[f'sin membresía en la empresa: {email}'] += 1
        return m.pk if m else None

    # Ids que viajan dentro de los JSON ---------------------------------------------------------------
    def _mapa(self, label, valor, conservar_tipo=True):
        nuevo = self.mapas[label].get(int(valor))
        if nuevo is None:
            self.avisos[f'id sin correspondencia en {label.split(".")[-1]}'] += 1
            return valor
        return type(valor)(nuevo) if conservar_tipo and not isinstance(valor, bool) else nuevo

    def remapear(self, label, kw, rec):
        if label == 'reg_gabinete_base.LineaBase':
            datos = kw['datos']
            for it in datos.get('items', []):
                it['id'] = self._mapa('reg_gabinete_base.ItemContrato', it['id'])
            for h in datos.get('hitos', []):
                h['id'] = self._mapa('reg_gabinete_base.Hito', h['id'])
                h['items'] = [self._mapa('reg_gabinete_base.ItemContrato', i) for i in h.get('items', [])]
        elif label == 'reg_gabinete_base.OrdenCambio':
            for it in kw['items'] or []:
                if it.get('item'):
                    it['item'] = self._mapa('reg_gabinete_base.ItemContrato', it['item'])
        elif label == 'reg_fotos.Foto':
            m = RE_ETAPA.match(kw['etapa'])
            if m:
                nuevo = self._mapa('reg_construccion_base.Hallazgo', int(m.group(2)))
                kw['etapa'] = f'{m.group(1)}-{nuevo}'
        elif label == 'reg_actividades.DatoPaso':
            self._remapear_paso(kw['paso_nombre'], kw['datos'])
        elif label == 'reg_ejecutivo.ReporteEjecutivo':
            kw['fuentes'] = {str(self._mapa('proyectos.ServicioProyecto', k)):
                             self._mapa('reg_gabinete_base.RegGabineteBase', v) for k, v in (kw['fuentes'] or {}).items()}
            kw['cambios_mostrados'] = [self._mapa('reg_gabinete_base.OrdenCambio', i) for i in kw['cambios_mostrados'] or []]
            kw['bases_mostradas'] = [self._mapa('reg_gabinete_base.LineaBase', i) for i in kw['bases_mostradas'] or []]
            datos = kw['datos'] or {}
            for clave in ('fotos_orden', 'fotos_excluidas'):
                if datos.get(clave):
                    datos[clave] = [self._mapa('reg_fotos.Foto', i) for i in datos[clave]]

    def _remapear_paso(self, paso, datos):
        if paso == 'gb_anexos':
            w = datos.get('fotos_campo_widget') or {}
            w['fotos'] = [self._mapa('reg_fotos.Foto', i) for i in w.get('fotos', [])]
        elif paso == 'gb_avance_fisico':
            w = datos.get('avance_items_widget') or {}
            w['items'] = {str(self._mapa('reg_gabinete_base.ItemContrato', k)): v for k, v in (w.get('items') or {}).items()}
        elif paso == 'cb_seguimiento':
            for it in (datos.get('seguimiento_widget') or {}).get('items', []):
                if it.get('hallazgo'):
                    it['hallazgo'] = self._mapa('reg_construccion_base.Hallazgo', it['hallazgo'])

    # Construcción de cada fila -----------------------------------------------------------------------
    def kwargs(self, label, rec):
        modelo = _modelo(label)
        kw, diferidos = {}, []
        for nombre, valor in rec['f'].items():
            if nombre == 'registro':
                continue
            f = modelo._meta.get_field(nombre)
            if not f.is_relation:
                kw[nombre] = f.to_python(valor)
                if nombre == 'serie':   # identifica una serie de revisiones y es única en toda la base: serie nueva
                    kw[nombre] = self.series.setdefault(valor, uuid.uuid4())
                continue
            if valor is None:
                kw[f.attname] = None
            elif 'r' in valor:
                destino, pk = valor['r']
                nuevo = self.mapas[destino].get(pk)
                if nuevo is None:
                    kw[f.attname] = None
                    diferidos.append((f.attname, destino, pk))
                else:
                    kw[f.attname] = nuevo
            elif 'u' in valor:
                kw[f.attname] = self.usuario(valor['u'], f.null)
            elif 'm' in valor:
                kw[f.attname] = self.membresia(valor['m'])
                if kw[f.attname] is None and not f.null:
                    return None, []
            elif 'c' in valor:
                kw[f.attname] = self.contratistas[valor['c']]
            elif 't' in valor:
                kw[f.attname] = self.tipo_id
        return kw, diferidos

    def crear(self, label, rec):
        modelo = _modelo(label)
        kw, diferidos = self.kwargs(label, rec)
        if kw is None:
            self.conteo[f'{label} (omitido)'] += 1
            return
        self.remapear(label, kw, rec)
        if any(f.name == 'empresa' for f in modelo._meta.concrete_fields):
            kw['empresa_id'] = self.empresa.pk
        if label == 'proyectos.Proyecto':
            kw['legacy_source'] = MARCA
        if label in GENERICOS:
            etiqueta, pk = rec['f']['registro']
            kw['content_type'] = ContentType.objects.get_for_model(_modelo(etiqueta))
            kw['object_id'] = self.mapas[etiqueta][pk]
        obj = modelo(**kw)
        if 'archivos' in rec:
            self._archivos(label, obj, rec['archivos'])
        modelo._base_manager.bulk_create([obj])     # sin save(): conserva números y fechas del ejemplo
        # Las fechas automáticas (auto_now…) se pusieron «ahora»: se devuelven a las del ejemplo.
        auto = {f.name: f.to_python(rec['f'][f.name]) for f in modelo._meta.concrete_fields
                if getattr(f, 'auto_now', False) or getattr(f, 'auto_now_add', False)}
        if auto:
            modelo._base_manager.filter(pk=obj.pk).update(**auto)
        self.mapas[label][rec['k']] = obj.pk
        self.conteo[label] += 1
        for campo, destino, pk in diferidos:
            self.pendientes.append((label, obj.pk, campo, destino, pk))
        for nombre, ids in rec.get('m2m', {}).items():
            relacionado = modelo._meta.get_field(nombre).related_model._meta.label
            getattr(obj, nombre).set([self.mapas[relacionado][i] for i in ids if i in self.mapas[relacionado]])

    def _archivos(self, label, obj, archivos):
        obj.tamano = None
        nombre = archivos['nombre']
        datos = (CARPETA / archivos['imagen']).read_bytes()
        if hasattr(obj, 'tamano'):
            obj.tamano = len(datos)
        if self.dry_run:
            return
        obj.imagen.save(nombre, ContentFile(datos), save=False)
        self.archivos_escritos.append(obj.imagen)
        if archivos.get('miniatura'):
            obj.miniatura.save(Path(nombre).stem + '.jpg', ContentFile((CARPETA / archivos['miniatura']).read_bytes()),
                               save=False)
            self.archivos_escritos.append(obj.miniatura)

    def limpiar_archivos(self):
        for campo in self.archivos_escritos:
            try:
                campo.delete(save=False)
            except Exception:
                pass


def cargar(slug, usuario=None, dry_run=False, salida=print):
    """Crea el proyecto de ejemplo en la empresa. Devuelve el Proyecto (o None en dry-run)."""
    from empresas.models import Contratista, Empresa
    from proyectos.models import Proyecto, TipoProyecto
    try:
        empresa = Empresa.objects.get(slug=slug)
    except Empresa.DoesNotExist:
        raise ValueError(f'No existe la empresa «{slug}».')
    datos = json.loads((CARPETA / 'datos.json').read_text(encoding='utf-8'))
    if Proyecto._base_manager.filter(empresa=empresa, codigo__iexact=datos['proyecto_codigo']).exists():
        raise ValueError(f'«{empresa}» ya tiene un proyecto con el código {datos["proyecto_codigo"]}: '
                         f'bórralo antes con borrar_ejemplo_nave3.')
    c = _Cargador(empresa, usuario, dry_run, salida)
    try:
        with transaction.atomic():
            t = datos['tipo']
            c.tipo_id = TipoProyecto.objects.get_or_create(
                empresa=empresa, nombre=t['nombre'], defaults={'descripcion': t['descripcion'], 'orden': t['orden']})[0].pk
            for ct in datos['contratistas']:
                c.contratistas[ct['codigo']] = Contratista.objects.get_or_create(
                    empresa=empresa, codigo__iexact=ct['codigo'], is_deleted=False,
                    defaults={'codigo': ct['codigo'], 'nombre': ct['nombre'], 'activo': ct['activo'],
                              'legacy_source': MARCA})[0].pk
            for label in MODELOS:
                for rec in datos['registros'][label]:
                    c.crear(label, rec)
            for label, pk, campo, destino, orig in c.pendientes:
                nuevo = c.mapas[destino].get(orig)
                if nuevo:
                    _modelo(label)._base_manager.filter(pk=pk).update(**{campo: nuevo})
            if dry_run:
                transaction.set_rollback(True)
    except Exception:
        c.limpiar_archivos()
        raise
    for label, n in c.conteo.items():
        salida(f'  {label}: {n}')
    for aviso, n in c.avisos.items():
        salida(f'  aviso · {aviso} ({n})')
    from . import tipos
    for clave, nombre in (('construccion-base', 'Supervisión Campo'), ('gabinete-base', 'Supervisión Gabinete')):
        if not tipos.esta_habilitado(empresa, clave):
            salida(f'  aviso · «{nombre}» no está habilitado en {empresa}: actívalo en Reportes → Configuración '
                   f'para ver los reportes del ejemplo.')
    if dry_run:
        return None
    return Proyecto._base_manager.get(pk=next(iter(c.mapas['proyectos.Proyecto'].values())))


# ── Eliminar ────────────────────────────────────────────────────────────────────────────────────────────────
def _ajenos(proyecto):
    """Qué más, fuera del ejemplo, quedaría borrado o modificado al eliminar el proyecto (debe salir vacío)."""
    from django.db.models import ProtectedError
    from django.db.models.deletion import Collector
    propios = set(MODELOS)
    c = Collector(using='default')
    try:
        c.collect([proyecto])
    except ProtectedError as exc:
        return Counter({f'protegido por {o._meta.label}': 1 for o in exc.protected_objects})
    ajenos = Counter()
    for modelo, objs in c.data.items():
        if modelo._meta.label not in propios:
            ajenos[modelo._meta.label] += len(objs)
    for qs in c.fast_deletes:
        if qs.model._meta.label not in propios and not qs.model._meta.auto_created:
            n = qs.count()
            if n:
                ajenos[qs.model._meta.label] += n
    return +ajenos


def borrar(slug, dry_run=False, salida=print):
    """Elimina de UNA empresa el proyecto de ejemplo (el cargado por este script, marcado con `MARCA`), con todo lo que
    cuelga de él: reportes, observaciones, fotos y archivos. Se niega si algo ajeno al ejemplo dependiera del proyecto."""
    from empresas.models import Contratista, Empresa
    from proyectos.models import Proyecto
    from reg_actividades.models import ImagenMapa
    try:
        empresa = Empresa.objects.get(slug=slug)
    except Empresa.DoesNotExist:
        raise ValueError(f'No existe la empresa «{slug}».')
    todos = Proyecto._base_manager.filter(empresa=empresa, codigo__iexact=CODIGO)
    proyectos = list(todos.filter(legacy_source=MARCA))
    if not proyectos:
        extra = (f' Hay un proyecto con el código {CODIGO} que NO lo cargó este script, y no se toca.'
                 if todos.exists() else '')
        salida(f'«{empresa}» no tiene el proyecto de ejemplo cargado por el script: no hay nada que borrar.{extra}')
        return Counter()
    for p in proyectos:
        ajenos = _ajenos(p)
        if ajenos:
            raise ValueError('No se borra: el proyecto tiene datos que no son del ejemplo (' + ', '.join(
                f'{k}: {v}' for k, v in ajenos.items()) + '). Retíralos o elimina el proyecto a mano.')
    datos = json.loads((CARPETA / 'datos.json').read_text(encoding='utf-8'))
    n = Counter()
    modelos = {l: _modelo(l) for l in MODELOS}
    ct_campo = ContentType.objects.get_for_model(modelos['reg_construccion_base.RegConstruccionBase'])
    ct_gab = ContentType.objects.get_for_model(modelos['reg_gabinete_base.RegGabineteBase'])
    for p in proyectos:
        reg_c = modelos['reg_construccion_base.RegConstruccionBase']._base_manager.filter(proyecto=p)
        reg_g = modelos['reg_gabinete_base.RegGabineteBase']._base_manager.filter(proyecto=p)
        ids_c, ids_g = list(reg_c.values_list('pk', flat=True)), list(reg_g.values_list('pk', flat=True))
        n['proyectos'] += 1
        n['reportes de campo'] += len(ids_c)
        n['reportes de gabinete'] += len(ids_g)
        n['observaciones'] += modelos['reg_construccion_base.Hallazgo']._base_manager.filter(proyecto=p).count()
        n['reportes ejecutivos'] += modelos['reg_ejecutivo.ReporteEjecutivo'].objects.filter(proyecto=p).count()
        n['fotos'] += (modelos['reg_fotos.Foto'].objects.filter(content_type=ct_campo, object_id__in=ids_c).count()
                       + modelos['reg_fotos.Foto'].objects.filter(content_type=ct_gab, object_id__in=ids_g).count())
        if dry_run:
            continue
        with transaction.atomic():
            modelos['reg_ejecutivo.ReporteEjecutivo'].objects.filter(proyecto=p).delete()
            modelos['reg_gabinete_base.ComentarioObservacion'].objects.filter(hallazgo__proyecto=p).delete()
            for r in reg_g:
                r.delete()                       # arrastra SUS fotos (y archivos) y SUS datos de pasos
            modelos['reg_gabinete_base.ProyectoGabinete'].objects.filter(proyecto=p).delete()
            Hallazgo = modelos['reg_construccion_base.Hallazgo']
            Hallazgo._base_manager.filter(proyecto=p).update(origen=None, cerrado_en=None)
            modelos['reg_construccion_base.SeguimientoHallazgo'].objects.filter(hallazgo__proyecto=p).delete()
            Hallazgo._base_manager.filter(proyecto=p).delete()
            for r in ImagenMapa.objects.filter(content_type=ct_campo, object_id__in=ids_c):
                r.delete()
            for r in reg_c:
                r.delete()
            Proyecto._base_manager.filter(pk=p.pk, legacy_source=MARCA).delete()
    if not dry_run:
        # Contratistas de ejemplo: solo los que creó el script (marcados), de esta empresa y que nadie usa.
        from django.db.models import ProtectedError
        for ct in datos['contratistas']:
            for c in Contratista.objects.filter(empresa=empresa, codigo__iexact=ct['codigo'], legacy_source=MARCA,
                                                membresias__isnull=True):
                try:
                    with transaction.atomic():
                        c.delete()
                    n['contratistas'] += 1
                except ProtectedError:
                    pass
    for k, v in n.items():
        salida(f'  {k}: {v}')
    return n
