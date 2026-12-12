"""PDF «Reporte de Supervisión de campo» (Supervisión Campo), pensado para dirección y gerencia: resumen en cifras
en la primera página, después el detalle y al final el anexo fotográfico. Usa el color de la empresa.

Reutiliza la hoja de estilos y los ayudantes de imagen del reporte de Construcción; añade `reporte_cb.css` para
hallazgos y firmas. Las imágenes viajan incrustadas (data URI): nada se pide por red."""
import re
from pathlib import Path

from django.contrib.contenttypes.models import ContentType
from django.db.models import Prefetch, Q
from django.template.loader import render_to_string
from django.utils import timezone

from reg_actividades import mapas
from reg_actividades.models import DatoPaso
from reg_construccion.pdf.reporte import CSS, _buscar, _data_uri, _decimal, _dms, _logo_data_uri, logo_proveedor
from proyectos.campos import campos_de
from reg_fotos.models import Foto

from ..models import Hallazgo, RegConstruccionBase, SeguimientoHallazgo

CSS_CB = Path(__file__).with_name('reporte_cb.css')
SECCIONES_FOTOS = (('actividades', 'Actividades'), ('hallazgos', 'Observaciones'), ('seguimiento', 'Verificación'),
                   ('libro', 'Libro de obras'))
SEVERIDADES = (('critica', 'Crítica'), ('mayor', 'Mayor'), ('menor', 'Menor'))
ORDEN_SEVERIDAD = {clave: n for n, (clave, _) in enumerate(SEVERIDADES)}
COLOR_POR_DEFECTO = '#1e3a5f'   # azul marino, si la empresa no tiene color primario
MAPA_MINIMO, MAPA_MAXIMO, MAPA_POR_DEFECTO = 140, 520, 230   # alto del mapa, en puntos


def _dato(registro, ct, paso):
    return DatoPaso.objects.filter(content_type=ct, object_id=registro.pk, paso_nombre=paso).first()


def _lista(registro, ct, paso):
    return [str(i) for i in (_buscar(_dato(registro, ct, paso), 'entradas') or []) if str(i).strip()]


def _fotos(registro, ct, etapas, desde, leyendas=None):
    """Fotos de una o varias etapas, numeradas «Imagen n» desde `desde`. `leyendas`: {etapa: prefijo}."""
    salida = []
    leyendas = leyendas or {}
    qs = Foto.objects.filter(content_type=ct, object_id=registro.pk, etapa__in=etapas).order_by('etapa', 'orden', 'id')
    for n, p in enumerate(qs, start=desde):
        uri, orientacion = _data_uri(p.imagen)
        if uri is None:
            continue
        texto = (p.descripcion or '').strip()
        prefijo = leyendas.get(p.etapa, '')
        texto = f'{prefijo}: {texto}'.strip(': ') if prefijo else texto
        salida.append({
            'url': uri, 'orientation': orientacion,
            'descripcion': f'Imagen {n}: {texto}' if texto else f'Imagen {n}',
            'exif_datetime': f'{timezone.localtime(p.exif_fecha):%d/%m/%Y %H:%M}' if p.exif_fecha else None,
            'exif_lat': round(p.exif_lat, 6) if p.exif_lat is not None else None,
            'exif_lon': round(p.exif_lon, 6) if p.exif_lon is not None else None,
        })
    return salida


def secciones_con_fotos(registro):
    ct = ContentType.objects.get_for_model(RegConstruccionBase)
    etapas = set(Foto.objects.filter(content_type=ct, object_id=registro.pk).values_list('etapa', flat=True))
    prefijos = {'hallazgos': 'hallazgo-', 'seguimiento': 'seguimiento-'}
    return [{'key': k, 'label': l} for k, l in SECCIONES_FOTOS
            if f'cb_{k}' in etapas or (k in prefijos and any(e.startswith(prefijos[k]) for e in etapas))]


def nombre_archivo(registro):
    def limpio(s):
        return re.sub(r'[\\/:*?"<>|]', '', str(s or '')).strip()
    p = registro.proyecto
    partes = [limpio(p.codigo) if p else '', f'visita{registro.numero}', f'rev{registro.rev_numero}',
              registro.fecha.strftime('%Y%m%d')]
    if not registro.concluido:
        partes.append('borrador')
    return '-'.join(x for x in partes if x) + '.pdf'


def _estado_a_la_fecha(hallazgo, numero):
    """Estado que tenía el hallazgo al terminar la visita N° `numero`, aunque después haya cambiado.
    Usa `hallazgo.historial`: sus seguimientos válidos en orden de visita."""
    hasta = [s for s in hallazgo.historial if s.visita.numero <= numero]
    if hasta:
        ultimo = hasta[-1]
        return ultimo.estado_previo if ultimo.estado == SeguimientoHallazgo.Resultado.SIN_CAMBIOS else ultimo.estado
    despues = [s for s in hallazgo.historial if s.visita.numero > numero]
    if despues:
        return despues[0].estado_previo
    if hallazgo.estado == Hallazgo.Estado.CERRADO and hallazgo.cerrado_en and hallazgo.cerrado_en.numero > numero:
        return Hallazgo.Estado.ABIERTO.value
    return hallazgo.estado


def _inicio_contrato(registro):
    if not registro.servicio_id:
        return None
    from reg_gabinete_base.models import ProyectoGabinete
    return ProyectoGabinete.objects.filter(servicio_id=registro.servicio_id).values_list('fecha_inicio', flat=True).first()


def _observaciones_proyecto(registro):
    """Hallazgos del proyecto hasta esta visita, vistos A LA FECHA DE LA VISITA (estado, vencimiento y antigüedad),
    para que el reporte reimpreso diga lo mismo que el día en que se emitió. Cada uno lleva `estado_fecha`,
    `estado_texto`, `vencido_fecha` y `dias_abierto`."""
    historial = (SeguimientoHallazgo.objects.filter(visita__is_deleted=False)
                 .select_related('visita').order_by('visita__numero', 'visita__rev_numero'))
    qs = (Hallazgo.objects.filter(empresa_id=registro.empresa_id, proyecto_id=registro.proyecto_id, is_deleted=False)
          .filter(Q(visita=registro) | Q(visita__is_deleted=False, visita__rev_vigente=True,
                                         visita__numero__lt=registro.numero))
          .select_related('visita', 'cerrado_en').prefetch_related(Prefetch('seguimientos', queryset=historial))
          .order_by('numero'))
    nombres = dict(Hallazgo.Estado.choices)
    salida = []
    for h in qs:
        # Valen las revisiones vigentes y la propia visita (que puede ser una revisión ya reemplazada).
        h.historial = [s for s in h.seguimientos.all() if s.visita_id == registro.pk
                       or (s.visita.rev_vigente and s.visita.numero != registro.numero)]
        h.estado_fecha = _estado_a_la_fecha(h, registro.numero)
        h.estado_texto = nombres.get(h.estado_fecha, h.estado_fecha)
        h.vencido_fecha = bool(h.plazo and h.plazo < registro.fecha and h.estado_fecha != Hallazgo.Estado.CERRADO)
        h.cerrado_el = None
        if h.estado_fecha == Hallazgo.Estado.CERRADO:
            cierres = [s.visita.fecha for s in h.historial if s.visita.numero <= registro.numero
                       and s.estado == SeguimientoHallazgo.Resultado.CERRADO]
            h.cerrado_el = cierres[-1] if cierres else h.cerrado_fecha
        h.dias_abierto = max(((h.cerrado_el or registro.fecha) - h.visita.fecha).days, 0)
        # Lo que se constató en ESTA visita sobre un hallazgo anterior.
        h.verificacion = next((s for s in h.historial if s.visita_id == registro.pk), None)
        salida.append(h)
    return salida


def _por_severidad(hallazgos):
    return [{'clave': k, 'nombre': n, 'n': sum(1 for h in hallazgos if h.severidad == k)} for k, n in SEVERIDADES]


def _resumen(nuevas, anteriores, seguimientos):
    """Cifras del resumen. `nuevas` son las de esta visita; `anteriores`, todas las de visitas previas."""
    estados = [h.estado_fecha for h in anteriores]
    return {
        'nuevas': len(nuevas), 'nuevas_severidad': _por_severidad(nuevas),
        'anteriores': len(anteriores),
        'abiertas': estados.count(Hallazgo.Estado.ABIERTO),
        'en_proceso': estados.count(Hallazgo.Estado.EN_PROCESO),
        'cerradas': estados.count(Hallazgo.Estado.CERRADO),
        'vencidas': sum(1 for h in anteriores if h.vencido_fecha),
        'verificadas': len(seguimientos),
    }


def _colores_pdf(empresa):
    """Color de la empresa para el reporte: el pleno, su versión legible como texto y la tinta que va encima."""
    color = (getattr(empresa, 'color_primario', '') or '').strip()
    if not re.fullmatch(r'#[0-9A-Fa-f]{6}', color):
        color = COLOR_POR_DEFECTO
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]

    def luminancia(canales):
        lineales = [c / 3294.6 if c <= 10 else ((c / 255 + .055) / 1.055) ** 2.4 for c in canales]
        return .2126 * lineales[0] + .7152 * lineales[1] + .0722 * lineales[2]

    oscuro = list(rgb)
    while luminancia(oscuro) > .18:   # los títulos van sobre blanco: un color claro se oscurece hasta leerse
        oscuro = [int(c * .9) for c in oscuro]
    return {
        'color': color,
        'texto': '#%02x%02x%02x' % tuple(oscuro),
        'tinta': '#111111' if luminancia(rgb) > .3 else '#ffffff',
    }


def _ficha_proyecto(empresa, proyecto, servicio=None):
    """[(etiqueta, valor)] del cuadro «Proyecto»: solo los campos que la empresa tiene habilitados, con sus nombres
    (nombre, fase y estado se usan siempre). Los datos de la cartera de inversión (gestión, tipo de inversión,
    solicitante, cuenta y presupuesto) y el tipo del proyecto NO van en el reporte. Un campo habilitado sin dato sale con «—».
    El Estado es el del `servicio` del reporte (o el del proyecto si no tiene uno propio)."""
    if proyecto is None:
        return []
    campos = campos_de(empresa)

    def configurables(*claves):
        return [(campos[c]['nombre'], getattr(proyecto, c)) for c in claves if campos[c]['usar']]

    if servicio is not None:
        fecha_estado, estado_txt = servicio.estado_origen[0], servicio.estado_efectivo_info['nombre']
    else:
        fecha_estado, estado_txt = proyecto.fecha_estado, proyecto.get_estado_display()
    estado_desde = f' desde {fecha_estado:%d/%m/%Y}' if fecha_estado else ''
    filas = [('Nombre', proyecto.nombre),
             *configurables('codigo', 'codigo_operador'),
             ('Fase', proyecto.fase_info['nombre'] if proyecto.fase else ''),
             ('Estado', f'{estado_txt}{estado_desde}'),
             *configurables('region', 'comuna', 'ciudad')]
    return [(etiqueta, '—' if valor in (None, '') else str(valor)) for etiqueta, valor in filas]


def _descripcion_proyecto(empresa, proyecto):
    """{etiqueta, texto} de la descripción del proyecto (va a todo el ancho, antes del resumen); None si la empresa
    no usa el campo."""
    campo = campos_de(empresa)['descripcion']
    if proyecto is None or not campo['usar']:
        return None
    return {'etiqueta': campo['nombre'], 'texto': proyecto.descripcion.strip() or '—'}


def contexto(registro, columnas):
    """`columnas`: {'actividades'|'hallazgos'|'seguimiento'|'libro': 1 | 2}."""
    p = registro.proyecto
    ct = ContentType.objects.get_for_model(RegConstruccionBase)
    # Días transcurridos del proyecto: desde el inicio del contrato del servicio (orden de proceder, si su línea base
    # de Gabinete ya lo fijó); si no, desde la primera visita.
    inicio = _inicio_contrato(registro) or (
        RegConstruccionBase.objects.filter(proyecto=p, empresa=registro.empresa, is_deleted=False)
        .order_by('fecha').values_list('fecha', flat=True).first())
    ubic = (_dato(registro, ct, 'cb_datos').datos if _dato(registro, ct, 'cb_datos') else {}).get('ubicacion_widget') or {}
    lat, lon = ubic.get('lat'), ubic.get('lon')
    imagen = mapas.mapa_ubicacion(registro, 'cb_datos', ubic)            # solo si se marcó incluirla
    mapa_llegada = _data_uri(imagen.imagen)[0] if imagen else None
    plat, plon = p.coordenada_principal if p else (None, None)
    con_gps = lat not in (None, '') and lon not in (None, '')
    precision = ubic.get('accuracy') if con_gps else None
    if not con_gps:
        lat, lon = plat, plon
    lat = float(lat) if lat not in (None, '') else None
    lon = float(lon) if lon not in (None, '') else None

    d_datos, d_rec = _dato(registro, ct, 'cb_datos'), _dato(registro, ct, 'cb_recursos')
    hallazgos = list(registro.hallazgos.filter(is_deleted=False).order_by('numero'))
    seguimientos = list(SeguimientoHallazgo.objects.filter(visita=registro).select_related('hallazgo__visita')
                        .order_by('hallazgo__numero'))
    observaciones = _observaciones_proyecto(registro)
    de_la_visita = [h for h in observaciones if h.visita_id == registro.pk]
    # Las de visitas anteriores: primero las pendientes, por severidad y plazo. Las de esta visita no van aquí:
    # aparecen en el reporte siguiente. Una ya cerrada en una visita ANTERIOR y sin nada que decir en esta no se
    # muestra (su cierre está en el reporte de esa visita).
    anteriores = sorted((h for h in observaciones if h.visita_id != registro.pk
                         and not (h.estado_fecha == Hallazgo.Estado.CERRADO and h.verificacion is None)),
                        key=lambda h: (h.estado_fecha == Hallazgo.Estado.CERRADO, ORDEN_SEVERIDAD.get(h.severidad, 9),
                                       h.plazo is None, h.plazo.toordinal() if h.plazo else 0, h.numero))
    sin_hallazgos = bool(_buscar(_dato(registro, ct, 'cb_hallazgos'), 'sin_hallazgos'))

    # Las imágenes se numeran en el orden en que se leen: las de observaciones, verificación y libro de obras van en
    # su capítulo; las de actividades, en el anexo del final.
    et_hal = ['cb_hallazgos'] + [h.etapa_fotos for h in hallazgos]
    f_hal = _fotos(registro, ct, et_hal, 1, {h.etapa_fotos: h.codigo for h in hallazgos})
    et_seg = ['cb_seguimiento'] + [s.etapa_fotos for s in seguimientos]
    f_seg = _fotos(registro, ct, et_seg, len(f_hal) + 1, {s.etapa_fotos: s.hallazgo.codigo for s in seguimientos})
    f_lib = _fotos(registro, ct, ['cb_libro'], len(f_hal) + len(f_seg) + 1)
    f_act = _fotos(registro, ct, ['cb_actividades'], len(f_hal) + len(f_seg) + len(f_lib) + 1)
    cols = lambda k: columnas.get(k, 2)   # noqa: E731
    empresa = registro.empresa
    return {
        'registro': registro, 'empresa': empresa, 'proyecto': p, 'codigo': p.codigo if p else '',
        'logo_empresa': _logo_data_uri(empresa.logo_claro) if getattr(empresa, 'logo_claro', None) else None,
        'logo_proveedor': logo_proveedor(empresa)[0], 'proveedor': logo_proveedor(empresa)[1],
        'borrador': not registro.concluido, 'supervisor': registro.responsable_nombre,
        # El servicio inspeccionado solo se nombra si el proyecto tiene más de uno (regla de Reportes).
        'servicio': registro.servicio if registro.servicio_id and p and p.servicios.count() > 1 else None,
        'fecha_inicio': inicio, 'dias_transcurridos': (registro.fecha - inicio).days if inicio else None,

        'motivo': _buscar(d_datos, 'motivo') or '', 'situacion': _buscar(d_datos, 'situacion') or '',
        'comentario': str(_buscar(d_datos, 'comentario') or '').strip(),
        'mapa_llegada': mapa_llegada,
        'coord_lat': _dms(lat, 'N', 'S'), 'coord_lon': _dms(lon, 'E', 'O'),
        'coord_lat_deg': _decimal(lat), 'coord_lon_deg': _decimal(lon),
        'actividades': _lista(registro, ct, 'cb_actividades'),
        'recursos': _lista(registro, ct, 'cb_recursos'),
        # Visitas anteriores al cambio a lista: los dos campos fijos de entonces.
        'trabajadores': _buscar(d_rec, 'trabajadores'), 'equipo_pesado': _buscar(d_rec, 'equipo_pesado') or '',
        'hallazgos': de_la_visita, 'sin_hallazgos': sin_hallazgos, 
        'anteriores': anteriores, 'resumen': _resumen(de_la_visita, anteriores, seguimientos),
        # El cuadro abre con el título y, debajo, el código (ambos sin etiqueta).
        'titulo_proyecto': p.nombre if p else '',
        'codigo_proyecto': p.codigo if p and campos_de(empresa)['codigo']['usar'] else '',
        'ficha_proyecto': [f for f in _ficha_proyecto(empresa, p, registro.servicio if registro.servicio_id else None)
                           if not p or f[0] not in ('Nombre', campos_de(empresa)['codigo']['nombre'])],
        'descripcion_proyecto': _descripcion_proyecto(empresa, p),
        'colores': _colores_pdf(empresa),
        'con_gps': con_gps, 'hay_coordenadas': lat is not None and lon is not None,
        'precision': round(float(precision)) if precision not in (None, '') else None,
        'hay_anexo': bool(f_act),
        'instrucciones': _lista(registro, ct, 'cb_instrucciones'),
        'fotos_actividades': f_act, 'fotos_actividades_cols': cols('actividades'),
        'fotos_hallazgos': f_hal, 'fotos_hallazgos_cols': cols('hallazgos'),
        'fotos_seguimiento': f_seg, 'fotos_seguimiento_cols': cols('seguimiento'),
        'fotos_libro': f_lib, 'fotos_libro_cols': cols('libro'),
    }


def _alto_mapa(ctx, hojas):
    """Alto (pt) más grande con el que la ubicación sigue en la primera hoja. WeasyPrint no sabe «llenar lo que
    queda», así que se prueba con la portada sola (hasta la ubicación) y se acota por bisección."""
    from weasyprint import HTML

    def cabe(alto):
        html = render_to_string('reg_construccion_base/pdf/reporte.html',
                                {**ctx, 'solo_portada': True, 'alto_mapa': alto})
        return len(HTML(string=html).render(stylesheets=hojas).pages) == 1

    if not cabe(MAPA_MINIMO):   # la ficha ya llena la hoja: el mapa irá en la siguiente, a tamaño normal
        return MAPA_POR_DEFECTO
    bajo, alto = MAPA_MINIMO, MAPA_MAXIMO
    while alto - bajo > 4:
        medio = (bajo + alto) // 2
        bajo, alto = (medio, alto) if cabe(medio) else (bajo, medio)
    return bajo


def generar(registro, columnas=None):
    """Bytes del PDF."""
    from weasyprint import CSS as Css, HTML
    hojas = [Css(filename=str(CSS)), Css(filename=str(CSS_CB))]
    ctx = contexto(registro, columnas or {})
    if ctx['mapa_llegada']:
        ctx['alto_mapa'] = _alto_mapa(ctx, hojas)
    html = render_to_string('reg_construccion_base/pdf/reporte.html', ctx)
    return HTML(string=html).write_pdf(stylesheets=hojas)
