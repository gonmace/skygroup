"""Importación de la planilla de ítems del contrato: desde Excel o copiando los APU del proyecto."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.core.exceptions import ValidationError

from .models import ItemContrato

COLUMNAS = ('Capítulo', 'Código', 'Descripción', 'Unidad', 'Cantidad', 'Precio unitario', 'Inicio', 'Fin')
MAX_ITEMS = 1000
MAX_BYTES = 5 * 1024 * 1024


def plantilla_excel():
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = 'Ítems'
    ws.append(COLUMNAS)
    for celda in ws[1]:
        celda.font = Font(bold=True)
    ws.append(['Obras preliminares', '1.1', 'Instalación de faenas', 'glb', 1, 15000, None, None])
    for letra, ancho in zip('ABCDEFGH', (24, 10, 56, 9, 12, 16, 13, 13)):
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


def leer_excel(archivo):
    """[dict de campos de ItemContrato] de la primera hoja. Los encabezados se buscan por nombre en las 10 primeras
    filas. Lanza ValidationError con todo lo que haya que corregir (no se importa a medias)."""
    from openpyxl import load_workbook
    if archivo.size > MAX_BYTES:
        raise ValidationError('El archivo supera los 5 MB.')
    try:
        wb = load_workbook(archivo, data_only=True, read_only=True)
        filas = []
        for n, fila in enumerate(wb.worksheets[0].iter_rows(values_only=True)):
            filas.append(fila)
            if n > MAX_ITEMS + 500:
                break
    except Exception as exc:   # openpyxl lanza tipos muy variados con archivos dañados
        raise ValidationError('No se pudo leer el archivo: debe ser un Excel .xlsx.') from exc
    normal = lambda v: _texto(v).casefold()   # noqa: E731
    buscadas = [normal(c) for c in COLUMNAS]
    for inicio, fila in enumerate(filas[:10]):
        encabezados = [normal(v) for v in fila]
        if {'descripción', 'unidad', 'cantidad', 'precio unitario'} <= set(encabezados):
            posiciones = {c: encabezados.index(c) for c in buscadas if c in encabezados}
            break
    else:
        raise ValidationError('No encontré los encabezados «Descripción», «Unidad», «Cantidad» y «Precio unitario». '
                              'Usa la plantilla descargable.')
    items, errores, grupo = [], [], ''
    for n, fila in enumerate(filas[inicio + 1:], start=inicio + 2):
        def v(columna):
            i = posiciones.get(normal(columna))
            return fila[i] if i is not None and i < len(fila) else None
        descripcion, unidad = _texto(v('Descripción')), _texto(v('Unidad'))
        capitulo = _texto(v('Capítulo'))
        grupo = capitulo or grupo
        if not unidad and v('Cantidad') in (None, '') and v('Precio unitario') in (None, ''):
            if descripcion:   # fila de título: abre un capítulo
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
        items.append({'agrupador': grupo[:120], 'codigo': _texto(v('Código'))[:30], 'descripcion': descripcion[:300],
                      'unidad': unidad[:20], 'cantidad': cantidad, 'precio_unitario': precio,
                      'inicio': fechas['Inicio'], 'fin': fechas['Fin']})
    if errores:
        raise ValidationError(errores[:8] + ([f'…y {len(errores) - 8} más.'] if len(errores) > 8 else []))
    if not items:
        raise ValidationError('El archivo no tiene ítems.')
    if len(items) > MAX_ITEMS:
        raise ValidationError(f'La planilla admite hasta {MAX_ITEMS} ítems.')
    return items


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
