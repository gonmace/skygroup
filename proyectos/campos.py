"""Qué campos de `Proyecto` usa cada empresa y cómo los llama (lo define el superusuario en Plataforma → Empresas).

`Empresa.campos_proyecto` guarda solo lo configurado: {clave: {"usar": bool, "nombre": str}}. Lo que falta toma el
valor por defecto. Nombre, fase y estado se usan siempre. Apagar un campo no borra sus datos: solo deja de mostrarse y de
pedirse (formulario, ficha, lista e importación)."""
from typing import NamedTuple


class Campo(NamedTuple):
    clave: str
    nombre: str
    por_defecto: bool
    ayuda: str = ''


CAMPOS = (
    Campo('codigo', 'Código', True, 'Identifica el registro al importar desde Excel.'),
    Campo('codigo_operador', 'Código del operador', True),
    Campo('tipo', 'Tipo de estructura', True, 'Los valores se definen en la pantalla de tipos de la empresa.'),
    Campo('region', 'Región', True),
    Campo('comuna', 'Comuna', True),
    Campo('ciudad', 'Ciudad/Sede/Localidad', True),
    Campo('gestion', 'Gestión', False, 'Año.'),
    Campo('tipo_inversion', 'Tipo de inversión', True),
    Campo('solicitante', 'Solicitante', False),
    Campo('cuenta', 'Cuenta', False, 'Registro SAP u otro número que identifique al proyecto.'),
    Campo('presupuesto', 'Presupuesto', False, 'En la ficha solo lo ve quien gestiona proyectos.'),
    Campo('descripcion', 'Descripción', True),
)
LARGO_NOMBRE = 40
FIJOS = ('Nombre', 'Fase', 'Estado')   # se usan siempre y no cambian de nombre; la pantalla de campos los muestra bloqueados


def campos_de(empresa):
    """{clave: {'usar': bool, 'nombre': str}} de todos los campos configurables, ya con los valores por defecto."""
    guardado = empresa.campos_proyecto or {}
    salida = {}
    for c in CAMPOS:
        propio = guardado.get(c.clave) or {}
        salida[c.clave] = {'usar': bool(propio.get('usar', c.por_defecto)), 'nombre': propio.get('nombre') or c.nombre}
    return salida


# Columnas fijas de la plantilla de importación: ningún campo puede llamarse igual.
RESERVADOS = ('Nombre', 'Fase', 'Estado', 'Latitud', 'Longitud')


def nombre_repetido(valores):
    """El primer nombre que chocaría con otro campo o con una columna fija; None si no hay."""
    vistos = {n.casefold() for n in RESERVADOS}
    originales = {c.clave: c.nombre for c in CAMPOS}
    for clave, (_, nombre) in valores.items():
        final = ' '.join(nombre.split())[:LARGO_NOMBRE] or originales[clave]
        if final.casefold() in vistos:
            return final
        vistos.add(final.casefold())
    return None


def guardar_campos(empresa, valores):
    """`valores`: {clave: (usar, nombre)}. El nombre vacío o igual al original no se guarda."""
    por_clave = {c.clave: c for c in CAMPOS}
    config = {}
    for clave, (usar, nombre) in valores.items():
        nombre = ' '.join(nombre.split())[:LARGO_NOMBRE]
        config[clave] = {'usar': bool(usar), 'nombre': '' if nombre == por_clave[clave].nombre else nombre}
    empresa.campos_proyecto = config
    empresa.save(update_fields=['campos_proyecto', 'actualizada'])


def activar(empresa, claves):
    """Enciende campos sin tocar sus nombres ni el resto de la configuración (lo usan las cargas de datos)."""
    actual = campos_de(empresa)
    guardar_campos(empresa, {k: (v['usar'] or k in claves, v['nombre']) for k, v in actual.items()})
