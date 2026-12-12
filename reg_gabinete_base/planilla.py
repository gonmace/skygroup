"""Importación de la planilla de ítems del contrato: desde Excel o copiando los APU del proyecto."""
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.core.exceptions import ValidationError

from .models import ItemContrato

COLUMNAS = ('Grupo (opcional)', 'Código', 'Descripción', 'Unidad', 'Cantidad', 'Precio unitario')   # el monto lo calcula el sistema
MAX_ITEMS = 1000
MAX_BYTES = 30 * 1024 * 1024   # las planillas de contrato traen fotos y carátulas


def plantilla_excel():
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = 'Ítems'
    ws.append(COLUMNAS)
    for celda in ws[1]:
        celda.font = Font(bold=True)
    ws.append(['Obras preliminares', '1.1', 'Instalación de faenas', 'glb', 1, 15000])
    for letra, ancho in zip('ABCDEF', (24, 10, 56, 9, 12, 16)):
        ws.column_dimensions[letra].width = ancho
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()


def _texto(v):
    return ' '.join(str(v if v is not None else '').split())


def numero(v, decimales='0.0001'):
    """Número de una celda: acepta números de Excel y textos «1.234,56» o «1234.56». None si no se entiende."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float, Decimal)):
        texto = str(v)
    else:
        texto = _texto(v).replace(' ', '')
        if ',' in texto:
            texto = texto.replace('.', '').replace(',', '.') if texto.rfind(',') > texto.rfind('.') \
                else texto.replace(',', '')
    try:
        n = Decimal(texto)
        return n.quantize(Decimal(decimales)) if n.is_finite() and 0 <= n < Decimal('1e11') else None
    except InvalidOperation:
        return None


def _fecha(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    for formato in ('%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y'):
        try:
            return datetime.strptime(_texto(v), formato).date()
        except ValueError:
            pass
    return None


# Encabezados aceptados por columna (normalizados: sin tildes ni puntuación). Las planillas de contrato reales los
# escriben de muchas formas («Item», «Item Descripción», «Und.», «P.U.»…).
SINONIMOS = {
    'Grupo': ('grupo', 'grupo opcional', 'capitulo', 'modulo', 'rubro', 'titulo'),
    'Código': ('codigo', 'item', 'n', 'no', 'nro', 'num', 'numero'),
    'Descripción': ('descripcion', 'item descripcion', 'descripcion del item', 'actividad', 'detalle', 'concepto'),
    'Unidad': ('unidad', 'und', 'unid', 'ud'),
    'Cantidad': ('cantidad', 'cant'),
    'Precio unitario': ('precio unitario', 'pu', 'p u', 'precio unit', 'costo unitario'),
    # Opcional: solo se usa para avisar si no cuadra con cantidad × precio unitario (el monto se calcula siempre).
    'Total': ('total', 'parcial', 'precio total', 'precio parcial', 'costo total', 'costo parcial', 'importe', 'monto'),
    'Inicio': ('inicio', 'fecha de inicio', 'comienzo'),
    'Fin': ('fin', 'fecha de fin', 'termino'),
}
OBLIGATORIAS = ('Descripción', 'Unidad', 'Cantidad', 'Precio unitario')
MAX_FILAS = MAX_ITEMS + 500
# Fila del total de la planilla: lo que sigue (firmas, notas) ya no son ítems. Los subtotales de grupo se saltan.
_TOTAL = re.compile(r'^(costo |monto |precio )?total\b')
_SUBTOTAL = re.compile(r'^sub ?total\b')


def _normal(v):
    texto = unicodedata.normalize('NFKD', _texto(v)).casefold()
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    return ' '.join(re.sub(r'[^\w ]+', ' ', texto).split())


def _columnas(fila):
    """{columna: posición} si la fila es la de encabezados (tiene las cuatro obligatorias); None si no."""
    posiciones = {}
    for i, valor in enumerate(fila):
        texto = _normal(valor)
        for columna, nombres in SINONIMOS.items():
            if texto in nombres and columna not in posiciones:
                posiciones[columna] = i
                break
    return posiciones if all(c in posiciones for c in OBLIGATORIAS) else None


def _hoja_con_items(wb):
    """(filas de datos, número de la primera, columnas) de la primera hoja con los encabezados en sus 20 primeras filas
    (la planilla de un contrato suele venir con carta, carátula y fotos en otras hojas). None si ninguna los tiene."""
    from itertools import islice
    for hoja in wb.worksheets:
        filas = hoja.iter_rows(values_only=True)
        for n, fila in enumerate(islice(filas, 20), start=1):
            posiciones = _columnas(fila)
            if posiciones:
                return list(islice(filas, MAX_FILAS)), n + 1, posiciones
    return None


def leer_excel(archivo, avisos=None):
    """[dict de campos de ItemContrato] de la hoja que tenga los encabezados. Lanza ValidationError con todo lo que
    haya que corregir (no se importa parcialmente). Si la planilla trae la columna Total, en `avisos` (lista) deja las filas
    cuyo total no es cantidad × precio unitario y si la suma no cuadra con el total que declara al pie: no bloquean."""
    avisos = [] if avisos is None else avisos
    from openpyxl import load_workbook
    if archivo.size > MAX_BYTES:
        raise ValidationError(f'El archivo supera los {MAX_BYTES // 1024 // 1024} MB.')
    try:
        wb = load_workbook(archivo, data_only=True, read_only=True)
        encontrada = _hoja_con_items(wb)
    except Exception as exc:   # openpyxl lanza tipos muy variados con archivos dañados
        raise ValidationError('No se pudo leer el archivo: debe ser un Excel .xlsx.') from exc
    if encontrada is None:
        raise ValidationError('No encontré en ninguna hoja los encabezados «Descripción», «Unidad», «Cantidad» y '
                              '«Precio unitario». Usa la plantilla descargable.')
    filas, primera, posiciones = encontrada
    items, errores, grupo, descuadres, declarado = [], [], '', [], None
    for n, fila in enumerate(filas, start=primera):
        def v(columna):
            i = posiciones.get(columna)
            return fila[i] if i is not None and i < len(fila) else None
        descripcion, unidad = _texto(v('Descripción')), _texto(v('Unidad'))
        sin_valores = v('Cantidad') in (None, '') and v('Precio unitario') in (None, '')
        if not unidad and _TOTAL.match(_normal(descripcion)):
            declarado = numero(v('Total'), '0.01') if v('Total') not in (None, '') else None
            break
        if _SUBTOTAL.match(_normal(descripcion)):
            continue
        grupo = _texto(v('Grupo')) or grupo
        if not unidad and sin_valores:
            if descripcion:   # fila de título: abre un grupo
                grupo = descripcion
            continue
        cantidad, precio = numero(v('Cantidad')), numero(v('Precio unitario'))
        fechas = {c: _fecha(v(c)) for c in ('Inicio', 'Fin')}
        problemas = [t for t, mal in (
            ('falta la descripción', not descripcion), ('falta la unidad', not unidad),
            ('cantidad no válida', cantidad is None), ('precio unitario no válido', precio is None),
            ('fecha no válida', any(v(c) not in (None, '') and fechas[c] is None for c in fechas)),
            ('el fin es anterior al inicio', all(fechas.values()) and fechas['Fin'] < fechas['Inicio'])) if mal]
        if problemas:
            errores.append(f'Fila {n}: {", ".join(problemas)}.')
            continue
        total = numero(v('Total'), '0.01') if v('Total') not in (None, '') else None
        if total is not None and not _cuadra(total, cantidad * precio):
            descuadres.append(f'fila {n} ({_codigo(v("Código")) or descripcion[:30]}): dice {_miles(total)} y '
                              f'cantidad × P.U. da {_miles(cantidad * precio)}')
        items.append({'agrupador': grupo[:120], 'codigo': _codigo(v('Código')), 'descripcion': descripcion[:300],
                      'unidad': unidad[:20], 'cantidad': cantidad, 'precio_unitario': precio,
                      'inicio': fechas['Inicio'], 'fin': fechas['Fin']})
    if errores:
        raise ValidationError(errores[:8] + ([f'…y {len(errores) - 8} más.'] if len(errores) > 8 else []))
    if not items:
        raise ValidationError('El archivo no tiene ítems.')
    if len(items) > MAX_ITEMS:
        raise ValidationError(f'La planilla admite hasta {MAX_ITEMS} ítems.')
    if descuadres:
        avisos.append(f'{len(descuadres)} total(es) de la planilla no cuadran con cantidad × precio unitario '
                      f'(se usa el cálculo): {"; ".join(descuadres[:4])}{"…" if len(descuadres) > 4 else ""}.')
    suma = sum((i['cantidad'] * i['precio_unitario'] for i in items), Decimal(0))
    if declarado is not None and not _cuadra(declarado, suma):
        avisos.append(f'El total al pie de la planilla dice {_miles(declarado)} y la suma de los ítems da {_miles(suma)}.')
    return items


def _cuadra(a, b):
    """Iguales salvo redondeo: la planilla redondea cada total a 2 decimales y el P.U. puede traer más."""
    return abs(a - b) <= max(Decimal('0.01'), abs(b) * Decimal('0.0005'))


def _miles(valor):
    texto = f'{Decimal(valor):,.2f}'
    return texto.replace(',', '·').replace('.', ',').replace('·', '.')


def _codigo(v):
    """Código de una celda: «1» y no «1.0» cuando Excel lo guardó como número."""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return _texto(v)[:30]


def clave_codigo(codigo):
    """El código tal como se compara: sin espacios de más ni mayúsculas («1.1» = «1.1 »). Vacío = sin código."""
    return ' '.join(str(codigo or '').split()).casefold()


def codigos_repetidos(items):
    """Códigos que están en dos o más ítems (se ignoran los ítems sin código). Una planilla real puede traerlos, pero un
    código identifica un solo ítem: el avance, el cronograma y los hitos se emparejan por él."""
    vistos, repetidos = set(), []
    for i in items:
        c = i['codigo'] if isinstance(i, dict) else i.codigo
        k = clave_codigo(c)
        if k and k in vistos and c not in repetidos:
            repetidos.append(c)
        vistos.add(k)
    return repetidos


def desde_apu(proyecto):
    """Los APU del proyecto como ítems: cantidad = metrado y precio = precio unitario calculado (0 si falta)."""
    from apu_catalogo.calculo import analizar
    from apu_catalogo.models import ItemModelo
    items = []
    for apu in ItemModelo.objects.filter(proyecto=proyecto, activo=True).select_related('categoria').order_by('codigo'):
        total = analizar(apu).total
        items.append({'agrupador': str(apu.categoria.nombre if apu.categoria_id else '')[:120], 'codigo': apu.codigo[:30],
                      'descripcion': apu.descripcion[:300], 'unidad': apu.unidad[:20],
                      'cantidad': apu.metrado or Decimal(0),
                      'precio_unitario': (total or Decimal(0)).quantize(Decimal('0.0001')), 'inicio': None, 'fin': None})
    return items


def agregar(pg, items):
    ultimo = pg.items.order_by('-orden').values_list('orden', flat=True).first() or 0
    ItemContrato.objects.bulk_create(
        [ItemContrato(base=pg, orden=ultimo + n, **item) for n, item in enumerate(items, start=1)])
    return len(items)


# ── Cronograma desde Excel ────────────────────────────────────────────────────
# Solo pone inicio y fin a los ítems que ya existen, emparejados como con MS Project (`project.emparejar`): por código o
# por descripción. Basta con las columnas Código y/o Descripción, Inicio y Fin.

def plantilla_cronograma(pg):
    """Excel con los ítems de la línea base (grupo, código, descripción) y las columnas Inicio y Fin para llenar."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = 'Cronograma'
    ws.append(('Código', 'Descripción', 'Inicio', 'Fin'))
    for celda in ws[1]:
        celda.font = Font(bold=True)
    grupo = None
    for i in pg.items.all():
        if i.agrupador != grupo:
            grupo = i.agrupador
            if grupo:
                ws.append((None, grupo))
                ws.cell(ws.max_row, 2).font = Font(bold=True)
        ws.append((i.codigo, i.descripcion, i.inicio, i.fin))
        for col in (3, 4):
            ws.cell(ws.max_row, col).number_format = 'dd/mm/yyyy'
    for letra, ancho in zip('ABCD', (10, 60, 13, 13)):
        ws.column_dimensions[letra].width = ancho
    ws.freeze_panes = 'A2'
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()


def _columnas_fechas(fila):
    posiciones = {}
    for i, valor in enumerate(fila):
        texto = _normal(valor)
        for columna in ('Código', 'Descripción', 'Inicio', 'Fin'):
            if texto in SINONIMOS[columna] and columna not in posiciones:
                posiciones[columna] = i
                break
    tiene = ('Inicio' in posiciones and 'Fin' in posiciones
             and ('Código' in posiciones or 'Descripción' in posiciones))
    return posiciones if tiene else None


def leer_cronograma_excel(archivo):
    """[project.Tarea] de la primera hoja con encabezados Inicio, Fin y Código o Descripción. Lanza ValidationError
    con las filas que hay que corregir (no se aplica parcialmente)."""
    from itertools import islice
    from openpyxl import load_workbook
    from .project import Tarea
    if archivo.size > MAX_BYTES:
        raise ValidationError(f'El archivo supera los {MAX_BYTES // 1024 // 1024} MB.')
    try:
        wb = load_workbook(archivo, data_only=True, read_only=True)
        encontrada = None
        for hoja in wb.worksheets:
            filas = hoja.iter_rows(values_only=True)
            for n, fila in enumerate(islice(filas, 20), start=1):
                posiciones = _columnas_fechas(fila)
                if posiciones:
                    encontrada = list(islice(filas, MAX_FILAS)), n + 1, posiciones
                    break
            if encontrada:
                break
    except Exception as exc:   # openpyxl lanza tipos muy variados con archivos dañados
        raise ValidationError('No se pudo leer el archivo: debe ser un Excel .xlsx.') from exc
    if encontrada is None:
        raise ValidationError('No encontré los encabezados «Inicio» y «Fin» junto a «Código» o «Descripción». '
                              'Descarga la planilla con los ítems y llénala.')
    filas, primera, posiciones = encontrada
    tareas, errores = [], []
    for n, fila in enumerate(filas, start=primera):
        def v(columna):
            i = posiciones.get(columna)
            return fila[i] if i is not None and i < len(fila) else None
        codigo, descripcion = _codigo(v('Código')), _texto(v('Descripción'))
        if not codigo and _TOTAL.match(_normal(descripcion)):
            break
        if not (codigo or descripcion):
            continue
        inicio, fin = _fecha(v('Inicio')), _fecha(v('Fin'))
        problemas = [t for t, mal in (
            ('fecha de inicio no válida', v('Inicio') not in (None, '') and inicio is None),
            ('fecha de fin no válida', v('Fin') not in (None, '') and fin is None),
            ('el fin es anterior al inicio', inicio and fin and fin < inicio)) if mal]
        if problemas:
            errores.append(f'Fila {n} ({codigo or descripcion[:30]}): {", ".join(problemas)}.')
            continue
        tareas.append(Tarea(nombre=descripcion, wbs=codigo, esquema='', inicio=inicio, fin=fin, resumen=False))
    if errores:
        raise ValidationError(errores[:8] + ([f'…y {len(errores) - 8} más.'] if len(errores) > 8 else []))
    if not tareas:
        raise ValidationError('El archivo no tiene filas con código o descripción.')
    return tareas


# ── Avance del período desde Excel ───────────────────────────────────────────
# Columnas Código, Descripción y «Este período». Se empareja SOLO por código; la descripción es para quien llena la
# planilla. No guarda nada: rellena las casillas del capítulo para revisarlas.

ESTE_PERIODO = ('este periodo', 'periodo', 'cantidad este periodo', 'avance del periodo', 'avance este periodo')


def plantilla_avance(filas):
    """Excel con los ítems (`servicios.filas_avance`) y la columna «Este período» vacía."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = 'Avance'
    ws.append(('Código', 'Descripción', 'Este período'))
    for celda in ws[1]:
        celda.font = Font(bold=True)
    for f in filas:
        ws.append((f['codigo'], f['descripcion'], None))
        ws.cell(ws.max_row, 1).number_format = '@'   # texto: «1.10» no debe volverse 1.1
    for letra, ancho in zip('ABC', (12, 60, 16)):
        ws.column_dimensions[letra].width = ancho
    ws.freeze_panes = 'A2'
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()


def _codigo_de_celda(celda):
    """El código como se ve en Excel: un número con formato «0.00» conserva sus ceros («2.10», no «2.1»)."""
    v = celda.value
    decimales = re.match(r'^0\.(0+)$', getattr(celda, 'number_format', '') or '')
    if isinstance(v, (int, float)) and not isinstance(v, bool) and decimales:
        return f'{v:.{len(decimales.group(1))}f}'
    return _codigo(v)


def _cantidad_periodo(v):
    """Como `numero`, admitiendo negativos (correcciones). None si no se entiende."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        texto = str(v)
        negativo, v = texto.startswith('-'), abs(v)
    else:
        texto = _texto(v).replace(' ', '')
        negativo, v = texto.startswith('-'), texto.lstrip('-')
    n = numero(v)
    return None if n is None else -n if negativo else n


def leer_avance_excel(archivo, filas_avance):
    """({id de ítem: cantidad}, avisos) de la primera hoja con las columnas «Código» y «Este período». Las filas sin
    cantidad no tocan nada. Lanza ValidationError si no se puede leer o si hay cantidades o códigos que corregir."""
    from itertools import islice
    from openpyxl import load_workbook
    if archivo.size > MAX_BYTES:
        raise ValidationError(f'El archivo supera los {MAX_BYTES // 1024 // 1024} MB.')
    encontrada = None
    try:
        wb = load_workbook(archivo, data_only=True, read_only=True)
        for hoja in wb.worksheets:
            filas = hoja.iter_rows()
            for n, fila in enumerate(islice(filas, 20), start=1):
                textos = [_normal(c.value) for c in fila]
                codigo = next((i for i, t in enumerate(textos) if t in SINONIMOS['Código']), None)
                periodo = next((i for i, t in enumerate(textos) if t in ESTE_PERIODO), None)
                if codigo is not None and periodo is not None:
                    encontrada = list(islice(filas, MAX_FILAS)), n + 1, codigo, periodo
                    break
            if encontrada:
                break
    except Exception as exc:   # openpyxl lanza tipos muy variados con archivos dañados
        raise ValidationError('No se pudo leer el archivo: debe ser un Excel .xlsx.') from exc
    if encontrada is None:
        raise ValidationError('No encontré los encabezados «Código» y «Este período». Descarga la planilla y llénala.')
    filas, primera, col_codigo, col_periodo = encontrada
    por_codigo = {clave_codigo(f['codigo']): f['id'] for f in filas_avance if clave_codigo(f['codigo'])}
    valores, errores, desconocidos, sin_codigo = {}, [], [], 0
    for n, fila in enumerate(filas, start=primera):
        crudo = fila[col_periodo].value if col_periodo < len(fila) else None
        if crudo is None or _texto(crudo) == '':
            continue
        celda = fila[col_codigo] if col_codigo < len(fila) else None
        codigo = _codigo_de_celda(celda) if celda is not None else ''
        if not codigo:
            sin_codigo += 1
            continue
        item = por_codigo.get(clave_codigo(codigo))
        # Un código escrito como número pierde los ceros finales: «1.10» llega como 1.1. Si ambos existen, no se adivina.
        if (celda is not None and isinstance(celda.value, float) and not celda.value.is_integer() and codigo == _codigo(celda.value)
                and clave_codigo(codigo + '0') in por_codigo):
            errores.append(f'Fila {n}: el código {codigo} está como número y puede ser {codigo} o {codigo}0; '
                           'escríbelo como texto (o usa la planilla descargable).')
            continue
        if item is None:
            desconocidos.append(codigo)
            continue
        cantidad = _cantidad_periodo(crudo)
        if cantidad is None:
            errores.append(f'Fila {n} ({codigo}): «{_texto(crudo)[:20]}» no es un número.')
        elif item in valores:
            errores.append(f'Fila {n}: el código {codigo} está repetido en el archivo.')
        else:
            valores[item] = cantidad
    if errores:
        raise ValidationError(errores[:8] + ([f'…y {len(errores) - 8} más.'] if len(errores) > 8 else []))
    avisos = []
    if desconocidos:
        avisos.append(f'{len(desconocidos)} código(s) no están en los ítems del contrato: {", ".join(desconocidos[:6])}'
                      f'{"…" if len(desconocidos) > 6 else ""}.')
    if sin_codigo:
        avisos.append(f'{sin_codigo} fila(s) con cantidad pero sin código no se cargaron.')
    if not valores:
        raise ValidationError(' '.join(['No se cargó nada: ninguna fila con cantidad coincide por código.', *avisos]))
    return valores, avisos
