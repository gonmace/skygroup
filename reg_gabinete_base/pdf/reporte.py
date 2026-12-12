"""PDF del informe semanal de Supervisión Gabinete, para gerencia. Sigue el patrón del reporte de Supervisión Campo
(misma ficha de proyecto, color de la empresa e imágenes incrustadas) y suma `reporte_gb.css`."""
import base64
import re
from datetime import datetime
from pathlib import Path

from django.contrib.contenttypes.models import ContentType
from django.template.loader import render_to_string
from django.utils import timezone

from proyectos.campos import campos_de
from reg_actividades.models import DatoPaso
from reg_construccion.pdf.reporte import CSS, _data_uri, _logo_data_uri, logo_proveedor
from reg_construccion_base.pdf.reporte import CSS_CB, _colores_pdf, _descripcion_proyecto, _ficha_proyecto
from reg_fotos.models import Foto

from .. import calculo, grafico, servicios
from ..models import RegGabineteBase

CSS_GB = Path(__file__).with_name('reporte_gb.css')


def _bloques(registro):
    """{(paso, widget): datos guardados}."""
    ct = ContentType.objects.get_for_model(RegGabineteBase)
    salida = {}
    for d in DatoPaso.objects.filter(content_type=ct, object_id=registro.pk):
        for slug, bloque in (d.datos or {}).items():
            salida[d.paso_nombre, slug] = bloque or {}
    return salida


def _anexo(registro, ids):
    """Fotos de campo elegidas (por fecha de captura) y, a continuación, las imágenes propias del anexo (en su orden)."""
    from .. import widgets
    ct = ContentType.objects.get_for_model(RegGabineteBase)
    de_campo = list(Foto.objects.filter(pk__in=ids, empresa_id=registro.empresa_id).order_by('exif_fecha', 'id'))
    propias = list(Foto.objects.filter(content_type=ct, object_id=registro.pk, etapa=widgets.ETAPA_ANEXO,
                                       empresa_id=registro.empresa_id).order_by('orden', 'id'))
    salida = []
    for p in de_campo + propias:
        uri, orientacion = _data_uri(p.imagen)
        if uri is None:
            continue
        texto = (p.descripcion or '').strip()
        n = len(salida) + 1
        salida.append({
            'id': p.pk, 'url': uri, 'orientation': orientacion, 'descripcion': f'Imagen {n}: {texto}' if texto else f'Imagen {n}',
            'exif_datetime': f'{timezone.localtime(p.exif_fecha):%d/%m/%Y %H:%M}' if p.exif_fecha else None,
            'exif_lat': round(p.exif_lat, 6) if p.exif_lat is not None else None,
            'exif_lon': round(p.exif_lon, 6) if p.exif_lon is not None else None})
    return salida


def _hallazgos(registro):
    """Observaciones de campo al corte; las cerradas desde Gabinete llevan sus imágenes de cierre ya incrustadas."""
    resumen = servicios.hallazgos_del_periodo(registro)
    for h in resumen['lista']:
        if h.cierre:
            h.cierre.imagenes = [uri for uri, _ in (_data_uri(f.imagen) for f in h.cierre.fotos_lista) if uri]
    return resumen


def _visible_al_corte(entrada, registro):
    """Una entrada del seguimiento de un cambio se muestra desde el reporte en que se hizo. Las que no nacen de un reporte
    (`reporte` vacío: p. ej. «Atendido en la versión N» al aprobar una actualización) se miden por su fecha contra el corte."""
    if entrada.get('reporte') is not None:
        return entrada['reporte'] <= registro.numero
    try:
        return datetime.strptime(entrada.get('fecha', ''), '%d/%m/%Y').date() <= registro.fecha
    except ValueError:
        return True


TONO_ESTADO = dict(zip(calculo.ESTADOS_GENERALES, ('ok', 'alerta', 'vacio')))


def _items_nuevos(med):
    """{id de ítem: versión de la línea base que lo agregó}; los de la línea base inicial no figuran."""
    versiones = [v for v in med['pg'].versiones.order_by('version') if v.version <= med['version'].version]
    if not versiones:
        return {}
    vistos = {i['id'] for i in versiones[0].datos['items']}
    nuevos = {}
    for v in versiones[1:]:
        for i in v.datos['items']:
            if i['id'] not in vistos:
                vistos.add(i['id'])
                nuevos[i['id']] = v.version
    return nuevos


def contexto(registro):
    empresa, proyecto = registro.empresa, registro.proyecto
    med = servicios.medicion(registro)
    b = _bloques(registro)
    colores = _colores_pdf(empresa)
    svg = grafico.svg_curva(med['curva'], corte=registro.fecha, colores={'real': '#1d4ed8'},
                            valores={'programado': med['ind']['pct_programado'], 'real': med['ind']['pct_real']})
    grupos = {}
    nuevos = _items_nuevos(med)
    for f in servicios.filas_avance(med):
        f['nuevo_en'] = nuevos.get(f['id'])
        f['ganado'] = max(min(f['acumulado'], f['cantidad']), 0) * f['precio_unitario']
        g = grupos.setdefault(f['agrupador'], {'nombre': f['agrupador'] or registro.servicio.nombre, 'filas': [], 'monto': 0, 'ganado': 0})
        g['filas'].append(f)
        g['monto'] += f['monto']
        g['ganado'] += f['ganado']
    for g in grupos.values():
        g['pct'] = g['ganado'] / g['monto'] * 100 if g['monto'] else 0
        # Un grupo sin ningún avance acumulado se contrae: solo su fila, sin el detalle de sus ítems.
        # (con un ítem agregado por una actualización se muestra siempre, para que se vea cuál es)
        g['sin_avance'] = all(not f['acumulado'] and not f['nuevo_en'] for f in g['filas'])
    corte = registro.fecha
    planillas = [{'o': p, 'estado': p.estado_al(corte)[1]} for p in med['pg'].planillas.filter(presentada__lte=corte)]
    cambios = [{'o': c, 'estado': c.estado_al(corte).label,
                'historial': [h for h in c.historial or [] if _visible_al_corte(h, registro)]}
               for c in med['pg'].cambios.filter(fecha_solicitud__lte=corte)]
    firma = b.get(('gb_anexos', 'firma_widget'), {})
    png = firma.get('png', '')
    # En el título el servicio se nombra solo si el proyecto tiene varios; en el cuadro «Proyecto» va siempre, con su OC.
    varios = bool(proyecto and registro.servicio_id and proyecto.servicios.count() > 1)
    servicio = ([('Servicio', registro.servicio.nombre), ('N.º de OC', registro.servicio.numero_oc or 'Sin OC')]
                if registro.servicio_id else [])
    return {
        'registro': registro, 'empresa': empresa, 'proyecto': proyecto,
        'servicio': registro.servicio if varios else None,
        'codigo': proyecto.codigo if proyecto else '', 'colores': colores, 'borrador': not registro.concluido,
        'supervisor': registro.responsable_nombre, 'med': med, 'ind': med['ind'], 'moneda': med['moneda'],
        'contratista': med['pg'].contratista,
        'logo_empresa': _logo_data_uri(empresa.logo_claro) if getattr(empresa, 'logo_claro', None) else None,
        'logo_proveedor': logo_proveedor(empresa)[0], 'proveedor': logo_proveedor(empresa)[1],
        # El cuadro abre con el título y, debajo, el código (ambos sin etiqueta); luego el servicio con su OC.
        'titulo_proyecto': proyecto.nombre if proyecto else '',
        'codigo_proyecto': proyecto.codigo if proyecto and campos_de(empresa)['codigo']['usar'] else '',
        'ficha_proyecto': servicio + [f for f in _ficha_proyecto(empresa, proyecto, registro.servicio if registro.servicio_id else None)
                                      if f[0] not in ('Nombre', campos_de(empresa)['codigo']['nombre'])],
        'descripcion_proyecto': _descripcion_proyecto(empresa, proyecto),
        'umbrales': servicios.umbrales(med['base']),
        'tolerancia_dias': med['ind']['plazo_dias'] * servicios.umbrales(med['base']).atraso_pct / 100,
        'estado_plazo': _estado_plazo(med, med['ind']['plazo_dias'] * servicios.umbrales(med['base']).atraso_pct / 100),
        'tono': _tonos(med, _estado_plazo(med, med['ind']['plazo_dias'] * servicios.umbrales(med['base']).atraso_pct / 100)['clase'],
                       med['ind']['plazo_dias'] * servicios.umbrales(med['base']).atraso_pct / 100),
        'periodo': (periodo := _periodo(b, None if registro.concluido else med['estado_sugerido'][1])),
        'estado_tono': TONO_ESTADO.get(periodo.get('estado_general'), 'parcial'),
        'conclusiones': b.get(('gb_conclusiones', 'form_dinamico_widget'), {}),
        'analisis_plazo': b.get(('gb_plazo_hitos', 'comentario_widget'), {}).get('comentario', ''),
        'comentario_recursos': b.get(('gb_recursos', 'comentario_widget'), {}).get('comentario', ''),
        'ensayos': b.get(('gb_calidad', 'lista_texto_widget'), {}).get('entradas', []),
        'curva': 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode() if svg else '',
        'grupos': list(grupos.values()), 'planillas': planillas, 'cambios': cambios,
        'hallazgos': _hallazgos(registro),
        'visitas': servicios.fotos_de_campo(registro),
        # Las fotos elegidas se buscan por id: siguen en el informe aunque la visita se haya revisado después.
        'fotos': _anexo(registro, b.get(('gb_anexos', 'fotos_campo_widget'), {}).get('fotos', [])),
        'firma': png if png.startswith('data:image/png;base64,') else '', 'firmante': firma.get('nombre', ''),
    }


def _dias(n):
    return f'{n} día' if n == 1 else f'{n} días'


def _estado_plazo(med, tolerancia_dias):
    """Estado respecto al plazo para la tarjeta del SPI: {clase, texto, detalle}. Verde = en plazo con SPI ≥ 1; amarillo =
    en plazo pero con atraso dentro de la tolerancia; naranja = con atraso; rojo = crítico."""
    ind, u = med['ind'], servicios.umbrales(med['base'])
    clase, texto = med['estado_sugerido']
    atraso, spi = ind.get('atraso_dias'), ind['spi']
    tol = f'{tolerancia_dias:.1f}'.replace('.', ',')
    if clase == 'ok':
        if spi is None or spi >= 1:
            return {'clase': 'ok', 'texto': texto, 'detalle': 'Ritmo igual o mayor al programado.'}
        partes = [f'Atraso de {_dias(atraso)}, dentro de la tolerancia ({tol} d).' if atraso and atraso > 0
                  else 'Dentro de la tolerancia.']
        if spi >= u.spi_tolerado:
            partes.append(f'SPI sobre el mínimo tolerado ({str(u.spi_tolerado).replace(".", ",")}).')
        return {'clase': 'parcial', 'texto': texto, 'detalle': ' '.join(partes)}
    detalle = f'Atraso de {_dias(atraso)}; la tolerancia es de {tol} d.' if atraso is not None else 'Según el SPI.'
    if ind['dias_restantes'] < 0 and ind['pct_real'] < 100:
        detalle = 'El plazo del contrato ya venció sin terminar.'
    return {'clase': 'alerta' if clase == 'parcial' else 'vacio', 'texto': texto, 'detalle': detalle}


def _tonos(med, clase_plazo, tolerancia_dias):
    """Color de cada tarjeta del resumen según su valor: 'ok' (verde), 'parcial' (amarillo), 'alerta' (naranja), 'vacio'
    (rojo) o '' (neutra, cuando el valor no es bueno ni malo por sí mismo)."""
    ind, u = med['ind'], servicios.umbrales(med['base'])
    spi = ind.get('spi')
    tonos = {'real': clase_plazo if spi is not None else '', 'spi': clase_plazo if spi is not None else ''}
    if ind['dias_restantes'] < 0 and ind['pct_real'] < 100:
        tonos['plazo'] = 'vacio'
    fin, contractual = ind.get('fin_proyectado'), ind.get('fecha_fin')
    if fin and contractual:
        demora = (fin - contractual).days
        tonos['fin'] = 'ok' if demora <= 0 else 'parcial' if demora <= tolerancia_dias else 'vacio'
    if ind.get('sv') is not None:
        tonos['sv'] = 'ok' if ind['sv'] >= 0 else ('parcial' if clase_plazo == 'ok' else clase_plazo)
    ev, pv = med.get('ev_semana'), med.get('pv_semana')
    if ev is not None and pv:
        razon = float(ev) / float(pv)
        tonos['ev'] = ('ok' if razon >= 1 else 'parcial' if razon >= float(u.spi_tolerado)
                       else 'alerta' if razon >= float(u.spi_critico) else 'vacio')
    tspi = med.get('tspi')
    if tspi is not None:
        tspi = float(tspi)
        tonos['tspi'] = 'ok' if tspi <= 1 else 'parcial' if tspi <= 1.1 else 'alerta' if tspi <= 1.25 else 'vacio'
    return tonos


def _periodo(b, sugerido=None):
    """Resumen ejecutivo con el estado general: el del widget de estado (propuesto por el análisis y confirmado por el
    supervisor); en los reportes anteriores, el que se escribía a mano en el formulario."""
    periodo = dict(b.get(('gb_periodo', 'form_dinamico_widget'), {}))
    estado = b.get(('gb_conclusiones', 'estado_general_widget'), {}) or b.get(('gb_periodo', 'estado_general_widget'), {})
    if estado.get('estado'):
        periodo['estado_general'] = estado['estado']
        periodo['estado_justificacion'] = estado.get('justificacion', '')
        periodo['estado_sugerido'] = estado.get('sugerido', '')
        # En un borrador (`sugerido`: el análisis de hoy) no sale un estado mejor que el análisis; lo emitido no cambia.
        if sugerido and calculo.estado_efectivo(estado['estado'], sugerido) != estado['estado']:
            periodo.update(estado_general=sugerido, estado_justificacion='', estado_sugerido=sugerido)
    return periodo


def generar(registro):
    """Bytes del PDF."""
    from weasyprint import CSS as Css, HTML
    html = render_to_string('reg_gabinete_base/pdf/reporte.html', contexto(registro))
    return HTML(string=html).write_pdf(stylesheets=[Css(filename=str(c)) for c in (CSS, CSS_CB, CSS_GB)])


PANTALLA = """
/* Vista previa en pantalla: una hoja A4 sobre fondo gris. Solo para el navegador; el PDF no lo usa. */
html { background: #e5e7eb; }
body { width: 21cm; max-width: 100%; box-sizing: border-box; margin: 1rem auto; padding: 1.5cm; background: #fff;
       box-shadow: 0 1px 6px rgba(0,0,0,.25); }
#page-footer { margin-top: 1rem; border-top: .5pt solid #000; padding-top: 4px; }
/* Con saltos de página (static/js/reporte-paginas.js): cada hoja es un A4 con su cabecera y su pie. */
html.paginado body { width: auto; padding: 0; background: none; box-shadow: none; margin: 0; }
.hoja { position: relative; display: flex; flex-direction: column; box-sizing: border-box; width: 21cm; height: 29.7cm;
        margin: 1rem auto; padding: 1.2cm 1.5cm 1cm; background: #fff; box-shadow: 0 1px 6px rgba(0,0,0,.25); overflow: hidden; }
.hoja .marca-agua { position: absolute; top: 40%; z-index: 0; pointer-events: none; }
.hoja-cab { flex: none; margin-bottom: .5cm; }
.hoja-cuerpo { flex: none; height: auto; display: flow-root; }
.hoja-pie { flex: none; display: flex; justify-content: space-between; margin: .3cm 0 0; padding-top: 4px; border-top: .5pt solid #000; }
.hoja-num { font-size: 8pt; color: #6b7280; }
"""


def css_vista(registro):
    """Las mismas hojas del PDF, más las variables de color y el marco de «hoja» para verlo en el navegador (la política
    de seguridad no admite estilos dentro de la página, por eso va aparte)."""
    c = _colores_pdf(registro.empresa)
    variables = f":root {{ --pdf-color: {c['color']}; --pdf-texto: {c['texto']}; --pdf-tinta: {c['tinta']}; }}\n"
    return variables + '\n'.join(Path(h).read_text(encoding='utf-8') for h in (CSS, CSS_CB, CSS_GB)) + PANTALLA


def html_vista(registro, url_css):
    return render_to_string('reg_gabinete_base/pdf/reporte.html', {**contexto(registro), 'vista_css': url_css})


def nombre_archivo(registro):
    codigo = re.sub(r'[\\/:*?"<>|]', '', registro.proyecto.codigo if registro.proyecto else '').strip()
    servicio = ''
    if registro.servicio_id and registro.proyecto and registro.proyecto.servicios.count() > 1:
        servicio = re.sub(r'[^\w-]+', '-', registro.servicio.nombre).strip('-').lower()
    partes = [codigo, servicio, 'reporte-periodico', str(registro.numero), f'rev{registro.rev_numero}', f'{registro.fecha:%Y%m%d}',
              '' if registro.concluido else 'borrador']
    return '-'.join(p for p in partes if p) + '.pdf'
