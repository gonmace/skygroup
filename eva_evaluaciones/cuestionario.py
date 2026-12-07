"""Cuestionario por defecto (acordado con el cliente). Se copia a cada ronda nueva; la ronda guarda su propia copia.

Bloque común para todos; bloque propio del cargo según `aplica_a` (se compara con el cargo de la empresa, no con el
puesto: «Project Manager» con puesto «Supervisor Mecánico Regional» recibe el bloque de PM). Almacén y cualquier otro
cargo responden solo el bloque común.
"""
from .models import Criterio

E, O, T = Criterio.Tipo.ESCALA, Criterio.Tipo.OPCION, Criterio.Tipo.TEXTO
COMUN, CARGO, CIERRE = Criterio.Bloque.COMUN, Criterio.Bloque.CARGO, Criterio.Bloque.CIERRE

CONTINUIDAD = ['Sí', 'Sí, con reservas', 'No']
COINCIDEN = ['Sí', 'Parcialmente', 'No']

POR_DEFECTO = (
    # ── Bloque común (9) ──
    dict(codigo='plazos', bloque=COMUN, texto='Cumple lo que se compromete a hacer dentro de los plazos acordados.'),
    dict(codigo='calidad', bloque=COMUN, texto='La calidad del trabajo entregado cumple los estándares técnicos esperados.'),
    dict(codigo='conocimiento', bloque=COMUN, texto='Demuestra el conocimiento técnico necesario para su rol.'),
    dict(codigo='iniciativa', bloque=COMUN, texto='Actúa por iniciativa propia, sin necesidad de supervisión constante.'),
    dict(codigo='soluciones', bloque=COMUN, texto='Ante problemas o imprevistos, propone soluciones viables.'),
    dict(codigo='coord_embol', bloque=COMUN,
         texto='Se coordina eficazmente con las áreas de EMBOL para acordar criterios técnicos y resolver temas.'),
    dict(codigo='coord_contratistas', bloque=COMUN, texto='Dirige y controla eficazmente a los contratistas a su cargo.'),
    dict(codigo='comunicacion', bloque=COMUN,
         texto='Informa oportunamente sobre avances, riesgos y problemas, sin que sea necesario consultarle.'),
    dict(codigo='trato', bloque=COMUN, texto='Mantiene un trato profesional, respetuoso y colaborativo.'),
    # ── Propias del cargo ──
    dict(codigo='pm_planificacion', bloque=CARGO, aplica_a='Project Manager',
         texto='Planifica los proyectos y mantiene un seguimiento claro de su avance.'),
    dict(codigo='pm_alcance_costo', bloque=CARGO, aplica_a='Project Manager',
         texto='Controla el alcance y el costo, gestionando formalmente los cambios.'),
    dict(codigo='sup_ejecucion', bloque=CARGO, aplica_a='Supervisor',
         texto='Verifica en obra que la ejecución cumpla los planos y especificaciones.'),
    dict(codigo='sup_libro_obra', bloque=CARGO, aplica_a='Supervisor',
         texto='Mantiene el libro de obra al día, con anotaciones claras de órdenes, observaciones y avances.'),
    dict(codigo='sup_registro', bloque=CARGO, aplica_a='Supervisor',
         texto='Registra la obra de forma oportuna y completa (reportes, fotos, actas).'),
    # ── Cierre ──
    dict(codigo='general', bloque=CIERRE, requerido=False, admite_na=False,
         texto='En general, ¿cómo califica el desempeño de esta persona?'),
    dict(codigo='continuidad', bloque=CIERRE, tipo=O, opciones=CONTINUIDAD, admite_na=False,
         texto='¿Considera oportuna la continuidad de esta persona en el equipo?'),
    dict(codigo='justificacion', bloque=CIERRE, tipo=T, requerido=False, admite_na=False,
         texto='Justifique brevemente su respuesta.'),
    dict(codigo='datos_coinciden', bloque=CIERRE, tipo=O, opciones=COINCIDEN, requerido=False, admite_na=False,
         texto='¿Lo que registró coincide con lo que usted ve de su trabajo?',
         ayuda='El panel «Lo que registró» lo llena la propia persona en sus reportes diarios.'),
    dict(codigo='fortalezas', bloque=CIERRE, tipo=T, requerido=False, admite_na=False,
         texto='Principales fortalezas de la persona evaluada',
         ayuda='¿Qué hace muy bien? ¿Qué aporta de valor al equipo?'),
    dict(codigo='mejoras', bloque=CIERRE, tipo=T, requerido=False, admite_na=False,
         texto='Áreas de mejora',
         ayuda='¿En qué aspectos podría mejorar? Si puede, indique un ejemplo concreto.'),
)

# Códigos con un papel propio en los resultados.
GENERAL, CONTINUIDAD_COD, JUSTIFICACION, COINCIDEN_COD, FORTALEZAS, MEJORAS = (
    'general', 'continuidad', 'justificacion', 'datos_coinciden', 'fortalezas', 'mejoras')


def copiar_a(ronda):
    """Crea en la ronda los criterios por defecto (si aún no tiene)."""
    if ronda.criterios.exists():
        return
    Criterio.objects.bulk_create([
        Criterio(ronda=ronda, orden=(i + 1) * 10, codigo=c['codigo'], texto=c['texto'], ayuda=c.get('ayuda', ''),
                 tipo=c.get('tipo', E), bloque=c['bloque'], aplica_a=c.get('aplica_a', ''),
                 opciones=c.get('opciones', []), requerido=c.get('requerido', True), admite_na=c.get('admite_na', True))
        for i, c in enumerate(POR_DEFECTO)])
