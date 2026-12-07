from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from . import calculo


def item(pk, cantidad, precio, inicio, fin):
    return {'id': pk, 'cantidad': str(cantidad), 'precio_unitario': str(precio), 'inicio': inicio, 'fin': fin}


BASE = {'fecha_inicio': '2026-11-02', 'plazo_dias': 70, 'items': [
    item(1, 100, 200, '2026-11-02', '2026-11-15'),
    item(2, 50, 1000, '2026-11-09', '2026-11-29'),
    item(3, 3000, 10, '2026-11-23', '2027-01-10'),
]}
CORTE = date(2026, 11, 20)
ACUMULADO = {1: Decimal(100), 2: Decimal(30)}


class CalculoTests(SimpleTestCase):
    def test_reparto_lineal_cuenta_el_primer_y_el_ultimo_dia(self):
        i = BASE['items'][0]
        self.assertEqual(calculo.fraccion_programada(i, date(2026, 11, 1)), 0)
        self.assertEqual(calculo.fraccion_programada(i, date(2026, 11, 8)), Decimal('0.5'))
        self.assertEqual(calculo.fraccion_programada(i, date(2026, 11, 15)), 1)

    def test_valor_ganado(self):
        ind = calculo.indicadores(BASE, ACUMULADO, CORTE)
        self.assertEqual(ind['bac'], 100000)
        self.assertEqual(round(ind['pv'], 2), Decimal('48571.43'))
        self.assertEqual(ind['ev'], 50000)
        self.assertEqual(round(ind['spi'], 2), Decimal('1.03'))
        self.assertEqual(ind['fecha_fin'], date(2027, 1, 10))

    def test_el_valor_ganado_no_pasa_de_lo_contratado(self):
        self.assertEqual(calculo.ev(BASE['items'], {1: Decimal(500)}), 20000)

    def test_hito_se_cumple_en_el_primer_corte_con_sus_items_completos(self):
        historia = [(date(2026, 11, 13), {1: Decimal(100)}), (CORTE, {1: Decimal(100)})]
        h = calculo.hito(BASE, {'nombre': 'Excavación', 'items': [1]}, historia, CORTE)
        self.assertEqual((h['estado'], h['cumplido_el']), ('cumplido', date(2026, 11, 13)))

    def test_hito_atrasado_al_pasar_su_fecha(self):
        h = calculo.hito(BASE, {'nombre': 'Excavación', 'items': [1]}, [(CORTE, {1: Decimal(90)})], CORTE)
        self.assertEqual(h['estado'], 'atrasado')


def _xml(tareas):
    cuerpo = ''.join(f'<Task>{t}</Task>' for t in tareas)
    return ('<?xml version="1.0" encoding="UTF-8"?><Project xmlns="http://schemas.microsoft.com/project">'
            f'<Name>Obra</Name><Tasks>{cuerpo}</Tasks></Project>').encode()


def _tarea(nombre, wbs, inicio, fin, resumen=0, extra=''):
    return (f'<Name>{nombre}</Name><WBS>{wbs}</WBS><OutlineNumber>1.{wbs}</OutlineNumber><Summary>{resumen}</Summary>'
            f'<Start>{inicio}T08:00:00</Start><Finish>{fin}T17:00:00</Finish><Duration>PT8H0M0S</Duration>{extra}')


class ProjectTests(SimpleTestCase):
    XML = _xml([
        _tarea('2. Movilización', '2', '2024-03-05', '2024-07-06', resumen=1),
        _tarea('2.1 Ida', '2.1', '2024-03-05', '2024-03-13',
               extra='<Baseline><Number>0</Number><Start>2024-01-01T08:00:00</Start><Finish>2024-01-02T17:00:00</Finish></Baseline>'),
        _tarea('11. Losa de piso H°A° e=22 cm', '11', '2024-03-30', '2024-08-30'),
        '<Name>12. Bordillo</Name><WBS>12</WBS><Manual>1</Manual><Estimated>1</Estimated><Duration>PT0H0M0S</Duration>'
        '<Start>2024-03-05T08:00:00</Start><Finish>2024-03-05T08:00:00</Finish>',
        _tarea('Limpieza y retiro de escombros', 'V.2', '2024-11-30', '2024-12-03'),
    ])

    def leer(self, contenido=None):
        from io import BytesIO
        from . import project
        return project.leer_xml(BytesIO(contenido or self.XML))

    def test_lee_fechas_propias_no_las_de_la_linea_base(self):
        ida = self.leer()[1]
        self.assertEqual((ida.inicio, ida.fin), (date(2024, 3, 5), date(2024, 3, 13)))

    def test_tarea_manual_sin_fechas_queda_sin_fechas(self):
        bordillo = self.leer()[3]
        self.assertEqual((bordillo.inicio, bordillo.fin), (None, None))

    def test_empareja_por_codigo_y_por_nombre(self):
        from . import project
        pares = project.emparejar([(1, '2', 'Movilización y desmovilización'), (2, '11.', 'Losa'),
                                   (3, '', 'LIMPIEZA y retiro de escombros'), (4, '99', 'Ítem que no está')], self.leer())
        self.assertEqual(pares[1].fin, date(2024, 7, 6))   # el resumen abarca sus subtareas
        self.assertEqual(pares[2].inicio, date(2024, 3, 30))
        self.assertEqual(pares[3].fin, date(2024, 12, 3))
        self.assertNotIn(4, pares)

    def test_codigo_repetido_no_se_adivina(self):
        from . import project
        tareas = self.leer(_xml([_tarea('Excavación A', '3', '2024-03-01', '2024-03-05'),
                                 _tarea('Excavación B', '3', '2024-04-01', '2024-04-05')]))
        self.assertEqual(project.emparejar([(1, '3', 'Excavación')], tareas), {})

    def test_rechaza_lo_que_no_es_xml_de_project(self):
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.leer(b'<?xml version="1.0"?><hoja><fila/></hoja>')
        with self.assertRaises(ValidationError):
            self.leer(b'no es xml')

    def test_no_resuelve_entidades_externas(self):
        xxe = (b'<?xml version="1.0"?><!DOCTYPE p [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
               b'<Project xmlns="http://schemas.microsoft.com/project"><Tasks><Task><Name>&x;</Name>'
               b'<Start>2024-01-01T08:00:00</Start><Finish>2024-01-02T08:00:00</Finish></Task></Tasks></Project>')
        try:
            tareas = self.leer(xxe)
        except Exception:
            return
        self.assertTrue(all('root:' not in t.nombre for t in tareas))
