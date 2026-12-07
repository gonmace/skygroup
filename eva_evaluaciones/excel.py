"""Excel de una ronda: resumen por persona, mapa de competencias y respuestas en bruto (una fila por evaluación)."""
from io import BytesIO

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import servicios
from .models import Asignacion, Criterio, Respuesta

CABECERA = Font(bold=True, color='FFFFFF')
FONDO = PatternFill('solid', fgColor='334155')


def _hoja(wb, titulo, columnas, filas, anchos=None, primera=False):
    ws = wb.active if primera else wb.create_sheet()
    ws.title = titulo
    ws.append(columnas)
    for celda in ws[1]:
        celda.font, celda.fill = CABECERA, FONDO
        celda.alignment = Alignment(wrap_text=True, vertical='top')
    for fila in filas:
        ws.append(fila)
    for i, ancho in enumerate(anchos or [], 1):
        ws.column_dimensions[get_column_letter(i)].width = ancho
    ws.freeze_panes = 'B2'
    return ws


def libro(ronda):
    res = servicios.resultados(ronda)
    wb = Workbook()

    _hoja(wb, 'Resumen', ['Persona', 'Cargo', 'Evaluaciones', 'Representativo', 'Competencias (prom.)', 'Nivel',
                          'Propias del cargo (prom.)', 'General (prom.)', 'Continuidad: Sí', 'Sí, con reservas', 'No',
                          'Registro coincide con lo observado: Sí', 'Parcialmente', 'No'],
          [[f['nombre'], f['cargo_completo'], f['n'], 'Sí' if f['representativo'] else 'No', f['prom_comun'],
            f['nivel']['texto'], f['prom_cargo'], f['general'], *[c['n'] for c in f['continuidad']],
            *[c['n'] for c in f['coinciden']]] for f in res['filas']],
          [30, 34, 12, 14, 14, 16, 14, 12, 12, 12, 8, 14, 12, 8], primera=True)

    _hoja(wb, 'Competencias', ['Persona', *[c.texto for c in res['comunes']]],
          [[f['nombre'], *[x['prom'] for x in f['competencias']]] for f in res['filas']]
          + [['Equipo', *[x['prom'] for x in res['equipo']]]],
          [30] + [18] * len(res['comunes']))

    criterios = list(ronda.criterios.all())
    asignaciones = (Asignacion.objects.filter(evaluador__ronda=ronda, completada_en__isnull=False)
                    .select_related('evaluador', 'evaluado__perfil__membresia__user', 'evaluado__perfil__membresia__rol')
                    .order_by('evaluado__perfil__membresia__user__first_name', 'evaluador__email'))
    valores = {}
    for r in Respuesta.objects.filter(asignacion__in=asignaciones).select_related('criterio'):
        valores[(r.asignacion_id, r.criterio_id)] = (r.valor_num if r.criterio.tipo == Criterio.Tipo.ESCALA
                                                     and r.valor_num is not None else r.valor_texto)
    filas = []
    for a in asignaciones:
        filas.append([a.evaluado.nombre, a.evaluado.cargo_completo, a.evaluador.nombre, a.evaluador.email,
                      'No' if not a.evaluador.activo or a.evaluado.excluido else 'Sí',
                      a.get_frecuencia_display(), timezone.localtime(a.completada_en).strftime('%d/%m/%Y %H:%M'),
                      *[valores.get((a.pk, c.pk), '') for c in criterios]])
    ws = _hoja(wb, 'Respuestas', ['Evaluado', 'Cargo', 'Evaluador', 'Correo', 'Cuenta en resultados', 'Frecuencia de trato',
                                  'Respondida', *[c.texto for c in criterios]],
               filas, [28, 30, 24, 28, 12, 14, 16] + [16] * len(criterios))
    for fila in ws.iter_rows(min_row=2):
        for celda in fila:
            celda.alignment = Alignment(wrap_text=True, vertical='top')

    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()
