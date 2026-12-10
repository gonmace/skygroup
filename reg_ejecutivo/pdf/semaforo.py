"""Semáforo del reporte ejecutivo: una columna vertical con la carcasa oscura, tres lámparas con su aro y visera, y la luz del
estado encendida (con brillo); las otras dos, apagadas pero con su tinte. El PowerPoint lo dibuja con las mismas medidas."""
import base64

# viewBox 64 × 136; lámparas de radio 15 centradas en x = 32
ANCHO, ALTO = 64, 136
CENTROS = {'rojo': 28, 'amarillo': 68, 'verde': 108}
RADIO = 15
COLORES = {   # (encendida, brillo claro, apagada)
    'rojo': ('#ef4444', '#fecaca', '#4a2a2d'),
    'amarillo': ('#fbbf24', '#fde68a', '#4b4228'),
    'verde': ('#22c55e', '#bbf7d0', '#27432f'),
}
CARCASA, BORDE, ARO = '#2f343b', '#14171b', '#0e1013'


def svg(estado):
    partes = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ANCHO} {ALTO}" width="{ANCHO}" height="{ALTO}">',
              '<defs>']
    for clave, (vivo, claro, _) in COLORES.items():
        partes.append(f'<radialGradient id="l-{clave}" cx="40%" cy="35%" r="70%"><stop offset="0" stop-color="{claro}"/>'
                      f'<stop offset=".45" stop-color="{vivo}"/><stop offset="1" stop-color="{vivo}"/></radialGradient>'
                      f'<radialGradient id="b-{clave}" r="50%"><stop offset=".55" stop-color="{vivo}" stop-opacity=".55"/>'
                      f'<stop offset="1" stop-color="{vivo}" stop-opacity="0"/></radialGradient>')
    partes.append('</defs>')
    partes.append(f'<rect x="12" y="2" width="40" height="{ALTO - 4}" rx="9" fill="{CARCASA}" stroke="{BORDE}" stroke-width="2"/>')
    for clave, cy in CENTROS.items():
        vivo, claro, apagado = COLORES[clave]
        encendida = clave == estado
        if encendida:
            partes.append(f'<circle cx="32" cy="{cy}" r="{RADIO + 9}" fill="url(#b-{clave})"/>')
        partes.append(f'<circle cx="32" cy="{cy}" r="{RADIO + 2}" fill="{ARO}"/>')
        partes.append(f'<circle cx="32" cy="{cy}" r="{RADIO}" fill="{"url(#l-" + clave + ")" if encendida else apagado}"/>')
        if not encendida:   # reflejo tenue de la lente apagada
            partes.append(f'<ellipse cx="{27}" cy="{cy - 6}" rx="6" ry="3" fill="#ffffff" opacity=".12"/>')
        # visera sobre la lámpara
        partes.append(f'<path d="M{32 - RADIO - 3} {cy - 7} Q32 {cy - RADIO - 9} {32 + RADIO + 3} {cy - 7} L{32 + RADIO + 1} {cy - 3} '
                      f'Q32 {cy - RADIO - 3} {32 - RADIO - 1} {cy - 3} Z" fill="#1f2328" stroke="{BORDE}" stroke-width="1"/>')
    partes.append('</svg>')
    return ''.join(partes)


def data_uri(estado):
    return 'data:image/svg+xml;base64,' + base64.b64encode(svg(estado).encode()).decode()
