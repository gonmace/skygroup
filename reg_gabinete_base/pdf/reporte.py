"""PDF del informe semanal de Supervisión Gabinete, para gerencia. Sigue el patrón del reporte de Supervisión Campo
(misma ficha de proyecto, color de la empresa e imágenes incrustadas) y suma `reporte_gb.css`."""
import base64
import re
from pathlib import Path

from django.contrib.contenttypes.models import ContentType
from django.template.loader import render_to_string
from django.utils import timezone

from reg_actividades.models import DatoPaso
from reg_construccion.pdf.reporte import CSS, _data_uri, _logo_data_uri, logo_proveedor
from reg_construccion_base.pdf.reporte import CSS_CB, _colores_pdf, _descripcion_proyecto, _ficha_proyecto
from reg_fotos.models import Foto

from .. import grafico, servicios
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
    fotos = Foto.objects.filter(pk__in=ids, empresa_id=registro.empresa_id).order_by('exif_fecha', 'id')
    salida = []
    for p in fotos:
        uri, orientacion = _data_uri(p.imagen)
        if uri is None:
            continue
        texto = (p.descripcion or '').strip()
        n = len(salida) + 1
        salida.append({
            'url': uri, 'orientation': orientacion, 'descripcion': f'Imagen {n}: {texto}' if texto else f'Imagen {n}',
            'exif_datetime': f'{timezone.localtime(p.exif_fecha):%d/%m/%Y %H:%M}' if p.exif_fecha else None,
            'exif_lat': round(p.exif_lat, 6) if p.exif_lat is not None else None,
            'exif_lon': round(p.exif_lon, 6) if p.exif_lon is not None else None})
    return salida


def contexto(registro):
    empresa, proyecto = registro.empresa, registro.proyecto
    med = servicios.medicion(registro)
    b = _bloques(registro)
    colores = _colores_pdf(empresa)
    svg = grafico.svg_curva(med['curva'], corte=registro.fecha, colores={'real': colores['texto']})
    grupos = {}
    for f in servicios.filas_avance(med):
        f['ganado'] = max(min(f['acumulado'], f['cantidad']), 0) * f['precio_unitario']
        g = grupos.setdefault(f['agrupador'], {'nombre': f['agrupador'] or 'Sin capítulo', 'filas': [], 'monto': 0, 'ganado': 0})
        g['filas'].append(f)
        g['monto'] += f['monto']
        g['ganado'] += f['ganado']
    for g in grupos.values():
        g['pct'] = g['ganado'] / g['monto'] * 100 if g['monto'] else 0
    corte = registro.fecha
    planillas = [{'o': p, 'estado': p.estado_al(corte)[1]} for p in med['pg'].planillas.filter(presentada__lte=corte)]
    cambios = [{'o': c, 'estado': c.estado_al(corte).label}
               for c in med['pg'].cambios.filter(fecha_solicitud__lte=corte)]
    firma = b.get(('gb_anexos', 'firma_widget'), {})
    png = firma.get('png', '')
    # El servicio se nombra solo si el proyecto tiene varios (con uno solo no se menciona).
    varios = bool(proyecto and registro.servicio_id and proyecto.servicios.count() > 1)
    servicio = [('Servicio', registro.servicio.nombre)] if varios else []
    return {
        'registro': registro, 'empresa': empresa, 'proyecto': proyecto,
        'servicio': registro.servicio if varios else None,
        'codigo': proyecto.codigo if proyecto else '', 'colores': colores, 'borrador': not registro.concluido,
        'supervisor': registro.responsable_nombre, 'med': med, 'ind': med['ind'], 'moneda': med['moneda'],
        'contratista': med['pg'].contratista,
        'logo_empresa': _logo_data_uri(empresa.logo_claro) if getattr(empresa, 'logo_claro', None) else None,
        'logo_proveedor': logo_proveedor(empresa)[0], 'proveedor': logo_proveedor(empresa)[1],
        'ficha_proyecto': _ficha_proyecto(empresa, proyecto) + servicio,
        'descripcion_proyecto': _descripcion_proyecto(empresa, proyecto),
        'periodo': b.get(('gb_periodo', 'form_dinamico_widget'), {}),
        'conclusiones': b.get(('gb_conclusiones', 'form_dinamico_widget'), {}),
        'analisis_plazo': b.get(('gb_plazo_hitos', 'comentario_widget'), {}).get('comentario', ''),
        'comentario_recursos': b.get(('gb_recursos', 'comentario_widget'), {}).get('comentario', ''),
        'ensayos': b.get(('gb_calidad', 'lista_texto_widget'), {}).get('entradas', []),
        'curva': 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode() if svg else '',
        'grupos': list(grupos.values()), 'planillas': planillas, 'cambios': cambios,
        'hallazgos': servicios.hallazgos_del_periodo(registro),
        'visitas': servicios.fotos_de_campo(registro),
        # Las fotos elegidas se buscan por id: siguen en el informe aunque la visita se haya revisado después.
        'fotos': _anexo(registro, b.get(('gb_anexos', 'fotos_campo_widget'), {}).get('fotos', [])),
        'firma': png if png.startswith('data:image/png;base64,') else '', 'firmante': firma.get('nombre', ''),
    }


def generar(registro):
    """Bytes del PDF."""
    from weasyprint import CSS as Css, HTML
    html = render_to_string('reg_gabinete_base/pdf/reporte.html', contexto(registro))
    return HTML(string=html).write_pdf(stylesheets=[Css(filename=str(c)) for c in (CSS, CSS_CB, CSS_GB)])


def nombre_archivo(registro):
    codigo = re.sub(r'[\\/:*?"<>|]', '', registro.proyecto.codigo if registro.proyecto else '').strip()
    servicio = ''
    if registro.servicio_id and registro.proyecto and registro.proyecto.servicios.count() > 1:
        servicio = re.sub(r'[^\w-]+', '-', registro.servicio.nombre).strip('-').lower()
    partes = [codigo, servicio, 'informe-semanal', str(registro.numero), f'rev{registro.rev_numero}', f'{registro.fecha:%Y%m%d}',
              '' if registro.concluido else 'borrador']
    return '-'.join(p for p in partes if p) + '.pdf'
