"""Curva S y valor ganado (PMBOK). Python puro: trabaja sobre la foto de la línea base (`LineaBase.datos`).

- BAC: suma de cantidad × precio unitario de los ítems.
- PV (valor planificado) a una fecha: cada ítem se reparte linealmente, día por día, entre su inicio y su fin.
- EV (valor ganado): cantidad ejecutada × precio unitario, con tope en la cantidad contratada del ítem.
- SPI = EV / PV · SV = EV − PV. No se calcula costo real (el supervisor no lo conoce).
- Fin proyectado = inicio + plazo / SPI. Es una estimación gruesa: cerca del final el SPI tiende a 1.
"""
from datetime import date, timedelta
from decimal import Decimal
from math import ceil

CERO, UNO, CIEN = Decimal(0), Decimal(1), Decimal(100)
TOLERANCIA_RIESGO = Decimal(2)   # puntos porcentuales por debajo de lo programado para marcar «en riesgo»
SPI_CRITICO = Decimal('0.85')


def d(valor):
    return Decimal(str(valor)) if valor not in (None, '') else CERO


def fecha(valor):
    return valor if isinstance(valor, date) else date.fromisoformat(valor)


def monto(item):
    return d(item['cantidad']) * d(item['precio_unitario'])


def bac(items):
    return sum((monto(i) for i in items), CERO)


def fraccion_programada(item, al):
    """Parte del ítem (0–1) que debía estar ejecutada al terminar el día `al`."""
    inicio, fin = fecha(item['inicio']), fecha(item['fin'])
    if al < inicio:
        return CERO
    if al >= fin:
        return UNO
    return Decimal((al - inicio).days + 1) / Decimal((fin - inicio).days + 1)


def pv(items, al):
    return sum((monto(i) * fraccion_programada(i, al) for i in items), CERO)


def ev_item(item, acumulado):
    """Valor ganado de un ítem: lo ejecutado a precio de contrato, sin pasar de lo contratado."""
    return max(min(d(acumulado), d(item['cantidad'])), CERO) * d(item['precio_unitario'])


def ev(items, acumulados):
    """`acumulados`: {id del ítem: cantidad ejecutada acumulada}."""
    return sum((ev_item(i, acumulados.get(i['id'], CERO)) for i in items), CERO)


def porcentaje(parte, total):
    return parte / total * CIEN if total else CERO


def indicadores(base, acumulados, corte):
    """Indicadores a la fecha de corte. `base` es la foto de la línea base."""
    items = base['items']
    total = bac(items)
    planificado, ganado = pv(items, corte), ev(items, acumulados)
    spi = ganado / planificado if planificado else None
    inicio, plazo = fecha(base['fecha_inicio']), int(base['plazo_dias'])
    fin = inicio + timedelta(days=plazo - 1)
    transcurridos = max((corte - inicio).days + 1, 0)
    fin_proyectado = None
    if total and ganado >= total:
        fin_proyectado = corte
    elif spi:
        dias = ceil(Decimal(plazo) / spi)
        if dias < 36500:
            fin_proyectado = inicio + timedelta(days=dias - 1)
    return {
        'bac': total, 'pv': planificado, 'ev': ganado, 'sv': ganado - planificado, 'spi': spi,
        'pct_programado': porcentaje(planificado, total), 'pct_real': porcentaje(ganado, total),
        'desviacion': porcentaje(ganado - planificado, total),
        'fecha_inicio': inicio, 'fecha_fin': fin, 'plazo_dias': plazo,
        'dias_transcurridos': transcurridos, 'dias_restantes': (fin - corte).days,
        'pct_plazo': min(porcentaje(Decimal(transcurridos), Decimal(plazo)), Decimal(999)),
        'fin_proyectado': fin_proyectado,
        'atraso_proyectado': (fin_proyectado - fin).days if fin_proyectado else None,
    }


def estado_sugerido(ind):
    """('ok' | 'parcial' | 'vacio', texto) según el SPI y el plazo."""
    spi, avance = ind['spi'], ind['pct_real']
    if ind['dias_restantes'] < 0 and avance < CIEN:
        return 'vacio', 'Crítico'
    if spi is None or spi >= Decimal('0.98'):
        return 'ok', 'En plazo'
    return ('vacio', 'Crítico') if spi < SPI_CRITICO else ('parcial', 'Con atraso')


def hito(base, datos_hito, historia, corte):
    """Estado de un hito a la fecha de corte. `historia`: [(fecha de corte, {id: acumulado}), …] en orden, incluida la
    actual: sirve para saber en qué informe se cumplió."""
    ids = set(datos_hito['items'])
    items = [i for i in base['items'] if i['id'] in ids]
    total = bac(items)
    planificada = max((fecha(i['fin']) for i in items), default=None)
    acumulados = historia[-1][1] if historia else {}

    def completo(acc):
        return bool(items) and all(d(acc.get(i['id'], CERO)) >= d(i['cantidad']) for i in items)

    cumplido_el = None
    if completo(acumulados):
        cumplido_el = next(f for f, acc in historia if completo(acc))
    avance = porcentaje(ev(items, acumulados), total)
    programado = porcentaje(pv(items, corte), total)
    if cumplido_el:
        estado = ('cumplido', 'Cumplido', 'ok')
    elif planificada and corte > planificada:
        estado = ('atrasado', 'Atrasado', 'vacio')
    elif avance < programado - TOLERANCIA_RIESGO:
        estado = ('riesgo', 'En riesgo', 'parcial')
    elif not avance and not programado:
        estado = ('pendiente', 'Pendiente', '')
    else:
        estado = ('en_plazo', 'En plazo', 'ok')
    return {'nombre': datos_hito['nombre'], 'items': items, 'fecha': planificada, 'avance': avance,
            'programado': programado, 'cumplido_el': cumplido_el, 'estado': estado[0], 'estado_texto': estado[1],
            'fila': estado[2]}


def semanas(inicio, fin):
    """Fechas cada 7 días desde el fin de la primera semana hasta cubrir `fin` (que siempre queda incluida)."""
    salida, f = [], inicio + timedelta(days=6)
    while f < fin:
        salida.append(f)
        f += timedelta(days=7)
    return salida + [fin]


def curva_s(base, reales):
    """Puntos de la curva S en % del BAC. `reales`: [(fecha de corte, EV)].
    Devuelve {'programado': [(fecha, %)], 'real': [(fecha, %)]}, ambas partiendo de 0 en el inicio."""
    items = base['items']
    total = bac(items)
    inicio = fecha(base['fecha_inicio'])
    fin = max([fecha(i['fin']) for i in items] + [inicio + timedelta(days=int(base['plazo_dias']) - 1)])
    cero = (inicio - timedelta(days=1), CERO)
    return {
        'programado': [cero] + [(f, porcentaje(pv(items, f), total)) for f in semanas(inicio, fin)],
        'real': [cero] + [(f, porcentaje(v, total)) for f, v in reales],
    }
