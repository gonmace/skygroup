from datetime import date

from django.core.cache import cache
from django.test import TestCase, override_settings

from cuentas.models import RolEmpresa, RolPermiso, User
from cuentas.roles import RolBase
from cuentas.services import agregar_miembro, crear_empresa, rol_por_base
from empresas.models import Contratista
from proyectos.models import Proyecto, TipoProyecto

from . import alcance, estado, tipos

AJUSTES = dict(
    SECURE_SSL_REDIRECT=False,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
    STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    },
)


def persona(email, empresa, rol_base, contratista=None):
    u = User.objects.create_user(email, 'x', first_name=email.split('@')[0].title())
    agregar_miembro(u, empresa, rol_por_base(empresa, rol_base), contratista)
    return u


@override_settings(**AJUSTES)
class BaseRegistros(TestCase):
    """Empresa «tekon» (con Registros) con 2 contratistas, todos los roles y proyectos Poste/Torre."""

    @classmethod
    def setUpTestData(cls):
        cls.a = crear_empresa(nombre='Tekon', slug='tekon', modulos=['reg'], termino_proyecto_singular='Sitio',
                              termino_proyecto_plural='Sitios')
        cls.b = crear_empresa(nombre='Otra', slug='otra', modulos=['reg'])
        for empresa in (cls.a, cls.b):   # los tipos de registro se activan por empresa
            for clave in ('txtss', 'construccion'):
                tipos.habilitar(empresa, clave)
        cls.c1 = Contratista.objects.create(empresa=cls.a, nombre='Redes SA', codigo='C1')
        cls.c2 = Contratista.objects.create(empresa=cls.a, nombre='Torres SpA', codigo='C2')
        cls.pmo = persona('pmo@x.cl', cls.a, RolBase.COORDINADOR)
        cls.root = User.objects.create_superuser('root_cfg@x.cl', 'x')   # la configuración es solo del superusuario
        cls.patro = persona('patro@x.cl', cls.a, RolBase.OBSERVADOR)
        cls.dir1 = persona('dir1@x.cl', cls.a, RolBase.COORDINADOR, cls.c1)
        cls.dir2 = persona('dir2@x.cl', cls.a, RolBase.COORDINADOR, cls.c2)
        cls.dir_solo = persona('dirsolo@x.cl', cls.a, RolBase.COORDINADOR)       # director sin contratista
        cls.ito1 = persona('ito1@x.cl', cls.a, RolBase.MIEMBRO, cls.c1)
        cls.ito2 = persona('ito2@x.cl', cls.a, RolBase.MIEMBRO, cls.c1)
        cls.ito3 = persona('ito3@x.cl', cls.a, RolBase.MIEMBRO, cls.c2)
        cls.visita = persona('visita@x.cl', cls.a, RolBase.OBSERVADOR)
        cls.pmo_b = persona('pmob@x.cl', cls.b, RolBase.COORDINADOR)
        cls.poste = TipoProyecto.objects.create(empresa=cls.a, nombre='Poste')
        cls.torre = TipoProyecto.objects.create(empresa=cls.a, nombre='Torre')
        cls.p1 = Proyecto.objects.create(empresa=cls.a, nombre='Poste Norte', codigo='P1', tipo=cls.poste)
        cls.t1 = Proyecto.objects.create(empresa=cls.a, nombre='Torre Sur', codigo='T1', tipo=cls.torre)
        cls.t2 = Proyecto.objects.create(empresa=cls.a, nombre='Torre Este', codigo='T2', tipo=cls.torre)
        cls.pb = Proyecto.objects.create(empresa=cls.b, nombre='Ajeno', codigo='B1')

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)


class AlcanceTests(BaseRegistros):
    def setUp(self):
        super().setUp()
        from reg_txtss.models import RegTxtss
        self.M = RegTxtss
        mk = lambda p, u, e=None: RegTxtss.objects.create(empresa=e or self.a, proyecto=p, user=u)
        self.r1, self.r2 = mk(self.p1, self.ito1), mk(self.t1, self.ito2)
        self.r3 = mk(self.t2, self.ito3)
        self.rb = RegTxtss.objects.create(empresa=self.b, proyecto=self.pb, user=self.pmo_b)

    def ids(self, user, empresa=None):
        return set(alcance.registros_visibles(user, empresa or self.a, self.M.objects.all()).values_list('pk', flat=True))

    def test_miembro_solo_ve_lo_suyo(self):
        self.assertEqual(self.ids(self.ito1), {self.r1.pk})
        self.assertEqual(self.ids(self.ito3), {self.r3.pk})

    def test_director_ve_los_de_su_contratista_y_no_los_de_otro(self):
        self.assertEqual(self.ids(self.dir1), {self.r1.pk, self.r2.pk})
        self.assertEqual(self.ids(self.dir2), {self.r3.pk})

    def test_coordinador_sin_contratista_ve_toda_la_empresa(self):
        self.assertEqual(self.ids(self.dir_solo), {self.r1.pk, self.r2.pk, self.r3.pk})

    def test_coordinador_acotado_no_tiene_capacidades_de_empresa(self):
        from cuentas.capacidades import tiene_capacidad
        for cap in ('reg.alcance.todo', 'empresas.sedes.manage'):
            self.assertTrue(tiene_capacidad(self.dir_solo, cap, self.a), cap)
            self.assertFalse(tiene_capacidad(self.dir1, cap, self.a), cap)
        self.assertTrue(tiene_capacidad(self.dir1, 'reg.alcance.contratista', self.a))
        self.assertFalse(tiene_capacidad(self.dir_solo, 'reg.config.manage', self.a))   # solo el superusuario

    def test_coordinador_observador_y_visita_ven_toda_la_empresa(self):
        todos = {self.r1.pk, self.r2.pk, self.r3.pk}
        for u in (self.pmo, self.patro, self.visita):
            self.assertEqual(self.ids(u), todos, u.email)

    def test_nunca_se_ve_otra_empresa_ni_siquiera_con_alcance_total(self):
        self.assertNotIn(self.rb.pk, self.ids(self.pmo))
        self.assertEqual(self.ids(self.pmo_b, self.b), {self.rb.pk})
        root = User.objects.create_superuser('root@x.cl', 'x')
        self.assertEqual(self.ids(root), {self.r1.pk, self.r2.pk, self.r3.pk})   # superusuario: la empresa pedida

    def test_los_eliminados_no_se_ven(self):
        self.r1.soft_delete()
        self.assertNotIn(self.r1.pk, self.ids(self.pmo))

    def test_la_persona_de_varias_empresas_no_cruza_contratistas(self):
        """Un Coordinador de C1 en Tekon que es Miembro de «Otra» no hereda alcance allá."""
        agregar_miembro(self.dir1, self.b, rol_por_base(self.b, RolBase.MIEMBRO))
        self.assertEqual(self.ids(self.dir1, self.b), set())

    def test_escritura_exige_permiso_alcance_y_no_estar_concluido(self):
        self.assertTrue(alcance.puede_escribir(self.ito1, self.r1))
        self.assertFalse(alcance.puede_escribir(self.ito1, self.r2))      # fuera de alcance
        self.assertFalse(alcance.puede_escribir(self.visita, self.r1))    # ve pero no escribe
        self.assertFalse(alcance.puede_escribir(self.patro, self.r1))
        self.r1.concluido = True
        self.assertFalse(alcance.puede_escribir(self.ito1, self.r1))      # concluido = solo lectura

    def test_responsables_posibles(self):
        emails = lambda u: sorted(x.email for x in alcance.responsables_posibles(u, self.a))
        self.assertEqual(emails(self.pmo), ['ito1@x.cl', 'ito2@x.cl', 'ito3@x.cl'])
        self.assertEqual(emails(self.dir1), ['ito1@x.cl', 'ito2@x.cl'])    # solo su contratista
        self.assertEqual(emails(self.dir2), ['ito3@x.cl'])

    def test_un_rol_personalizado_puede_ampliar_el_alcance(self):
        rol = RolEmpresa.objects.create(empresa=self.a, nombre='Supervisor', rol_base=RolBase.MIEMBRO)
        RolPermiso.objects.create(rol_empresa=rol, capacidad='reg.alcance.todo', habilitado=True)
        u = User.objects.create_user('sup@x.cl', 'x')
        agregar_miembro(u, self.a, rol)
        self.assertEqual(self.ids(u), {self.r1.pk, self.r2.pk, self.r3.pk})


class EstadoTests(BaseRegistros):
    def test_sin_datos_es_rojo_concluido_es_verde(self):
        from reg_txtss.models import RegTxtss
        r = RegTxtss.objects.create(empresa=self.a, proyecto=self.p1, user=self.ito1)
        self.assertEqual(estado.color_estado(RegTxtss.objects.with_estado().get(pk=r.pk)), 'rojo')
        r.concluido = True
        r.save()
        self.assertEqual(estado.color_estado(RegTxtss.objects.with_estado().get(pk=r.pk)), 'verde')

    def test_las_fuentes_de_datos_de_otras_apps_vuelven_amarillo(self):
        from django.db.models import Exists, OuterRef
        from reg_txtss.models import RegTxtss
        r = RegTxtss.objects.create(empresa=self.a, proyecto=self.p1, user=self.ito1)
        otra = RegTxtss.objects.create(empresa=self.a, proyecto=self.t1, user=self.ito1)
        # Fuente de prueba: «tiene datos» si el proyecto es p1 (simula fotos/pasos).
        fuente = lambda modelo: Exists(modelo.objects.filter(pk=OuterRef('pk'), proyecto=self.p1))
        estado.registrar_fuente(fuente)
        self.addCleanup(estado._FUENTES.remove, fuente)
        qs = {x.pk: estado.color_estado(x) for x in RegTxtss.objects.with_estado()}
        self.assertEqual((qs[r.pk], qs[otra.pk]), ('amarillo', 'rojo'))
        RegTxtss.objects.filter(pk=r.pk).update(concluido=True)
        self.assertEqual(estado.color_estado(RegTxtss.objects.with_estado().get(pk=r.pk)), 'verde')   # concluido gana

    def test_dos_fuentes_se_combinan_con_o(self):
        from django.db.models import Exists, OuterRef
        from reg_txtss.models import RegTxtss
        r = RegTxtss.objects.create(empresa=self.a, proyecto=self.p1, user=self.ito1)
        f1 = lambda m: Exists(m.objects.filter(pk=OuterRef('pk'), proyecto__codigo='NO-EXISTE'))
        f2 = lambda m: Exists(m.objects.filter(pk=OuterRef('pk'), proyecto__codigo='P1'))
        for f in (f1, f2):
            estado.registrar_fuente(f)
            self.addCleanup(estado._FUENTES.remove, f)
        self.assertEqual(estado.color_estado(RegTxtss.objects.with_estado().get(pk=r.pk)), 'amarillo')


class ConfigYModuloTests(BaseRegistros):
    def test_solo_el_superusuario_configura(self):
        for u in (self.pmo, self.dir1, self.ito1, self.visita):
            self.client.force_login(u)
            for url in ('/tekon/registros/config/', '/tekon/registros/config/tipos-de-registro/'):
                self.assertEqual(self.client.get(url).status_code, 403, (u.email, url))
        self.client.force_login(self.root)
        self.assertEqual(self.client.get('/tekon/registros/config/tipos-de-registro/').status_code, 200)
        # La URL de siempre lleva a los tipos de proyecto, que se gestionan solo en Proyectos.
        self.assertRedirects(self.client.get('/tekon/registros/config/'), '/tekon/proyectos/tipos/')

    def test_el_administrador_no_configura_registros(self):
        adm = User.objects.create_user('adm@example.com', 'x')
        adm.empresas_administradas.add(self.a)
        self.client.force_login(adm)
        for url in ('/tekon/registros/config/tipos-de-registro/', '/tekon/registros/config/pasos/'):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_tipos_de_proyecto_titula_por_el_nombre_del_campo_de_la_empresa(self):
        self.client.force_login(self.root)
        url = '/tekon/proyectos/tipos/'
        html = self.client.get(url).content.decode()
        self.assertIn('Agregar tipo de estructura', html)       # nombre de partida del campo
        self.assertNotIn('Tipo con Construcción', html)         # eso no aplica
        self.assertNotIn('Aún no hay tipos', html)              # hay tipos definidos (Poste, Torre)
        from proyectos.models import Proyecto
        Proyecto.objects.filter(empresa=self.a).update(tipo=None)
        self.a.tipos_proyecto.all().delete()
        self.assertIn('Aún no hay tipos', self.client.get(url).content.decode())
        self.a.campos_proyecto = {'tipo': {'usar': True, 'nombre': 'Clase de obra'}}
        self.a.save()
        self.assertIn('Agregar clase de obra', self.client.get(url).content.decode())

    def test_define_y_elimina_tipos_desde_la_configuracion(self):
        self.client.force_login(self.root)
        r = self.client.post('/tekon/proyectos/tipos/', {'nombre': 'Rooftop', 'orden': 5})
        self.assertRedirects(r, '/tekon/proyectos/tipos/', fetch_redirect_response=False)
        rooftop = TipoProyecto.objects.get(empresa=self.a, nombre='Rooftop')
        self.assertEqual(self.client.post('/tekon/proyectos/tipos/', {'nombre': 'rooftop', 'orden': 0}).status_code, 200)  # repetido
        self.assertEqual(TipoProyecto.objects.filter(empresa=self.a, nombre__iexact='rooftop').count(), 1)
        self.client.post(f'/tekon/proyectos/tipos/{self.torre.pk}/eliminar/')   # tiene proyectos: no se borra
        self.assertTrue(TipoProyecto.objects.filter(pk=self.torre.pk).exists())
        self.client.post(f'/tekon/proyectos/tipos/{rooftop.pk}/eliminar/')
        self.assertFalse(TipoProyecto.objects.filter(pk=rooftop.pk).exists())
        ajeno = TipoProyecto.objects.create(empresa=self.b, nombre='Ajeno')
        self.assertEqual(self.client.post(f'/tekon/proyectos/tipos/{ajeno.pk}/eliminar/').status_code, 404)
        self.client.force_login(self.ito1)
        self.assertEqual(self.client.post(f'/tekon/proyectos/tipos/{self.poste.pk}/eliminar/').status_code, 403)

    def test_modulo_no_habilitado_es_404(self):
        sin = crear_empresa(nombre='Sin', slug='sinreg', modulos=['tar'])
        u = persona('x@sin.cl', sin, RolBase.COORDINADOR)
        self.client.force_login(u)
        for url in ('/sinreg/registros/', '/sinreg/registros/txtss/', '/sinreg/registros/construccion/'):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_inicio_resume_solo_lo_que_ve_cada_rol(self):
        from reg_txtss.models import RegTxtss
        RegTxtss.objects.create(empresa=self.a, proyecto=self.p1, user=self.ito1)
        RegTxtss.objects.create(empresa=self.a, proyecto=self.t1, user=self.ito3, concluido=True)
        self.client.force_login(self.ito1)
        tarjetas = {t['nombre']: t for t in self.client.get('/tekon/registros/').context['tarjetas']}
        self.assertEqual((tarjetas['TX/TSS Poste']['reportes'], tarjetas['TX/TSS Poste']['vacios'], tarjetas['TX/TSS Poste']['sitios']), (1, 1, 1))
        self.client.force_login(self.pmo)
        tarjetas = {t['nombre']: t for t in self.client.get('/tekon/registros/').context['tarjetas']}
        poste, torre = tarjetas['TX/TSS Poste'], tarjetas['TX/TSS Torre']   # una tarjeta por tipo de proyecto
        self.assertEqual((poste['reportes'], poste['vacios'], poste['concluidos'], poste['sitios']), (1, 1, 0, 1))
        self.assertEqual((torre['reportes'], torre['vacios'], torre['concluidos'], torre['sitios']), (1, 0, 1, 1))
        self.assertFalse(tarjetas['Construcción']['con_estados'])   # construcción no usa vacío/en proceso/concluido

    def test_menu_del_modulo_segun_capacidades(self):
        nombres = lambda u: [i['nombre'] for i in (self.client.force_login(u) or self.client.get('/tekon/registros/')).context['menu_lateral']]
        for u in (self.pmo, self.ito1):   # Configuración, Pasos y Plantillas son solo del superusuario
            for admin in ('Configuración', 'Tipos de registro', 'Pasos', 'Plantillas'):
                self.assertNotIn(admin, nombres(u), (u.email, admin))
        root = nombres(self.root)
        self.assertIn('Configuración', root)          # una sola entrada: Pasos y Plantillas son sus pestañas
        self.assertNotIn('Pasos', root)
        self.assertNotIn('Plantillas', root)
        self.assertEqual(root[-1], 'Roles-Registros')                                # «Roles» va siempre al pie
        self.assertEqual(nombres(self.ito1), ['Resumen', 'TX/TSS', 'Construcción',
                                              'Supervisión Campo', 'Hallazgos'])   # los tipos de proyecto son pestañas; solo los tipos activos

    def test_registros_aparece_como_aplicacion_disponible(self):
        self.client.force_login(self.ito1)
        estados = {m['codigo']: m['estado'] for m in self.client.get('/tekon/').context['lanzador_modulos']}
        self.assertEqual(estados['reg'], 'disponible')


class PanelConstruccionTests(BaseRegistros):
    """Panel de Construcción del inicio de Registros (port del dashboard de reg.tekon-rl.cl)."""

    def setUp(self):
        super().setUp()
        from datetime import timedelta
        from django.utils import timezone
        from proyectos.models import ProyectoUbicacion
        from reg_construccion.models import RegConstruccion
        hoy = timezone.localdate()
        ProyectoUbicacion.objects.create(proyecto=self.p1, etiqueta='Mandato', lat='-33.1', lon='-70.1')
        ProyectoUbicacion.objects.create(proyecto=self.p1, etiqueta='Construcción', lat='-33.5', lon='-70.5')
        Proyecto.objects.filter(pk__in=[self.p1.pk, self.t1.pk]).update(estado='EN_CURSO', fase='CONSTRUCCION')
        self.t2.estado = Proyecto.Estado.CONCLUIDO
        self.t2.save()
        # (el avance lo recalcula la tabla de avance al guardar, por eso se fija con update)
        # p1: en obra, última visita hace 20 días al 40 %; t1: en obra, visita reciente al 80 %; t2: concluido.
        RegConstruccion.objects.create(empresa=self.a, proyecto=self.p1, user=self.ito1, contratista=self.c1,
                                       fecha=hoy - timedelta(days=20), avance_pct=40)
        RegConstruccion.objects.create(empresa=self.a, proyecto=self.t1, user=self.ito3, contratista=self.c2,
                                       fecha=hoy - timedelta(days=2), avance_pct=80)
        RegConstruccion.objects.create(empresa=self.a, proyecto=self.t2, user=self.ito3, contratista=self.c2,
                                       fecha=hoy - timedelta(days=5), avance_pct=100, concluido=True)
        for proyecto, pct in ((self.p1, 40), (self.t1, 80), (self.t2, 100)):
            RegConstruccion.objects.filter(proyecto=proyecto).update(avance_pct=pct)

    def contexto(self, user):
        self.client.force_login(user)
        return self.client.get('/tekon/registros/').context

    def test_kpis_y_listas_para_quien_ve_todo(self):
        c = self.contexto(self.pmo)
        k = c['kpis']
        self.assertEqual((k['proyectos'], k['en_obra'], k['concluidos']), (3, 2, 1))
        self.assertEqual(k['avance_en_obra'], 60)
        self.assertEqual((k['visitas_30'], k['total_visitas'], k['sin_visita'], k['sin_concluir']), (3, 3, 1, 2))
        self.assertEqual([f['proyecto__codigo'] for f in c['menor_avance']], ['P1', 'T1'])
        self.assertEqual([f['proyecto__codigo'] for f in c['sin_visita_reciente']], ['P1'])
        self.assertEqual({g['codigo']: g['proyectos'] for g in c['contratistas']}, {'C1': 1, 'C2': 2})
        self.assertEqual(sum(e['n'] for e in c['estados']), 3)

    def test_la_tarjeta_cuenta_sitios_y_no_visitas(self):
        from reg_construccion.models import RegConstruccion
        RegConstruccion.objects.create(empresa=self.a, proyecto=self.p1, user=self.ito1, contratista=self.c1,
                                       fecha=date(2026, 1, 5))        # segunda visita (antigua) del mismo sitio
        RegConstruccion.objects.filter(proyecto=self.p1).update(avance_pct=40)   # al crear se recalcula
        tarjeta = next(t for t in self.contexto(self.pmo)['tarjetas'] if t['nombre'] == 'Construcción')
        self.assertEqual([texto for _, texto in tarjeta['por_obra']], ['En curso 2', 'Concluido 1'])
        self.assertEqual(tarjeta['avance_medio'], 60)

    def test_el_alcance_acota_el_panel(self):
        self.assertEqual(self.contexto(self.ito1)['kpis']['proyectos'], 1)     # solo lo suyo
        self.assertEqual(self.contexto(self.dir2)['kpis']['proyectos'], 2)     # solo su contratista
        self.assertEqual(self.contexto(self.dir1)['kpis']['proyectos'], 1)

    def test_mapa_prefiere_la_ubicacion_de_construccion(self):
        puntos = {p['codigo']: p for p in self.contexto(self.pmo)['puntos']}
        self.assertEqual(list(puntos), ['P1'])   # los demás no tienen ubicación
        self.assertEqual((puntos['P1']['lat'], puntos['P1']['lon']), (-33.5, -70.5))
        self.assertIn('Redes SA', puntos['P1']['detalle'])

    def test_otra_empresa_no_ve_datos_ajenos(self):
        self.client.force_login(self.pmo_b)
        c = self.client.get('/otra/registros/').context
        self.assertEqual(c['kpis']['proyectos'], 0)
        self.assertEqual(c['puntos'], [])
        self.assertEqual(c['actividad'], [])


class AdministradorSoloLecturaTests(BaseRegistros):
    """El administrador de sistema (Plataforma → Administradores) que no es miembro ve todos los registros de la
    empresa, pero no carga datos, concluye, reabre ni elimina registros. La excepción son las fotos, que sí gestiona."""

    def setUp(self):
        super().setUp()
        from reg_construccion.models import RegConstruccion
        from reg_txtss.models import RegTxtss
        self.adm = User.objects.create_user('adm@x.cl', 'x')
        self.adm.empresas_administradas.add(self.a)
        self.tx = RegTxtss.objects.create(empresa=self.a, proyecto=self.p1, user=self.ito1)
        self.co = RegConstruccion.objects.create(empresa=self.a, proyecto=self.t1, user=self.ito2)

    def get(self, ruta, user=None):
        self.client.force_login(user or self.adm)
        return self.client.get(f'/tekon/registros/{ruta}')

    def post(self, ruta):
        self.client.force_login(self.adm)
        return self.client.post(f'/tekon/registros/{ruta}')

    def test_ve_resumen_listas_detalle_y_pdf_de_toda_la_empresa(self):
        for ruta in ('', 'txtss/', 'construccion/', f'txtss/{self.tx.pk}/', f'construccion/{self.co.pk}/',
                     f'txtss/{self.tx.pk}/pdf/', f'construccion/{self.co.pk}/pdf/', f'txtss/{self.tx.pk}/fotos/general/',
                     'imagenes/'):
            self.assertEqual(self.get(ruta).status_code, 200, ruta)
        for ruta in ('config/', 'config/tipos-de-registro/'):      # la configuración es solo del superusuario
            self.assertEqual(self.get(ruta).status_code, 403, ruta)

    def test_no_ve_registros_de_otra_empresa(self):
        from reg_txtss.models import RegTxtss
        ajeno = RegTxtss.objects.create(empresa=self.b, proyecto=self.pb, user=self.pmo_b)
        self.assertEqual(self.get(f'txtss/{ajeno.pk}/').status_code, 404)

    def test_gestiona_fotos_mientras_el_registro_no_este_concluido(self):
        ruta = f'txtss/{self.tx.pk}/fotos/general/subir/'
        self.assertEqual(self.post(ruta).status_code, 302)   # sin archivos: vuelve a la galería con el aviso
        type(self.tx).objects.filter(pk=self.tx.pk).update(concluido=True)
        self.assertEqual(self.post(ruta).status_code, 403)

    def test_no_edita_concluye_reabre_ni_elimina(self):
        for ruta in (f'txtss/{self.tx.pk}/concluir/', f'txtss/{self.tx.pk}/eliminar/', f'txtss/{self.tx.pk}/formatear/',
                     f'txtss/{self.tx.pk}/fecha/', f'txtss/{self.tx.pk}/responsable/', f'construccion/{self.co.pk}/concluir/',
                     f'construccion/{self.co.pk}/eliminar/',
                     f'txtss/{self.tx.pk}/paso/sitio/guardar/', 'txtss/activar/'):
            self.assertEqual(self.post(ruta).status_code, 403, ruta)
        self.tx.refresh_from_db()
        self.assertFalse(self.tx.concluido)
        self.assertFalse(self.tx.is_deleted)

    def test_el_administrador_de_otra_empresa_no_entra(self):
        otro = User.objects.create_user('otro@x.cl', 'x')
        otro.empresas_administradas.add(self.b)
        self.assertEqual(self.get('', otro).status_code, 403)
        self.assertEqual(self.get('txtss/', otro).status_code, 403)

    def test_los_cargos_no_cambian(self):
        """La lectura para administradores no altera lo que tienen los cargos: el Observador sigue sin editar."""
        self.assertEqual(self.get('txtss/', self.patro).status_code, 200)
        self.client.force_login(self.patro)
        self.assertEqual(self.client.post(f'/tekon/registros/txtss/{self.tx.pk}/concluir/').status_code, 403)
