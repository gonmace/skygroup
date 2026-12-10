from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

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


class CronogramaRealTests(SimpleTestCase):
    """Casos de un cronograma real (obra de Tarija): el del contratista pasa del plazo y deja un ítem sin programar."""
    BASE = {'fecha_inicio': '2024-03-05', 'plazo_dias': 90, 'items': [
        item(1, 1, 1000, '2024-03-05', '2024-12-03'),
        item(2, 1, 500, None, None),
    ]}

    def test_item_sin_fechas_no_suma_al_programado_pero_si_al_ganado(self):
        ind = calculo.indicadores(self.BASE, {2: Decimal(1)}, date(2024, 12, 31))
        self.assertEqual((ind['pv'], ind['ev'], ind['sin_programar']), (1000, 500, 1))

    def test_cronograma_fuera_del_plazo_se_informa(self):
        ind = calculo.indicadores(self.BASE, {}, date(2024, 6, 4))
        self.assertEqual((ind['fecha_fin'], ind['fin_programado'], ind['exceso_cronograma']),
                         (date(2024, 6, 2), date(2024, 12, 3), 184))

    def test_fin_proyectado_parte_del_cronograma_si_es_mas_largo_que_el_plazo(self):
        # 274 días programados a mitad de camino: SPI 1 → termina cuando dice el cronograma, no a los 90 días.
        corte = date(2024, 7, 21)
        pv = calculo.pv(self.BASE['items'], corte) / 1000
        ind = calculo.indicadores(self.BASE, {1: pv}, corte)
        self.assertEqual(ind['fin_proyectado'], date(2024, 12, 3))

    def test_curva_y_hitos_con_items_sin_fechas(self):
        self.assertTrue(calculo.curva_s(self.BASE, [])['programado'])
        h = calculo.hito(self.BASE, {'nombre': 'Bordillo', 'items': [2]}, [], date(2024, 6, 4))
        self.assertIsNone(h['fecha'])

    def test_codigo_repetido_en_la_planilla_se_empareja_por_nombre(self):
        from . import project
        tareas = ProjectTests().leer(_xml([_tarea('15. Sellado de juntas', '15', '2024-09-09', '2024-10-02'),
                                           _tarea('18. Pintura en pisos', '18', '2024-09-30', '2024-11-30')]))
        pares = project.emparejar([(1, '15', 'Sellado de juntas'), (2, '15', 'Pintura en pisos')], tareas)
        self.assertEqual((pares[1].wbs, pares[2].wbs), ('15', '18'))


class PlanillaExcelTests(SimpleTestCase):
    """Una planilla de contrato tal como llega: carta en la primera hoja, encabezados propios, capítulos en números
    romanos, total y firmas al pie."""

    def archivo(self):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook
        wb = Workbook()
        wb.active.title = 'CARTA'
        wb.active.append(['Señores EMBOL: adjuntamos la planilla'])
        ws = wb.create_sheet('PLANILLA 01')
        ws.append(['PROYECTO: Pavimentación'])
        ws.append([None, None, None, 'PRECIOS CONTRATO'])
        ws.append(['Item', 'Item Descripción ', 'Unidad', 'Cantidad', 'Precio Unitario', 'Precio Parcial'])
        ws.append(['I ', 'Trabajos Preliminares'])
        ws.append([1, 'Cerco provisorio', 'ML', 50, 263.8748, 13193.74])
        ws.append(['II', 'Hormigones'])
        ws.append([11.0, 'Losa de piso H°A°', 'M3', 278, 2418.9536, 672469.10])
        ws.append([15, 'Pintura en pisos', 'ML', 500, 20.6584, 10329.20])
        ws.append([15, 'Sellado de juntas', 'ML', 1890, 27.4792, 51935.69])
        ws.append([None, 'Costo Total Obra (Bolivianos)', None, None, None, 747927.73])
        ws.append([None, 'ING. LUIS PÉREZ', 'ING. JUAN GÓMEZ'])
        salida = BytesIO()
        wb.save(salida)
        return SimpleUploadedFile('planilla.xlsx', salida.getvalue())

    def test_lee_la_hoja_con_encabezados_propios_y_se_detiene_en_el_total(self):
        from . import planilla
        items = planilla.leer_excel(self.archivo())
        self.assertEqual([(i['codigo'], i['agrupador']) for i in items],
                         [('1', 'Trabajos Preliminares'), ('11', 'Hormigones'), ('15', 'Hormigones'), ('15', 'Hormigones')])
        self.assertEqual(planilla.codigos_repetidos(items), ['15'])


class EstadoCronogramaTests(SimpleTestCase):
    def test_el_atraso_sale_de_comparar_ev_con_pv(self):
        self.assertEqual(calculo.estado_cronograma(Decimal('0.63'))[0], 'vacio')
        self.assertEqual(calculo.estado_cronograma(Decimal('0.85'))[0], 'parcial')
        self.assertEqual(calculo.estado_cronograma(Decimal('0.90'))[0], 'ok')   # dentro del ±10 % tolerado
        self.assertEqual(calculo.estado_cronograma(Decimal('1')), ('ok', 'Al día'))
        self.assertEqual(calculo.estado_cronograma(Decimal('1.05')), ('ok', 'Adelantado'))
        self.assertEqual(calculo.estado_cronograma(Decimal('0.95')), ('ok', 'Dentro de la tolerancia'))   # no es «Al día»
        self.assertEqual(calculo.estado_cronograma(None)[0], '')


class OrdenCambioLineaBaseTests(TestCase):
    """Los cambios y reclamos son solo requerimientos: no tocan la línea base; una versión nueva no rige sobre lo emitido."""

    @classmethod
    def setUpTestData(cls):
        from datetime import date
        from decimal import Decimal
        from django.contrib.auth import get_user_model
        from empresas.models import Empresa
        from proyectos.models import Proyecto, ServicioProyecto
        from . import servicios
        from .models import ItemContrato, OrdenCambio, ProyectoGabinete
        cls.servicios, cls.date, cls.D, cls.OrdenCambio = servicios, date, Decimal, OrdenCambio
        cls.user = get_user_model().objects.create_user('sup@example.com', 'x', is_superuser=True)
        empresa = Empresa.objects.create(nombre='Prueba', slug='prueba')
        proyecto = Proyecto.objects.create(empresa=empresa, nombre='Obra', codigo='X.1')
        servicio = ServicioProyecto.objects.create(empresa=empresa, proyecto=proyecto, nombre='Civiles', fecha_inicio=date(2026, 1, 5))
        cls.pg = ProyectoGabinete.objects.create(empresa=empresa, proyecto=proyecto, servicio=servicio, presupuesto=Decimal('1000'),
                                                 fecha_inicio=date(2026, 1, 5), plazo_dias=100)
        ItemContrato.objects.create(base=cls.pg, descripcion='Ítem', unidad='m2', cantidad=1, precio_unitario=Decimal('1000'),
                                    inicio=date(2026, 1, 5), fin=date(2026, 4, 14))
        servicios.confirmar_base(cls.pg, cls.user)
        cls.pg.refresh_from_db()   # confirmar_base trabaja con su propia copia
        cls.oc = OrdenCambio.objects.create(base=cls.pg, tipos=['nuevas', 'plazo'], monto=Decimal('50'), dias=5,
                                            fecha_solicitud=date(2026, 2, 1), estado='aprobada', fecha_resolucion=date(2026, 2, 3),
                                            descripcion='Cambio de prueba')

    def test_un_cambio_solo_se_registra_y_no_abre_ni_cambia_la_linea_base(self):
        self.assertFalse(self.servicios.base_editable(self.pg))
        self.pg.refresh_from_db()
        self.assertEqual((self.pg.presupuesto, self.pg.plazo_dias), (self.D('1000'), 100))

    def test_la_version_no_puede_regir_hasta_el_corte_del_ultimo_emitido(self):
        from .models import RegGabineteBase
        RegGabineteBase.objects.create(empresa=self.pg.empresa, proyecto=self.pg.proyecto, servicio=self.pg.servicio, user=self.user,
                                       fecha=self.date(2026, 2, 20), periodo_desde=self.date(2026, 1, 5), concluido=True)
        self.pg.presupuesto, self.pg.plazo_dias = self.D('1050'), 105
        self.pg.save()
        with self.assertRaises(ValidationError):
            self.servicios.confirmar_base(self.pg, self.user, 'Ajuste', self.date(2026, 2, 20))
        self.assertEqual(self.servicios.fecha_minima_version(self.pg), self.date(2026, 2, 21))


class OrdenCambioTiposEItemsTests(SimpleTestCase):
    """Tipos de cambio (varios a la vez) y tabla opcional de ítems con su impacto."""

    def test_impacto_de_cada_accion(self):
        from .models import OrdenCambio
        impacto = OrdenCambio.impacto_item
        self.assertEqual(impacto('nueva', '60', '210'), Decimal('12600.00'))
        self.assertEqual(impacto('cantidad', '-10', '95'), Decimal('-950.00'))
        self.assertEqual(impacto('suprimir', '1150', '38'), Decimal('-43700.00'))   # suprimir siempre resta

    def test_los_tipos_salen_en_orden_y_con_su_etiqueta(self):
        from .models import OrdenCambio
        oc = OrdenCambio(tipos=['plazo', 'nuevas', 'presupuesto'])
        self.assertEqual(oc.tipos_etiquetas, ['Agregar actividades', 'Impacto en el precio', 'Impacto en el plazo'])
        self.assertEqual(OrdenCambio(tipos=[]).tipos_texto, 'Sin tipo')

    def test_el_total_de_los_items_suma_el_impacto_de_cada_fila(self):
        from .models import OrdenCambio
        oc = OrdenCambio(items=[
            {'accion': 'nueva', 'cantidad': '60', 'precio_unitario': '210'},
            {'accion': 'nueva', 'cantidad': '2600', 'precio_unitario': '14'},
            {'accion': 'suprimir', 'cantidad': '1150', 'precio_unitario': '38'}])
        self.assertEqual(oc.items_total, Decimal('5300.00'))


class CierreObservacionTests(TestCase):   # cerrar_observacion abre una transacción
    def test_un_reporte_emitido_no_cierra_ni_reabre_observaciones(self):
        from types import SimpleNamespace
        from . import servicios
        emitido = SimpleNamespace(concluido=True)
        with self.assertRaises(ValidationError):
            servicios.cerrar_observacion(emitido, 1, 'Se verificó la corrección en obra y cumple.', [object()], None)
        with self.assertRaises(ValidationError):
            servicios.reabrir_observacion(emitido, 1)
