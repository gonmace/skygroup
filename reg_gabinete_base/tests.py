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
