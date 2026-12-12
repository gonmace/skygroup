"""Curva S y valor ganado (PMBOK). Python puro: trabaja sobre la foto de la línea base (`LineaBase.datos`).

- BAC: suma de cantidad × precio unitario de los ítems.
- PV (valor planificado) a una fecha: cada ítem se reparte linealmente, día por día, entre su inicio y su fin. Un ítem
  sin fechas (el contratista no lo programó) no suma al PV, pero su avance sí suma al EV.
- EV (valor ganado): cantidad ejecutada × precio unitario, con tope en la cantidad contratada del ítem.
- SPI = EV / PV · SV = EV − PV. No se calcula costo real (el supervisor no lo conoce).
- Fin proyectado: con el cronograma dentro de la tolerancia, el fin programado + el atraso actual en días (el atraso no
  se repite); fuera de ella, inicio + duración / SPI. La duración es la del plazo o, si el cronograma de la línea base
  pasa del plazo, la del cronograma. Es una estimación gruesa: al inicio y cerca del final el SPI es poco fiable.
"""
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from math import ceil
from typing import NamedTuple

CERO, UNO, CIEN = Decimal(0), Decimal(1), Decimal(100)
TOLERANCIA_RIESGO = Decimal(2)   # puntos porcentuales por debajo de lo programado para marcar «en riesgo»
SPI_CRITICO = Decimal('0.85')
SPI_TOLERADO = Decimal('0.90')        # desde aquí no se reporta atraso (±10 %)
SPI_FUERA_CONTROL = Decimal('0.80')   # por debajo, y con atraso en días, el estado es «Crítico»


def d(valor):
    return Decimal(str(valor)) if valor not in (None, '') else CERO


def fecha(valor):
    return valor if isinstance(valor, date) else date.fromisoformat(valor)


def monto(item):
    return d(item['cantidad']) * d(item['precio_unitario'])


def bac(items):
    return sum((monto(i) for i in items), CERO)


def programado(item):
    """¿Tiene inicio y fin? Sin ellos el ítem no entra en el valor planificado."""
    return bool(item.get('inicio') and item.get('fin'))


def fin_cronograma(items):
    """Último fin programado de los ítems (None si ninguno tiene fechas)."""
    return max((fecha(i['fin']) for i in items if programado(i)), default=None)


def fraccion_programada(item, al):
    """Parte del ítem (0–1) que debía estar ejecutada al terminar el día `al` (0 si no está programado)."""
    if not programado(item):
        return CERO
    inicio, fin = fecha(item['inicio']), fecha(item['fin'])
    if al < inicio:
        return CERO
    if al >= fin:
        return UNO
    return Decimal((al - inicio).days + 1) / Decimal((fin - inicio).days + 1)


def pv(items, al):
    return sum((monto(i) * fraccion_programada(i, al) for i in items), CERO)


def dias_de_atraso(items, ganado, corte):
    """Tiempo ganado (PMBOK, «earned schedule»): días entre el corte y el día en que lo planificado igualaba lo ganado.
    Positivo = atraso; negativo = adelanto. None si no hay nada programado o lo ganado supera todo lo planificado."""
    if not any(programado(i) for i in items):
        return None
    inicio = min(fecha(i['inicio']) for i in items if programado(i))
    if pv(items, inicio - timedelta(days=1)) >= ganado and ganado > 0:
        return None
    fin = fin_cronograma(items)
    if pv(items, fin) < ganado:
        return None
    bajo, alto = inicio - timedelta(days=1), fin      # pv(bajo) < ganado <= pv(alto)
    while (alto - bajo).days > 1:
        medio = bajo + (alto - bajo) // 2
        if pv(items, medio) >= ganado:
            alto = medio
        else:
            bajo = medio
    return (corte - alto).days if ganado > 0 else (corte - inicio).days + 1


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
    fin_programado = fin_cronograma(items)
    duracion = max(plazo, (fin_programado - inicio).days + 1 if fin_programado else 0)
    transcurridos = max((corte - inicio).days + 1, 0)
    atraso = dias_de_atraso(items, ganado, corte)
    clase = _clase(spi, atraso, plazo, umbrales_de(base))
    fin_proyectado = None
    if total and ganado >= total:
        fin_proyectado = corte
    elif clase == 'ok' and atraso is not None:
        # Dentro de la tolerancia no se extrapola el SPI (al inicio exagera): el atraso actual se suma al fin programado.
        fin_proyectado = inicio + timedelta(days=duracion - 1 + atraso)
    elif spi:
        dias = ceil(Decimal(duracion) / spi)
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
        # El cronograma de la línea base puede pasar del plazo del contrato (p. ej. el del contratista, sin ampliación
        # aprobada): se informa, no se corrige.
        'fin_programado': fin_programado,
        'exceso_cronograma': max((fin_programado - fin).days, 0) if fin_programado else 0,
        'sin_programar': sum(1 for i in items if not programado(i)),
        'estado_cronograma': estado_cronograma(spi, umbrales_de(base), atraso, plazo),
        'atraso_dias': atraso,
    }


class Umbrales(NamedTuple):
    """Umbrales de control del cronograma (PMBOK los deja al plan de gestión del cronograma). Son RELATIVOS, para que
    valgan igual en un proyecto de un mes que en uno de tres años; cada empresa los ajusta."""
    spi_tolerado: Decimal = SPI_TOLERADO          # desde aquí no se reporta atraso (±10 %)
    spi_critico: Decimal = SPI_FUERA_CONTROL      # por debajo, y con atraso fuera de tolerancia, es «Crítico»
    atraso_pct: Decimal = Decimal('3')            # atraso tolerado, en % del plazo del contrato


def umbrales_de(base):
    """Umbrales de control de una línea base; las anteriores a esto usan los de partida."""
    u, p = base.get('umbrales') or {}, Umbrales()
    return Umbrales(d(u.get('spi_tolerado', p.spi_tolerado)), d(u.get('spi_critico', p.spi_critico)),
                    d(u.get('atraso_pct', p.atraso_pct)))


def _clase(spi, atraso, plazo, u):
    """'ok' | 'parcial' | 'vacio' del cronograma contra los umbrales. En plazo: SPI ≥ `spi_tolerado` O atraso dentro de la
    tolerancia (`atraso_pct` % del plazo). Fuera de ella: «parcial» si el SPI está sobre `spi_critico`, «vacio» si no.
    Sin atraso en días (no hay cronograma que lo mida) decide solo el SPI."""
    if spi is None or spi >= u.spi_tolerado:
        return 'ok'
    if atraso is not None and Decimal(atraso) <= Decimal(plazo) * u.atraso_pct / CIEN:
        return 'ok'
    return 'vacio' if spi < u.spi_critico else 'parcial'


def estado_cronograma(spi, u=None, atraso=None, plazo=0):
    """('ok' | 'parcial' | 'vacio' | '', texto) del valor ganado frente al planificado (PMBOK: SV y SPI), con los mismos
    umbrales que el estado general. El EV siempre es positivo; lo que dice si hay atraso es su comparación con el PV."""
    if spi is None:
        return '', 'Sin valor planificado'
    clase = _clase(spi, atraso, plazo, u or Umbrales())
    if clase == 'ok':
        if spi > Decimal('1.02'):
            return 'ok', 'Adelantado'
        # «Al día» solo con SPI ≥ 1: un atraso dentro de la tolerancia no es estar al día.
        return ('ok', 'Al día') if spi >= 1 else ('ok', 'Dentro de la tolerancia')
    return ('vacio', 'Atraso crítico') if clase == 'vacio' else ('parcial', 'Atrasado')


def estado_sugerido(ind, umbrales=None):
    """('ok' | 'parcial' | 'vacio', texto) del estado general propuesto (el supervisor lo confirma). Mismos umbrales que
    `estado_cronograma` (ver `_clase`); además, «Crítico» si el plazo ya venció sin terminar.
    Con atraso: SPI entre `spi_critico` y `spi_tolerado` y atraso fuera de tolerancia; Crítico: SPI bajo `spi_critico`."""
    if ind['dias_restantes'] < 0 and ind['pct_real'] < CIEN:
        return 'vacio', 'Crítico'
    clase = _clase(ind['spi'], ind.get('atraso_dias'), ind['plazo_dias'], umbrales or Umbrales())
    return {'ok': ('ok', 'En plazo'), 'parcial': ('parcial', 'Con atraso'), 'vacio': ('vacio', 'Crítico')}[clase]


ESTADOS_GENERALES = ('En plazo', 'Con atraso', 'Crítico')   # de mejor a peor


def estados_admitidos(sugerido):
    """Los que el supervisor puede fijar: el que indica el análisis o uno peor. Nunca uno mejor: taparía un atraso."""
    return ESTADOS_GENERALES[ESTADOS_GENERALES.index(sugerido):] if sugerido in ESTADOS_GENERALES else ESTADOS_GENERALES


def estado_efectivo(guardado, sugerido):
    """El guardado, salvo que el análisis de hoy sea peor (cambiaron los volúmenes): entonces manda el análisis."""
    return guardado if guardado in estados_admitidos(sugerido) else sugerido


def hito(base, datos_hito, historia, corte, cumplidos=None):
    """Estado de un hito a la fecha de corte. `historia`: [(fecha de corte, {id: acumulado}), …] en orden, incluida la
    actual: sirve para saber en qué informe se cumplió. Un hito sin ítems pero con fecha propia usa su fecha programada y
    `cumplidos` ({id del hito: fecha real}); se ve cumplido solo si esa fecha no pasa del corte."""
    if not datos_hito['items'] and datos_hito.get('fecha'):
        return hito_de_contrato(datos_hito, corte, (cumplidos or {}).get(datos_hito.get('id')))
    ids = set(datos_hito['items'])
    items = [i for i in base['items'] if i['id'] in ids]
    total = bac(items)
    # Un hito con ítems y fecha propia: el avance sale de los ítems y la fecha programada es la propia.
    planificada = fecha(datos_hito['fecha']) if datos_hito.get('fecha') else fin_cronograma(items)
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
            'fila': estado[2], 'tipo': 'items', 'id': datos_hito.get('id')}


def hito_de_contrato(datos_hito, corte, cumplido):
    """Hito sin ítems: no tiene avance en %, solo si se cumplió (y cuándo) contra su fecha programada."""
    planificada = fecha(datos_hito['fecha'])
    cumplido_el = cumplido if cumplido and cumplido <= corte else None
    if cumplido_el:
        estado = ('cumplido', 'Cumplido', 'ok') if cumplido_el <= planificada else ('cumplido', 'Cumplido con atraso', 'parcial')
    elif corte > planificada:
        estado = ('atrasado', 'Atrasado', 'vacio')
    else:
        estado = ('pendiente', 'Pendiente', '')
    return {'nombre': datos_hito['nombre'], 'items': [], 'fecha': planificada, 'avance': None, 'programado': None,
            'cumplido_el': cumplido_el, 'estado': estado[0], 'estado_texto': estado[1], 'fila': estado[2],
            'tipo': 'contrato', 'id': datos_hito.get('id'),
            'atraso': (cumplido_el - planificada).days if cumplido_el and cumplido_el > planificada
            else ((corte - planificada).days if not cumplido_el and corte > planificada else 0)}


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
    fin = max([fin_cronograma(items) or inicio, inicio + timedelta(days=int(base['plazo_dias']) - 1)])
    cero = (inicio - timedelta(days=1), CERO)
    return {
        'programado': [cero] + [(f, porcentaje(pv(items, f), total)) for f in semanas(inicio, fin)],
        'real': [cero] + [(f, porcentaje(v, total)) for f, v in reales],
    }


def leer_monto(texto):
    """Decimal de un monto escrito en un campo con separador de miles: «1.234.567,89» (punto de miles, coma decimal), o
    sin miles («1234,5», «1234.5»). None si no es un número razonable (finito, menor de 1e11)."""
    t = str(texto if texto is not None else '').strip().replace(' ', '')
    if not t:
        return None
    if ',' in t:
        t = t.replace('.', '').replace(',', '.')
    elif re.fullmatch(r'-?\d{1,3}(\.\d{3})+', t):
        t = t.replace('.', '')
    try:
        valor = Decimal(t)
    except InvalidOperation:
        return None
    return valor if valor.is_finite() and abs(valor) < Decimal('1e11') else None
