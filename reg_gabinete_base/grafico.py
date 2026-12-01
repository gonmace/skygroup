"""Curva S dibujada en SVG en el servidor (sin librerías). La usan la pantalla (colores por clase CSS) y el PDF
(`colores` explícitos, porque la imagen no hereda estilos)."""
from datetime import timedelta
from html import escape

ANCHO, ALTO = 760, 300
IZQ, DER, ARR, ABA = 44, 14, 14, 34


def svg_curva(curva, corte=None, colores=None):
    puntos = curva['programado'] + curva['real']
    if len(curva['programado']) < 2:
        return ''
    desde = min(f for f, _ in puntos)
    hasta = max(f for f, _ in puntos)
    rango = max((hasta - desde).days, 1)

    def x(f):
        return IZQ + (ANCHO - IZQ - DER) * (f - desde).days / rango

    def y(p):
        return ARR + (ALTO - ARR - ABA) * (1 - min(float(p), 100) / 100)

    def estilo(clase, **atributos):
        if colores is None:
            return f'class="{clase}"'
        return ' '.join(f'{k.replace("_", "-")}="{v}"' for k, v in atributos.items())

    c = colores or {}
    texto = estilo('gb-curva-texto', fill='#555555', font_size='10', font_family='sans-serif')
    partes = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ANCHO} {ALTO}" width="{ANCHO}" height="{ALTO}" '
              f'class="gb-curva" role="img" aria-label="Curva S: avance programado y real">']
    for p in (0, 25, 50, 75, 100):
        partes.append(f'<line x1="{IZQ}" x2="{ANCHO - DER}" y1="{y(p):.1f}" y2="{y(p):.1f}" '
                      f'{estilo("gb-curva-rejilla", stroke="#dddddd", stroke_width="1")}/>')
        partes.append(f'<text x="{IZQ - 6}" y="{y(p) + 3:.1f}" text-anchor="end" {texto}>{p}%</text>')
    marcas = 6
    for n in range(marcas + 1):
        f = desde + timedelta(days=round(rango * n / marcas))
        ancla = 'start' if n == 0 else 'end' if n == marcas else 'middle'
        partes.append(f'<text x="{x(f):.1f}" y="{ALTO - 12}" text-anchor="{ancla}" {texto}>{f:%d/%m/%y}</text>')
    if corte and desde <= corte <= hasta:
        partes.append(f'<line x1="{x(corte):.1f}" x2="{x(corte):.1f}" y1="{ARR}" y2="{ALTO - ABA}" stroke-dasharray="3 3" '
                      f'{estilo("gb-curva-corte", stroke="#888888", stroke_width="1")}/>')
    for serie, clase, color, trazo, etiqueta in (
            ('programado', 'gb-curva-programado', c.get('programado', '#6b7280'), '6 4', 'Programado'),
            ('real', 'gb-curva-real', c.get('real', '#1e3a5f'), '', 'Real')):
        linea = ' '.join(f'{x(f):.1f},{y(p):.1f}' for f, p in curva[serie])
        guion = f' stroke-dasharray="{trazo}"' if trazo else ''
        partes.append(f'<polyline fill="none" points="{linea}"{guion} {estilo(clase, stroke=color, stroke_width="2.5")}/>')
        if serie == 'real':
            for f, p in curva[serie][1:]:
                partes.append(f'<circle cx="{x(f):.1f}" cy="{y(p):.1f}" r="3.5" {estilo(clase + "-punto", fill=color)}>'
                              f'<title>{escape(etiqueta)} {f:%d/%m/%Y}: {float(p):.1f}%</title></circle>')
    return ''.join(partes) + '</svg>'
