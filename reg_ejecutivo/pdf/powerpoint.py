"""PowerPoint del reporte ejecutivo (python-pptx). Mismas láminas que el PDF, con objetos nativos y **editables** (textos, tablas y la
curva S como gráfico real). Se dibuja en las mismas coordenadas del PDF (1280 × 720 px = 13,333 × 7,5 in)."""
import base64
import io
import math

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Pt

from ..contenido import LOOKAHEAD_POR_SERVICIO, recortar

PX = 9525   # EMU por píxel (96 dpi)
ANCHO, ALTO = 1280, 720
GRIS, GRIS_CLARO, TEXTO = '6B7280', 'F3F4F6', '1F2937'
VERDE, AMBAR, ROJO, AZUL, NARANJA, TURQUESA = '22C55E', 'FBBF24', 'EF4444', '2563EB', 'F97316', '0891B2'
# Tarjetas de «Avance del proyecto»: (fondo, contorno, texto) en pastel. La de brecha cambia con `tono_brecha`.
TONOS_KPI = {'azul': ('DBEAFE', '93C5FD', '1E40AF'), 'naranja': ('FFEDD5', 'FDBA74', '9A3412'), 'turquesa': ('CFFAFE', '67E8F9', '155E75'),
             'verde': ('DCFCE7', '86EFAC', '166534'), 'amarillo': ('FEF3C7', 'FCD34D', '92400E'), 'rojo': ('FEE2E2', 'FCA5A5', '991B1B'),
             'gris': ('F3F4F6', 'D1D5DB', '374151')}
CUADRANTES = (('Bloqueo', 'bloqueo', 'EF4444', 'FEF2F2', 'Sin bloqueos'),
              ('Riesgo', 'riesgos', 'D97706', 'FFFBEB', 'Sin riesgos identificados'),
              ('Acciones de mitigación', 'mitigacion', '059669', 'ECFDF5', 'Sin acciones registradas'),
              ('Lookahead', 'lookahead', '2563EB', 'EFF6FF', 'Sin próximos hitos'))


def _e(px):
    return Emu(int(px * PX))


def _rgb(hex6):
    return RGBColor.from_string(hex6.lstrip('#').upper())


def _bytes(uri):
    """Bytes de una imagen en data URI (o None)."""
    if not uri or ',' not in uri:
        return None
    try:
        return base64.b64decode(uri.split(',', 1)[1])
    except ValueError:
        return None


class Lamina:
    """Una diapositiva con las operaciones de dibujo que usa el reporte (coordenadas en px)."""

    def __init__(self, prs, c, barra=True):
        self.c, self.s = c, prs.slides.add_slide(prs.slide_layouts[6])
        self.n = len(prs.slides)   # N.º de lámina (folio)
        self.marca = c['colores']['color'].lstrip('#').upper()
        self.marca_texto = c['colores']['texto'].lstrip('#').upper()
        if barra:
            self.caja(0, 0, ANCHO, 8, fill=self.marca)

    # —— formas
    def caja(self, x, y, w, h, fill=None, line=None, ancho=1.0, radio=None):
        forma = self.s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radio else MSO_SHAPE.RECTANGLE, _e(x), _e(y), _e(w), _e(h))
        if radio:
            forma.adjustments[0] = min(radio / min(w, h), .5)
        if fill:
            forma.fill.solid()
            forma.fill.fore_color.rgb = _rgb(fill)
        else:
            forma.fill.background()
        if line:
            forma.line.color.rgb = _rgb(line)
            forma.line.width = Pt(ancho)
        else:
            forma.line.fill.background()
        forma.shadow.inherit = False
        return forma

    def circulo(self, x, y, d, fill):
        forma = self.s.shapes.add_shape(MSO_SHAPE.OVAL, _e(x), _e(y), _e(d), _e(d))
        forma.fill.solid()
        forma.fill.fore_color.rgb = _rgb(fill)
        forma.line.fill.background()
        forma.shadow.inherit = False
        return forma

    def linea(self, x1, y1, x2, y2, color='E5E7EB', ancho=1.0):
        conector = self.s.shapes.add_connector(1, _e(x1), _e(y1), _e(x2), _e(y2))
        conector.line.color.rgb = _rgb(color)
        conector.line.width = Pt(ancho)

    # —— texto
    def texto(self, x, y, w, h, contenido, tam=13, negrita=False, color=TEXTO, alinear=None, ancla=MSO_ANCHOR.TOP, mayus=False,
              cursiva=False, margen=2, fuente=None, interlineado=None):
        """`contenido`: un texto o una lista de párrafos; cada párrafo es un texto o una lista de (texto, negrita)."""
        caja = self.s.shapes.add_textbox(_e(x), _e(y), _e(w), _e(h))
        marco = caja.text_frame
        marco.word_wrap = True
        marco.vertical_anchor = ancla
        marco.margin_left = marco.margin_right = _e(margen)
        marco.margin_top = marco.margin_bottom = _e(1)
        parrafos = contenido if isinstance(contenido, list) else [contenido]
        for i, p in enumerate(parrafos):
            par = marco.paragraphs[0] if i == 0 else marco.add_paragraph()
            if alinear:
                par.alignment = alinear
            if interlineado:
                par.line_spacing = interlineado
            for texto, fuerte in (p if isinstance(p, list) else [(p, negrita)]):
                run = par.add_run()
                run.text = str(texto).upper() if mayus else str(texto)
                run.font.size = Pt(tam * .75)
                run.font.bold = bool(fuerte)
                run.font.italic = cursiva
                run.font.color.rgb = _rgb(color)
                if fuente:
                    run.font.name = fuente
        return caja

    def puntos(self, x, y, w, h, items, tam=13, vacio='', color=TEXTO, espacio=3, max_items=6, max_car=170):
        """Lista con viñetas que cabe en el recuadro: reduce la letra hasta que entre y, si aun así no cabe, quita los últimos."""
        items = [recortar(i, max_car) for i in list(items)[:max_items]]
        if not items:
            return self.texto(x, y, w, h, vacio, tam=tam, color='9CA3AF', cursiva=True)
        while tam > 9 and self._alto(items, w, tam, espacio) > h:
            tam -= 1
        while len(items) > 1 and self._alto(items, w, tam, espacio) > h:
            items = items[:-1]
        caja = self.texto(x, y, w, h, [f'•  {i}' for i in items], tam=tam, color=color)
        for par in caja.text_frame.paragraphs:
            par.space_after = Pt(espacio * .75)
        return caja

    @staticmethod
    def _alto(items, w, tam, espacio):
        por_linea = max(int(w / (tam * .53)), 8)
        lineas = sum(math.ceil((len(i) + 3) / por_linea) for i in items)
        return lineas * tam * 1.3 + len(items) * espacio

    # —— imágenes
    def foto(self, datos, x, y, w, h, modo='contain', forma=None):
        """Coloca una imagen (bytes) en el recuadro: 'contain' la deja entera y centrada; 'cover' la recorta para llenarlo."""
        if not datos:
            return None
        from PIL import Image
        ancho, alto = Image.open(io.BytesIO(datos)).size
        if modo == 'cover':
            pic = self.s.shapes.add_picture(io.BytesIO(datos), _e(x), _e(y), _e(w), _e(h))
            relacion, destino = ancho / alto, w / h
            if relacion > destino:   # más ancha que el recuadro: se recortan los lados
                pic.crop_left = pic.crop_right = (1 - destino / relacion) / 2
            else:
                pic.crop_top = pic.crop_bottom = (1 - relacion / destino) / 2
        elif modo == 'estirar':
            pic = self.s.shapes.add_picture(io.BytesIO(datos), _e(x), _e(y), _e(w), _e(h))
        else:
            escala = min(w / ancho, h / alto)
            pw, ph = ancho * escala, alto * escala
            pic = self.s.shapes.add_picture(io.BytesIO(datos), _e(x + (w - pw) / 2), _e(y + (h - ph) / 2), _e(pw), _e(ph))
        if forma:
            pic.auto_shape_type = forma
        return pic

    # —— estructura común
    def titulo(self, texto, aparte=''):
        caja = self.texto(48, 30, 1100, 44, [[(texto, True)]], tam=26, color=self.marca_texto, mayus=True, ancla=MSO_ANCHOR.MIDDLE)
        if aparte:
            run = caja.text_frame.paragraphs[0].add_run()
            run.text = f'  · {aparte}'
            run.font.size = Pt(16 * .75)
            run.font.color.rgb = _rgb(GRIS)
        return caja

    def pie(self):
        c = self.c
        self.linea(48, 678, 1232, 678)
        borrador = ' · BORRADOR' if c['fijos']['borrador'] else ''
        self.texto(960, 684, 140, 20, f"Pág. {self.n} de {c['total_paginas']}", tam=10, color='374151', negrita=True, alinear=PP_ALIGN.RIGHT)
        self.texto(48, 684, 900, 20, f"{c['titulo']} · {c['subtitulo']} · Corte {c['f']['corte']}{borrador}", tam=10, color=GRIS)
        logo = _bytes(c['logo'])
        if logo:
            self.foto(logo, 1112, 682, 120, 26)


def _portada(prs, c):
    """Lámina de título: copia de la del modelo («Reporte diario ejecutivo»).
    Las medidas salen de `portada.py`, las mismas que usa el PDF."""
    from . import portada as pt
    d = c['portada']
    l = Lamina(prs, c, barra=False)
    x, y, w, h = d['trazo_rect']
    l.foto(d['trazo'], x, y, w, h, modo='estirar')
    x, y, w = d['titulo_pos']
    l.texto(x, y, w, d['tam_titulo'] * 2.2, [[('REPORTE DIARIO EJECUTIVO', False)], [(f"#{c['fijos']['numero']}", False)]],
            tam=d['tam_titulo'], color=pt.COLOR_TEXTO.lstrip('#'), fuente='Calibri', interlineado=.9, margen=0)
    x, y, w = d['subtitulo_pos']
    l.texto(x, y, w, d['tam_subtitulo'] * 2.2, c['subtitulo'], tam=d['tam_subtitulo'], color=pt.COLOR_TEXTO.lstrip('#'),
            fuente='Calibri', interlineado=.92, mayus=True, margen=0)
    if c['fijos']['borrador']:
        x = d['titulo_pos'][0]
        l.caja(x, 640, 330, 24, fill='FEF3C7', line='D97706', radio=12)
        l.texto(x, 640, 330, 24, 'Borrador: el reporte de Gabinete aún no se emitió', tam=11, negrita=True, color='92400E',
                alinear=PP_ALIGN.CENTER, ancla=MSO_ANCHOR.MIDDLE)
    if d['logo_cliente']:
        l.foto(_bytes(d['logo_cliente']), *d['logo_cliente_rect'])
    x, y, w, h = d['mosaico_rect']
    l.foto(d['mosaico'], x, y, w, h, modo='estirar')


def _barra(l, x, y, w, rotulo, valor, pct, color, grueso=8):
    """Rótulo a la izquierda, cifra a la derecha y, debajo, una barra de 0 a 100 %."""
    l.texto(x, y, w - 70, 14, rotulo, tam=10.5, color='4B5563')
    l.texto(x + w - 70, y, 70, 14, valor, tam=10.5, negrita=True, color='111827', alinear=PP_ALIGN.RIGHT)
    l.caja(x, y + 17, w, grueso, fill='E5E7EB', radio=grueso / 2)
    if pct > 0:
        l.caja(x, y + 17, max(w * min(pct, 100) / 100, grueso), grueso, fill=color, radio=grueso / 2)


def _chip(l, x, y, texto, tono):
    fondo, linea, tinta = TONOS_KPI[tono]
    ancho = 22 + len(texto) * 6.4
    l.caja(x, y, ancho, 20, fill=fondo, line=linea, radio=10)
    l.texto(x, y, ancho, 20, texto, tam=10.5, negrita=True, color=tinta, alinear=PP_ALIGN.CENTER, ancla=MSO_ANCHOR.MIDDLE)
    return ancho


def _semaforo(l, x, y, estado):
    """Semáforo vertical: carcasa oscura, aro y visera por lámpara y la luz del estado encendida con halo (mismas medidas que el PDF)."""
    from . import semaforo as sm
    k = 96 / sm.ALTO   # escala de 136 unidades a 96 px
    l.caja(x + 12 * k, y + 2 * k, 40 * k, (sm.ALTO - 4) * k, fill='2F343B', line='14171B', ancho=1.5, radio=9 * k)
    for clave, cy in sm.CENTROS.items():
        vivo, claro, apagado = (v.lstrip('#').upper() for v in sm.COLORES[clave])
        r, cx, cy = sm.RADIO * k, x + 32 * k, y + cy * k
        encendida = clave == estado
        if encendida:   # halo: un anillo más claro y translúcido
            halo = l.circulo(cx - r * 1.55, cy - r * 1.55, r * 3.1, vivo)
            _transparencia(halo, 28)
        l.circulo(cx - r - 2 * k, cy - r - 2 * k, 2 * (r + 2 * k), '0E1013')
        l.circulo(cx - r, cy - r, 2 * r, vivo if encendida else apagado)
        if encendida:
            l.circulo(cx - r * .55, cy - r * .6, r * .55, claro)
        # visera
        l.caja(cx - r - 3 * k, cy - r - 5 * k, 2 * r + 6 * k, 6 * k, fill='1F2328', line='14171B', ancho=.75, radio=3 * k)


def _transparencia(forma, porcentaje):
    """Opacidad de la forma (python-pptx no la expone): `porcentaje` 0–100."""
    from lxml import etree
    clr = forma.fill._xPr.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}srgbClr')
    alfa = etree.SubElement(clr, '{http://schemas.openxmlformats.org/drawingml/2006/main}alpha')
    alfa.set('val', str(int(porcentaje * 1000)))


def _desempeno(prs, c):
    f, fi = c['f'], c['fijos']
    l = Lamina(prs, c)
    l.titulo('Desempeño del proyecto', f['corte'])
    # cabecera: equipo · objetivo · estado de salud
    l.caja(48, 82, 395, 108, fill='F9FAFB', line='D1D5DB', radio=10)
    l.texto(60, 88, 370, 16, 'Equipo del proyecto', tam=11, negrita=True, color=l.marca_texto, mayus=True)
    l.texto(60, 106, 375, 80, [[('Patrocinador: ', True), (c['patrocinador'] or '—', False)],
                                [('Propietario del producto: ', True), (c['propietario'] or '—', False)],
                                [('Supervisor: ', True), (c['supervisor'] or '—', False)],
                                [('PMO responsable: ', True), (c['pmo'] or '—', False)],
                                [('Actualizado en fecha: ', True), (f['actualizado'], False)]], tam=11)
    l.caja(455, 82, 520, 108, fill='F9FAFB', line='D1D5DB', radio=10)
    l.texto(467, 88, 496, 16, 'Objetivo general', tam=11, negrita=True, color=l.marca_texto, mayus=True)
    l.texto(467, 106, 496, 80, recortar(c['objetivo'] or '—', 400), tam=12)
    l.caja(987, 82, 245, 108, fill='F9FAFB', line='D1D5DB', radio=10)
    _semaforo(l, 1000, 88, c['semaforo'])
    tinta = {'verde': '15803D', 'amarillo': 'B45309', 'rojo': 'B91C1C'}[c['semaforo']]
    l.texto(1072, 96, 156, 16, 'Estado de salud', tam=11, negrita=True, color=l.marca_texto, mayus=True)
    l.texto(1072, 114, 158, 30, c['semaforo_texto'], tam=20, negrita=True, color=tinta)
    l.texto(1072, 148, 158, 34, [f"SPI {f['spi']}", f"Brecha {f['brecha']}"], tam=10.5, color=GRIS)

    # columna izquierda: cuatro tarjetas
    def tarjeta(y, h, titulo, icono=None):
        l.caja(48, y, 372, h, fill='F9FAFB', line=l.marca, ancho=1.5, radio=12)
        if icono:   # el icono del modelo, arriba a la derecha de la tarjeta
            l.foto(_bytes(c['iconos'][icono]), 366, y + (h - (54 if h > 100 else 46)) / 2, 46, 54 if h > 100 else 46, modo='contain')
        l.circulo(60, y + 12, 8, l.marca)
        l.texto(72, y + 5, 330, 18, titulo, tam=11, negrita=True, color=l.marca_texto, mayus=True)
    tarjeta(200, 128, 'Económico', 'economico')
    for x, rot, val, tam in ((60, 'Total contrato', f['total'], 18), (222, 'Saldo por ejecutar', f['saldo'], 15)):
        l.texto(x, 226, 150, 12, rot, tam=9.5, color=GRIS, mayus=True)
        l.texto(x, 238, 150, 26, val, tam=min(tam, 14) if len(val) > 15 else tam, negrita=True)
    _barra(l, 60, 268, 282, f"Ejecutado · {f['ejecutado']}", f['real'], f['barras']['real'], AZUL)
    _barra(l, 60, 296, 282, f"Desembolsado · {f['desembolsado_monto']}", f['desembolsado'], f['barras']['desembolsado'], TURQUESA)
    tarjeta(338, 128, 'Cronograma', 'cronograma')
    _barra(l, 60, 366, 282, 'Avanzado', f['real'], f['barras']['real'], AZUL, grueso=11)
    _barra(l, 60, 396, 282, 'Planificado', f['plan'], f['barras']['plan'], NARANJA, grueso=11)
    x = 60
    for texto, tono in ((f"Brecha {f['brecha']}", f['tono_brecha']), (f"SPI {f['spi']}", 'gris'), (f"Fin {f['fin_corto']}", 'gris')):
        x += _chip(l, x, 436, texto, tono) + 6
    tarjeta(476, 102, 'Contratos / OCs / acuerdos', 'contratos')
    for i, x_ in enumerate(f['contratos'][:3]):
        l.texto(60, 500 + i * 20, 96, 18, recortar(x_['etiqueta'], 14), tam=11)
        l.texto(158, 500 + i * 20, 80, 18, recortar(x_['oc'], 13), tam=10, color=GRIS)
        l.texto(236, 500 + i * 20, 106, 18, x_['monto'], tam=11, negrita=True, alinear=PP_ALIGN.RIGHT)
    if not f['contratos']:
        l.texto(60, 500, 340, 18, 'Sin contratista asignado', tam=11, color='9CA3AF', cursiva=True)
    elif len(f['contratos']) > 3:
        l.texto(60, 560, 340, 14, f"y {len(f['contratos']) - 3} más", tam=10, color=GRIS)
    tarjeta(588, 88, 'Hitos', 'hitos')
    l.texto(60, 608, 90, 26, f['hitos'].split(' de ')[0] + ' de ' + f['hitos'].split(' de ')[1], tam=18, negrita=True)
    l.texto(138, 616, 80, 16, 'cumplidos', tam=10.5, color=GRIS)
    if fi['hitos_atrasados']:
        _chip(l, 232, 610, f"{fi['hitos_atrasados']} atrasado{'s' if fi['hitos_atrasados'] != 1 else ''}", 'rojo')
    l.caja(60, 638, 282, 7, fill='E5E7EB', radio=3.5)
    if f['barras']['hitos'] > 0:
        l.caja(60, 638, max(282 * f['barras']['hitos'] / 100, 7), 7, fill=VERDE, radio=3.5)
    l.texto(60, 650, 282, 16, recortar(' · '.join(c['hitos_periodo'][:2]) or 'Ninguno en el período', 46), tam=10.5, color=GRIS)

    # cuadrantes 2 × 2
    for (titulo, clave, borde, fondo, vacio), (x, y) in zip(CUADRANTES, ((434, 200), (839, 200), (434, 444), (839, 444))):
        w, h = 393, 232
        l.caja(x, y, w, h, fill=fondo, line=borde, ancho=1.5, radio=14)
        l.caja(x + 12, y + 10, 30 + len(titulo) * 8.5, 24, fill=borde, radio=12)
        l.texto(x + 12, y + 10, 30 + len(titulo) * 8.5, 24, titulo, tam=12, negrita=True, color='FFFFFF', mayus=True,
                alinear=PP_ALIGN.CENTER, ancla=MSO_ANCHOR.MIDDLE)
        l.puntos(x + 14, y + 42, w - 28, h - 52, c[clave], tam=13, vacio=vacio, max_items=4, max_car=320)
    l.pie()


def _estado(prs, c):
    f, fi = c['f'], c['fijos']
    l = Lamina(prs, c)
    l.titulo('Estado del reporte')
    l.linea(48, 86, 1232, 86, color='D1D5DB')
    n = len(f['contratos'])
    bloques = [(48, 'Último avance cuantificado (real / plan)', f"{f['real']} / {f['plan']}", f"Avance global del proyecto con corte al {f['corte']}."),
               (440, 'Fecha de corte', f['corte_corto'], f"Período {f['periodo']}."),
               (832, 'Contratistas', f"{n} contratista{'s' if n != 1 else ''}", ' · '.join(x['texto'] for x in f['contratos']))]
    for x, rot, val, nota in bloques:
        l.texto(x, 96, 360, 16, rot, tam=10.5, color=GRIS, mayus=True)
        l.texto(x, 114, 380, 50, val, tam=34, negrita=True, color='111827')
        l.texto(x, 168, 370, 36, recortar(nota, 150), tam=11.5, color='4B5563')
    l.texto(48, 222, 560, 22, 'Lo ejecutado en el período', tam=15, negrita=True, color=l.marca_texto, mayus=True)
    l.puntos(48, 248, 560, 150, fi['resumen'], tam=15, vacio='Sin actividades registradas en Gabinete.', max_items=5, max_car=260)
    if fi.get('estado_justificacion'):
        l.texto(640, 222, 592, 22, f"Estado general: {c['semaforo_texto']}", tam=15, negrita=True, color=l.marca_texto, mayus=True)
        l.texto(640, 248, 592, 150, [recortar(x, 260) for x in fi['estado_justificacion'].split('\n')], tam=13)
    l.caja(48, 414, 1184, 220, fill='F9FAFB', radio=12)
    l.caja(48, 414, 8, 220, fill=l.marca)
    l.texto(76, 426, 1100, 22, 'Puntos que requieren decisión o confirmación', tam=15, negrita=True, color=l.marca_texto, mayus=True)
    l.puntos(76, 456, 1130, 170, c['decisiones'], tam=19, vacio='Ninguno por ahora.', max_items=5, max_car=240, espacio=6)
    l.pie()


def _servicios(prs, c):
    """Avance por servicio (solo con dos o más servicios): tabla nativa editable y, debajo, barras real / plan de cada uno."""
    f, fi = c['f'], c['fijos']
    if not fi['varios']:
        return
    l = Lamina(prs, c)
    l.titulo('Avance por servicio', f"Corte al {f['corte']}")
    cols = [('Servicio', 190), ('Contratista', 230), ('Contrato', 130), ('Real', 75), ('Plan', 75), ('Brecha', 85), ('SPI', 60),
            ('Fin contractual', 120), ('Estado', 119)]
    filas = [[s['nombre'], s['contratista'], s['monto'], s['real'], s['plan'], s['brecha'], s['spi'], s['fin'], s['estado']]
             for s in f['servicios']]
    filas.append(['Proyecto', '', f['total'], f['real'], f['plan'], f['brecha'], f['spi'], f['fecha_fin'], c['semaforo_texto']])
    tabla = l.s.shapes.add_table(len(filas) + 1, len(cols), _e(48), _e(92), _e(sum(w for _, w in cols)), _e(34 * (len(filas) + 1))).table
    for j, (nombre, ancho) in enumerate(cols):
        tabla.columns[j].width = _e(ancho)
    for i, fila in enumerate([[n for n, _ in cols]] + filas):
        tabla.rows[i].height = _e(34)
        for j, valor in enumerate(fila):
            celda = tabla.cell(i, j)
            celda.text = str(valor)
            celda.vertical_anchor = MSO_ANCHOR.MIDDLE
            celda.fill.solid()
            celda.fill.fore_color.rgb = _rgb('4B5563' if i == 0 else 'FFFFFF' if i == len(filas) else 'F3F4F6' if i % 2 else 'FFFFFF')
            par = celda.text_frame.paragraphs[0]
            par.alignment = PP_ALIGN.RIGHT if j in (2, 3, 4, 6) else PP_ALIGN.LEFT
            for run in par.runs:
                run.font.size = Pt((10 if i == 0 else 11.5) * .75)
                run.font.bold = i == 0 or j in (0, 3) or i == len(filas)
                run.font.color.rgb = _rgb('FFFFFF' if i == 0 else TEXTO)
    y = 92 + 34 * (len(filas) + 1) + 26
    for k, s in enumerate(f['servicios'][:8]):
        x, yy = 48 + (k % 2) * 600, y + (k // 2) * 62
        if yy > 640:
            break
        l.texto(x, yy, 560, 16, s['nombre'], tam=12, negrita=True)
        _barra(l, x, yy + 16, 560, f"Real {s['real']}", '', s['real_n'], AZUL, grueso=10)
        _barra(l, x, yy + 36, 560, f"Plan {s['plan']}", '', s['plan_n'], NARANJA, grueso=10)
    l.pie()


def _interpolar(puntos, fecha, extrapolar=False):
    """Valor lineal de una serie ((fecha, %), …) en `fecha`; fuera de su rango, None (o el extremo si `extrapolar`)."""
    if not puntos:
        return None
    if fecha < puntos[0][0]:
        return puntos[0][1] if extrapolar else None
    if fecha > puntos[-1][0]:
        return puntos[-1][1] if extrapolar else None
    for (f0, v0), (f1, v1) in zip(puntos, puntos[1:]):
        if f0 <= fecha <= f1:
            dias = (f1 - f0).days
            return v0 if not dias else v0 + (v1 - v0) * (fecha - f0).days / dias
    return puntos[-1][1]


def _avance(prs, c):
    f, fi = c['f'], c['fijos']
    l = Lamina(prs, c)
    l.titulo('Avance del proyecto', f"Corte al {f['corte']}")
    for i, (rot, val, nota, color) in enumerate((
            ('Avance real', f['real'], 'al corte', TONOS_KPI['azul']), ('Avance plan', f['plan'], 'al corte', TONOS_KPI['naranja']),
            ('Brecha', f['brecha'], 'vs plan' + (f" · SPI {f['spi']}" if f['spi'] != '—' else ''), TONOS_KPI[f['tono_brecha']]),
            ('Término plan', f['fin_corto'], f"proyectado {f['fin_proyectado']}" if fi['fin_proyectado'] else f"fin contractual {f['fecha_fin']}", TONOS_KPI['turquesa']))):
        x = 48 + i * 299
        fondo, linea, tinta = color
        l.caja(x, 86, 285, 92, fill=fondo, line=linea, radio=14)
        l.texto(x + 14, 92, 260, 16, rot, tam=11, color=tinta, mayus=True)
        l.texto(x + 14, 108, 260, 44, val, tam=34, negrita=True, color=tinta)
        l.texto(x + 14, 154, 260, 18, nota, tam=11.5, color=tinta)
    curva = c['curva']
    prog, real = sorted(curva['programado']), sorted(curva['real'])
    fechas = sorted({d for d, _ in prog} | {d for d, _ in real})
    if len(prog) >= 2:
        datos = CategoryChartData()
        datos.categories = [f'{d:%d/%m/%y}' for d in fechas]
        datos.add_series('Planificado', [round(float(_interpolar(prog, d, True)), 1) for d in fechas])
        datos.add_series('Real', [None if (v := _interpolar(real, d)) is None else round(float(v), 1) for d in fechas])
        grafico = l.s.shapes.add_chart(XL_CHART_TYPE.LINE, _e(48), _e(194), _e(1184), _e(470), datos).chart
        grafico.has_legend = True
        grafico.legend.position = XL_LEGEND_POSITION.BOTTOM
        grafico.legend.include_in_layout = False
        grafico.legend.font.size = Pt(11)
        grafico.has_title = False
        grafico.value_axis.maximum_scale, grafico.value_axis.minimum_scale = 100, 0
        grafico.value_axis.tick_labels.font.size = Pt(10)
        grafico.value_axis.has_major_gridlines = True
        grafico.value_axis.major_gridlines.format.line.color.rgb = _rgb('E5E7EB')
        grafico.category_axis.tick_labels.font.size = Pt(9)
        for serie, color, guiones in ((grafico.plots[0].series[0], NARANJA, True), (grafico.plots[0].series[1], AZUL, False)):
            serie.smooth = False
            serie.format.line.color.rgb = _rgb(color)
            serie.format.line.width = Pt(2.5)
            if guiones:
                serie.format.line.dash_style = MSO_LINE.DASH
        l.texto(48, 662, 1184, 14, f"Curva S del proyecto · Real {f['real']} frente a plan {f['plan']} al corte del {f['corte']}", tam=10.5, color=GRIS)
    else:
        l.texto(48, 200, 1184, 40, 'Sin datos suficientes para la curva S.', tam=16, color='9CA3AF', cursiva=True)
    l.pie()


def _linea_hitos(l, c, y):
    """Línea de tiempo: los hitos como círculos numerados en su fecha prevista y una línea vertical con el corte (lo transcurrido, relleno)."""
    lh = c['f']['linea_hitos']
    x0 = 48 + (1184 - lh['ancho']) / 2
    l.caja(x0, y + 44, lh['ancho'], 6, fill='E5E7EB', radio=3)
    if lh['corte_x'] > 0:
        l.caja(x0, y + 44, min(lh['corte_x'], lh['ancho']), 6, fill=l.marca, radio=3)
    for t in lh['ticks']:
        l.linea(x0 + t['x'], y + 62, x0 + t['x'], y + 68, color='9CA3AF')
        l.texto(x0 + t['x'] - 30, y + 69, 60, 14, t['texto'], tam=9.5, color=GRIS, alinear=PP_ALIGN.CENTER)
    xc = x0 + lh['corte_x']
    l.caja(xc - 1, y + 14, 2, 56, fill='DC2626')
    l.caja(xc - 50, y, 100, 17, fill='FEE2E2', line='DC2626', radio=8.5)
    l.texto(xc - 50, y, 100, 17, f"Corte {lh['corte']}", tam=10, negrita=True, color='991B1B', alinear=PP_ALIGN.CENTER, ancla=MSO_ANCHOR.MIDDLE)
    for m in lh['hitos']:
        forma = l.circulo(x0 + m['x'] - 13, y + 34, 26, m['hex'])   # el número va en el propio círculo: centrado exacto
        marco = forma.text_frame
        marco.margin_left = marco.margin_right = marco.margin_top = marco.margin_bottom = 0
        marco.vertical_anchor = MSO_ANCHOR.MIDDLE
        marco.word_wrap = False
        par = marco.paragraphs[0]
        par.alignment = PP_ALIGN.CENTER
        run = par.add_run()
        run.text = str(m['n'])
        run.font.size = Pt(14 * .75)
        run.font.bold = True
        run.font.color.rgb = _rgb('FFFFFF')


def _hitos(prs, c):
    """Lista de todos los hitos (tabla nativa editable) con una línea de tiempo y el corte; varias láminas si son muchos."""
    paginas = c['paginas_hitos']
    cols = [('N.º', 56), ('Hito', 560), ('Fecha prevista', 170), ('Cumplido el', 170), ('Estado', 228)]
    for n, pagina in enumerate(paginas, start=1):
        l = Lamina(prs, c)
        l.titulo('Hitos', f"{c['f']['hitos']} cumplidos" + (f' · {n} de {len(paginas)}' if len(paginas) > 1 else ''))
        _linea_hitos(l, c, 84)
        filas = [[str(h['n']), h['nombre'], h['fecha'], h['cumplido'], h['texto']] for h in pagina]
        alto = 40
        tabla = l.s.shapes.add_table(len(filas) + 1, len(cols), _e(48), _e(184), _e(sum(w for _, w in cols)), _e(alto * (len(filas) + 1))).table
        for j, (nombre, ancho) in enumerate(cols):
            tabla.columns[j].width = _e(ancho)
        for i, fila in enumerate([[nom for nom, _ in cols]] + filas):
            tabla.rows[i].height = _e(34 if i == 0 else alto)
            for j, valor in enumerate(fila):
                celda = tabla.cell(i, j)
                celda.text = recortar(valor, 90)
                celda.vertical_anchor = MSO_ANCHOR.MIDDLE
                celda.fill.solid()
                celda.fill.fore_color.rgb = _rgb('4B5563' if i == 0 else 'F3F4F6' if i % 2 else 'FFFFFF')
                tono = TONOS_KPI[pagina[i - 1]['tono']] if i and j in (0, 4) else None
                if tono:
                    celda.fill.fore_color.rgb = _rgb(tono[0])
                par = celda.text_frame.paragraphs[0]
                par.alignment = PP_ALIGN.CENTER if j == 0 else PP_ALIGN.LEFT
                for run in par.runs:
                    run.font.size = Pt((10.5 if i == 0 else 12.5) * .75)
                    run.font.bold = i == 0 or j in (0, 1, 4)
                    run.font.color.rgb = _rgb('FFFFFF' if i == 0 else tono[2] if tono else TEXTO)
        l.pie()


def _cambios(prs, c):
    """Solicitudes de cambio de los servicios (tabla nativa editable), solo si el reporte los incluye."""
    paginas = c['paginas_cambios']
    varios = c['fijos']['varios']
    cols = ([('Código', 80)] + ([('Servicio', 150)] if varios else []) + [('Necesidad identificada', 470 if varios else 620),
            ('Tipo de solicitud', 170), ('Precio', 120), ('Plazo', 70), ('Estado', 120)])
    for n, pagina in enumerate(paginas, start=1):
        l = Lamina(prs, c)
        l.titulo('Solicitudes de cambio', f"{len(c['cambios_incluidos'])}" + (f' · {n} de {len(paginas)}' if len(paginas) > 1 else ''))
        l.texto(48, 78, 1100, 20, 'Solicitudes identificadas para que se conozcan: no modifican el contrato ni la línea base.', tam=12, color='6B7280')
        filas = []
        for x in pagina:
            fila = [x['codigo'] + (' · Nuevo' if x['nuevo'] else '')]
            if varios:
                fila.append(x['servicio'])
            fila += [f"{x['necesidad']}\nIdentificada el {x['fecha']}", x['que_cambia'], x['precio'], x['plazo'],
                     x['estado'] + (f" el {x['cierre']}" if x['cierre'] else '') + (f"\n{x['comentario']}" if x['cierre'] and x['comentario'] else '')]
            filas.append(fila)
        alto = 92
        tabla = l.s.shapes.add_table(len(filas) + 1, len(cols), _e(48), _e(108), _e(sum(w for _, w in cols)), _e(alto * len(filas) + 34)).table
        for j, (nombre, ancho) in enumerate(cols):
            tabla.columns[j].width = _e(ancho)
        for i, fila in enumerate([[nom for nom, _ in cols]] + filas):
            tabla.rows[i].height = _e(34 if i == 0 else alto)
            for j, valor in enumerate(fila):
                celda = tabla.cell(i, j)
                celda.text = str(valor)
                celda.vertical_anchor = MSO_ANCHOR.MIDDLE if i == 0 else MSO_ANCHOR.TOP
                celda.fill.solid()
                celda.fill.fore_color.rgb = _rgb('4B5563' if i == 0 else 'F3F4F6' if i % 2 else 'FFFFFF')
                for par in celda.text_frame.paragraphs:
                    par.alignment = PP_ALIGN.RIGHT if cols[j][0] in ('Precio', 'Plazo') else PP_ALIGN.LEFT
                    for run in par.runs:
                        run.font.size = Pt((10.5 if i == 0 else 12) * .75)
                        run.font.bold = i == 0 or cols[j][0] == 'Código'
                        run.font.color.rgb = _rgb('FFFFFF' if i == 0 else TEXTO)
        l.pie()


def _bases(prs, c):
    """Nueva línea base: una tarjeta por versión (documento de respaldo, motivo, qué cambió), solo si el reporte la explica."""
    paginas = c['paginas_bases']
    for n, pagina in enumerate(paginas, start=1):
        l = Lamina(prs, c)
        l.titulo('Nueva línea base', f"{len(c['bases_incluidas'])}" + (f' · {n} de {len(paginas)}' if len(paginas) > 1 else ''))
        l.texto(48, 78, 1100, 20, 'La línea base cambia por un cambio aprobado: desde su fecha de vigencia el avance se mide contra la versión nueva (hasta entonces, contra la anterior).', tam=12, color='6B7280')
        for k, b in enumerate(pagina):
            y = 108 + k * 262
            l.caja(48, y, 1184, 248, fill='F8FBFF', line='BFDBFE', radio=14)
            titulo = (f"{b['servicio']} · " if b['servicio'] else '') + f"Versión {b['version']} · rige desde {b['desde']}" + (' · APROBADA, AÚN NO RIGE' if b['futura'] else '') + (' · NUEVA' if b['nueva'] else '')
            l.texto(66, y + 8, 1150, 26, titulo, tam=15, negrita=True, color='1D4ED8')
            partes = [[('Documento de respaldo', True)], b['documento'], [('Motivo', True)], b['motivo']]
            if b['atiende']:
                partes += [[('Atiende las solicitudes de cambio', True)], f"{b['atiende']} ({'se resuelven al regir' if b['futura'] else 'resueltos'})"]
            if b['aprobada']:
                partes += [[('Aprobada el', True)], b['aprobada']]
            l.texto(66, y + 40, 430, 200, partes, tam=12)
            yy = y + 40
            if b['valores']:
                filas = [['Qué cambió', 'Antes', 'Ahora']] + [[v['etiqueta'], v['antes'], v['ahora']] for v in b['valores']]
                tabla = l.s.shapes.add_table(len(filas), 3, _e(520), _e(yy), _e(690), _e(26 * len(filas))).table
                for j, ancho in enumerate((290, 200, 200)):
                    tabla.columns[j].width = _e(ancho)
                for i, fila in enumerate(filas):
                    tabla.rows[i].height = _e(26)
                    for j, valor in enumerate(fila):
                        celda = tabla.cell(i, j)
                        celda.text = str(valor)
                        celda.fill.solid()
                        celda.fill.fore_color.rgb = _rgb('4B5563' if i == 0 else 'EEF4FB' if i % 2 else 'FFFFFF')
                        par = celda.text_frame.paragraphs[0]
                        par.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.RIGHT
                        for run in par.runs:
                            run.font.size = Pt((10 if i == 0 else 11.5) * .75)
                            run.font.bold = i == 0 or j == 2
                            run.font.color.rgb = _rgb('FFFFFF' if i == 0 else TEXTO)
                yy += 26 * len(filas) + 8
            if b['detalle']:
                l.puntos(520, yy, 690, max(y + 240 - yy, 30), [f"{d['etiqueta']} ({d['n']}): {d['texto']}" for d in b['detalle']],
                         tam=12, max_items=4, max_car=190, espacio=3)
            elif not b['valores']:
                l.texto(520, yy, 690, 24, 'Sin diferencias en valores, ítems ni hitos.', tam=12, color='9CA3AF', cursiva=True)
        l.pie()


def _proximas(prs, c):
    l = Lamina(prs, c)
    l.titulo('Próximas actividades')
    grupos = c['lookahead_grupos']
    if not grupos:
        l.puntos(60, 100, 1150, 540, c['lookahead'], tam=22, vacio='Sin próximos hitos pendientes.', max_items=8, max_car=200, espacio=10)
    else:   # un bloque por servicio, de a dos por fila
        filas = math.ceil(len(grupos) / 2)
        alto = min(260, (560 - 20 * (filas - 1)) / filas)
        for k, (nombre, items) in enumerate(grupos):
            x, y = 48 + (k % 2) * 600, 100 + (k // 2) * (alto + 20)
            l.caja(x, y, 560, alto, fill='F8FBFF', line='BFDBFE', radio=14)
            if nombre:
                l.texto(x + 14, y + 8, 530, 24, nombre, tam=14, negrita=True, color='1D4ED8')
            l.puntos(x + 14, y + (40 if nombre else 12), 532, alto - (50 if nombre else 20), items, tam=15,
                     vacio='Sin próximos hitos pendientes.', max_items=LOOKAHEAD_POR_SERVICIO, max_car=120, espacio=6)
    l.pie()


def _fotos(prs, c):
    paginas = c['paginas_fotos']
    total = len(c['fotos'])
    for n, pagina in enumerate(paginas, start=1):
        l = Lamina(prs, c)
        l.titulo('Registro fotográfico', f"{total} foto{'s' if total != 1 else ''}" + (f' · {n} de {len(paginas)}' if len(paginas) > 1 else ''))
        ancho, alto = (1184 - 18 * 2) / 3, 273   # cuadrícula fija de 3 × 2: todas las fotos del mismo tamaño en todas las láminas
        for i, foto in enumerate(pagina):
            x, y = 48 + (i % 3) * (ancho + 18), 92 + (i // 3) * (alto + 14)
            pic = l.foto(_bytes(foto['url']), x, y, ancho, alto - 38, modo='cover')   # recortada al centro para llenar la caja
            if pic:
                pic.line.color.rgb = _rgb('E5E7EB')
                pic.line.width = Pt(.75)
            leyenda = l.texto(x, y + alto - 34, ancho, 32, [[(foto['titulo'], True)]], tam=11.5, color=TEXTO, alinear=PP_ALIGN.CENTER)
            if foto['leyenda']:
                run = leyenda.text_frame.paragraphs[0].add_run()
                run.text = ' · ' + recortar(foto['leyenda'], 100)
                run.font.size = Pt(11.5 * .75)
                run.font.color.rgb = _rgb('4B5563')
        l.pie()


def pptx(c):
    """Bytes del .pptx."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = _e(ANCHO), _e(ALTO)
    for dibujar in (_portada, _desempeno, _estado, _servicios, _avance, _hitos, _cambios, _bases, _proximas, _fotos):
        dibujar(prs, c)
    propiedades = prs.core_properties
    propiedades.title = f"{c['titulo']} · {c['subtitulo']}"
    propiedades.subject = f"Corte al {c['f']['corte']}"
    salida = io.BytesIO()
    prs.save(salida)
    return salida.getvalue()
