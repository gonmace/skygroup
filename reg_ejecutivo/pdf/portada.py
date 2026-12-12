"""Portada del reporte ejecutivo: copia de la lámina de título del modelo («Reporte diario ejecutivo»). Se dibuja en el lienzo de la presentación (1280 × 720 px) con la composición del modelo (1056 × 816 px, 4:3)
a escala uniforme y centrada; el trazo rojo llega hasta el borde izquierdo, como en el modelo.

Del modelo se conserva: título fino de 40 px + «#N», subtítulo en mayúsculas, trazo de pincel rojo, logo del cliente abajo a la izquierda
y la foto de Coca-Cola del modelo (`foto.jpg`, fija) recortada en el mosaico de formas redondeadas de la derecha (`mosaico.json`: polígonos tomados del PDF original)."""
import base64
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw

DIR = Path(__file__).with_name('portada')

# Medidas del modelo (px del lienzo 1056 × 816). La escala lleva su alto (816) al de la lámina (720).
MODELO_ANCHO, MODELO_ALTO = 1056, 816
LAMINA_ANCHO, LAMINA_ALTO = 1280, 720
ESCALA = LAMINA_ALTO / MODELO_ALTO
DESPLAZAMIENTO = (LAMINA_ANCHO - MODELO_ANCHO * ESCALA) / 2

MOSAICO = (495, 137, 542, 542)          # x, y, ancho, alto del cuadrado que ocupa el mosaico
FOTO = (341.44, 136.96, 849.76, 542.4)  # donde el modelo coloca la foto detrás del recorte
TITULO = (16.8, 299, 470)               # x, y, ancho del título («REPORTE DIARIO EJECUTIVO» y «#N»; interlineado 0,9)
SUBTITULO = (16.5, 433, 470)            # x, y, ancho del subtítulo (proyecto · servicio, en mayúsculas)
TRAZO = (0, 472, 510, 12.2)             # x, y, ancho, alto del trazo rojo del modelo
LOGO_CLIENTE = (35.5, 503, 182, 182)    # caja del logo del cliente
LOGO_RECOMPUESTO = (35.5, 503, 330, 182)  # caja del logo recompuesto (es más ancho)
TAM_TITULO, TAM_SUBTITULO = 40.1, 22.4
COLOR_TEXTO = '#151912'


def _x(x):
    return DESPLAZAMIENTO + x * ESCALA


def _y(y):
    return y * ESCALA


def caja(rect):
    """(x, y, ancho, alto) de una medida del modelo, en px de la lámina."""
    x, y, w, h = rect
    return _x(x), _y(y), w * ESCALA, h * ESCALA


def tam(px):
    return px * ESCALA


def data_uri(datos, mime):
    return f'data:{mime};base64,' + base64.b64encode(datos).decode()


def trazo():
    """El trazo de pincel del modelo (PNG), estirado desde el borde izquierdo de la lámina hasta el mosaico."""
    return (DIR / 'trazo.png').read_bytes()


def rect_trazo():
    _, y, _, h = caja(TRAZO)
    return 0, y, _x(MOSAICO[0] + 15), h


def _recortar_cubriendo(foto, ancho, alto):
    """La foto escalada y recortada al centro para llenar ancho × alto."""
    f = max(ancho / foto.width, alto / foto.height)
    nueva = foto.resize((max(int(foto.width * f + .5), ancho), max(int(foto.height * f + .5), alto)), Image.LANCZOS)
    x, y = (nueva.width - ancho) // 2, (nueva.height - alto) // 2
    return nueva.crop((x, y, x + ancho, y + alto))


def mosaico_jpeg(foto_bytes, relleno='#e5e7eb', lado=1100):
    """JPEG cuadrado del mosaico: la foto (o el color de `relleno`) recortada en las formas del modelo, sobre blanco."""
    mx, my, mw, mh = MOSAICO
    fx, fy, fw, fh = FOTO
    k = lado / mw                                   # px de salida por px del modelo
    lienzo = Image.new('RGB', (lado, int(mh * k)), 'white')
    if foto_bytes:
        foto = _recortar_cubriendo(Image.open(io.BytesIO(foto_bytes)).convert('RGB'), int(fw * k), int(fh * k))
        capa = Image.new('RGB', lienzo.size, 'white')
        capa.paste(foto, (int((fx - mx) * k), int((fy - my) * k)))
    else:
        capa = Image.new('RGB', lienzo.size, relleno)
    sobre = 2                                       # sobremuestreo para el borde de las formas
    mascara = Image.new('L', (lienzo.width * sobre, lienzo.height * sobre), 0)
    pincel = ImageDraw.Draw(mascara)
    for poligono in json.loads((DIR / 'mosaico.json').read_text()):
        pincel.polygon([(x * k * sobre, y * k * sobre) for x, y in poligono], fill=255)
    mascara = mascara.resize(lienzo.size, Image.LANCZOS)
    lienzo.paste(capa, (0, 0), mascara)
    salida = io.BytesIO()
    lienzo.save(salida, 'JPEG', quality=88, optimize=True)
    return salida.getvalue()


def logo_pie(uri, alto=60):
    """El logo reducido para el pie de las láminas (se ve a 20 px de alto, a ~3× para que imprima nítido). El original
    (cientos de KB) se repetía en el HTML de cada lámina. Sin imagen legible, se devuelve tal cual."""
    if not uri or ',' not in uri:
        return uri
    try:
        im = Image.open(io.BytesIO(base64.b64decode(uri.split(',', 1)[1])))
        im.load()
    except (ValueError, OSError):
        return uri
    if im.height <= alto:
        return uri
    im = im.convert('RGBA').resize((max(1, round(im.width * alto / im.height)), alto), Image.LANCZOS)
    salida = io.BytesIO()
    im.save(salida, 'PNG', optimize=True)
    return data_uri(salida.getvalue(), 'image/png')


def logo_recompuesto(uri):
    """El logo de la empresa (isotipo + «Embol S.A.» chico + «RedLine» grande) con los tamaños cambiados: «Embol S.A.» mayor y
    «RedLine» menor. Solo si es la imagen de 549 × 251 px conocida (se corta por zonas); con otra, se devuelve tal cual."""
    if not uri or ',' not in uri:
        return uri
    try:
        im = Image.open(io.BytesIO(base64.b64decode(uri.split(',', 1)[1]))).convert('RGBA')
    except (ValueError, OSError):
        return uri
    if im.size != (549, 251):
        return uri
    isotipo = im.crop((0, 0, 265, 251))
    embol = im.crop((266, 62, 549, 120))
    redline = im.crop((262, 122, 549, 251))
    embol = embol.resize((int(embol.width * 1.55), int(embol.height * 1.55)), Image.LANCZOS)
    redline = redline.resize((int(redline.width * .72), int(redline.height * .72)), Image.LANCZOS)
    x = isotipo.width + 8
    lienzo = Image.new('RGBA', (x + embol.width, 251), (0, 0, 0, 0))
    lienzo.alpha_composite(isotipo, (0, 0))
    lienzo.alpha_composite(embol, (x, 14))
    lienzo.alpha_composite(redline, (x, 14 + embol.height + 10))
    salida = io.BytesIO()
    lienzo.save(salida, 'PNG')
    return data_uri(salida.getvalue(), 'image/png')


def datos(c):
    """Todo lo que necesitan el PDF y el PowerPoint para la portada (rectángulos en px de la lámina e imágenes)."""
    foto = (DIR / 'foto.jpg').read_bytes()   # la foto de Coca-Cola del modelo: va siempre, es la imagen del cliente
    logo = logo_recompuesto(c.get('logo'))
    mx, my, mw, mh = caja(MOSAICO)
    jpeg, recorte = mosaico_jpeg(foto), trazo()
    return {
        'mosaico': jpeg, 'mosaico_uri': data_uri(jpeg, 'image/jpeg'), 'mosaico_rect': (mx, my, mw, mh),
        'trazo': recorte, 'trazo_uri': data_uri(recorte, 'image/png'), 'trazo_rect': rect_trazo(),
        'titulo_pos': (_x(TITULO[0]), _y(TITULO[1]), TITULO[2] * ESCALA),
        'subtitulo_pos': (_x(SUBTITULO[0]), _y(SUBTITULO[1]), SUBTITULO[2] * ESCALA), 'tam_titulo': tam(TAM_TITULO), 'tam_subtitulo': tam(TAM_SUBTITULO),
        'logo_cliente_rect': caja(LOGO_RECOMPUESTO if logo != c.get('logo') else LOGO_CLIENTE), 'logo_cliente': logo,
        'color': COLOR_TEXTO,
    }
