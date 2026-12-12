"""Curva S dibujada en SVG en el servidor (sin librerías). La usan la pantalla (colores por clase CSS) y el PDF
(`colores` explícitos, porque la imagen no hereda estilos)."""
from html import escape

MESES = ('Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic')   # sin depender del idioma del servidor
ANCHO, ALTO = 760, 300
IZQ, DER, ARR, ABA = 44, 14, 14, 34


def svg_curva(curva, corte=None, colores=None, valores=None, fechar_corte=False):
    """`valores`: {'programado': %, 'real': %} a la fecha de corte; con ellos se marca cada valor sobre la escala.
    `fechar_corte`: escribe la fecha de corte en vertical junto a su línea."""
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
    # Eje de tiempo en meses (Ene/26): una marca el día 1 de cada mes; en proyectos largos, cada 2, 3, 6… meses (máx. ~12).
    inicios = []
    anio, mes = desde.year, desde.month
    while True:
        primero = desde.replace(year=anio, month=mes, day=1)
        if primero > hasta:
            break
        if primero >= desde:
            inicios.append(primero)
        anio, mes = (anio + 1, 1) if mes == 12 else (anio, mes + 1)
    paso = max(1, -(-len(inicios) // 12))
    for f in inicios[::paso]:
        partes.append(f'<line x1="{x(f):.1f}" x2="{x(f):.1f}" y1="{ALTO - ABA}" y2="{ALTO - ABA + 4}" '
                      f'{estilo("gb-curva-rejilla", stroke="#999999", stroke_width="1")}/>')
        partes.append(f'<text x="{x(f):.1f}" y="{ALTO - 12}" text-anchor="middle" {texto}>{MESES[f.month - 1]}/{f:%y}</text>')
    if corte and desde <= corte <= hasta:
        partes.append(f'<line x1="{x(corte):.1f}" x2="{x(corte):.1f}" y1="{ARR}" y2="{ALTO - ABA}" stroke-dasharray="3 3" '
                      f'{estilo("gb-curva-corte", stroke="#888888", stroke_width="1")}/>')
        if fechar_corte:   # a la izquierda de la línea y arriba: ahí las curvas todavía van por abajo
            xr, yr = x(corte) - 5, y(100) + 4
            partes.append(f'<text x="{xr:.1f}" y="{yr:.1f}" text-anchor="end" transform="rotate(-90 {xr:.1f} {yr:.1f})" '
                          f'{estilo("gb-curva-texto", fill="#555555", font_size="7.5", font_family="sans-serif")}>'
                          f'Corte {corte:%d/%m/%Y}</text>')
    colores_serie = {'programado': c.get('programado', '#6b7280'), 'real': c.get('real', '#1e3a5f')}
    marcas_corte = []   # se dibujan encima de las curvas
    if corte and valores and desde <= corte <= hasta:
        xc = x(corte)
        # «Prog.» arriba a la izquierda y «Real» abajo a la derecha del cruce: ahí no pasa ninguna línea.
        for serie, rotulo, desplazo, a_la_izquierda in (('programado', 'Prog.', -6, True), ('real', 'Real', 14, False)):
            v = float(valores[serie])
            texto_valor = f'{v:.1f}'.replace('.', ',')
            marcas_corte.append(
                f'<line x1="{IZQ}" x2="{xc:.1f}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke-dasharray="2 3" '
                f'{estilo("gb-curva-corte", stroke=colores_serie[serie], stroke_width="1")}/>'
                f'<text x="{xc + (-6 if a_la_izquierda else 6):.1f}" y="{y(v) + desplazo:.1f}" '
                f'text-anchor="{"end" if a_la_izquierda else "start"}" font-weight="bold" '
                f'{estilo("gb-curva-texto", fill=colores_serie[serie], font_size="10", font_family="sans-serif")}>'
                f'{rotulo} {texto_valor} %</text>')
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
    return ''.join(partes + marcas_corte) + '</svg>'
