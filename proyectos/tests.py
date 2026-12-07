from datetime import timedelta
from decimal import Decimal
from importlib import import_module

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from cuentas.models import User
from cuentas.roles import RolBase
from cuentas.services import agregar_miembro, crear_empresa, rol_por_base

from . import estados
from .campos import campos_de, guardar_campos
from .models import AsignacionProyecto, Proyecto, TipoProyecto

AJUSTES = dict(
    SECURE_SSL_REDIRECT=False,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
    STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    },
)


def datos(**extra):
    base = {'nombre': 'Torre Norte', 'codigo': 'TX-001', 'estado': 'EN_CURSO',
            'ubicaciones-TOTAL_FORMS': 0, 'ubicaciones-INITIAL_FORMS': 0,
            'ubicaciones-MIN_NUM_FORMS': 0, 'ubicaciones-MAX_NUM_FORMS': 1000}
    base.update(extra)
    return base


@override_settings(**AJUSTES)
class ProyectosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = crear_empresa(nombre='Tekon', slug='tekon', termino_proyecto_singular='Sitio',
                              termino_proyecto_plural='Sitios')
        cls.b = crear_empresa(nombre='Embol', slug='embol')
        cls.pmo = User.objects.create_user('pmo@example.com', 'x')
        agregar_miembro(cls.pmo, cls.a, rol_por_base(cls.a, RolBase.COORDINADOR))
        cls.lector = User.objects.create_user('lector@example.com', 'x')
        agregar_miembro(cls.lector, cls.a, rol_por_base(cls.a, RolBase.OBSERVADOR))
        cls.pmo_b = User.objects.create_user('pmob@example.com', 'x')
        agregar_miembro(cls.pmo_b, cls.b, rol_por_base(cls.b, RolBase.COORDINADOR))
        cls.torre = TipoProyecto.objects.create(empresa=cls.a, nombre='Torre')
        cls.p = Proyecto.objects.create(empresa=cls.a, nombre='Sitio Uno', codigo='A-1', tipo=cls.torre, ciudad='Santiago')
        cls.pb = Proyecto.objects.create(empresa=cls.b, nombre='Otra empresa', codigo='A-1')


    def test_campos_apagados_no_se_piden_ni_se_muestran_y_conservan_su_dato(self):
        self.addCleanup(cache.clear)      # la empresa se guarda en caché y el rollback no la limpia
        Proyecto.objects.filter(pk=self.p.pk).update(solicitante='Ana Pérez')
        self.client.force_login(self.pmo)
        url = f'/tekon/proyectos/{self.p.pk}/'
        self.assertNotIn('solicitante', self.client.get(url + 'editar/').context['form'].fields)    # apagado por defecto
        self.assertNotContains(self.client.get(url), 'Ana Pérez')
        guardar_campos(self.a, {'solicitante': (True, 'Responsable'), 'ciudad': (False, ''), 'codigo': (False, ''),
                                'tipo': (False, ''), 'tipo_inversion': (False, '')})
        form = self.client.get(url + 'editar/').context['form']
        self.assertEqual(form.fields['solicitante'].label, 'Responsable')
        self.assertFalse({'ciudad', 'codigo', 'tipo'} & set(form.fields))
        r = self.client.get(url)
        self.assertContains(r, 'Responsable')
        self.assertNotContains(r, 'Santiago')
        titulos = [c['titulo'] for c in self.client.get('/tekon/proyectos/').context['columnas']]
        self.assertEqual(titulos, ['Nombre', 'Ubicación', 'Fase', 'Estado'])
        # Guardar con campos apagados no borra lo que había en ellos.
        self.client.post(url + 'editar/', datos(nombre='Cambiado', solicitante='Ana Pérez'))
        self.p.refresh_from_db()
        self.assertEqual((self.p.nombre, self.p.codigo, self.p.ciudad, self.p.tipo), ('Cambiado', 'A-1', 'Santiago', self.torre))
        self.assertFalse(campos_de(self.b)['solicitante']['usar'])      # cada empresa tiene lo suyo

    def test_proyecto_sin_tipo_muestra_el_tipo_por_defecto(self):
        sin = Proyecto.objects.create(empresa=self.a, nombre='Sin tipo', codigo='A-2')
        self.client.force_login(self.pmo)
        html = self.client.get('/tekon/proyectos/').content.decode()
        self.assertIn('badge-outline">Sitio<', html)                                  # término de la empresa, sin tono
        self.assertIn(f'badge-outline badge-tipo-{self.torre.color_idx}">Torre<', html)   # tipo real, con su tono
        self.assertContains(self.client.get(f'/tekon/proyectos/{sin.pk}/'), 'badge-outline">Sitio<')

    def test_titulo_y_menu_usan_el_termino_de_la_empresa(self):
        self.client.force_login(self.pmo)
        r = self.client.get('/tekon/proyectos/')
        self.assertContains(r, 'Sitios')
        self.assertIn('Sitios', [i['nombre'] for i in r.context['menu_lateral']])

    def test_vista_mapa_solo_con_proyectos_ubicados_y_con_tipo(self):
        self.client.force_login(self.pmo)
        r = self.client.get('/tekon/proyectos/?vista=mapa')
        self.assertEqual(r.context['puntos'], [])
        self.assertNotContains(r, 'data-proyectos-mapa')
        self.p.ubicaciones.create(etiqueta='Principal', lat='-33.45', lon='-70.66')
        sin = Proyecto.objects.create(empresa=self.a, nombre='Sin tipo', codigo='A-9')
        sin.ubicaciones.create(etiqueta='Principal', lat='-33.5', lon='-70.7')
        r = self.client.get('/tekon/proyectos/?vista=mapa')
        self.assertEqual({p['tipo'] for p in r.context['puntos']}, {'Torre', 'Sitio'})   # sin tipo → término de la empresa
        self.assertContains(r, 'data-proyectos-mapa')
        self.assertContains(r, 'data-mapa-tipos')
        self.assertNotContains(r, '<table')   # la vista mapa no repite la tabla

    def test_boton_ubicar_solo_con_ubicacion_y_el_mapa_recibe_el_destino(self):
        self.client.force_login(self.pmo)
        self.assertNotContains(self.client.get('/tekon/proyectos/'), 'Ubicar en el mapa')
        self.p.ubicaciones.create(etiqueta='Principal', lat='-33.45', lon='-70.66')
        r = self.client.get('/tekon/proyectos/?q=sitio')
        self.assertContains(r, f'q=sitio&amp;vista=mapa&amp;ubicar={self.p.pk}')
        self.assertContains(r, 'title="Ubicar en el mapa"', count=2)   # un proyecto: tarjeta (móvil) + fila (escritorio)
        r = self.client.get(f'/tekon/proyectos/?vista=mapa&ubicar={self.p.pk}')
        self.assertContains(r, f'data-ubicar="{self.p.pk}"')
        self.assertEqual(r.context['puntos'][0]['id'], self.p.pk)
        self.assertNotContains(self.client.get('/tekon/proyectos/?vista=mapa&ubicar=x'), 'data-ubicar')   # valor inválido

    def test_vista_lista_no_carga_el_mapa(self):
        self.client.force_login(self.pmo)
        self.p.ubicaciones.create(etiqueta='Principal', lat='-33.45', lon='-70.66')
        r = self.client.get('/tekon/proyectos/')
        self.assertEqual(r.context['puntos'], [])
        self.assertNotContains(r, 'data-proyectos-mapa')
        self.assertContains(r, '<table')

    def test_botones_de_tipo_filtran_la_tabla(self):
        poste = TipoProyecto.objects.create(empresa=self.a, nombre='Poste')
        Proyecto.objects.create(empresa=self.a, nombre='Poste Sur', codigo='P-9', tipo=poste)
        self.client.force_login(self.pmo)
        r = self.client.get('/tekon/proyectos/')
        self.assertEqual([(b['nombre'], b['n']) for b in r.context['botones_tipo']],
                         [('Todos', 2), ('Poste', 1), ('Torre', 1)])
        r = self.client.get(f'/tekon/proyectos/?tipo={poste.pk}')
        self.assertContains(r, 'Poste Sur')
        self.assertNotContains(r, 'Sitio Uno')
        self.assertContains(r, f'fila-tipo badge-tipo-{poste.color_idx}')
        self.assertContains(r, 'class="segmentado')
        self.assertContains(r, 'aria-current="true"')   # chip activo
        self.assertNotContains(r, '>Filtrar<')
        self.assertContains(r, 'data-autobuscar="3"')

    def test_la_lista_solo_muestra_la_empresa_activa(self):
        self.client.force_login(self.pmo)
        html = self.client.get('/tekon/proyectos/').content.decode()
        self.assertIn('Sitio Uno', html)
        self.assertNotIn('Otra empresa', html)

    def test_no_se_ve_ni_edita_un_proyecto_de_otra_empresa(self):
        self.client.force_login(self.pmo)
        for url in (f'/tekon/proyectos/{self.pb.pk}/', f'/tekon/proyectos/{self.pb.pk}/editar/'):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.post(f'/tekon/proyectos/{self.pb.pk}/eliminar/').status_code, 404)
        self.pb.refresh_from_db()
        self.assertFalse(self.pb.is_deleted)

    def test_interesado_ve_pero_no_modifica(self):
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get('/tekon/proyectos/').status_code, 200)
        self.assertEqual(self.client.get(f'/tekon/proyectos/{self.p.pk}/').status_code, 200)
        self.assertEqual(self.client.get('/tekon/proyectos/nuevo/').status_code, 403)
        self.assertEqual(self.client.post(f'/tekon/proyectos/{self.p.pk}/eliminar/').status_code, 403)

    def test_crear_con_ubicacion_adicional(self):
        self.client.force_login(self.pmo)
        r = self.client.post('/tekon/proyectos/nuevo/', datos(
            tipo=self.torre.pk,
            **{'ubicaciones-TOTAL_FORMS': 1, 'ubicaciones-0-etiqueta': 'Ingeniería',
               'ubicaciones-0-lat': '-33.5', 'ubicaciones-0-lon': '-70.7'},
        ))
        p = Proyecto.objects.get(codigo='TX-001')
        self.assertRedirects(r, f'/tekon/proyectos/{p.pk}/', fetch_redirect_response=False)
        self.assertEqual((p.empresa, p.ubicaciones.get().etiqueta), (self.a, 'Ingeniería'))

    def test_codigo_duplicado_en_la_empresa_rechazado_pero_no_entre_empresas(self):
        self.client.force_login(self.pmo)
        r = self.client.post('/tekon/proyectos/nuevo/', datos(codigo='a-1'))  # ya existe «A-1» (sin distinguir mayúsculas)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Proyecto.objects.filter(empresa=self.a, codigo__iexact='a-1').count(), 1)
        # En otra empresa el mismo código es válido (Otra empresa ya tiene A-1).
        self.client.force_login(self.pmo_b)
        r = self.client.post('/embol/proyectos/nuevo/', datos(codigo='B-9'))
        self.assertEqual(r.status_code, 302)

    def test_no_se_puede_usar_un_tipo_de_otra_empresa(self):
        tipo_b = TipoProyecto.objects.create(empresa=self.b, nombre='Ajeno')
        self.client.force_login(self.pmo)
        r = self.client.post('/tekon/proyectos/nuevo/', datos(tipo=tipo_b.pk))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Proyecto.objects.filter(codigo='TX-001').exists())

    def test_codigo_opcional_y_repetible_vacio(self):
        self.client.force_login(self.pmo)
        for nombre in ('Sin código 1', 'Sin código 2'):
            r = self.client.post('/tekon/proyectos/nuevo/', datos(nombre=nombre, codigo=''))
            self.assertEqual(r.status_code, 302, r.content.decode()[:500] if r.status_code == 200 else '')
        self.assertEqual(Proyecto.objects.filter(empresa=self.a, codigo='').count(), 2)

    def test_eliminar_es_logico_y_libera_el_codigo(self):
        self.client.force_login(self.pmo)
        self.client.post(f'/tekon/proyectos/{self.p.pk}/eliminar/')
        self.p.refresh_from_db()
        self.assertTrue(self.p.is_deleted)
        self.assertEqual(self.client.get(f'/tekon/proyectos/{self.p.pk}/').status_code, 404)
        r = self.client.post('/tekon/proyectos/nuevo/', datos(codigo='A-1'))
        self.assertEqual(r.status_code, 302)

    def test_filtros_y_busqueda(self):
        Proyecto.objects.create(empresa=self.a, nombre='Poste Sur', codigo='P-2', estado='CONCLUIDO')
        self.client.force_login(self.pmo)
        html = self.client.get('/tekon/proyectos/?q=poste').content.decode()
        self.assertIn('Poste Sur', html)
        self.assertNotIn('Sitio Uno', html)
        self.assertIn('Poste Sur', self.client.get('/tekon/proyectos/?estado=CONCLUIDO').content.decode())

    def test_orden_de_la_tabla_por_columna(self):
        Proyecto.objects.filter(pk=self.p.pk).update(estado='EN_CURSO')
        Proyecto.objects.create(empresa=self.a, nombre='Zeta', codigo='Z-1', estado='CONCLUIDO')
        Proyecto.objects.create(empresa=self.a, nombre='alfa', codigo='B-1')
        self.client.force_login(self.pmo)

        def nombres(qs=''):
            r = self.client.get('/tekon/proyectos/' + qs)
            return [p.nombre for p in r.context['pagina']]

        self.assertEqual(nombres('?orden=nombre'), ['alfa', 'Sitio Uno', 'Zeta'])               # sin distinguir mayúsculas
        self.assertEqual(nombres('?orden=nombre&dir=desc'), ['Zeta', 'Sitio Uno', 'alfa'])
        self.assertEqual(nombres('?orden=estado'), ['alfa', 'Sitio Uno', 'Zeta'])               # orden de la lista: Sin iniciar… Concluido
        self.assertEqual(nombres('?orden=estado&dir=desc'), ['Zeta', 'Sitio Uno', 'alfa'])
        self.assertEqual(len(nombres('?orden=inventado;drop')), 3)                              # columna inválida: se ignora
        r = self.client.get('/tekon/proyectos/?orden=nombre&q=a')
        self.assertTrue(next(c for c in r.context['columnas'] if c['titulo'] == 'Nombre')['activa'])
        self.assertContains(r, 'q=a&amp;orden=nombre&amp;dir=desc')                            # reclic invierte y conserva filtros

    def test_tipos_crud_y_proteccion(self):
        self.client.force_login(self.pmo)
        self.client.post('/tekon/proyectos/tipos/', {'nombre': 'Poste'})
        self.assertTrue(TipoProyecto.objects.filter(empresa=self.a, nombre='Poste').exists())
        self.client.post('/tekon/proyectos/tipos/', {'nombre': 'poste'})  # duplicado
        self.assertEqual(TipoProyecto.objects.filter(empresa=self.a, nombre__iexact='poste').count(), 1)
        self.client.post(f'/tekon/proyectos/tipos/{self.torre.pk}/eliminar/')  # en uso
        self.assertTrue(TipoProyecto.objects.filter(pk=self.torre.pk).exists())
        tipo_b = TipoProyecto.objects.create(empresa=self.b, nombre='Ajeno')
        self.assertEqual(self.client.post(f'/tekon/proyectos/tipos/{tipo_b.pk}/eliminar/').status_code, 404)

    def test_tipo_con_solo_proyectos_eliminados_se_puede_borrar(self):
        self.client.force_login(self.pmo)
        tipo = TipoProyecto.objects.create(empresa=self.a, nombre='Rooftop')
        borrado = Proyecto.objects.create(empresa=self.a, nombre='Viejo', codigo='A-77', tipo=tipo, is_deleted=True)
        self.client.post(f'/tekon/proyectos/tipos/{tipo.pk}/eliminar/')
        self.assertFalse(TipoProyecto.objects.filter(pk=tipo.pk).exists())
        borrado.refresh_from_db()
        self.assertIsNone(borrado.tipo_id)                                 # el proyecto eliminado se conserva, sin tipo
        activo = Proyecto.objects.create(empresa=self.a, nombre='Nuevo', codigo='A-78', tipo=self.torre)
        self.client.post(f'/tekon/proyectos/tipos/{self.torre.pk}/eliminar/')
        self.assertTrue(TipoProyecto.objects.filter(pk=self.torre.pk).exists() and activo.pk)   # con activos sigue protegido

    def test_slugs_de_rutas_de_la_app_estan_reservados(self):
        from django.core.exceptions import ValidationError
        for slug in ('config', 'proyectos', 'reportes', 'registros', 'tareas', 'jornadas'):
            with self.assertRaises(ValidationError, msg=slug):
                crear_empresa(nombre='X', slug=slug)

    def test_paginacion(self):
        Proyecto.objects.bulk_create([Proyecto(empresa=self.a, nombre=f'P{i}', codigo=f'Z-{i:03d}') for i in range(30)])
        self.client.force_login(self.pmo)
        r = self.client.get('/tekon/proyectos/')
        self.assertEqual(len(r.context['pagina']), 25)
        self.assertEqual(len(self.client.get('/tekon/proyectos/?page=2').context['pagina']), 6)


@override_settings(**AJUSTES)
class ImportarExcelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = crear_empresa(nombre='Tekon', slug='tekon')
        cls.pmo = User.objects.create_user('pmo@example.com', 'x')
        agregar_miembro(cls.pmo, cls.a, rol_por_base(cls.a, RolBase.COORDINADOR))
        cls.pmo.empresas_administradas.add(cls.a)
        cls.coord = User.objects.create_user('coord@example.com', 'x')
        agregar_miembro(cls.coord, cls.a, rol_por_base(cls.a, RolBase.COORDINADOR))
        cls.lector = User.objects.create_user('lector@example.com', 'x')
        agregar_miembro(cls.lector, cls.a, rol_por_base(cls.a, RolBase.OBSERVADOR))
        cls.torre = TipoProyecto.objects.create(empresa=cls.a, nombre='Torre')

    def xlsx(self, filas, nombre='p.xlsx', cabecera=None):
        from io import BytesIO

        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = 'Proyectos'
        ws.append(cabecera or ['Código', 'Nombre', 'Código operador', 'Tipo de estructura', 'Fase', 'Estado', 'Región', 'Comuna', 'Ciudad/Sede/Localidad',
                               'Descripción', 'Latitud', 'Longitud'])
        for f in filas:
            ws.append(f)
        b = BytesIO()
        wb.save(b)
        return SimpleUploadedFile(nombre, b.getvalue())

    def subir(self, filas, **kw):
        self.client.force_login(self.pmo)
        return self.client.post('/tekon/proyectos/importar/', {'archivo': self.xlsx(filas, **kw)})

    def test_plantilla_se_descarga_con_los_encabezados(self):
        from io import BytesIO

        from openpyxl import load_workbook
        self.client.force_login(self.pmo)
        r = self.client.get('/tekon/proyectos/plantilla.xlsx')
        ws = load_workbook(BytesIO(r.content))['Proyectos']
        self.assertEqual([c.value for c in ws[1]][:2], ['Código', 'Nombre'])

    def test_plantilla_e_importacion_respetan_los_campos_de_la_empresa(self):
        self.addCleanup(cache.clear)      # la empresa se guarda en caché y el rollback no la limpia
        from io import BytesIO

        from openpyxl import load_workbook
        guardar_campos(self.a, {'codigo_operador': (False, ''), 'solicitante': (True, 'Área pedidora'),
                                'presupuesto': (True, '')})
        self.client.force_login(self.pmo)
        ws = load_workbook(BytesIO(self.client.get('/tekon/proyectos/plantilla.xlsx').content))['Proyectos']
        titulos = [c.value for c in ws[1]]
        self.assertNotIn('Código operador', titulos)
        self.assertIn('Área pedidora', titulos)
        fila = {'Código': 'C-1', 'Nombre': 'Obra', 'Área pedidora': 'ING', 'Presupuesto': '1500,5'}
        self.assertRedirects(self.subir([[fila.get(t, '') for t in titulos]], cabecera=titulos), '/tekon/proyectos/')
        p = Proyecto.objects.get(codigo='C-1')
        self.assertEqual((p.solicitante, p.presupuesto), ('ING', Decimal('1500.50')))

    def test_crea_y_actualiza_por_codigo(self):
        Proyecto.objects.create(empresa=self.a, nombre='Viejo', codigo='A-1', ciudad='Lima')
        r = self.subir([['a-1', 'Nuevo nombre', '', 'torre', '', 'Concluido', '', '', '', '', '-33,4489', -70.6693],
                        ['B-2', 'Otro', '', '', '', '', '', 'Providencia', '', '', '', '']])
        self.assertRedirects(r, '/tekon/proyectos/')
        a, b = Proyecto.objects.get(codigo='A-1'), Proyecto.objects.get(codigo='B-2')
        self.assertEqual((a.nombre, a.ciudad, a.tipo, a.estado), ('Nuevo nombre', 'Lima', self.torre, 'CONCLUIDO'))
        self.assertEqual((b.estado, b.comuna, Proyecto.objects.count()), ('SIN_INICIAR', 'Providencia', 2))
        self.assertEqual(float(a.ubicaciones.get().lat), -33.4489)

    def test_con_errores_no_se_importa_nada(self):
        r = self.subir([['A-1', 'Bien', '', '', '', '', '', '', '', '', '', ''],
                        ['A-2', '', '', 'Inexistente', '', 'Raro', '', '', '', '', '95', '']])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Proyecto.objects.count(), 0)
        txt = ' '.join(r.context['errores'])
        for esperado in ('falta el nombre', 'Inexistente', 'estado', 'Latitud', 'juntas'):
            self.assertIn(esperado, txt)

    def test_codigo_repetido_en_el_archivo(self):
        r = self.subir([['A-1', 'Uno', '', '', '', '', '', '', '', '', '', ''], ['a-1', 'Dos', '', '', '', '', '', '', '', '', '', '']])
        self.assertEqual(Proyecto.objects.count(), 0)
        self.assertIn('repetido', ' '.join(r.context['errores']))

    def test_archivo_no_xlsx(self):
        r = self.subir([], nombre='datos.csv')
        self.assertIn('.xlsx', r.context['error_archivo'])

    def test_zip_que_no_es_excel_o_demasiado_grande_al_abrirse(self):
        from unittest import mock

        from proyectos import importacion
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.pmo)
        r = self.client.post('/tekon/proyectos/importar/', {'archivo': SimpleUploadedFile('x.xlsx', b'no es zip')})
        self.assertIn('.xlsx', r.context['error_archivo'])
        with mock.patch.object(importacion, 'MAX_DESCOMPRIMIDO', 10):
            r = self.subir([['A-1', 'Uno', '', '', '', '', '', '', '', '', '', '']])
        self.assertIn('demasiado grande', r.context['error_archivo'])
        self.assertEqual(Proyecto.objects.count(), 0)

    def test_sin_permiso_no_importa(self):
        for u in (self.lector, self.coord):    # el coordinador gestiona proyectos pero no es administrador
            self.client.force_login(u)
            self.assertEqual(self.client.get('/tekon/proyectos/importar/').status_code, 403)
            self.assertEqual(self.client.get('/tekon/proyectos/plantilla.xlsx').status_code, 403)

    def test_boton_importar_solo_para_administradores(self):
        self.client.force_login(self.pmo)
        self.assertContains(self.client.get('/tekon/proyectos/'), '/tekon/proyectos/importar/')
        self.client.force_login(self.coord)
        self.assertNotContains(self.client.get('/tekon/proyectos/'), '/tekon/proyectos/importar/')


class AsignacionProyectoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = crear_empresa(nombre='Tekon', slug='tekon')
        cls.user = User.objects.create_user('asignada@example.com', 'x')
        cls.m = agregar_miembro(cls.user, cls.a, rol_por_base(cls.a, RolBase.MIEMBRO))
        cls.p = Proyecto.objects.create(empresa=cls.a, nombre='Obra')

    def vigente(self):
        return AsignacionProyecto.objects.vigentes().de_usuario(self.user).filter(proyecto=self.p).exists()

    def test_solo_rigen_las_que_ya_empezaron_y_no_terminaron(self):
        hoy, dia = timezone.localdate(), timedelta(days=1)
        a = self.p.asignaciones.create(membresia=self.m, desde=hoy - 5 * dia)
        self.assertTrue(self.vigente())
        for desde, hasta, rige in ((hoy - 5 * dia, hoy, True), (hoy - 5 * dia, hoy - dia, False), (hoy + dia, None, False)):
            a.desde, a.hasta = desde, hasta
            a.save()
            self.assertEqual(self.vigente(), rige, (desde, hasta))

    def test_membresia_inactiva_no_da_acceso(self):
        self.p.asignaciones.create(membresia=self.m)
        self.m.activa = False
        self.m.save()
        self.assertFalse(self.vigente())

    def test_una_sola_abierta_por_persona_y_las_terminadas_quedan_de_historial(self):
        hoy = timezone.localdate()
        self.p.asignaciones.create(membresia=self.m, desde=hoy - timedelta(days=9), hasta=hoy - timedelta(days=2))
        self.p.asignaciones.create(membresia=self.m, papel='Supervisor')
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.p.asignaciones.create(membresia=self.m)
        self.assertEqual(self.p.asignaciones.count(), 2)

    def test_no_se_asigna_a_alguien_de_otra_empresa(self):
        otra = crear_empresa(nombre='Embol', slug='embol')
        ajeno = Proyecto.objects.create(empresa=otra, nombre='Ajeno')
        with self.assertRaises(ValidationError):
            AsignacionProyecto(proyecto=ajeno, membresia=self.m).full_clean()



@override_settings(**AJUSTES)
class EstadosPorEmpresaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = crear_empresa(nombre='Tekon', slug='tekon')
        cls.root = User.objects.create_superuser('root-estados@example.com', 'x')

    def setUp(self):
        self.addCleanup(cache.clear)      # la empresa se guarda en caché y el rollback no la limpia
        cache.clear()
        self.client.force_login(self.root)

    def filas(self, *extra, quitar=(), cambios=None):
        """El POST de la pantalla con la lista actual, más filas nuevas (nombre, color, cuenta, orden)."""
        self.a.refresh_from_db()
        filas = [(e['clave'], (cambios or {}).get(e['clave'], e['nombre']), e['color'], e['cuenta'], str(i + 1))
                 for i, e in enumerate(estados.estados_de(self.a))] + [('', *f) for f in extra]
        datos_post = {c: [f[i] for f in filas] for i, c in enumerate(('clave', 'nombre', 'color', 'cuenta', 'orden'))}
        return self.client.post(f'/panel/empresas/{self.a.pk}/estados-proyecto/', {**datos_post, 'quitar': list(quitar)})

    def test_sin_lista_propia_rigen_los_de_siempre(self):
        self.assertEqual([c for c, _ in estados.opciones(self.a)], Proyecto.Estado.values)
        self.assertEqual(estados.claves_que_cuentan(self.a, estados.OBRA, estados.FASES), {'CONSTRUCCION'})
        self.assertNotIn('Ingeniería', [n for _, n in estados.opciones(self.a)])
        self.assertContains(self.client.get(f'/panel/empresas/{self.a.pk}/estados-proyecto/'), 'value="Postergado"')

    def test_agregar_renombrar_ordenar_y_usar_en_un_proyecto(self):
        self.assertEqual(self.filas(('En licitación', 'violeta', 'marcha', '0'),
                                    cambios={'EN_CURSO': 'En ejecución'}).status_code, 302)
        self.a.refresh_from_db()
        self.assertEqual(estados.opciones(self.a)[0], ('E1', 'En licitación'))
        self.assertEqual(estados.claves_que_cuentan(self.a, estados.MARCHA), {'E1', 'EN_CURSO'})
        self.assertNotIn(estados.OBRA, dict(estados.CUENTA))       # «En obra» es solo de las fases
        r = self.client.post('/tekon/proyectos/nuevo/', datos(estado='E1'))
        self.assertEqual(r.status_code, 302)
        p = Proyecto.objects.get(empresa=self.a)
        self.assertEqual((p.estado, p.get_estado_display()), ('E1', 'En licitación'))
        self.assertContains(self.client.get('/tekon/proyectos/?estado=E1&orden=estado'), 'badge-violeta">En licitación<')

    def test_no_se_quita_uno_en_uso_ni_se_repite_un_nombre(self):
        Proyecto.objects.create(empresa=self.a, nombre='Obra', estado='STAND_BY')
        self.assertContains(self.filas(quitar=['STAND_BY']), 'No se puede quitar')
        self.assertContains(self.filas(('posterGADO', 'gris', '', '99')), 'está repetido')
        self.a.refresh_from_db()
        self.assertEqual(self.a.estados_proyecto, [])

    def test_quitado_el_estado_por_defecto_se_usa_el_primero(self):
        self.filas(quitar=['SIN_INICIAR'])
        self.a.refresh_from_db()
        self.assertEqual(estados.clave_inicial(self.a), 'EN_CURSO')
        form = self.client.get('/tekon/proyectos/nuevo/').context['form']
        self.assertEqual(form.initial['estado'], 'EN_CURSO')
        self.assertNotIn('SIN_INICIAR', dict(form.fields['estado'].choices))
        self.assertEqual(self.client.post('/tekon/proyectos/nuevo/', datos(estado='SIN_INICIAR')).status_code, 200)

    def test_solo_el_superusuario_los_define(self):
        u = User.objects.create_user('coord@example.com', 'x')
        agregar_miembro(u, self.a, rol_por_base(self.a, RolBase.COORDINADOR))
        self.client.force_login(u)
        self.assertEqual(self.client.get(f'/panel/empresas/{self.a.pk}/estados-proyecto/').status_code, 403)


@override_settings(**AJUSTES)
class FasesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = crear_empresa(nombre='Tekon', slug='tekon')
        cls.root = User.objects.create_superuser('root-fases@example.com', 'x')

    def setUp(self):
        self.addCleanup(cache.clear)      # la empresa se guarda en caché y el rollback no la limpia
        cache.clear()
        self.client.force_login(self.root)

    def test_se_pide_antes_del_estado_y_se_muestra(self):
        orden = list(self.client.get('/tekon/proyectos/nuevo/').context['form'].fields)
        self.assertEqual(orden.index('estado'), orden.index('fase') + 1)
        self.assertContains(self.client.get('/tekon/proyectos/nuevo/'), 'data-fase-en-marcha="EN_CURSO"')
        r = self.client.post('/tekon/proyectos/nuevo/', datos(estado='STAND_BY', fase='INGENIERIA'))
        self.assertEqual(r.status_code, 302)
        p = Proyecto.objects.get(empresa=self.a)
        self.assertEqual((p.fase, p.estado), ('INGENIERIA', 'STAND_BY'))
        self.assertContains(self.client.get('/tekon/proyectos/?fase=INGENIERIA&orden=fase'), 'Ingeniería')
        self.assertEqual(len(self.client.get('/tekon/proyectos/?fase=CONSTRUCCION').context['pagina']), 0)

    def test_en_obra_es_estado_de_obra_o_en_marcha_en_fase_de_obra(self):
        con = estados.criterio_obra(self.a)
        for estado, fase, es in (('EN_CURSO', 'CONSTRUCCION', True), ('EN_CURSO', 'INGENIERIA', False),
                                 ('STAND_BY', 'CONSTRUCCION', False), ('EN_CURSO', '', False)):
            self.assertEqual(con(estado, fase), es, (estado, fase))

    def test_lista_propia_y_no_se_quita_una_fase_en_uso(self):
        Proyecto.objects.create(empresa=self.a, nombre='Obra', fase='INGENIERIA')
        url = f'/panel/empresas/{self.a.pk}/fases-proyecto/'
        self.assertContains(self.client.get(url), 'value="Ingeniería"')
        solo = {'clave': [''], 'nombre': ['Única'], 'color': ['verde'], 'cuenta': [''], 'orden': ['1']}
        self.assertContains(self.client.post(url, solo), 'No se puede quitar')
        self.a.refresh_from_db()
        self.assertEqual(self.a.fases_proyecto, [])


class SepararFasesMigracionTests(TestCase):
    """La transformación de las listas propias en la migración 0019."""

    def nuevas(self, *filas):
        migracion = import_module('proyectos.migrations.0019_separar_fases_de_estados')
        return migracion.estados_nuevos([dict(zip(('clave', 'nombre', 'color', 'cuenta'), f)) for f in filas])

    def test_la_lista_que_equivale_a_la_nueva_por_defecto_se_restablece(self):
        self.assertEqual(self.nuevas(
            ('SIN_INICIAR', 'Sin iniciar', 'gris', ''), ('EN_CURSO', 'En curso', 'celeste', ''),
            ('STAND_BY', 'Stand by', 'ambar', ''), ('PARALIZADO', 'Paralizado', 'ambar', ''),
            ('CONSTRUCCION', 'Construcción', 'azul', 'obra'), ('CONCLUIDO', 'Concluido', 'verde', 'concluido'),
            ('CANCELADO', 'Cancelado', 'rojo', '')), [])

    def test_una_lista_personalizada_se_conserva_y_gana_en_curso(self):
        r = self.nuevas(('INGENIERIA', 'Diseño', 'violeta', ''), ('E1', 'En revisión', 'gris', ''))
        self.assertEqual([(e['clave'], e['cuenta']) for e in r], [('EN_CURSO', 'marcha'), ('E1', '')])


@override_settings(**AJUSTES)
class FechaDelEstadoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = crear_empresa(nombre='Tekon', slug='tekon')
        cls.root = User.objects.create_superuser('root-fecha@example.com', 'x')
        cls.pmo = User.objects.create_user('pmo-fecha@example.com', 'x')
        agregar_miembro(cls.pmo, cls.a, rol_por_base(cls.a, RolBase.COORDINADOR))

    def setUp(self):
        self.addCleanup(cache.clear)
        cache.clear()
        self.hoy = timezone.localdate()
        self.vieja = self.hoy - timedelta(days=40)
        self.p = Proyecto.objects.create(empresa=self.a, nombre='Obra', estado='EN_CURSO')
        Proyecto.objects.filter(pk=self.p.pk).update(fecha_estado=self.vieja)
        self.p.refresh_from_db()
        self.url = f'/tekon/proyectos/{self.p.pk}/editar/'

    def guardar(self, usuario, **extra):
        self.client.force_login(usuario)
        r = self.client.post(self.url, datos(nombre='Obra', codigo='', **extra))
        self.assertEqual(r.status_code, 302)
        self.p.refresh_from_db()
        return self.p.fecha_estado

    def test_se_anota_al_crear_y_al_cambiar_el_estado_no_al_editar_otra_cosa(self):
        self.assertEqual(Proyecto.objects.create(empresa=self.a, nombre='Nuevo').fecha_estado, self.hoy)
        self.assertEqual(self.guardar(self.pmo, estado='EN_CURSO', fase='INGENIERIA'), self.vieja)
        self.assertEqual(self.guardar(self.pmo, estado='PARALIZADO'), self.hoy)

    def test_se_anota_aunque_se_guarden_solo_algunos_campos(self):
        self.p.estado = 'CONCLUIDO'
        self.p.save(update_fields=['estado'])
        self.p.refresh_from_db()
        self.assertEqual(self.p.fecha_estado, self.hoy)

    def test_quien_no_es_superusuario_no_la_ve_ni_la_cambia(self):
        self.client.force_login(self.pmo)
        self.assertNotIn('fecha_estado', self.client.get(self.url).context['form'].fields)
        self.assertEqual(self.guardar(self.pmo, estado='EN_CURSO', fecha_estado='2020-01-01'), self.vieja)
        self.assertContains(self.client.get(f'/tekon/proyectos/{self.p.pk}/'), 'Estado desde')

    def test_el_superusuario_la_corrige_con_o_sin_cambio_de_estado(self):
        self.client.force_login(self.root)
        self.assertIn('fecha_estado', self.client.get(self.url).context['form'].fields)
        otra = self.hoy - timedelta(days=7)
        self.assertEqual(self.guardar(self.root, estado='EN_CURSO', fecha_estado=otra.isoformat()), otra)
        antes = self.hoy - timedelta(days=3)
        self.assertEqual(self.guardar(self.root, estado='PARALIZADO', fecha_estado=antes.isoformat()), antes)
        # Cambia el estado y deja la fecha que había: vale la de hoy.
        self.assertEqual(self.guardar(self.root, estado='EN_CURSO', fecha_estado=antes.isoformat()), self.hoy)

    def test_no_admite_una_fecha_futura(self):
        self.client.force_login(self.root)
        r = self.client.post(self.url, datos(nombre='Obra', codigo='', estado='EN_CURSO',
                                             fecha_estado=(self.hoy + timedelta(days=1)).isoformat()))
        self.assertContains(r, 'no puede ser futura')

