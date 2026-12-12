"""Los estados y las fases de proyecto de cada empresa (los define el superusuario en Plataforma → Empresas → Campos).

La fase dice en qué etapa está un proyecto; el estado, cómo marcha. Los dos se usan siempre (la fase puede quedar vacía).
`Empresa.estados_proyecto` y `fases_proyecto` guardan listas ordenadas [{clave, nombre, color, cuenta}]; vacías = las
de siempre. El proyecto guarda la `clave`, que no cambia al renombrar. El código nunca decide por la clave ni por el
nombre: usa `cuenta` (ver `criterio_obra` y `claves_que_cuentan`)."""
from typing import NamedTuple

from .models import Proyecto

# color → (nombre visible, insignia, punto o barra, relleno SVG, color en el mapa). Son colores de estado.
# Las clases van completas para que Tailwind las detecte al escanear este archivo.
COLORES = {
    'gris': ('Gris', 'badge-ghost', 'bg-base-content/30', 'fill-base-content/30', '#6b7280'),
    'celeste': ('Celeste', 'badge-info', 'bg-info', 'fill-info', '#0891b2'),
    'azul': ('Azul', 'badge-azul', 'bg-azul', 'fill-azul', '#2563eb'),
    'violeta': ('Violeta', 'badge-violeta', 'bg-violeta', 'fill-violeta', '#7c3aed'),
    'ambar': ('Ámbar', 'badge-warning', 'bg-warning', 'fill-warning', '#d97706'),
    'verde': ('Verde', 'badge-success', 'bg-success', 'fill-success', '#16a34a'),
    'rojo': ('Rojo', 'badge-error', 'bg-error', 'fill-error', '#dc2626'),
}
# Texto con el color del estado (sin insignia), p. ej. la fase bajo el título de un proyecto. Clases completas.
TEXTO = {'gris': 'text-base-content/60', 'celeste': 'text-info', 'azul': 'texto-azul', 'violeta': 'texto-violeta',
         'ambar': 'text-warning', 'verde': 'text-success', 'rojo': 'text-error'}
OBRA, MARCHA, CONCLUIDO = 'obra', 'marcha', 'concluido'
CUENTA = (('', 'Ninguno'), (MARCHA, 'En marcha'), (CONCLUIDO, 'Concluido'))      # «En obra» es solo de las fases
CUENTA_FASE = (('', 'Ninguno'), (OBRA, 'En obra'))


def _opcion(clave, nombre, color, cuenta=''):
    return {'clave': clave, 'nombre': nombre, 'color': color, 'cuenta': cuenta}


# Estados: cómo marcha. Fases: en qué etapa está (ciclo habitual en construcción/EPC; PMI deja los nombres a cada
# organización, y sus grupos de procesos no son fases). La clave tiene 12 caracteres como máximo.
DEFECTO = (
    _opcion('SIN_INICIAR', 'Sin iniciar', 'gris'),
    _opcion('EN_CURSO', 'En curso', 'celeste', MARCHA),
    _opcion('PARALIZADO', 'Paralizado', 'ambar'),            # empezó y se detuvo por un problema
    _opcion('STAND_BY', 'Postergado', 'violeta'),            # se decidió dejarlo para más adelante
    _opcion('CONCLUIDO', 'Concluido', 'verde', CONCLUIDO),
    _opcion('CANCELADO', 'Cancelado', 'rojo'),
)
FASES_DEFECTO = (
    _opcion('PLAN', 'Planificación', 'gris'),
    _opcion('INGENIERIA', 'Ingeniería', 'violeta'),
    _opcion('ADQUISICION', 'Adquisiciones', 'ambar'),
    _opcion('CONSTRUCCION', 'Construcción y montaje', 'azul', OBRA),
    _opcion('PUESTA', 'Puesta en marcha y recepción', 'celeste'),
    _opcion('CIERRE', 'Cierre', 'verde'),
)
LARGO_NOMBRE = 30
MAXIMO = 20


def _completo(e):
    _, badge, barra, fill, hexa = COLORES.get(e['color'], COLORES['gris'])
    return {**e, 'badge': badge, 'barra': barra, 'fill': fill, 'hex': hexa, 'texto': TEXTO.get(e['color'], TEXTO['gris'])}


class Lista(NamedTuple):
    atributo: str      # en Empresa
    campo: str         # en Proyecto
    defecto: tuple
    cuenta: tuple      # opciones de «Cuenta como»
    uno: str           # «estado» / «fase», para los mensajes


ESTADOS = Lista('estados_proyecto', 'estado', DEFECTO, CUENTA, 'estado')
FASES = Lista('fases_proyecto', 'fase', FASES_DEFECTO, CUENTA_FASE, 'fase')


def lista_de(empresa, lista=ESTADOS):
    return [_completo(e) for e in (getattr(empresa, lista.atributo) or lista.defecto)]


def estados_de(empresa):
    return lista_de(empresa)


def opciones(empresa, lista=ESTADOS):
    return [(e['clave'], e['nombre']) for e in lista_de(empresa, lista)]


def info(empresa, clave, lista=ESTADOS):
    """La opción `clave` como la ve la empresa. Si ya no está en su lista (p. ej. un proyecto eliminado o un dato
    importado) se muestra con su nombre original en gris."""
    for e in lista_de(empresa, lista):
        if e['clave'] == clave:
            return e
    base = {e['clave']: e['nombre'] for e in lista.defecto}
    return _completo({'clave': clave, 'nombre': base.get(clave, clave), 'color': 'gris', 'cuenta': ''})


def claves_que_cuentan(empresa, como, lista=ESTADOS):
    return {e['clave'] for e in lista_de(empresa, lista) if e['cuenta'] == como}


def criterio_obra(empresa):
    """→ función (estado, fase) → ¿es una obra en curso? Hacen falta las dos cosas: una fase marcada «En obra» y un
    estado marcado «En marcha» (una obra detenida no cuenta)."""
    en_marcha = claves_que_cuentan(empresa, MARCHA)
    fases = claves_que_cuentan(empresa, OBRA, FASES)
    return lambda estado, fase: estado in en_marcha and fase in fases


def clave_en_marcha(empresa):
    """El estado que se propone al cambiar de fase: «En curso» si cuenta como en marcha; si no, el primero que cuente.
    '' = la empresa no tiene ninguno y no se propone nada."""
    en_marcha = [e['clave'] for e in estados_de(empresa) if e['cuenta'] == MARCHA]
    preferido = Proyecto.Estado.EN_CURSO.value
    return preferido if preferido in en_marcha else next(iter(en_marcha), '')


def enlazar_fase_y_estado(empresa, campo_fase, campo_estado):
    """Marca el `<select>` de fase para que, al cambiarlo, la pantalla elija el estado en marcha (static/js/shell.js)."""
    campo_fase.field.widget.attrs.update({'data-fase-estado': campo_estado.html_name,
                                          'data-fase-en-marcha': clave_en_marcha(empresa)})


def clave_inicial(empresa):
    """El estado de un proyecto nuevo: el primero de la lista de la empresa."""
    return estados_de(empresa)[0]['clave']


def en_uso(empresa, lista=ESTADOS):
    """{clave: nº de proyectos activos}."""
    from django.db.models import Count
    activos = empresa.proyectos.filter(is_deleted=False).exclude(**{lista.campo: ''})
    return dict(activos.order_by().values_list(lista.campo).annotate(n=Count('pk')))


def _clave_nueva(usadas):
    n = 1
    while f'E{n}' in usadas:
        n += 1
    return f'E{n}'


def guardar(empresa, filas, lista=ESTADOS):
    """`filas`: [{clave ('' = nuevo), nombre, color, cuenta}] ya ordenadas. → lista de errores (vacía = guardado)."""
    errores, vistos, salida = [], set(), []
    conocidas = {e['clave'] for e in lista_de(empresa, lista)}
    # Una clave nueva no puede reutilizar la de ningún proyecto (tampoco eliminado): heredaría su valor.
    usadas = (conocidas | set(empresa.proyectos.values_list(lista.campo, flat=True))
              | {e['clave'] for e in lista.defecto})
    for f in filas:
        nombre = ' '.join(f['nombre'].split())
        if not nombre:
            errores.append(f'Falta un nombre ({lista.uno}).')
            continue
        if len(nombre) > LARGO_NOMBRE:
            errores.append(f'«{nombre}» supera {LARGO_NOMBRE} caracteres.')
        if nombre.casefold() in vistos:
            errores.append(f'El nombre «{nombre}» está repetido.')
        vistos.add(nombre.casefold())
        clave = f['clave'] if f['clave'] in conocidas else ''
        if not clave:
            clave = _clave_nueva(usadas)
            usadas.add(clave)
        salida.append({'clave': clave, 'nombre': nombre,
                       'color': f['color'] if f['color'] in COLORES else 'gris',
                       'cuenta': f['cuenta'] if f['cuenta'] in dict(lista.cuenta) else ''})
    if not salida:
        errores.append(f'Debe quedar al menos una opción ({lista.uno}).')
    if len(salida) > MAXIMO:
        errores.append(f'Máximo {MAXIMO} opciones.')
    quedan = {e['clave'] for e in salida}
    for clave, n in en_uso(empresa, lista).items():
        if clave in conocidas and clave not in quedan:
            errores.append(f'No se puede quitar «{info(empresa, clave, lista)["nombre"]}»: '
                           f'lo usan {n} registro{"s" if n != 1 else ""}.')
    if not errores:
        setattr(empresa, lista.atributo, salida)
        empresa.save(update_fields=[lista.atributo, 'actualizada'])
    return errores
